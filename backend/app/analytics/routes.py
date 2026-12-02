from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from ..identity import authenticate
from .csvio import csv_content, parse_csv
from .schemas import ConfirmImport, ImportInput
from .service import confirm_import, dashboard, preview_import, records

router = APIRouter(prefix="/api/v1/analytics")


class CsvInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    csv_text: Annotated[str, Field(min_length=1, max_length=120000)]


def _filters(mode, platform, start_date, end_date, outlet, industry):
    return {"mode": mode, "platform": platform, "start_date": start_date, "end_date": end_date,
            "outlet": outlet, "industry": industry}


@router.get("/dashboard")
def get_dashboard(request: Request, mode: str = "MOCK", platform: str = "ALL", start_date: str | None = None,
                  end_date: str | None = None, outlet: str = "ALL", industry: str = "ALL"):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        return dashboard(session, actor, **_filters(mode, platform, start_date, end_date, outlet, industry))


@router.get("/export")
def export(request: Request, mode: str = "MOCK", platform: str = "ALL", start_date: str | None = None,
           end_date: str | None = None, outlet: str = "ALL", industry: str = "ALL"):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session)
        rows = records(session, actor, **_filters(mode, platform, start_date, end_date, outlet, industry))
        return {"filename": f"经营日报-{'示例数据' if mode == 'MOCK' else '真实报表'}.csv", "content": csv_content(rows, mode=mode)}


@router.get("/template")
def template(request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session)
        return {"filename": "经营日报导入模板-金额单位元.csv", "content": csv_content([])}


@router.post("/imports/parse")
def parse(payload: CsvInput, request: Request):
    with request.app.state.session_factory() as session:
        authenticate(request, session, write=True)
        return parse_csv(payload.csv_text)


@router.post("/imports/preview")
def preview(payload: ImportInput, request: Request):
    with request.app.state.session_factory() as session:
        actor, _ = authenticate(request, session, write=True)
        return preview_import(session, actor, payload)


@router.post("/imports/confirm")
def confirm(payload: ConfirmImport, request: Request):
    with request.app.state.session_factory.begin() as session:
        actor, _ = authenticate(request, session, write=True)
        return confirm_import(session, actor, payload)
