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

### Windows: `uv` is not recognized

The `uv` installer adds itself to `PATH`, but PowerShell terminals already open
at installation time do not receive that update. Close the terminal and open a
new one, then run the commands above.

To run the demo immediately without restarting your terminal, use the installed
executable directly:

```powershell
& "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\astral-sh.uv_Microsoft.Winget.Source_8wekyb3d8bbwe\uv.exe" run python scripts/demo_m1.py
```

Open <http://127.0.0.1:8000/health>. It should return:

```json
{"status":"ok"}
```

Interactive API documentation is available at <http://127.0.0.1:8000/docs>.

## M1 local demo

M1 defaults to a deterministic mock provider, so it has no credentials,
downloaded model, or network requirement. It submits a mission, performs the
allow-listed `echo_objective` tool call, and returns a structured report:

```powershell
uv run python scripts/demo_m1.py
```

To use a locally running Ollama model, construct `MissionService` with
`OllamaProvider`. The adapter uses Ollama's documented `POST /api/chat`
endpoint with `stream: false`; it is intentionally not the default because it
would make ordinary tests depend on a local service and installed model.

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
