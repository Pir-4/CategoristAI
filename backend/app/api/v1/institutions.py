from fastapi import Depends
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.schemas import InstitutionResponse
from app.services import institution_parser

router = APIRouter(
    prefix="/institutions",
    tags=["institutions"],
    dependencies=[Depends(get_current_user)],
)


@router.get("")
async def get_institutions() -> list[InstitutionResponse]:
    """Every supported bank, with the choices an account there can be
    created with."""
    return [
        InstitutionResponse.model_validate(spec)
        for spec in institution_parser.supported_institutions()
    ]
