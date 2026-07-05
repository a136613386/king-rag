from fastapi import APIRouter

from app.core.config import get_settings
from app.core.responses import ApiResponse, success
from app.documents.worker_runtime import get_worker_health_snapshot
from app.infrastructure.dependencies import check_dependencies

router = APIRouter(prefix="/health")


@router.get("/live", response_model=ApiResponse[dict[str, str]])
async def live() -> ApiResponse[dict[str, str]]:
    settings = get_settings()
    return success(
        {
            "status": "ok",
            "service": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
        }
    )


@router.get("/dependencies", response_model=ApiResponse[dict[str, object]])
async def dependencies() -> ApiResponse[dict[str, object]]:
    return success(await check_dependencies(get_settings()))


@router.get("/index-worker", response_model=ApiResponse[dict[str, object]])
async def index_worker() -> ApiResponse[dict[str, object]]:
    return success(get_worker_health_snapshot())
