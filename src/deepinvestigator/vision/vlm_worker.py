"""One spawned resident worker, bounded JSON/RGB IPC and monitored resource gates."""

from __future__ import annotations

import base64
import multiprocessing
import os
import select
import socket
import struct
import threading
import time
from collections.abc import Callable
from multiprocessing.process import BaseProcess
from typing import Literal, Protocol

from PIL import Image
from pydantic import Field, model_validator

from deepinvestigator.vision.language import (
    TASK,
    Contract,
    Task,
    VisualConfiguration,
    VisualOperationError,
)
from deepinvestigator.vision.local_vlm import (
    GenerationStats,
    LocalSmolVLM,
    LocalVLMSettings,
    validate_output,
)
from deepinvestigator.vision.vlm_memory import MemorySample, sample_memory

MAX_REQUEST = 16_001_024
MAX_RESPONSE = 32_000


class WorkerSettings(Contract):
    pilot_diagnostics: bool = False
    load_seconds: float = Field(default=180.0, gt=0, le=600, allow_inf_nan=False)
    inference_seconds: float = Field(default=120.0, gt=0, le=300, allow_inf_nan=False)
    min_available_bytes: int = Field(default=6 * 1024**3, ge=0)
    reserve_bytes: int = Field(default=2 * 1024**3, ge=0)
    max_worker_bytes: int = Field(default=5 * 1024**3, gt=0)


class PixelRequest(Contract):
    request_id: int = Field(default=0, ge=0)
    task: Task
    width: int = Field(gt=0, le=4_000_000)
    height: int = Field(gt=0, le=4_000_000)
    rgb: str = Field(max_length=16_000_000)


class WorkerReply(Contract):
    request_id: int = Field(default=0, ge=0)
    status: Literal["ready", "result", "error", "stopped"]
    configuration: VisualConfiguration | None = None
    raw: str = Field(default="", max_length=16000)
    pilot_text: str | None = Field(default=None, max_length=8000)
    error: (
        Literal[
            "timeout",
            "resource_limit",
            "incompatible_model",
            "unavailable",
            "invalid_output",
            "inference_failed",
        ]
        | None
    ) = None
    stats: GenerationStats = GenerationStats()
    memory: MemorySample | None = None
    load_seconds: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    recoverable_output_failure: bool = False

    @model_validator(mode="after")
    def envelope(self) -> WorkerReply:
        if self.recoverable_output_failure and not (
            self.status == "error" and self.error == "invalid_output" and self.memory is not None
        ):
            raise ValueError("invalid recoverable error envelope")
        if (self.status == "error") != (self.error is not None):
            raise ValueError("inconsistent error envelope")
        if (self.status == "result") != bool(self.raw):
            raise ValueError("inconsistent result envelope")
        if (self.status == "ready") != (self.configuration is not None):
            raise ValueError("inconsistent startup envelope")
        return self


class RecoverableOutputError(VisualOperationError):
    """Internal signal: one rejected output after a complete, healthy IPC exchange."""

    def __init__(self) -> None:
        super().__init__("invalid_output")


class ResidentModel(Protocol):
    configuration: VisualConfiguration
    stats: GenerationStats

    def describe(self, image: Image.Image, task: Task) -> str: ...


def _read(sock: socket.socket, count: int) -> bytes:
    result = bytearray()
    while len(result) < count:
        chunk = sock.recv(min(count - len(result), 65536))
        if not chunk:
            raise EOFError
        result.extend(chunk)
    return bytes(result)


def _child_send(sock: socket.socket, reply: WorkerReply) -> None:
    raw = reply.model_dump_json().encode()
    if len(raw) > MAX_RESPONSE:
        raise ValueError("response too large")
    sock.sendall(struct.pack("!I", len(raw)) + raw)


def _worker(sock: socket.socket, factory: Callable[[], ResidentModel]) -> None:
    # Environment is child-local and set before optional ML modules are imported.
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        OMP_NUM_THREADS="4",
        MKL_NUM_THREADS="4",
    )
    try:
        started = time.monotonic()
        model = factory()
        _child_send(
            sock,
            WorkerReply(
                status="ready",
                configuration=model.configuration,
                memory=sample_memory(),
                load_seconds=time.monotonic() - started,
            ),
        )
        while True:
            size = struct.unpack("!I", _read(sock, 4))[0]
            if size > MAX_REQUEST:
                raise ValueError("request too large")
            raw = _read(sock, size)
            if raw == b'{"shutdown":true}':
                _child_send(sock, WorkerReply(status="stopped", memory=sample_memory()))
                break
            entered_inference = False
            request_id = 0
            try:
                request = PixelRequest.model_validate_json(raw)
                request_id = request.request_id
                if request.width * request.height > 4_000_000:
                    raise VisualOperationError("resource_limit")
                pixels = base64.b64decode(request.rgb, validate=True)
                if len(pixels) != request.width * request.height * 3:
                    raise VisualOperationError("incompatible_model")
                with Image.frombytes("RGB", (request.width, request.height), pixels) as image:
                    entered_inference = True
                    output = validate_output(model.describe(image, request.task))
                reply = WorkerReply(
                    status="result",
                    raw=output,
                    stats=model.stats,
                    memory=sample_memory(),
                    pilot_text=getattr(model, "pilot_text", None),
                    request_id=request_id,
                )
            except VisualOperationError as error:
                reply = WorkerReply(
                    status="error",
                    error=error.code,
                    stats=model.stats,
                    memory=sample_memory(),
                    pilot_text=getattr(model, "pilot_text", None),
                    request_id=request_id,
                    recoverable_output_failure=entered_inference and error.code == "invalid_output",
                )
            except MemoryError:
                reply = WorkerReply(status="error", error="resource_limit", request_id=request_id)
            except Exception:
                reply = WorkerReply(status="error", error="inference_failed", request_id=request_id)
            _child_send(sock, reply)
    except VisualOperationError as error:
        _child_send(sock, WorkerReply(status="error", error=error.code))
    except Exception:
        try:
            _child_send(sock, WorkerReply(status="error", error="inference_failed"))
        except (OSError, ValueError):
            pass
    finally:
        sock.close()


class LocalFactory:
    def __init__(self, settings: LocalVLMSettings) -> None:
        self.settings = settings

    def __call__(self) -> ResidentModel:
        return LocalSmolVLM.load(self.settings)


class VisualWorker:
    """Explicit lifecycle. No autostart, restart, retry or parallel requests.

    Memory thresholds are sampled termination gates, NOT Windows Job Object limits.
    The context manager must be used by callers to guarantee cleanup on exceptions.
    """

    def __init__(
        self, factory: Callable[[], ResidentModel], settings: WorkerSettings | None = None
    ) -> None:
        self.factory = factory
        self.settings = settings or WorkerSettings()
        self.process: BaseProcess | None = None
        self.pid: int | None = None
        self.exitcode: int | None = None
        self.sock: socket.socket | None = None
        self.configuration: VisualConfiguration | None = None
        self.stats = GenerationStats()
        self.pilot_text: str | None = None
        self.memory: MemorySample | None = None
        self.available_before_load = 0
        self.load_seconds = 0.0
        self._lock = threading.Lock()
        self.cleaned = True
        self._request_id = 0

    def _gate(self) -> None:
        if self.process is None or self.process.pid is None or not self.process.is_alive():
            raise VisualOperationError("inference_failed")
        try:
            measurement = sample_memory(self.process.pid)
        except OSError:
            raise VisualOperationError("inference_failed") from None
        self.memory = measurement
        if (
            measurement.peak_bytes > self.settings.max_worker_bytes
            or measurement.available_bytes < self.settings.reserve_bytes
        ):
            raise VisualOperationError("resource_limit")

    def _io(self, count: int, deadline: float, outgoing: bytes | None = None) -> bytes:
        assert self.sock is not None
        data = bytearray()
        offset = 0
        while offset < count:
            if time.monotonic() >= deadline:
                raise VisualOperationError("timeout")
            self._gate()
            readable, writable, _ = select.select(
                [self.sock] if outgoing is None else [],
                [self.sock] if outgoing is not None else [],
                [],
                min(0.05, max(0.0, deadline - time.monotonic())),
            )
            if writable and outgoing is not None:
                offset += self.sock.send(outgoing[offset : offset + 65536])
            elif readable:
                chunk = self.sock.recv(min(count - offset, 65536))
                if not chunk:
                    raise VisualOperationError("inference_failed")
                data.extend(chunk)
                offset += len(chunk)
        return bytes(data)

    def _receive(
        self, deadline: float, *, allow_output_failure: bool = False, request_id: int = 0
    ) -> WorkerReply:
        size = struct.unpack("!I", self._io(4, deadline))[0]
        if size > MAX_RESPONSE:
            raise VisualOperationError("invalid_output")
        reply = WorkerReply.model_validate_json(self._io(size, deadline))
        if reply.request_id != request_id:
            raise VisualOperationError("inference_failed")
        self._gate()
        if time.monotonic() >= deadline:
            raise VisualOperationError("timeout")
        assert self.sock is not None
        # A complete response must leave no extra frame bytes or EOF pending.
        if select.select([self.sock], [], [], 0)[0]:
            raise VisualOperationError("inference_failed")
        if reply.memory is not None:
            self.memory = reply.memory
        self.stats = reply.stats
        if self.settings.pilot_diagnostics and reply.pilot_text is not None:
            self.pilot_text = reply.pilot_text
        if reply.status == "error":
            if allow_output_failure and reply.recoverable_output_failure:
                raise RecoverableOutputError()
            raise VisualOperationError(reply.error or "inference_failed")
        return reply

    def start(self) -> None:
        if not self._lock.acquire(blocking=False):
            raise VisualOperationError("unavailable")
        try:
            if self.process is not None:
                raise VisualOperationError("unavailable")
            self.available_before_load = sample_memory().available_bytes
            if self.available_before_load < self.settings.min_available_bytes:
                raise VisualOperationError("resource_limit")
            deadline = time.monotonic() + self.settings.load_seconds
            parent, child = socket.socketpair()
            self.sock = parent
            self.process = multiprocessing.get_context("spawn").Process(
                target=_worker,
                args=(child, self.factory),
                daemon=True,
            )
            try:
                self.process.start()
                self.pid = self.process.pid
            finally:
                child.close()
            self.cleaned = False
            self.sock.setblocking(False)
            ready = self._receive(deadline)
            if ready.status != "ready" or ready.configuration is None:
                raise VisualOperationError("incompatible_model")
            self.configuration, self.load_seconds = ready.configuration, ready.load_seconds
        except BaseException as error:
            self._terminate()
            if not isinstance(error, Exception):
                raise
            if isinstance(error, VisualOperationError):
                raise
            raise VisualOperationError("inference_failed") from None
        finally:
            self._lock.release()

    def describe(self, image: Image.Image, task: Task) -> str:
        if not self._lock.acquire(blocking=False):
            raise VisualOperationError("unavailable")
        try:
            self.stats = GenerationStats()
            self.pilot_text = None
            if self.sock is None or self.configuration is None:
                raise VisualOperationError("unavailable")
            if (
                task != TASK
                or image.mode != "RGB"
                or image.info
                or image.width * image.height > 4_000_000
            ):
                raise VisualOperationError("resource_limit")
            self._request_id += 1
            request = PixelRequest(
                request_id=self._request_id,
                task=task,
                width=image.width,
                height=image.height,
                rgb=base64.b64encode(image.tobytes()).decode(),
            )
            raw = request.model_dump_json().encode()
            if len(raw) > MAX_REQUEST:
                raise VisualOperationError("resource_limit")
            deadline = time.monotonic() + self.settings.inference_seconds
            framed = struct.pack("!I", len(raw)) + raw
            self._io(len(framed), deadline, framed)
            reply = self._receive(deadline, allow_output_failure=True, request_id=self._request_id)
            if reply.status != "result":
                raise VisualOperationError("invalid_output")
            return validate_output(reply.raw)
        except RecoverableOutputError:
            # Do not retry or accept this output. The next independent request may run.
            raise
        except BaseException as error:
            self._terminate()
            if not isinstance(error, Exception):
                raise
            if isinstance(error, VisualOperationError):
                raise
            raise VisualOperationError("inference_failed") from None
        finally:
            self._lock.release()

    def _terminate(self) -> None:
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        process = self.process
        if process is not None and process.pid is not None:
            if process.is_alive():
                process.terminate()
            process.join(timeout=2)
            if process.is_alive():
                process.kill()
                process.join(timeout=2)
            self.cleaned = not process.is_alive()
            if not self.cleaned:
                raise RuntimeError("visual worker cleanup failed")
            self.exitcode = process.exitcode
            process.close()
        self.process = None
        self.configuration = None

    def close(self) -> None:
        with self._lock:
            try:
                if self.sock is not None and self.process is not None and self.process.is_alive():
                    deadline = time.monotonic() + 2
                    raw = b'{"shutdown":true}'
                    frame = struct.pack("!I", len(raw)) + raw
                    self._io(len(frame), deadline, frame)
                    self._receive(deadline)
                    self.process.join(timeout=1)
            except Exception:
                pass
            finally:
                self._terminate()

    def __enter__(self) -> VisualWorker:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.close()
