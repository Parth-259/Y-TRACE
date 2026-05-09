# Y-TRACE INDIA — Forensic Console

End-to-end working software for the Y-TRACE INDIA iGEM 2026 project — an engineered forensic genomics platform for Indian state forensic labs.

## What this is

A working **FastAPI + SQLite** web app that implements every screen from the Stitch design system:

- **Dashboard** with live case stats and a chain-of-custody event feed
- **Sample Analysis** workspace with mock ML pipeline (allele caller → NOC estimator → mixture deconvolution → likelihood ratio engine)
- **Mixture Deconvolution** view with NOC posterior chart and contributor profile cards
- **Population-stratified Database Query** with regional heatmap and SHAP-style feature importance
- **Chain of Custody Ledger** — SHA-256 hash chain with one-click integrity verification
- **Court-Ready Report** generation (PDF) with **direct e-filing to the court system**
- **Field Capture** sync endpoint for the mobile lateral-flow strip reader

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000.

## Deploy to a public URL

Push this folder to GitHub, then connect the repo on **Render.com**. The included `render.yaml` does the rest. Full step-by-step in `RUN_GUIDE.md`.

## Court submission

The new feature: a Lab Supervisor can sign off on a finalised report and the system files it directly with the court via the e-Courts CIS API. The mock returns deterministic receipts of the form `CRT/2026/DEL/A1B2C3D4E5F6`. Production swap is one file (`app/services/court_submit.py`) and two environment variables.

See `RUN_GUIDE.md` for the full workflow walkthrough.
