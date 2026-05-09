"""Y-TRACE INDIA — Forensic Console main app."""
import os
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from .db import init_db, get_session
from .seed import seed
from .models import Case, Analysis, Report, LedgerEntry, FieldCapture
from .services import ledger as ledger_svc
from .services import ml_pipeline as ml
from .api import router as api_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    seed()
    yield


app = FastAPI(
    title="Y-TRACE INDIA Console",
    description="Forensic genomics platform for Indian state forensic labs.",
    version="2.4.1",
    lifespan=lifespan,
)
app.include_router(api_router)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


# Make `now` available to all templates
@app.middleware("http")
async def add_now(request: Request, call_next):
    request.state.now = datetime.utcnow()
    return await call_next(request)


# ──────────────────── HTML page routes ────────────────────

@app.get("/", response_class=HTMLResponse)
def root():
    return RedirectResponse("/dashboard")


@app.get("/dashboard", response_class=HTMLResponse)
def page_dashboard(request: Request, session: Session = Depends(get_session)):
    cases = list(session.exec(select(Case).order_by(Case.received_date.desc())))[:5]
    pending_qc = sum(1 for c in cases if c.status == "Awaiting QC")
    recent_ledger = ledger_svc.history(session, limit=8)
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("dashboard.html", {
        "request": request,
        "cases": cases,
        "pending_qc": pending_qc,
        "recent_ledger": recent_ledger,
        "block_height": block_height,
        "active_page": "dashboard",
    })


@app.get("/cases", response_class=HTMLResponse)
def page_cases(request: Request, session: Session = Depends(get_session)):
    return RedirectResponse("/dashboard")


@app.get("/cases/{case_id}/analysis", response_class=HTMLResponse)
def page_sample_analysis(case_id: str, request: Request,
                         session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("sample_analysis.html", {
        "request": request, "case": case,
        "block_height": block_height,
        "active_page": "analysis",
    })


@app.get("/cases/{case_id}/mixture", response_class=HTMLResponse)
def page_mixture(case_id: str, request: Request,
                 session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("mixture.html", {
        "request": request, "case": case,
        "block_height": block_height,
        "active_page": "analysis",
    })


@app.get("/database", response_class=HTMLResponse)
def page_database(request: Request, session: Session = Depends(get_session)):
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("database.html", {
        "request": request, "block_height": block_height,
        "active_page": "database",
    })


@app.get("/ledger", response_class=HTMLResponse)
def page_global_ledger(request: Request, session: Session = Depends(get_session)):
    entries = ledger_svc.history(session, limit=50)
    chain = ledger_svc.verify(session)
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("ledger.html", {
        "request": request, "entries": entries, "chain": chain,
        "case_id": "ALL CASES", "block_height": block_height,
        "active_page": "ledger",
    })


@app.get("/ledger/{case_id}", response_class=HTMLResponse)
def page_case_ledger(case_id: str, request: Request,
                     session: Session = Depends(get_session)):
    entries = ledger_svc.history(session, case_id_str=case_id)
    chain = ledger_svc.verify(session, case_id_str=case_id)
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("ledger.html", {
        "request": request, "entries": entries, "chain": chain,
        "case_id": case_id, "block_height": block_height,
        "active_page": "ledger",
    })


@app.get("/reports/{case_id}", response_class=HTMLResponse)
def page_report(case_id: str, request: Request,
                session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = session.exec(
        select(Report).where(Report.case_id == case.id)
        .order_by(Report.created_at.desc())
    ).first()
    an = session.exec(
        select(Analysis).where(Analysis.case_id == case.id)
        .order_by(Analysis.created_at.desc())
    ).first()
    block_height = ledger_svc.latest_height(session)
    return templates.TemplateResponse("report.html", {
        "request": request, "case": case, "rep": rep, "an": an,
        "block_height": block_height,
        "active_page": "reports",
    })


@app.get("/field", response_class=HTMLResponse)
def page_field(request: Request, session: Session = Depends(get_session)):
    captures = list(session.exec(
        select(FieldCapture).order_by(FieldCapture.captured_at.desc())
    ))[:10]
    return templates.TemplateResponse("field.html", {
        "request": request, "captures": captures,
    })


@app.get("/healthz")
def healthz():
    return {"status": "ok"}
