"""Contract tests for parsing Ollama's documented completed chat response."""

from deepinvestigator.llm.providers import OllamaProvider, ProviderError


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
