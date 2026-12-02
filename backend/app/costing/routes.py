from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from ..identity import authenticate
from .schemas import WorksheetInput
from .service import (confirm_worksheet, export_worksheet, list_versions, list_worksheets,
                      preview_calculation, save_worksheet, worksheet_for, worksheet_json)

router = APIRouter(prefix="/api/v1/costing")


class SaveWorksheet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=0, le=9_007_199_254_740_991)
    data: WorksheetInput


class ConfirmWorksheet(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_version: int = Field(ge=1, le=9_007_199_254_740_991)
    content_hash: Annotated[str, StringConstraints(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")]


@router.post("/preview")
def preview(payload: WorksheetInput, request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, write=True)
        return preview_calculation(payload)


@router.get("/worksheets")
def worksheets(request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return list_worksheets(session, actor)


@router.get("/worksheets/{worksheet_id}")
def worksheet(worksheet_id: UUID, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return worksheet_json(session, actor, worksheet_for(session, actor, worksheet_id))


@router.put("/worksheets/{worksheet_id}")
def save(worksheet_id: UUID, payload: SaveWorksheet, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return save_worksheet(session, actor, worksheet_id, payload.expected_version, payload.data)


@router.post("/worksheets/{worksheet_id}/confirm")
def confirm(worksheet_id: UUID, payload: ConfirmWorksheet, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return confirm_worksheet(session, actor, worksheet_id, payload.expected_version, payload.content_hash)


@router.get("/worksheets/{worksheet_id}/versions")
def versions(worksheet_id: UUID, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return list_versions(session, actor, worksheet_id)


@router.get("/worksheets/{worksheet_id}/export")
def export(worksheet_id: UUID, request: Request, version: Annotated[int, Query(ge=1)]):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return export_worksheet(session, actor, worksheet_id, version)
