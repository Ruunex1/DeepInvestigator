"""FastAPI application entry point."""

from fastapi import FastAPI

from deepinvestigator.api.schemas import HealthResponse

app = FastAPI(
    title="DeepInvestigator AI",
    version="0.1.0",
    description="Evidence-backed multimodal investigation platform.",
)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health_check() -> HealthResponse:
    """Return a liveness response without depending on external services."""
    return HealthResponse(status="ok")
