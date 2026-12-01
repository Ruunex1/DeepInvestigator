"""FastAPI application entry point."""

from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, UploadFile, status

from deepinvestigator.api.schemas import (
    CreateMissionRequest,
    HealthResponse,
    MissionAcceptedResponse,
)
from deepinvestigator.domain.models import InvestigationReport, Mission
from deepinvestigator.llm.providers import MockLLMProvider
from deepinvestigator.retrieval.models import IngestedDocument, RetrievedPassage
from deepinvestigator.retrieval.service import IngestionError, RetrievalService
from deepinvestigator.services.missions import MissionNotFoundError, MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


def create_app(
    service: MissionService | None = None,
    retrieval_service: RetrievalService | None = None,
) -> FastAPI:
    """Construct an API with an injected service or safe deterministic defaults."""
    mission_service = service or MissionService(
        provider=MockLLMProvider(),
        tools=ToolRegistry([EchoObjectiveTool()]),
    )
    retrieval = retrieval_service or RetrievalService()
    application = FastAPI(
        title="DeepInvestigator AI",
        version="0.1.0",
        description="Evidence-backed multimodal investigation platform.",
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        """Return a liveness response without depending on external services."""
        return HealthResponse(status="ok")

    @application.post("/v1/documents", response_model=IngestedDocument, tags=["documents"])
    async def ingest_document(file: UploadFile) -> IngestedDocument:
        """Ingest a bounded text-PDF asset into the local retrieval index."""
        try:
            return retrieval.ingest_pdf(file.filename or "upload.pdf", await file.read())
        except IngestionError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error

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
        return retrieval.search(query, limit)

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


app = create_app()
