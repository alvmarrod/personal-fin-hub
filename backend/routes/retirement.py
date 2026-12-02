from fastapi import APIRouter, HTTPException

from models import (
    RetirementResult,
    RetirementScenario,
    RetirementScenarioBody,
    RetirementSimulation,
)
from services import retirement_svc

router = APIRouter(prefix="/retirement", tags=["retirement"])


def _raise(error: Exception) -> None:
    if isinstance(error, retirement_svc.RetirementNotFound):
        raise HTTPException(status_code=404, detail=str(error)) from error
    raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/simulate", response_model=RetirementResult)
async def simulate(body: RetirementSimulation):
    return retirement_svc.simulate(body)


@router.get("/scenarios", response_model=list[RetirementScenario])
async def list_scenarios():
    return retirement_svc.list_scenarios()


@router.post("/scenarios", response_model=RetirementScenario, status_code=201)
async def create_scenario(body: RetirementScenarioBody):
    try:
        return retirement_svc.create_scenario(body)
    except retirement_svc.RetirementError as e:
        _raise(e)


@router.put("/scenarios/{scenario_id}", response_model=RetirementScenario)
async def update_scenario(scenario_id: int, body: RetirementScenarioBody):
    try:
        return retirement_svc.update_scenario(scenario_id, body)
    except retirement_svc.RetirementError as e:
        _raise(e)


@router.delete("/scenarios/{scenario_id}", status_code=204)
async def delete_scenario(scenario_id: int):
    try:
        retirement_svc.delete_scenario(scenario_id)
    except retirement_svc.RetirementError as e:
        _raise(e)
