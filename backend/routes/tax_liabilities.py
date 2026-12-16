from fastapi import APIRouter, HTTPException

from models import TaxLiabilityCreate, TaxLiabilityResponse
from services.tax_catalog_svc import (
    TaxCatalogError,
    TaxLiabilityIdentityTaken,
    TaxLiabilityNotFound,
    create_tax_liability,
    delete_tax_liability,
    get_tax_liability,
    list_tax_liabilities,
    update_tax_liability,
)

router = APIRouter(prefix="/tax-liabilities", tags=["tax-liabilities"])


@router.get("", response_model=list[TaxLiabilityResponse])
async def list_all():
    return list_tax_liabilities()


@router.post("", response_model=TaxLiabilityResponse, status_code=201)
async def create(body: TaxLiabilityCreate):
    try:
        return create_tax_liability(body)
    except TaxLiabilityIdentityTaken as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except TaxCatalogError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.get("/{liability_id}", response_model=TaxLiabilityResponse)
async def get(liability_id: int):
    try:
        return get_tax_liability(liability_id)
    except TaxLiabilityNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@router.put("/{liability_id}", response_model=TaxLiabilityResponse)
async def update(liability_id: int, body: TaxLiabilityCreate):
    try:
        return update_tax_liability(liability_id, body)
    except TaxLiabilityNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except TaxLiabilityIdentityTaken as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except TaxCatalogError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.delete("/{liability_id}", status_code=204)
async def delete(liability_id: int):
    try:
        delete_tax_liability(liability_id)
    except TaxLiabilityNotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
