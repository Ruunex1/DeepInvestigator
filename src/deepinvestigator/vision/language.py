"""Offline visual-language boundary; model content never supplies provenance."""

from __future__ import annotations

import hashlib
import io
import warnings
from typing import Annotated, Literal, Protocol

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from deepinvestigator.vision.detector import fingerprint
from deepinvestigator.vision.service import VisionAssetCatalog, VisionError

type Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
type Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
type Task = Literal["visual_observations_v1"]
TASK: Task = "visual_observations_v1"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class VisualRequest(Contract):
    asset_id: str = Field(pattern=r"^asset_[a-zA-Z0-9_-]+$", max_length=128)


class VisualRegion(Contract):
    """Normalized original-image rectangle; no inferred localization implied."""

    coordinate_system: Literal["normalized_original_image"] = "normalized_original_image"
    x: float = Field(ge=0, le=1, allow_inf_nan=False)
    y: float = Field(ge=0, le=1, allow_inf_nan=False)
    width: float = Field(gt=0, le=1, allow_inf_nan=False)
    height: float = Field(gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def bounds(self) -> VisualRegion:
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("rectangle exceeds image bounds")
        return self


class AtomicObservation(Contract):
    """One visual claim; semantic atomicity requires human evaluation."""

    text: Text
    uncertainty: Literal["clear", "uncertain"]
    spatial_reference: VisualRegion | None = None


class VisualDescription(Contract):
    """Untrusted model content only; qualitative certainty is not probability."""

    status: Literal["observed", "partial", "abstained"]
    description: str = Field(max_length=1000)
    observations: tuple[AtomicObservation, ...] = Field(max_length=8)
    appearance: Literal["visible_irregularity", "no_visible_irregularity", "indeterminate"]
    abstention_reason: Text | None = None
    limitations: tuple[Text, ...] = Field(max_length=8)

    @model_validator(mode="after")
    def consistency(self) -> VisualDescription:
        if self.status == "abstained":
            if (
                self.description
                or self.observations
                or self.appearance != "indeterminate"
                or self.abstention_reason is None
                or not self.limitations
            ):
                raise ValueError("abstention must contain only reason and limitations")
        elif not self.description.strip() or not self.observations:
            raise ValueError("non-abstained output requires description and observations")
        elif self.status == "observed":
            if self.abstention_reason is not None or self.appearance == "indeterminate":
                raise ValueError("observed output cannot abstain or be indeterminate")
        elif self.abstention_reason is None or not self.limitations:
            raise ValueError("partial output requires reason and limitations")
        return self


class VisualConfiguration(Contract):
    """Trusted application configuration, never parsed from model output."""

    model_id: Text
    revision: Text
    weight_hashes: tuple[Digest, ...] = Field(min_length=1, max_length=16)
    processor_hash: Digest
    prompt_hash: Digest
    generation_hash: Digest
    runtime_hash: Digest
    device: Literal["cpu"] = "cpu"
    dtype: Literal["float32"] = "float32"


class VisualProvenance(Contract):
    asset_id: str
    asset_hash: Digest
    configuration: VisualConfiguration
    configuration_hash: Digest
    schema_hash: Digest
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    task: Task = TASK
    evidence_id: str = Field(pattern=r"^vlm-[0-9a-f]{64}$")


class VisualSuccess(Contract):
    content: VisualDescription
    provenance: VisualProvenance


class VisualFailure(Contract):
    code: Literal[
        "unavailable",
        "decode_failed",
        "resource_limit",
        "timeout",
        "invalid_output",
        "inference_failed",
        "incompatible_model",
    ]
    retryable: bool = False
    message: Text


class VisualOperationError(Exception):
    """Adapters may signal a known failure; raw exception text is never returned."""

    def __init__(
        self,
        code: Literal[
            "timeout",
            "resource_limit",
            "incompatible_model",
            "unavailable",
            "invalid_output",
            "inference_failed",
        ],
    ) -> None:
        self.code = code
        super().__init__(code)


class VisualLanguageModel(Protocol):
    def describe(self, image: Image.Image, task: Task) -> str:
        """Return bounded JSON content; no asset/configuration metadata is provided."""
        ...


class FakeVisualLanguageModel:
    """Deterministic contract fixture, not a trained model or semantic oracle."""

    def describe(self, image: Image.Image, task: Task) -> str:
        return VisualDescription(
            status="abstained",
            description="",
            observations=(),
            appearance="indeterminate",
            abstention_reason="Fake adapter does not inspect visual semantics.",
            limitations=("Offline contract fixture only.",),
        ).model_dump_json()


class VisualLanguageService:
    """Bound input bytes/pixels and rebuild RGB pixels without source metadata.

    Catalog controls asset access; caller must select an authorized catalog. Hard
    inference deadlines and process memory limits belong to the future worker.
    """

    def __init__(
        self,
        catalog: VisionAssetCatalog,
        model: VisualLanguageModel,
        configuration: VisualConfiguration,
        *,
        max_bytes: int = 20_000_000,
        max_pixels: int = 4_000_000,
    ) -> None:
        if max_bytes <= 0 or max_pixels <= 0:
            raise ValueError("image bounds must be positive")
        self.catalog = catalog
        self.model = model
        self.configuration = configuration
        self.max_bytes = max_bytes
        self.max_pixels = max_pixels

    def describe(self, request: VisualRequest) -> VisualSuccess | VisualFailure:
        try:
            path = self.catalog.image_path(request.asset_id)
            with path.open("rb") as stream:
                data = stream.read(self.max_bytes + 1)
        except (OSError, VisionError):
            return self._failure("unavailable")
        if len(data) > self.max_bytes:
            return self._failure("resource_limit")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(data)) as source:
                    if source.width * source.height > self.max_pixels:
                        return self._failure("resource_limit")
                    if getattr(source, "n_frames", 1) != 1:
                        return self._failure("decode_failed")
                    with source.convert("RGB") as rgb:
                        image = Image.frombytes("RGB", rgb.size, rgb.tobytes())
        except (Image.DecompressionBombError, Image.DecompressionBombWarning, MemoryError):
            return self._failure("resource_limit")
        except (OSError, ValueError, SyntaxError):
            return self._failure("decode_failed")
        width, height = image.size
        try:
            raw = self.model.describe(image, TASK)
            if not isinstance(raw, str) or len(raw) > 16000:
                return self._failure("invalid_output")
            content = VisualDescription.model_validate_json(raw)
        except ValidationError:
            return self._failure("invalid_output")
        except VisualOperationError as error:
            return self._failure(error.code)
        except MemoryError:
            return self._failure("resource_limit")
        except Exception:
            return self._failure("inference_failed")
        finally:
            image.close()
        asset_hash = hashlib.sha256(data).hexdigest()
        schema_hash = fingerprint(VisualDescription.model_json_schema())
        configuration_hash = fingerprint(
            {
                "model": self.configuration.model_dump(mode="json"),
                "max_bytes": self.max_bytes,
                "max_pixels": self.max_pixels,
                "decode": "single-frame-rgb-rebuilt-v1",
                "task": TASK,
            }
        )
        identity = fingerprint(
            {
                "asset_id": request.asset_id,
                "asset_hash": asset_hash,
                "configuration": configuration_hash,
                "schema": schema_hash,
            }
        )
        return VisualSuccess(
            content=content,
            provenance=VisualProvenance(
                asset_id=request.asset_id,
                asset_hash=asset_hash,
                configuration=self.configuration,
                configuration_hash=configuration_hash,
                schema_hash=schema_hash,
                image_width=width,
                image_height=height,
                evidence_id=f"vlm-{identity}",
            ),
        )

    @staticmethod
    def _failure(
        code: Literal[
            "unavailable",
            "decode_failed",
            "resource_limit",
            "timeout",
            "invalid_output",
            "inference_failed",
            "incompatible_model",
        ],
    ) -> VisualFailure:
        return VisualFailure(code=code, message=f"Visual operation failed: {code}.")
