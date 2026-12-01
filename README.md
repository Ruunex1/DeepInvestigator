# DeepInvestigator AI

An evidence-backed multimodal investigation platform for technical and
industrial incidents. The first milestone supplies a tested FastAPI foundation;
retrieval, investigation workflows, and vision analysis are deliberately added
in later milestones.

## Prerequisites

- [uv](https://docs.astral.sh/uv/)
- Python 3.12 (uv downloads the pinned project runtime automatically when
  necessary)

## Quickstart

```powershell
uv sync --all-groups
uv run uvicorn deepinvestigator.api.app:app --reload
```

Open <http://127.0.0.1:8000/health>. It should return:

```json
{"status":"ok"}
```

Interactive API documentation is available at <http://127.0.0.1:8000/docs>.

## Quality checks

```powershell
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

## Architecture decisions

The initial architecture is a local-first modular monolith. See
[ADR 0001](docs/adr/0001-modular-monolith-local-first.md) for the decision and
its trade-offs. The implementation roadmap is maintained in
[TASKS.md](TASKS.md).
