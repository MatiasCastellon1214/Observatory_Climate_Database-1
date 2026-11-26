from fastapi import APIRouter

from app.api.v1.ingestions import router as ingestions_router
from app.api.v1.observations import router as observations_router

router = APIRouter()
router.include_router(ingestions_router, prefix="/ingestions", tags=["ingestions"])
router.include_router(observations_router, prefix="/observations", tags=["observations"])
