"""Test-only application used by the local Uvicorn privacy regression."""

from deepinvestigator.api.app import create_app

app = create_app()


@app.get("/privacy/{identifier}")
async def privacy(identifier: str) -> dict[str, str]:
    return {"status": "ok"}


@app.get("/privacy-error")
async def privacy_error() -> None:
    raise RuntimeError("SYNTHETIC_EXCEPTION_SECRET")
