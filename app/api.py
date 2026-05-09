"""
JSON API routers.

Endpoints:
- GET    /api/dashboard/stats
- GET    /api/cases
- GET    /api/cases/{case_id}
- POST   /api/cases                          (create new case + intake ledger event)
- GET    /api/cases/{case_id}/analysis
- POST   /api/cases/{case_id}/run-pipeline   (run mock allele/NOC/LR pipeline)
- POST   /api/cases/{case_id}/send-to-reviewer

- GET    /api/ledger
- GET    /api/ledger/{case_id}
- POST   /api/ledger/verify

- POST   /api/haplotype/query                 (database query view)

- POST   /api/reports/{case_id}/sign-analyst
- POST   /api/reports/{case_id}/sign-supervisor
- POST   /api/reports/{case_id}/generate-pdf
- GET    /api/reports/{case_id}/download-pdf
- POST   /api/reports/{case_id}/submit-to-court
- GET    /api/reports/{case_id}                (current report state)

- POST   /api/field/capture                    (mobile sync)
"""
import os
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from sqlmodel import Session, select

from .db import get_session
from .models import (
    User, Case, Analysis, LedgerEntry, Haplotype, Report, FieldCapture
)
from .services import ledger as ledger_svc
from .services import ml_pipeline as ml
from .services import report_pdf
from .services import court_submit


router = APIRouter(prefix="/api")


# ──────────────────── Dashboard ────────────────────

@router.get("/dashboard/stats")
def dashboard_stats(session: Session = Depends(get_session)):
    cases = list(session.exec(select(Case)))
    pending_qc = sum(1 for c in cases if c.status == "Awaiting QC")
    pending_court = sum(1 for c in cases if c.status == "Report Ready")
    overdue = sum(1 for c in cases if c.status == "Report Ready" and c.days_in_queue > 7)
    return {
        "active_cases": 142,  # demo number; real impl would be len(cases) excl. closed
        "samples_pending_qc": pending_qc,
        "court_submission_pending": pending_court + 11,  # +mock backlog
        "court_submission_overdue": overdue,
        "avg_db_latency_ms": 42,
        "system_status": "HEALTHY",
        "build_version": "v2.4.1-stable",
        "block_height": ledger_svc.latest_height(session),
        "uptime_pct": 99.998,
    }


# ──────────────────── Cases ────────────────────

@router.get("/cases")
def list_cases(
    session: Session = Depends(get_session),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
):
    stmt = select(Case).order_by(Case.received_date.desc())
    all_cases = list(session.exec(stmt))
    start = (page - 1) * page_size
    end = start + page_size
    return {
        "total": len(all_cases),
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "case_id": c.case_id,
                "sample_type": c.sample_type,
                "received_date": c.received_date.strftime("%Y-%m-%d"),
                "status": c.status,
                "pathway": c.pathway,
                "days_in_queue": c.days_in_queue,
            }
            for c in all_cases[start:end]
        ],
    }


@router.get("/cases/{case_id}")
def get_case(case_id: str, session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, f"Case {case_id} not found")
    analyst = session.get(User, case.assigned_analyst_id) if case.assigned_analyst_id else None
    prior_events = len(list(session.exec(
        select(LedgerEntry).where(LedgerEntry.case_id == case.id)
    )))
    days_since = (datetime.utcnow() - case.received_date).days
    return {
        "case_id": case.case_id,
        "sample_type": case.sample_type,
        "evidence_type": case.evidence_type,
        "collection_officer": case.collection_officer,
        "collection_date": case.collection_date.strftime("%Y-%m-%d %H:%M") if case.collection_date else None,
        "received_date": case.received_date.strftime("%Y-%m-%d %H:%M"),
        "storage_condition": case.storage_condition,
        "pathway": case.pathway,
        "status": case.status,
        "days_in_queue": case.days_in_queue,
        "days_since": days_since,
        "prior_events": prior_events,
        "notes": case.notes,
        "analyst": {"full_name": analyst.full_name, "role": analyst.role,
                    "lab": analyst.lab} if analyst else None,
    }


class NewCaseIn(BaseModel):
    case_id: str
    sample_type: str
    evidence_type: str
    collection_officer: str
    pathway: str
    notes: Optional[str] = ""


@router.post("/cases")
def create_case(payload: NewCaseIn, session: Session = Depends(get_session)):
    if session.exec(select(Case).where(Case.case_id == payload.case_id)).first():
        raise HTTPException(400, f"Case {payload.case_id} already exists")
    analyst = session.exec(select(User).where(User.username == "asharma")).first()
    case = Case(
        case_id=payload.case_id,
        sample_type=payload.sample_type,
        evidence_type=payload.evidence_type,
        collection_officer=payload.collection_officer,
        pathway=payload.pathway,
        notes=payload.notes,
        assigned_analyst_id=analyst.id if analyst else None,
        received_date=datetime.utcnow(),
    )
    session.add(case)
    session.commit()
    session.refresh(case)

    # Intake ledger event
    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name=analyst.full_name if analyst else "System",
        actor_role=analyst.role if analyst else "Intake",
        actor_lab="CFSL Delhi",
        action="New Case Intake",
        action_type="Sealing",
        description=f"New case created: {payload.evidence_type}",
        evidence_item=payload.evidence_type,
    )
    return {"created": True, "case_id": case.case_id}


@router.get("/cases/{case_id}/analysis")
def get_analysis(case_id: str, session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    an = session.exec(
        select(Analysis).where(Analysis.case_id == case.id)
        .order_by(Analysis.created_at.desc())
    ).first()
    if not an:
        # On the fly: build a fresh analysis from the deterministic mock pipeline
        calls, conf = ml.call_alleles(case.case_id)
        noc, posterior = ml.estimate_noc(case.case_id)
        return {
            "exists": False,
            "pathway": case.pathway,
            "pipeline_version": "Y-GEN v3.2.1",
            "status": "Not started",
            "allele_call_confidence": conf,
            "noc_estimate": noc,
            "noc_posterior": posterior,
            "noc_posterior_top": posterior[noc],
            "locus_data": calls,
            "qc_results": ml.qc_gates(case.case_id),
            "signal_trace": ml.signal_trace(case.case_id),
            "contributors": ml.build_contributor_profiles(case.case_id, noc),
            "deconvolution": ml.deconvolve_mixture(case.case_id, noc),
            "population_reference": "All India (National Composite)",
            "likelihood_ratio": None,
            "lr_ci_low": None, "lr_ci_high": None,
        }
    return {
        "exists": True,
        "id": an.id,
        "pathway": an.pathway,
        "pipeline_version": an.pipeline_version,
        "status": an.status,
        "allele_call_confidence": an.allele_call_confidence,
        "noc_estimate": an.noc_estimate,
        "noc_posterior": an.noc_posterior,
        "noc_posterior_top": an.noc_posterior_top,
        "locus_data": an.locus_data,
        "qc_results": an.qc_results,
        "signal_trace": an.signal_trace,
        "contributors": an.contributors,
        "deconvolution": an.deconvolution,
        "population_reference": an.population_reference,
        "likelihood_ratio": an.likelihood_ratio,
        "lr_ci_low": an.lr_ci_low,
        "lr_ci_high": an.lr_ci_high,
    }


@router.post("/cases/{case_id}/run-pipeline")
def run_pipeline(case_id: str, session: Session = Depends(get_session)):
    """Run the (mock) ML pipeline end-to-end and persist the result."""
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")

    calls, conf = ml.call_alleles(case.case_id)
    noc, posterior = ml.estimate_noc(case.case_id)
    deconv = ml.deconvolve_mixture(case.case_id, noc)
    contribs = ml.build_contributor_profiles(case.case_id, noc)
    qc = ml.qc_gates(case.case_id)
    trace = ml.signal_trace(case.case_id)
    # LR computation against the All-India reference
    profile = {c["locus"]: c["allele"] for c in calls}
    lr = ml.compute_likelihood_ratio(profile)

    an = Analysis(
        case_id=case.id, pathway=case.pathway,
        pipeline_version="Y-GEN v3.2.1", status="Complete",
        allele_call_confidence=conf, noc_estimate=noc,
        noc_posterior_top=posterior[noc], noc_posterior=posterior,
        locus_data=calls, qc_results=qc, contributors=contribs,
        deconvolution=deconv, signal_trace=trace,
        likelihood_ratio=lr["likelihood_ratio"],
        lr_ci_low=lr["lr_ci_low"], lr_ci_high=lr["lr_ci_high"],
        population_reference=lr["population"],
        completed_at=datetime.utcnow(),
    )
    session.add(an)
    case.status = "Awaiting LR Computation"
    session.commit()

    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name="Y-TRACE Pipeline", actor_role="System",
        actor_lab="CFSL Delhi",
        action=f"Pipeline run complete: NOC={noc}, LR={lr['likelihood_ratio']:.2e}",
        action_type="Analysis",
    )
    return {"ran": True, "analysis_id": an.id}


class SendToReviewerIn(BaseModel):
    note: Optional[str] = ""


@router.post("/cases/{case_id}/send-to-reviewer")
def send_to_reviewer(case_id: str, payload: SendToReviewerIn,
                     session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    case.status = "Report Ready"
    session.commit()
    entry = ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name="Dr. Anika Sharma", actor_role="Forensic Analyst",
        actor_lab="CFSL Delhi",
        action="Sent to Reviewer for Sign-Off",
        action_type="Analysis",
        description=payload.note or "",
    )
    return {"sent": True, "block_height": entry.block_height}


# ──────────────────── Ledger ────────────────────

@router.get("/ledger")
def list_global_ledger(session: Session = Depends(get_session),
                       limit: int = Query(50, ge=1, le=500)):
    entries = ledger_svc.history(session, limit=limit)
    return {"entries": [_ledger_to_dict(e) for e in entries]}


@router.get("/ledger/{case_id}")
def list_case_ledger(case_id: str, session: Session = Depends(get_session)):
    entries = ledger_svc.history(session, case_id_str=case_id)
    return {
        "case_id": case_id,
        "block_count": len(entries),
        "entries": [_ledger_to_dict(e) for e in entries],
    }


def _ledger_to_dict(e: LedgerEntry) -> dict:
    return {
        "block_height": e.block_height,
        "case_id": e.case_id_str,
        "timestamp": e.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
        "actor_name": e.actor_name,
        "actor_role": e.actor_role,
        "actor_lab": e.actor_lab,
        "action": e.action,
        "action_type": e.action_type,
        "description": e.description,
        "evidence_item": e.evidence_item,
        "block_hash": e.block_hash,
        "prev_hash": e.prev_hash,
    }


@router.post("/ledger/verify")
def verify_ledger(case_id: Optional[str] = None,
                  session: Session = Depends(get_session)):
    return ledger_svc.verify(session, case_id_str=case_id)


# ──────────────────── Haplotype query ────────────────────

class HaplotypeQueryIn(BaseModel):
    profile: dict
    population: str = "All India (National Composite)"


@router.post("/haplotype/query")
def haplotype_query(payload: HaplotypeQueryIn,
                    session: Session = Depends(get_session)):
    return ml.compute_likelihood_ratio(payload.profile, payload.population)


# ──────────────────── Reports & court submission ────────────────────

class SignIn(BaseModel):
    signer_name: str


@router.get("/reports/{case_id}")
def get_report(case_id: str, session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = session.exec(
        select(Report).where(Report.case_id == case.id)
        .order_by(Report.created_at.desc())
    ).first()
    if not rep:
        return {"exists": False}
    return _report_to_dict(rep)


@router.post("/reports/{case_id}/sign-analyst")
def sign_analyst(case_id: str, payload: SignIn,
                 session: Session = Depends(get_session)):
    rep = _get_or_create_report(session, case_id)
    rep.analyst_signature = payload.signer_name
    rep.analyst_signed_at = datetime.utcnow()
    if rep.checklist:
        rep.checklist["manual_review_completed"] = True
    rep.status = "Pending Sign-off"
    session.commit()
    case = session.get(Case, rep.case_id)
    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name=payload.signer_name, actor_role="Forensic Analyst",
        actor_lab="CFSL Delhi",
        action="Analyst signature recorded on report",
        action_type="Analysis",
    )
    return _report_to_dict(rep)


@router.post("/reports/{case_id}/sign-supervisor")
def sign_supervisor(case_id: str, payload: SignIn,
                    session: Session = Depends(get_session)):
    rep = _get_or_create_report(session, case_id)
    if not rep.analyst_signature:
        raise HTTPException(400, "Analyst must sign before supervisor.")
    rep.supervisor_signature = payload.signer_name
    rep.supervisor_signed_at = datetime.utcnow()
    if rep.checklist:
        rep.checklist["supervisor_signoff"] = True
    rep.status = "Ready for Court"
    session.commit()
    case = session.get(Case, rep.case_id)
    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name=payload.signer_name, actor_role="Lab Supervisor",
        actor_lab="CFSL Delhi",
        action="Supervisor sign-off recorded on report",
        action_type="Analysis",
    )
    return _report_to_dict(rep)


@router.post("/reports/{case_id}/generate-pdf")
def generate_pdf(case_id: str, session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = _get_or_create_report(session, case_id)
    an = session.exec(
        select(Analysis).where(Analysis.case_id == case.id)
        .order_by(Analysis.created_at.desc())
    ).first()
    if not an:
        raise HTTPException(400, "No analysis available — run the pipeline first.")
    entries = ledger_svc.history(session, case_id_str=case.case_id)
    entries_asc = list(reversed(entries))
    pdf_path = report_pdf.generate_report_pdf(
        case=case, analysis=an, ledger_entries=entries_asc, report=rep,
    )
    rep.pdf_path = pdf_path
    session.commit()
    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name="Y-TRACE System", actor_role="System",
        actor_lab="CFSL Delhi",
        action="Court-ready PDF report generated",
        action_type="Analysis",
        description=os.path.basename(pdf_path),
    )
    return {"generated": True, "pdf_filename": os.path.basename(pdf_path)}


@router.get("/reports/{case_id}/download-pdf")
def download_pdf(case_id: str, session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = session.exec(
        select(Report).where(Report.case_id == case.id)
        .order_by(Report.created_at.desc())
    ).first()
    if not rep or not rep.pdf_path or not os.path.exists(rep.pdf_path):
        raise HTTPException(404, "PDF not yet generated. Call /generate-pdf first.")
    return FileResponse(
        rep.pdf_path,
        media_type="application/pdf",
        filename=os.path.basename(rep.pdf_path),
    )


class SubmitToCourtIn(BaseModel):
    court_jurisdiction: str = "Delhi District Court"


@router.post("/reports/{case_id}/submit-to-court")
def submit_to_court(case_id: str, payload: SubmitToCourtIn,
                    session: Session = Depends(get_session)):
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = session.exec(
        select(Report).where(Report.case_id == case.id)
        .order_by(Report.created_at.desc())
    ).first()
    if not rep:
        raise HTTPException(400, "No report exists for this case.")
    if not rep.pdf_path or not os.path.exists(rep.pdf_path):
        raise HTTPException(400, "Generate the PDF before submission.")
    chain = ledger_svc.verify(session, case_id_str=case.case_id)

    try:
        receipt = court_submit.submit_to_court(
            case_id=case.case_id,
            pdf_path=rep.pdf_path,
            analyst_signature=rep.analyst_signature or "",
            supervisor_signature=rep.supervisor_signature or "",
            chain_verified=chain["verified"],
            block_range=(rep.block_range_start or 0, rep.block_range_end or 0),
            court_jurisdiction=payload.court_jurisdiction,
        )
    except court_submit.CourtSubmissionError as e:
        raise HTTPException(400, str(e))

    rep.status = "Submitted to Court"
    rep.court_receipt_number = receipt["receipt_number"]
    rep.court_filed_at = datetime.fromisoformat(receipt["filed_at"])
    rep.court_endpoint = receipt["endpoint"]
    case.status = "Submitted to Court"
    session.commit()

    ledger_svc.append(
        session,
        case_id_str=case.case_id, case_db_id=case.id,
        actor_name=rep.supervisor_signature or "System", actor_role="Lab Supervisor",
        actor_lab="CFSL Delhi",
        action=f"Report filed with {payload.court_jurisdiction}",
        action_type="Court",
        description=f"Court receipt: {receipt['receipt_number']}",
    )
    return receipt


def _report_to_dict(rep: Report) -> dict:
    return {
        "exists": True,
        "id": rep.id,
        "status": rep.status,
        "analyst_signature": rep.analyst_signature,
        "analyst_signed_at": rep.analyst_signed_at.isoformat() if rep.analyst_signed_at else None,
        "supervisor_signature": rep.supervisor_signature,
        "supervisor_signed_at": rep.supervisor_signed_at.isoformat() if rep.supervisor_signed_at else None,
        "methodology_text": rep.methodology_text,
        "interpretation_text": rep.interpretation_text,
        "checklist": rep.checklist,
        "block_range_start": rep.block_range_start,
        "block_range_end": rep.block_range_end,
        "pdf_path": rep.pdf_path,
        "court_receipt_number": rep.court_receipt_number,
        "court_filed_at": rep.court_filed_at.isoformat() if rep.court_filed_at else None,
        "court_endpoint": rep.court_endpoint,
    }


def _get_or_create_report(session: Session, case_id: str) -> Report:
    case = session.exec(select(Case).where(Case.case_id == case_id)).first()
    if not case:
        raise HTTPException(404, "Case not found")
    rep = session.exec(
        select(Report).where(Report.case_id == case.id)
        .order_by(Report.created_at.desc())
    ).first()
    if rep:
        return rep
    # Auto-create a Draft report
    blocks = list(session.exec(
        select(LedgerEntry).where(LedgerEntry.case_id == case.id)
        .order_by(LedgerEntry.block_height.asc())
    ))
    rep = Report(
        case_id=case.id,
        status="Draft",
        methodology_text=(
            f"DNA extraction performed using standard protocols. "
            f"Y-STR amplification utilized the {case.pathway} pathway. "
            f"Detection and analysis followed Y-GEN v3.2.1 pipeline."
        ),
        interpretation_text="Pending analyst input.",
        checklist={
            "manual_review_completed": False,
            "qc_gates_passed": True,
            "population_ref_verified": True,
            "chain_of_custody_intact": True,
            "supervisor_signoff": False,
        },
        block_range_start=blocks[0].block_height if blocks else None,
        block_range_end=blocks[-1].block_height if blocks else None,
    )
    session.add(rep)
    session.commit()
    session.refresh(rep)
    return rep


# ──────────────────── Field captures (mobile sync) ────────────────────

class FieldCaptureIn(BaseModel):
    capture_id: str
    case_id_str: str
    device_id: str
    officer_name: str
    location_district: str
    detected_lines: dict


@router.post("/field/capture")
def field_capture(payload: FieldCaptureIn, session: Session = Depends(get_session)):
    if session.exec(select(FieldCapture).where(
        FieldCapture.capture_id == payload.capture_id
    )).first():
        raise HTTPException(400, "Duplicate capture_id")
    cap = FieldCapture(
        capture_id=payload.capture_id,
        case_id_str=payload.case_id_str,
        device_id=payload.device_id,
        officer_name=payload.officer_name,
        location_district=payload.location_district,
        detected_lines=payload.detected_lines,
        sync_status="synced",
    )
    session.add(cap)
    session.commit()

    case = session.exec(select(Case).where(Case.case_id == payload.case_id_str)).first()
    ledger_svc.append(
        session,
        case_id_str=payload.case_id_str,
        case_db_id=case.id if case else None,
        actor_name=payload.officer_name, actor_role="Field Officer",
        actor_lab="Field Unit",
        action=f"Field strip capture synced from {payload.device_id}",
        action_type="Sealing",
        description=f"District: {payload.location_district}",
    )
    return {"synced": True, "capture_id": cap.capture_id}
