"""FastAPI application entry point."""

from uuid import UUID

from fastapi import FastAPI, HTTPException, status

from deepinvestigator.api.schemas import (
    CreateMissionRequest,
    HealthResponse,
    MissionAcceptedResponse,
)
from deepinvestigator.domain.models import InvestigationReport, Mission
from deepinvestigator.llm.providers import MockLLMProvider
from deepinvestigator.services.missions import MissionNotFoundError, MissionService
from deepinvestigator.tools.registry import EchoObjectiveTool, ToolRegistry


def create_app(service: MissionService | None = None) -> FastAPI:
    """Construct an API with an injected service or safe deterministic defaults."""
    mission_service = service or MissionService(
        provider=MockLLMProvider(),
        tools=ToolRegistry([EchoObjectiveTool()]),
    )
    application = FastAPI(
        title="DeepInvestigator AI",
        version="0.1.0",
        description="Evidence-backed multimodal investigation platform.",
    )

    @application.get("/health", response_model=HealthResponse, tags=["system"])
    def health_check() -> HealthResponse:
        """Return a liveness response without depending on external services."""
        return HealthResponse(status="ok")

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
        """Request cancellation; only future asynchronous missions can remain pending."""
        return _mission_or_404(mission_service, mission_id, cancel=True)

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
