"""FastAPI application entry point."""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from time import monotonic
from typing import NoReturn
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile, status
from starlette.responses import Response

from deepinvestigator.api.schemas import (
    CreateMissionRequest,
    HealthResponse,
    MissionAcceptedResponse,
)
from deepinvestigator.domain.models import InvestigationReport, Mission, MissionBudget
from deepinvestigator.llm.config import LLMSettings, create_llm_provider
from deepinvestigator.observability import configure_logging, emit, request_id, safe_request_id
from deepinvestigator.retrieval.config import create_retrieval_service
from deepinvestigator.retrieval.ingestion import ingest_stored_document
from deepinvestigator.retrieval.models import IngestedDocument, RetrievedPassage
from deepinvestigator.retrieval.reranking import RerankingError
from deepinvestigator.retrieval.service import EmbeddingError, IngestionError, RetrievalService
from deepinvestigator.semantic import SemanticVerifier
from deepinvestigator.semantic_config import create_semantic_verifier
from deepinvestigator.services.config import MissionSettings, multimodal_tools
from deepinvestigator.services.missions import MissionNotFoundError, MissionService
from deepinvestigator.storage.config import create_document_storage
from deepinvestigator.storage.models import (
    DocumentConnectionError,
    DocumentNotFoundError,
    DocumentPermissionError,
    DocumentStorage,
    DocumentStorageError,
    StoredDocument,
)
from deepinvestigator.tools.documents import ToolPolicy, create_mission_tools


def create_app(
    service: MissionService | None = None,
    retrieval_service: RetrievalService | None = None,
    document_storage: DocumentStorage | None = None,
    semantic_verifier: SemanticVerifier | None = None,
    tool_policy: ToolPolicy | None = None,
    mission_settings: MissionSettings | None = None,
) -> FastAPI:
    """Construct an API with an injected service or safe deterministic defaults."""
    settings = LLMSettings.from_environment()
    retrieval = retrieval_service if retrieval_service is not None else create_retrieval_service()
    execution = mission_settings or MissionSettings.from_environment()
    analytics = None
    if service is None and (execution.analytics_directory is not None or execution.vision_enabled):
        tools, analytics = multimodal_tools(execution, retrieval)
    else:
        tools = create_mission_tools(
            retrieval,
            policy=tool_policy or ("mock" if settings.provider == "mock" else "investigation"),
        )
    try:
        mission_service = service or MissionService(
            provider=create_llm_provider(settings),
            tools=tools,
            iterative=execution.iterative,
            default_budget=MissionBudget(max_steps=execution.max_steps),
            max_rounds=execution.max_rounds,
            model=settings.model_id,
            semantic_verifier=semantic_verifier or create_semantic_verifier(),
        )
        storage = document_storage or create_document_storage()
    except Exception:
        if analytics is not None:
            analytics.close()
        raise

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        try:
            yield
        finally:
            if analytics is not None:
                analytics.close()

    application = FastAPI(
        title="DeepInvestigator AI",
        version="0.1.0",
        description="Evidence-backed multimodal investigation platform.",
        lifespan=lifespan,
    )

    application.state.mission_service = mission_service

    @application.middleware("http")
    async def observe_request(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        token = request_id.set(safe_request_id(request.headers.get("X-Request-ID")))
        started = monotonic()
        response = None
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id.get() or ""
            return response
        except Exception:
            emit("http.request.error", error_type="unhandled_exception")
            raise
        finally:
            route = request.scope.get("route")
            emit(
                "http.request.completed",
                method=request.method,
                route=getattr(route, "path", "<unmatched>"),
                status_code=response.status_code if response else None,
                duration_ms=round((monotonic() - started) * 1000, 3),
            )
            request_id.reset(token)

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        """Return a liveness response without depending on external services."""
        return HealthResponse(status="ok")

    @application.post("/v1/documents", response_model=IngestedDocument, tags=["documents"])
    async def ingest_document(file: UploadFile) -> IngestedDocument:
        """Ingest a bounded text-PDF asset into the local retrieval index."""
        started = monotonic()
        try:
            result = retrieval.ingest_pdf(file.filename or "upload.pdf", await file.read())
            emit(
                "document.ingestion.completed",
                storage_backend="upload",
                status="success",
                duration_ms=round((monotonic() - started) * 1000, 3),
                chunk_count=result.chunk_count,
            )
            return result
        except IngestionError as error:
            emit(
                "document.ingestion.completed",
                storage_backend="upload",
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error
        except (EmbeddingError, RerankingError) as error:
            emit(
                "document.ingestion.completed",
                storage_backend="upload",
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Embedding backend unavailable",
            ) from error
        except Exception:
            emit(
                "document.ingestion.completed",
                storage_backend="upload",
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise

    @application.get(
        "/v1/documents/storage",
        response_model=list[StoredDocument],
        tags=["documents"],
    )
    def list_stored_documents() -> list[StoredDocument]:
        """List PDFs visible through the configured, read-only document storage."""
        return _storage_or_http(storage.list_documents)

    @application.post(
        "/v1/documents/storage/{document_key:path}",
        response_model=IngestedDocument,
        tags=["documents"],
    )
    def ingest_stored_pdf(document_key: str) -> IngestedDocument:
        """Ingest one configured storage document through the normal PDF pipeline."""
        started = monotonic()
        try:
            result = ingest_stored_document(retrieval, storage, document_key)
            emit(
                "document.ingestion.completed",
                storage_backend=type(storage).__name__,
                status="success",
                duration_ms=round((monotonic() - started) * 1000, 3),
                chunk_count=result.chunk_count,
            )
            return result
        except IngestionError as error:
            emit(
                "document.ingestion.completed",
                storage_backend=type(storage).__name__,
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error
        except (EmbeddingError, RerankingError) as error:
            emit(
                "document.ingestion.completed",
                storage_backend=type(storage).__name__,
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Embedding backend unavailable",
            ) from error
        except DocumentStorageError as error:
            emit(
                "document.ingestion.completed",
                storage_backend=type(storage).__name__,
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="storage_error",
            )
            _raise_storage_http_error(error)
        except Exception:
            emit(
                "document.ingestion.completed",
                storage_backend=type(storage).__name__,
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                error_type="ingestion_error",
            )
            raise

    @application.get(
        "/v1/documents/search",
        response_model=list[RetrievedPassage],
        tags=["documents"],
    )
    def search_documents(
        query: str = Query(min_length=1),
        limit: int = Query(default=5, ge=1, le=20),
    ) -> list[RetrievedPassage]:
        """Retrieve source-attributed evidence passages."""
        started = monotonic()
        try:
            results = retrieval.search(query, limit)
            emit(
                "retrieval.completed",
                status="success",
                duration_ms=round((monotonic() - started) * 1000, 3),
                requested_top_k=limit,
                retrieved_count=len(results),
                strategy=(
                    "hashing-dense-v1"
                    if retrieval.mode == "dense"
                    and retrieval.embedding_identity == "hashing-dense-v1"
                    else "minilm-l6-v2"
                    if retrieval.mode == "dense"
                    else retrieval.mode
                ),
            )
            return results
        except (EmbeddingError, RerankingError) as error:
            emit(
                "retrieval.completed",
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                requested_top_k=limit,
                error_type="retrieval_error",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Embedding backend unavailable",
            ) from error
        except Exception:
            emit(
                "retrieval.completed",
                status="failure",
                duration_ms=round((monotonic() - started) * 1000, 3),
                requested_top_k=limit,
                error_type="retrieval_error",
            )
            raise

    @application.post(
        "/v1/missions",
        response_model=MissionAcceptedResponse,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["missions"],
    )
    def submit_mission(request: CreateMissionRequest) -> MissionAcceptedResponse:
        """Submit a baseline mission; M3 will replace synchronous execution with a worker."""
        mission = mission_service.submit(request.objective)
        return MissionAcceptedResponse(mission_id=mission.id)

    @application.get("/v1/missions/{mission_id}", response_model=Mission, tags=["missions"])
    def get_mission(mission_id: UUID) -> Mission:
        """Fetch the current mission state."""
        return _mission_or_404(mission_service, mission_id)

    @application.get(
        "/v1/missions/{mission_id}/report",
        response_model=InvestigationReport,
        tags=["missions"],
    )
    def get_report(mission_id: UUID) -> InvestigationReport:
        """Fetch the structured report for a completed mission."""
        try:
            return mission_service.report(mission_id)
        except MissionNotFoundError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Mission report not found",
            ) from error

    @application.post("/v1/missions/{mission_id}/cancel", response_model=Mission, tags=["missions"])
    def cancel_mission(mission_id: UUID) -> Mission:
        """Request cancellation at the next workflow transition."""
        return _mission_or_404(mission_service, mission_id, cancel=True)

    @application.post("/v1/missions/{mission_id}/resume", response_model=Mission, tags=["missions"])
    def resume_mission(mission_id: UUID) -> Mission:
        """Resume a checkpointed mission after an explicit interruption."""
        try:
            return mission_service.resume(mission_id)
        except MissionNotFoundError as error:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found"
            ) from error
        except ValueError as error:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error

    return application


def _mission_or_404(service: MissionService, mission_id: UUID, *, cancel: bool = False) -> Mission:
    try:
        return service.cancel(mission_id) if cancel else service.get(mission_id)
    except MissionNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mission not found",
        ) from error


def _storage_or_http[StorageResult](operation: Callable[[], StorageResult]) -> StorageResult:
    try:
        return operation()
    except DocumentStorageError as error:
        _raise_storage_http_error(error)


def _raise_storage_http_error(error: DocumentStorageError) -> NoReturn:
    if isinstance(error, DocumentNotFoundError):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="document not found"
        ) from error
    if isinstance(error, DocumentPermissionError):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="document access denied"
        ) from error
    if isinstance(error, DocumentConnectionError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="document storage is unavailable",
        ) from error
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
    ) from error


app = create_app()
