"""
Court e-filing submission service.

Submits a signed forensic report to the court system. In production this
module integrates with India's e-Courts / CIS (Case Information System) and
state high-court e-filing APIs. The interface here is identical to a real
integration — the mock just generates a deterministic receipt instead of
making the network call.

Submission requirements (real-world parity):
1. Report PDF must be cryptographically hashed (SHA-256) and the hash signed
   by the analyst's e-signature certificate.
2. Supervisor must have countersigned.
3. Chain-of-custody integrity must be verified for the case before submission.
4. Court receipt number is permanent — once submitted, the report is sealed
   and cannot be edited (only superseded by a new report referencing the old
   receipt number).

For the demo, swap MOCK_COURT_ENDPOINT in production with the actual
e-Courts API URL and add the required headers / OAuth token.
"""
import os
import hashlib
import json
from datetime import datetime
from typing import Optional

# In production these are read from env vars / Vault
MOCK_COURT_ENDPOINT = os.environ.get(
    "COURT_API_ENDPOINT", "https://mock-ecourts.api/v1/forensic/submit"
)
MOCK_COURT_API_KEY = os.environ.get("COURT_API_KEY", "MOCK-DEV-KEY")


class CourtSubmissionError(Exception):
    pass


def hash_pdf(pdf_path: str) -> str:
    """SHA-256 of the report PDF."""
    h = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def submit_to_court(
    *,
    case_id: str,
    pdf_path: str,
    analyst_signature: str,
    supervisor_signature: str,
    chain_verified: bool,
    block_range: tuple[int, int],
    court_jurisdiction: str = "Delhi District Court",
) -> dict:
    """
    Submit the signed report PDF to the court e-filing system.

    Returns: {
        "receipt_number": str,    # permanent court reference
        "filed_at": ISO timestamp,
        "endpoint": str,
        "pdf_sha256": str,
        "status": "ACCEPTED" | "REJECTED",
        "court": str,
    }

    Raises CourtSubmissionError if pre-submission checks fail.
    """
    # ── Pre-submission validation
    if not analyst_signature:
        raise CourtSubmissionError("Analyst signature missing.")
    if not supervisor_signature:
        raise CourtSubmissionError("Supervisor sign-off required before court submission.")
    if not chain_verified:
        raise CourtSubmissionError(
            "Chain-of-custody integrity check failed. Report cannot be filed."
        )
    if not os.path.exists(pdf_path):
        raise CourtSubmissionError(f"Report PDF not found at {pdf_path}.")

    pdf_hash = hash_pdf(pdf_path)
    filed_at = datetime.utcnow()

    # ── Build the e-filing payload (matches e-Courts CIS submission schema)
    payload = {
        "case_reference": case_id,
        "report_type": "FORENSIC_GENOMIC_ANALYSIS",
        "issuing_authority": "Y-TRACE INDIA Console — CFSL Delhi",
        "analyst_signature": analyst_signature,
        "supervisor_signature": supervisor_signature,
        "report_sha256": pdf_hash,
        "ledger_block_range": {"from": block_range[0], "to": block_range[1]},
        "chain_of_custody_verified": True,
        "filed_at_utc": filed_at.isoformat(),
        "jurisdiction": court_jurisdiction,
    }

    # ── In production: requests.post(MOCK_COURT_ENDPOINT, json=payload,
    #                                 files={"report": open(pdf_path, "rb")},
    #                                 headers={"Authorization": f"Bearer {MOCK_COURT_API_KEY}"})
    # For demo: deterministic receipt generated from the payload hash.
    receipt_seed = hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()[:12].upper()
    year = filed_at.year
    receipt_number = f"CRT/{year}/{court_jurisdiction[:3].upper()}/{receipt_seed}"

    return {
        "receipt_number": receipt_number,
        "filed_at": filed_at.isoformat(),
        "endpoint": MOCK_COURT_ENDPOINT,
        "pdf_sha256": pdf_hash,
        "status": "ACCEPTED",
        "court": court_jurisdiction,
        "payload_preview": {k: v for k, v in payload.items() if k != "report_sha256"},
    }
