"""Contract tests for parsing Ollama's documented completed chat response."""

from types import SimpleNamespace

import httpx
import pytest

from deepinvestigator.llm.models import ChatMessage, CompletionRequest
from deepinvestigator.llm.providers import OllamaProvider, OllamaStructuredOptions, ProviderError


def test_ollama_response_parses_tool_call_and_usage() -> None:
    """The adapter normalizes Ollama's function-call response shape."""
    response = OllamaProvider._parse_response(
        {
            "message": {
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "echo_objective",
                            "arguments": {"objective": "Inspect this asset."},
                        }
                    }
                ],
            },
            "prompt_eval_count": 9,
            "eval_count": 3,
        }
    )

    assert response.tool_calls[0].name == "echo_objective"
    assert response.tool_calls[0].arguments == {"objective": "Inspect this asset."}
    assert response.input_tokens == 9
    assert response.output_tokens == 3


def test_ollama_response_rejects_invalid_tool_arguments() -> None:
    """Malformed provider payloads fail before reaching the registry."""
    payload = {
        "message": {"tool_calls": [{"function": {"name": "echo_objective", "arguments": "{"}}]}
    }

    try:
        OllamaProvider._parse_response(payload)
    except ProviderError as error:
        assert str(error) == "Ollama returned invalid tool-call JSON"
    else:
        raise AssertionError("Expected invalid tool-call JSON to be rejected")


def test_default_payload_remains_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []

    def post(_url: str, **kwargs: object) -> SimpleNamespace:
        sent.append(kwargs)
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"message": {"content": "ok"}},
        )

    monkeypatch.setattr("deepinvestigator.llm.providers.httpx.post", post)
    result = OllamaProvider().complete(
        CompletionRequest(
            model="llama3:instruct", messages=[ChatMessage(role="user", content="Hi")]
        )
    )
    assert sent[0]["json"] == {
        "model": "llama3:instruct",
        "messages": [{"role": "user", "content": "Hi"}],
        "stream": False,
    }
    assert sent[0]["timeout"] == 30.0
    assert result.stop_reason == "end_turn" and result.load_duration_ns is None


def test_opt_in_structured_payload_and_server_metadata(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = []

    def post(_url: str, **kwargs: object) -> SimpleNamespace:
        sent.append(kwargs)
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "model": "llama3:instruct",
                "done": True,
                "done_reason": "stop",
                "message": {"content": '{"verdict":"insufficient_evidence"}'},
                "load_duration": 123,
                "total_duration": 456,
                "prompt_eval_count": 30,
                "eval_count": 8,
            },
        )

    monkeypatch.setattr("deepinvestigator.llm.providers.httpx.post", post)
    schema = {"type": "object", "additionalProperties": False, "properties": {}}
    options = {
        "temperature": 0,
        "seed": 42,
        "num_ctx": 2048,
        "num_predict": 128,
        "num_gpu": 0,
        "num_thread": 4,
    }
    provider = OllamaProvider(
        timeout_seconds=180,
        structured=OllamaStructuredOptions(schema=schema, generation=options, keep_alive="5m"),
    )
    request = CompletionRequest(
        model="llama3:instruct", messages=[ChatMessage(role="user", content="Hi")]
    )
    result = provider.complete(request)
    assert sent[0]["json"] == {
        "model": "llama3:instruct",
        "messages": [{"role": "user", "content": "Hi"}],
        "stream": False,
        "format": schema,
        "options": options,
        "keep_alive": "5m",
        "truncate": False,
        "shift": False,
    }
    assert sent[0]["timeout"] == 180
    assert result.load_duration_ns == 123 and result.server_total_duration_ns == 456
    assert result.provider_done_reason == "stop"


def test_structured_options_reject_unsupported_or_invalid_settings() -> None:
    schema = {"type": "object", "additionalProperties": False}
    settings = {
        "temperature": 0,
        "seed": 42,
        "num_ctx": 2048,
        "num_predict": 128,
        "num_gpu": 0,
        "num_thread": 4,
    }
    with pytest.raises(ValueError, match="six keys"):
        OllamaStructuredOptions(schema, settings | {"unsupported": 1}, "5m")
    with pytest.raises(ValueError, match="num_thread"):
        OllamaStructuredOptions(schema, settings | {"num_thread": 0}, "5m")
    with pytest.raises(ValueError, match="truncation"):
        OllamaStructuredOptions(schema, settings, "5m", truncate=True)


@pytest.mark.parametrize("change", ["done", "done_reason", "model", "load_duration"])
def test_structured_response_rejects_incomplete_or_wrong_model(change: str) -> None:
    payload = {
        "model": "llama3:instruct",
        "done": True,
        "done_reason": "stop",
        "message": {"content": "{}"},
        "load_duration": 123,
        "total_duration": 456,
        "prompt_eval_count": 1,
        "eval_count": 1,
    }
    payload[change] = {
        "done": False,
        "done_reason": "length",
        "model": "other",
        "load_duration": None,
    }[change]
    with pytest.raises(ProviderError, match="incomplete"):
        OllamaProvider._parse_response(payload, model_id="llama3:instruct", strict=True)


def test_structured_invalid_json_and_context_http_error_are_permanent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = {
        "temperature": 0,
        "seed": 42,
        "num_ctx": 2048,
        "num_predict": 128,
        "num_gpu": 0,
        "num_thread": 4,
    }
    provider = OllamaProvider(
        structured=OllamaStructuredOptions(
            {"type": "object", "additionalProperties": False}, settings, "5m"
        )
    )
    request = CompletionRequest(model="llama3:instruct", messages=[ChatMessage(role="user")])
    monkeypatch.setattr(
        "deepinvestigator.llm.providers.httpx.post",
        lambda *_args, **_kwargs: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: (_ for _ in ()).throw(ValueError("bad JSON")),
        ),
    )
    with pytest.raises(ProviderError, match="malformed JSON"):
        provider.complete(request)

    def rejected(*_args: object, **_kwargs: object) -> httpx.Response:
        return httpx.Response(
            400,
            request=httpx.Request("POST", "http://127.0.0.1:11434/api/chat"),
        )

    monkeypatch.setattr("deepinvestigator.llm.providers.httpx.post", rejected)
    with pytest.raises(ProviderError) as error:
        provider.complete(request)
    assert not error.value.retryable
    with pytest.raises(ProviderError, match="non-object"):
        OllamaProvider._parse_response([], model_id="llama3:instruct", strict=True)
