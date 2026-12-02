"""FastAPI application for the usage dashboard."""

from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .metrics import filter_usage, load_usage, summarize
from .models import NotesResponse, ServicesResponse, SummaryResponse, UsageResponse

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "service-usage.json"
DIST_PATH = ROOT.parent / "frontend" / "dist"


def create_app(data_path: str | Path = DATA_PATH, dist_path: str | Path = DIST_PATH) -> FastAPI:
    app = FastAPI(title="Service Usage Dashboard", version="1.0.0")
    app.state.data_path = Path(data_path)
    app.state.dist_path = Path(dist_path)

    def get_data() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        try:
            return load_usage(app.state.data_path)
        except ValueError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.get("/api/services", response_model=ServicesResponse)
    def services() -> dict[str, Any]:
        rows, _ = get_data()
        return {"services": sorted({row["service"] for row in rows})}

    @app.get("/api/usage", response_model=UsageResponse)
    def usage(service: str | None = None, from_date: date | None = Query(default=None, alias="from"),
              to_date: date | None = Query(default=None, alias="to")) -> dict[str, Any]:
        rows, _ = get_data()
        try:
            return {"records": filter_usage(rows, service, from_date, to_date)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/summary", response_model=SummaryResponse)
    def summary(service: str | None = None, from_date: date | None = Query(default=None, alias="from"),
                to_date: date | None = Query(default=None, alias="to")) -> dict[str, Any]:
        rows, _ = get_data()
        try:
            return summarize(rows, service, from_date, to_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/data-notes", response_model=NotesResponse)
    def data_notes(service: str | None = None, from_date: date | None = Query(default=None, alias="from"),
                   to_date: date | None = Query(default=None, alias="to")) -> dict[str, Any]:
        rows, notes = get_data()
        if from_date and to_date and from_date > to_date:
            raise HTTPException(status_code=400, detail="from date must be on or before to date")
        normalized = service.strip().lower() if service else None
        filtered = [n for n in notes if (normalized is None or n["service"] == normalized)
                    and (n["date"] is None or from_date is None or date.fromisoformat(n["date"]) >= from_date)
                    and (n["date"] is None or to_date is None or date.fromisoformat(n["date"]) <= to_date)]
        return {"notes": filtered}

    if app.state.dist_path.is_dir():
        assets = app.state.dist_path / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def frontend(path: str) -> FileResponse:
            candidate = (app.state.dist_path / path).resolve()
            try:
                candidate.relative_to(app.state.dist_path.resolve())
            except ValueError:
                candidate = app.state.dist_path / "index.html"
            if candidate.is_file():
                return FileResponse(candidate)
            index = app.state.dist_path / "index.html"
            if index.is_file():
                return FileResponse(index)
            raise HTTPException(status_code=404)

    return app


app = create_app()
