from __future__ import annotations

import contextlib
import hashlib
import json
import os
import socket
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from deepinvestigator.vision.language import (
    TASK,
    FakeVisualLanguageModel,
    VisualConfiguration,
    VisualOperationError,
)
from deepinvestigator.vision.local_vlm import (
    FILES,
    PROMPT,
    REVISION,
    GenerationStats,
    LocalSmolVLM,
    LocalVLMSettings,
    OutputDiagnosticError,
    generation_fingerprint,
    validate_output,
    verify_snapshot,
)
from deepinvestigator.vision.vlm_memory import sample_memory
from deepinvestigator.vision.vlm_worker import VisualWorker, WorkerSettings


def configuration() -> VisualConfiguration:
    return VisualConfiguration(
        model_id="fake",
        revision="test",
        weight_hashes=("a" * 64,),
        processor_hash="b" * 64,
        prompt_hash="c" * 64,
        generation_hash="d" * 64,
        runtime_hash="e" * 64,
    )


def output() -> str:
    return FakeVisualLanguageModel().describe(Image.new("RGB", (1, 1)), TASK)


class Tensor:
    def __init__(self, values: list[list[int]]) -> None:
        self.values = values
        self.shape = (len(values), len(values[0]))

    def __eq__(self, other: object) -> Tensor:  # type: ignore[override]
        return Tensor([[int(v == other) for v in row] for row in self.values])

    def sum(self) -> SimpleNamespace:
        return SimpleNamespace(item=lambda: sum(sum(row) for row in self.values))

    def __getitem__(self, key: tuple[int, slice]) -> list[SimpleNamespace]:
        row, selection = key
        return [SimpleNamespace(item=lambda v=v: v) for v in self.values[row][selection]]


class Processor:
    image_seq_len = 64
    image_token_id = 49190

    def __init__(self) -> None:
        self.raw = output()
        self.visual = 64
        self.pixels = (1, 1, 3, 512, 512)
        self.count = 70
        self.decoded = 0
        self.image_processor = SimpleNamespace(do_image_splitting=False)

    def apply_chat_template(self, messages: Any, **kwargs: Any) -> str:
        assert messages[0]["content"][1]["text"] == PROMPT
        assert kwargs == {"tokenize": False, "add_generation_prompt": True}
        return "<image>fixed prompt"

    def __call__(self, **kwargs: Any) -> dict[str, Any]:
        assert kwargs["truncation"] is False and kwargs["padding"] is False
        assert "do_image_splitting" not in kwargs
        assert self.image_processor.do_image_splitting is False
        assert kwargs["max_image_size"] == {"longest_edge": 512}
        assert len(kwargs["images"]) == len(kwargs["images"][0]) == 1
        ids = [49190] * self.visual + [3] * (self.count - self.visual)
        return {
            "input_ids": Tensor([ids]),
            "pixel_values": SimpleNamespace(shape=self.pixels),
            "attention_mask": Tensor([[1] * self.count]),
        }

    def decode(self, tokens: Any, **kwargs: Any) -> str:
        self.decoded = len(tokens)
        assert kwargs == {"skip_special_tokens": True, "clean_up_tokenization_spaces": False}
        return self.raw


class Model:
    config = SimpleNamespace(image_token_id=49190)

    def __init__(self) -> None:
        self.eos = 49279
        self.calls = 0

    def to(self, **kwargs: Any) -> Model:
        assert kwargs == {"device": "cpu", "dtype": "fp32"}
        return self

    def eval(self) -> Model:
        return self

    def generate(self, **kwargs: Any) -> Tensor:
        assert kwargs["do_sample"] is False and kwargs["num_beams"] == 1
        assert kwargs["max_new_tokens"] == 384
        self.calls += 1
        return Tensor([kwargs["input_ids"].values[0] + [4, self.eos]])


def test_local_only_loading(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import deepinvestigator.vision.local_vlm as module

    calls: list[dict[str, Any]] = []
    model, processor = Model(), Processor()

    def loader(result: Any) -> Any:
        def load(path: str, **kwargs: Any) -> Any:
            assert path == str(tmp_path)
            calls.append(kwargs)
            return result

        return SimpleNamespace(from_pretrained=load)

    monkeypatch.setattr(module, "verify_snapshot", lambda _: {name: "a" * 64 for name in FILES})
    monkeypatch.setattr(
        module.importlib.metadata,
        "version",
        lambda name: "4.57.6" if name == "transformers" else "test",
    )
    threads: list[int] = []
    torch = SimpleNamespace(
        float32="fp32",
        set_num_threads=threads.append,
        set_num_interop_threads=lambda n: None,
        use_deterministic_algorithms=lambda b: None,
        inference_mode=contextlib.nullcontext,
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(
        sys.modules,
        "transformers",
        SimpleNamespace(
            AutoProcessor=loader(processor), SmolVLMForConditionalGeneration=loader(model)
        ),
    )
    adapter = LocalSmolVLM.load(LocalVLMSettings(snapshot=str(tmp_path)))
    assert threads == [4]
    assert all(c["local_files_only"] and c["trust_remote_code"] is False for c in calls)
    assert calls[1]["use_safetensors"] is True
    assert calls[1]["dtype"] == "fp32" and "torch_dtype" not in calls[1]
    assert adapter.configuration.revision == REVISION
    assert adapter.describe(Image.new("RGB", (4, 3)), TASK) == output()
    assert processor.decoded == 2 and adapter.stats.visual_tokens == 64


def adapter() -> LocalSmolVLM:
    return LocalSmolVLM(
        LocalVLMSettings(snapshot="unused"),
        Model(),
        Processor(),
        SimpleNamespace(inference_mode=contextlib.nullcontext),
        configuration(),
    )


@pytest.mark.parametrize("missing", ["torch", "transformers"])
def test_missing_optional_dependency_is_sanitized(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    import deepinvestigator.vision.local_vlm as module

    monkeypatch.setattr(module, "verify_snapshot", lambda _: {name: "a" * 64 for name in FILES})

    def optional_import(name: str) -> Any:
        if name == missing:
            raise ModuleNotFoundError("Optional package unavailable")
        return SimpleNamespace()

    monkeypatch.setattr(module.importlib, "import_module", optional_import)
    with pytest.raises(VisualOperationError, match="incompatible_model"):
        LocalSmolVLM.load(LocalVLMSettings(snapshot="unused"))


@pytest.mark.parametrize("case", ["json", "truncated", "visual", "pixels", "tokens", "spatial"])
def test_generation_rejections(case: str) -> None:
    instance = adapter()
    if case == "json":
        instance.processor.raw = "invalid"
    elif case == "truncated":
        instance.model.eos = 5
    elif case == "visual":
        instance.processor.visual = 63
    elif case == "pixels":
        instance.processor.pixels = (1, 5, 3, 512, 512)
    elif case == "tokens":
        instance.processor.count = 1600
    else:
        instance.processor.raw = json.dumps(
            {
                "status": "observed",
                "description": "x",
                "observations": [
                    {
                        "text": "x",
                        "uncertainty": "clear",
                        "spatial_reference": {"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                    }
                ],
                "appearance": "visible_irregularity",
                "limitations": [],
            }
        )
    with pytest.raises(VisualOperationError):
        instance.describe(Image.new("RGB", (4, 3)), TASK)


def test_snapshots_and_fingerprints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import deepinvestigator.vision.local_vlm as module

    settings = LocalVLMSettings(snapshot=str(tmp_path))
    with pytest.raises(VisualOperationError, match="unavailable"):
        verify_snapshot(settings)
    (tmp_path / "model.safetensors").write_bytes(b"abc")
    expected = hashlib.sha256(b"abc").hexdigest()
    monkeypatch.setattr(module, "FILES", {"model.safetensors": (3, expected)})
    assert verify_snapshot(settings) == {"model.safetensors": expected}
    (tmp_path / "model.safetensors").write_bytes(b"bad")
    with pytest.raises(VisualOperationError):
        verify_snapshot(settings)
    with pytest.raises(VisualOperationError):
        verify_snapshot(settings.model_copy(update={"revision": "main"}))
    (tmp_path / "remote.py").write_text("bad")
    with pytest.raises(VisualOperationError):
        verify_snapshot(settings)


@dataclass
class FixtureFactory:
    mode: str = "ok"

    def __call__(self) -> FixtureResident:
        if self.mode == "slow_load":
            time.sleep(2)
        return FixtureResident(self.mode)


class FixtureResident:
    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.configuration = configuration()
        self.stats = GenerationStats()
        self.calls = 0
        self.pilot_text: str | None = None

    def describe(self, image: Image.Image, task: Any) -> str:
        assert image.mode == "RGB" and image.info == {} and not getattr(image, "filename", None)
        assert task == TASK
        if self.mode == "diagnostics":
            self.pilot_text = "private generated text"
        if self.mode == "slow":
            time.sleep(2)
        if self.mode == "crash":
            os._exit(7)
        if self.mode == "bad":
            return "invalid"
        self.calls += 1
        self.stats = GenerationStats(input_tokens=64, output_tokens=self.calls, visual_tokens=64)
        if self.mode == "recover" and self.calls == 2:
            self.pilot_text = '{"status":"observed"}'
            return self.pilot_text
        if self.mode == "resource":
            raise MemoryError("private")
        return output()


def limits(**kwargs: Any) -> WorkerSettings:
    return WorkerSettings(min_available_bytes=0, reserve_bytes=0, **kwargs)


def test_resident_worker_repeated_requests_and_cleanup() -> None:
    worker = VisualWorker(FixtureFactory(), limits())
    with worker:
        pid = worker.process.pid if worker.process else None
        assert worker.configuration == configuration()
        assert worker.available_before_load > 0
        for expected in (1, 2):
            assert worker.describe(Image.new("RGB", (2, 2)), TASK) == output()
            assert worker.stats.output_tokens == expected
            assert worker.process and worker.process.pid == pid
        assert worker.memory and worker.memory.peak_bytes > 0
    assert worker.cleaned and worker.process is None
    worker.close()


@pytest.mark.parametrize(
    ("mode", "code"),
    [("slow", "timeout"), ("crash", "inference_failed"), ("resource", "resource_limit")],
)
def test_worker_failures_terminate(mode: str, code: str) -> None:
    worker = VisualWorker(FixtureFactory(mode), limits(inference_seconds=0.25))
    worker.start()
    with pytest.raises(VisualOperationError, match=code):
        worker.describe(Image.new("RGB", (2, 2)), TASK)
    assert worker.cleaned and worker.process is None
    worker.close()


def test_valid_rejected_valid_same_healthy_worker() -> None:
    worker = VisualWorker(FixtureFactory("recover"), limits())
    with worker:
        pid = worker.pid
        assert worker.describe(Image.new("RGB", (1, 1)), TASK) == output()
        with pytest.raises(VisualOperationError, match="invalid_output"):
            worker.describe(Image.new("RGB", (1, 1)), TASK)
        assert not worker.cleaned and worker.process and worker.process.is_alive()
        assert worker.describe(Image.new("RGB", (1, 1)), TASK) == output()
        assert worker.stats.output_tokens == 3 and worker.pid == pid
    assert worker.cleaned


def corrupt_request_worker(sock: socket.socket, factory: FixtureFactory) -> None:
    from deepinvestigator.vision.vlm_worker import WorkerReply, _child_send, _read

    _child_send(
        sock, WorkerReply(status="ready", configuration=configuration(), memory=sample_memory())
    )
    request = json.loads(_read(sock, struct.unpack("!I", _read(sock, 4))[0]))
    data = WorkerReply(
        status="error",
        error="invalid_output",
        request_id=request["request_id"],
        memory=sample_memory(),
        recoverable_output_failure=True,
    ).model_dump(mode="json")
    if factory.mode == "malformed":
        raw = b"{"
    else:
        if factory.mode == "stale":
            data["request_id"] += 1
        if factory.mode == "fatal_flag":
            data["error"] = "resource_limit"
        if factory.mode == "unmarked":
            data["recoverable_output_failure"] = False
        raw = json.dumps(data).encode()
    frame = struct.pack("!I", len(raw)) + raw
    sock.sendall(frame + (b"unexpected" if factory.mode == "extra" else b""))
    if factory.mode == "closed":
        sock.close()
    time.sleep(2)


@pytest.mark.parametrize(
    "mode", ["malformed", "stale", "fatal_flag", "unmarked", "extra", "closed"]
)
def test_corrupt_or_unhealthy_ipc_never_recovers(
    monkeypatch: pytest.MonkeyPatch, mode: str
) -> None:
    import deepinvestigator.vision.vlm_worker as module

    monkeypatch.setattr(module, "_worker", corrupt_request_worker)
    worker = VisualWorker(FixtureFactory(mode), limits())
    worker.start()
    with pytest.raises(VisualOperationError):
        worker.describe(Image.new("RGB", (1, 1)), TASK)
    assert worker.cleaned and worker.process is None
    with pytest.raises(VisualOperationError, match="unavailable"):
        worker.describe(Image.new("RGB", (1, 1)), TASK)


def test_loading_timeout_and_memory_preflight() -> None:
    worker = VisualWorker(FixtureFactory("slow_load"), limits(load_seconds=0.1))
    with pytest.raises(VisualOperationError, match="timeout"):
        worker.start()
    assert worker.cleaned and worker.process is None
    worker = VisualWorker(FixtureFactory(), WorkerSettings(min_available_bytes=10**18))
    with pytest.raises(VisualOperationError, match="resource_limit"):
        worker.start()
    assert worker.process is None


def test_monitored_memory_limit() -> None:
    worker = VisualWorker(FixtureFactory(), limits(max_worker_bytes=1))
    with pytest.raises(VisualOperationError, match="resource_limit"):
        worker.start()
    assert worker.cleaned


def test_unstarted_and_input_bounds() -> None:
    worker = VisualWorker(FixtureFactory(), limits())
    with pytest.raises(VisualOperationError, match="unavailable"):
        worker.describe(Image.new("RGB", (1, 1)), TASK)
    worker = VisualWorker(FixtureFactory(), limits())
    worker.start()
    image = Image.new("RGB", (1, 1))
    image.info["label"] = "private"
    with pytest.raises(VisualOperationError, match="resource_limit"):
        worker.describe(image, TASK)
    assert worker.cleaned


def test_duplicate_json_and_memory() -> None:
    with pytest.raises(VisualOperationError, match="invalid_output"):
        validate_output('{"status":"observed","status":"abstained"}')
    assert sample_memory().peak_bytes > 0


def oversized_reply(sock: socket.socket, factory: Any) -> None:
    sock.sendall(struct.pack("!I", 100000))
    time.sleep(2)


def test_oversized_ipc_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    import deepinvestigator.vision.vlm_worker as module

    monkeypatch.setattr(module, "_worker", oversized_reply)
    worker = VisualWorker(FixtureFactory(), limits())
    with pytest.raises(VisualOperationError, match="invalid_output"):
        worker.start()
    assert worker.cleaned and worker.process is None


def test_one_in_flight_and_exception_cleanup() -> None:
    worker = VisualWorker(FixtureFactory(), limits())
    with pytest.raises(RuntimeError, match="caller"):
        with worker:
            worker._lock.acquire()
            try:
                with pytest.raises(VisualOperationError, match="unavailable"):
                    worker.describe(Image.new("RGB", (1, 1)), TASK)
            finally:
                worker._lock.release()
            assert worker.process and worker.process.is_alive()
            raise RuntimeError("caller")
    assert worker.cleaned and worker.process is None


def test_small_file_git_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import deepinvestigator.vision.local_vlm as module

    data = b"{}\n"
    blob = hashlib.sha1(b"blob 3\0" + data, usedforsecurity=False).hexdigest()
    monkeypatch.setattr(module, "FILES", {"config.json": (3, blob)})
    (tmp_path / "config.json").write_bytes(data)
    assert verify_snapshot(LocalVLMSettings(snapshot=str(tmp_path))) == {
        "config.json": hashlib.sha256(data).hexdigest()
    }


def test_imports_without_optional_ml() -> None:
    code = """
import sys
for name in ('torch', 'torchvision', 'transformers', 'numpy', 'num2words'):
    sys.modules[name] = None
from deepinvestigator.vision.local_vlm import LocalSmolVLM
from deepinvestigator.vision.vlm_worker import VisualWorker
assert LocalSmolVLM and VisualWorker
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        ("", "invalid_json"),
        ("{", "invalid_json"),
        ('{"a":1,"a":2}', "invalid_json"),
        ('{"status":"other"}', "schema_validation_failed"),
        (output().replace('"abstained"', '"observed"'), "status_invariant_failed"),
    ],
)
def test_output_reason_codes(raw: str, reason: str) -> None:
    with pytest.raises(OutputDiagnosticError) as error:
        validate_output(raw)
    assert error.value.reason == reason
    assert str(error.value) == "invalid_output"


@pytest.mark.parametrize(
    ("count", "eos", "valid"),
    [
        (0, False, False),
        (2, False, False),
        (384, False, False),
        (384, True, True),
        (385, True, False),
        (2, True, True),
    ],
)
def test_eos_and_limit_diagnostics(count: int, eos: bool, valid: bool) -> None:
    instance = adapter()
    instance.settings = instance.settings.model_copy(update={"retain_pilot_text": True})

    def generate(**kwargs: Any) -> Tensor:
        suffix = [4] * count
        if eos:
            suffix[-1] = 49279
        return Tensor([kwargs["input_ids"].values[0] + suffix])

    instance.model.generate = generate
    if valid:
        assert instance.describe(Image.new("RGB", (1, 1)), TASK) == output()
    else:
        with pytest.raises(VisualOperationError, match="invalid_output"):
            instance.describe(Image.new("RGB", (1, 1)), TASK)
    assert instance.stats.eos_present is eos
    assert ("generation_limit_reached" in instance.stats.diagnostic_reasons) == (count >= 384)
    assert ("empty_generation" in instance.stats.diagnostic_reasons) == (count == 0)
    assert ("missing_eos" in instance.stats.diagnostic_reasons) == (count > 0 and not eos)
    assert instance.pilot_text == output()
    assert instance.processor.decoded == count


def test_raw_retention_opt_in_and_bounds() -> None:
    instance = adapter()
    instance.processor.raw = "private" * 2000
    with pytest.raises(VisualOperationError):
        instance.describe(Image.new("RGB", (1, 1)), TASK)
    assert instance.pilot_text is None
    instance.settings = instance.settings.model_copy(update={"retain_pilot_text": True})
    with pytest.raises(VisualOperationError):
        instance.describe(Image.new("RGB", (1, 1)), TASK)
    assert instance.pilot_text is not None and len(instance.pilot_text) == 8000
    assert generation_fingerprint(instance.settings) == generation_fingerprint(
        instance.settings.model_copy(update={"retain_pilot_text": False})
    )


def test_preprocessing_reason() -> None:
    instance = adapter()
    instance.processor.image_processor.do_image_splitting = True
    with pytest.raises(VisualOperationError):
        instance.describe(Image.new("RGB", (1, 1)), TASK)
    assert instance.stats.diagnostic_reasons == ("preprocessing_contract_failed",)
    assert instance.model.calls == 0


def test_preprocessing_exception_is_sanitized() -> None:
    instance = adapter()
    instance.processor.count = "private invalid preprocessing"
    with pytest.raises(VisualOperationError, match="incompatible_model"):
        instance.describe(Image.new("RGB", (1, 1)), TASK)
    assert instance.stats.diagnostic_reasons == ("preprocessing_contract_failed",)


def test_installed_processor_only_no_model(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = Path("data/processed/vlm/pinned-flat")
    if not snapshot.is_dir():
        pytest.skip("optional local processor snapshot unavailable")
    transformers = pytest.importorskip("transformers")
    processor = transformers.AutoProcessor.from_pretrained(
        str(snapshot), local_files_only=True, trust_remote_code=False, use_fast=False
    )
    processor.image_processor.do_image_splitting = False
    messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
    rendered = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    assert rendered == f"<|im_start|>User:<image>{PROMPT}<end_of_utterance>\nAssistant:"
    assert processor.tokenizer.convert_tokens_to_ids("<end_of_utterance>") == 49279
    with Image.new("RGB", (800, 600)) as image:
        inputs = processor(
            text=[rendered],
            images=[[image]],
            return_tensors="pt",
            truncation=False,
            padding=False,
            size={"longest_edge": 512},
            max_image_size={"longest_edge": 512},
        )
    assert tuple(inputs["pixel_values"].shape) == (1, 1, 3, 512, 512)
    assert int((inputs["input_ids"] == 49190).sum()) == 64
    assert inputs["input_ids"].shape[1] <= 1536
    assert "will be ignored" not in caplog.text


@pytest.mark.parametrize("enabled", [False, True])
def test_worker_pilot_text_opt_in(enabled: bool) -> None:
    worker = VisualWorker(FixtureFactory("diagnostics"), limits(pilot_diagnostics=enabled))
    with worker:
        worker.describe(Image.new("RGB", (1, 1)), TASK)
        assert worker.pilot_text == ("private generated text" if enabled else None)
        assert "private" not in worker.stats.model_dump_json()


def test_prompt_example_is_schema_valid() -> None:
    example, _ = json.JSONDecoder().raw_decode(PROMPT[PROMPT.index("{") :])
    validate_output(json.dumps(example))
