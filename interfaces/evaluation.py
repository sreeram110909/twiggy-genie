"""The public Round 2 provisioning contract."""

from fastapi import APIRouter, HTTPException, Request

from .limits import JsonRoute
from .schemas import Evaluation, TokenResponse

router = APIRouter(route_class=JsonRoute)


@router.post("/api/eval/token")
async def provision(form: Evaluation, request: Request) -> TokenResponse:
    state = request.app.state
    state.limits.check("eval")
    raw = await state.identity.provision(form.city, form.stored())
    if not raw:
        raise HTTPException(503, "Catalogue unavailable")
    return TokenResponse(token=raw)
