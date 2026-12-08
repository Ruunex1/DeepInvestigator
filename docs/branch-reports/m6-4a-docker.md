# M6.4a: local container packaging

## Scope and design

The multi-stage Dockerfile builds the locked Python 3.12 environment without
development dependencies, copies it into a slim runtime image, and runs a
single Uvicorn worker as UID 10001. The health check requests only `/health`;
it does not invoke an LLM or call AWS. The build context is allow-listed to
exclude local datasets, credentials, environment files, reports, and Git data.
Image tags pin Python and uv versions, but are not digest-pinned; tags can be
republished and platform-specific digests should be pinned for a later release.

Mock and local document storage remain the defaults. AWS settings can be passed
at runtime; no AWS credentials or account resources are included in the image.

## Validation status

On 2026-12-03, the initial check could not contact the Docker daemon. After
Docker Desktop was started, Docker client and server both reported 24.0.7.
The image built successfully: Docker reports 210,750,205 bytes. The cold build
elapsed time was not captured; a separately measured cached rebuild took 2.99 s.

- The container ran as UID/GID 10001, with Mock and local storage defaults and
  no AWS credentials supplied. Docker health was `healthy`, and `/health`
  returned `{"status":"ok"}`.
- A Mock mission completed and wrote its checkpoint to the dedicated named
  volume. A replacement container using that volume retrieved the same mission.
- The read-only corpus mount listed three PDFs. Manual A ingested as 14 chunks;
  `temperature limit` returned evidence on pages 4 and 5. Mount inspection
  confirmed `RW=false`, and the non-root user could not write to the corpus.
- Search in the replacement container returned no results before re-ingestion,
  confirming that checkpoint persistence does not persist the retrieval index.
- Both test containers stopped cleanly; Uvicorn logged application shutdown
  complete. The stopped containers and dedicated checkpoint volume were retained.
- A runtime-image check found no installed pytest, Ruff, mypy, or uv executable.

No ECR or other AWS action was performed.

The existing offline pytest suite passed (51 tests) with pytest caching disabled.
It emitted the previously documented Starlette TestClient deprecation warning.
That pytest run verified the local Python application; the separate container
checks above verified the built image.

## Optional cleanup of validation resources

After reviewing the results, remove only the two stopped validation containers:

```powershell
docker rm deepinvestigator-m64a deepinvestigator-m64a-restart
```

To also delete the dedicated checkpoint volume and its stored mission data,
after removing those containers, run:

```powershell
docker volume rm deepinvestigator-m64a-checkpoints
```

Volume deletion is permanent unless its contents have been backed up. These
commands do not target the image or other containers and volumes.

## Operational limitations

Retrieval state is in-process and disappears on restart; it is not shared
between workers or ECS tasks. Checkpoints use a local filesystem directory;
persisting it with a writable volume does not persist the retrieval index.
Local container volumes do not automatically provide shared durable storage in
ECS. A future deployment needs an explicit persistence and scaling design.
The `/health` endpoint indicates process liveness, not AWS or retrieval readiness.
