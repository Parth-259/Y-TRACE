# Y-TRACE INDIA — Run Guide

How to run the Y-TRACE INDIA Forensic Console locally, and how to deploy it to a public URL anyone can visit.

---

## 1. What's in this folder

```
y-trace-india/
├── app/
│   ├── main.py              ← FastAPI app + page routes
│   ├── api.py               ← JSON API endpoints
│   ├── models.py            ← Database schema (SQLModel)
│   ├── db.py                ← DB session/engine
│   ├── seed.py              ← Mock-data seeder (5 demo cases)
│   ├── services/
│   │   ├── ledger.py        ← SHA-256 hash-chain ledger (mock blockchain)
│   │   ├── ml_pipeline.py   ← Mock allele caller / NOC / LR engine
│   │   ├── report_pdf.py    ← Court-ready PDF generator (ReportLab)
│   │   └── court_submit.py  ← e-Courts CIS submission service
│   ├── templates/           ← Jinja2 HTML pages (1 per Stitch screen)
│   └── static/              ← CSS + JS assets
├── data/                    ← SQLite DB + generated PDFs (created on first run)
├── requirements.txt
├── render.yaml              ← Render.com one-click deploy
├── Procfile                 ← Railway / Heroku-style hosts
├── runtime.txt              ← Python version pin
├── Dockerfile               ← optional container deploy
└── RUN_GUIDE.md             ← this file
```

---

## 2. Run it locally (5 minutes)

### Prerequisites

- Python 3.10 or newer (`python --version`)
- A terminal (Command Prompt / PowerShell on Windows, Terminal on macOS/Linux)

### Steps

```bash
# 1. Open a terminal in this folder
cd y-trace-india

# 2. Create a virtual environment
python -m venv .venv

# 3. Activate it
#    macOS / Linux:
source .venv/bin/activate
#    Windows (PowerShell):
.venv\Scripts\Activate.ps1

# 4. Install dependencies
pip install -r requirements.txt

# 5. Run the server
uvicorn app.main:app --reload --port 8000
```

You'll see something like:

```
INFO:     Uvicorn running on http://127.0.0.1:8000
INFO:     Application startup complete.
Seeded 5 users, 5 cases, 47 ledger blocks, 300 haplotypes.
```

Open **http://localhost:8000** in your browser. The dashboard loads with 5 pre-seeded demo cases.

### Quick test of the workflow

1. **Dashboard** → click any case → Sample Analysis page → click **Run Full Pipeline**
2. Watch the AI Pipeline Status stepper progress through 5 steps
3. Click **Send to Reviewer** → goes to the Report page
4. On the Report page, click **Sign as Analyst**, then **Supervisor Sign-Off**, then **Export as PDF**, then **Submit to Court**
5. You get a court receipt number like `CRT/2026/DEL/A1B2C3D4E5F6`
6. Visit **Chain of Custody** → all of those actions are logged as immutable hash-chained blocks

That's the complete forensic workflow, end to end.

---

## 3. Deploy it as a public website (free, ~10 min)

The easiest free option is **Render.com**. Steps below.

### Option A — Render.com (recommended)

#### 3.1 Push the code to GitHub

```bash
cd y-trace-india
git init
git add .
git commit -m "Y-TRACE INDIA — initial deploy"

# Create a new GitHub repo at https://github.com/new
# (call it y-trace-india, public is fine)

git remote add origin https://github.com/YOUR_USERNAME/y-trace-india.git
git branch -M main
git push -u origin main
```

#### 3.2 Deploy on Render

1. Go to https://render.com → sign up / log in (free account, no card needed for free tier).
2. Click **New +** → **Blueprint**.
3. Connect your GitHub account, select the **y-trace-india** repo.
4. Render reads `render.yaml` automatically and shows: "Web service: y-trace-india, Disk: 1 GB".
5. Click **Apply**.
6. Wait ~3–5 min while it installs and boots. The log will show `Application startup complete`.
7. You get a URL like `https://y-trace-india.onrender.com`.

That URL is your public website. Share it with anyone.

> **Note (free tier):** Free services on Render sleep after 15 min of inactivity. The first visit after sleep takes 30–60 sec to wake up. Upgrading to the **Starter** plan ($7/mo) keeps it always-on.

#### 3.3 If something goes wrong

- **Build fails on `pip install`**: check that `requirements.txt` was committed and `runtime.txt` says `3.11.10`.
- **App boots but pages 404**: ensure `app/templates/` and `app/static/` were committed. Run `git ls-files app/templates` to verify.
- **Database resets between deploys**: that's expected unless you mount the persistent disk. The `render.yaml` already does this — check that the disk shows up under "Disks" in the Render dashboard.

### Option B — Railway

1. Go to https://railway.app → log in with GitHub.
2. New Project → Deploy from GitHub repo → pick **y-trace-india**.
3. Railway auto-detects Python and uses the `Procfile`. Add a Volume mounted at `/data` if you want persistence.
4. Set environment variable `YSTR_DB_PATH=/data/ystr.db`.
5. Get the public URL from the project settings.

### Option C — Fly.io

```bash
brew install flyctl                 # or: curl -L https://fly.io/install.sh | sh
flyctl auth signup
flyctl launch                       # answer prompts; uses the Dockerfile
flyctl deploy
```

### Option D — Self-host on your own server

```bash
# On any Ubuntu/Debian VPS:
git clone https://github.com/YOU/y-trace-india.git
cd y-trace-india
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# Run with a process manager:
pip install gunicorn
gunicorn app.main:app -k uvicorn.workers.UvicornWorker -b 0.0.0.0:8000 --daemon

# Then point a domain at the server (Caddy or Nginx for HTTPS).
```

---

## 4. Hooking up real systems (production swap-out points)

The demo uses safe, deterministic mocks for three real-world integrations. Each is isolated to one file so production swaps are clean:

### 4.1 Real chain-of-custody blockchain

**File:** `app/services/ledger.py`

The current implementation is a single-node SHA-256 hash chain in SQLite. The interface (`append`, `verify`, `latest_hash`, `history`) deliberately matches Hyperledger Fabric chaincode invocations.

**To swap:** replace the function bodies with calls to a Fabric SDK (`hfc-py` or `fabric-sdk-py`). The page templates and routers don't need to change.

### 4.2 Real ML pipeline

**File:** `app/services/ml_pipeline.py`

The pipeline returns deterministic synthetic outputs (same case ID → same numbers every time, so the demo is reproducible). The functions are:

- `call_alleles(case_id)` → swap with a PyTorch CNN trained on real electropherograms / CRISPR fluorescence traces.
- `estimate_noc(case_id)` → swap with NOCIt or NOC-MAR.
- `compute_likelihood_ratio(profile, population)` → swap with EuroForMix / DNAStatistX with India-stratified frequency tables.

### 4.3 Real court e-filing (the feature you asked for)

**File:** `app/services/court_submit.py`

Currently mocks the e-Courts CIS API by generating a deterministic receipt. To go live:

1. Get API credentials from the **e-Courts Mission Mode Project** (https://ecourts.gov.in) or the relevant high-court e-filing portal.
2. Set environment variables:
   ```bash
   export COURT_API_ENDPOINT="https://api.ecourts.gov.in/v1/forensic/submit"
   export COURT_API_KEY="YOUR_REAL_TOKEN"
   ```
3. In `submit_to_court()`, replace the mock receipt block with the real HTTP call (the comment in the file shows exactly which lines):
   ```python
   import requests
   resp = requests.post(
       MOCK_COURT_ENDPOINT, json=payload,
       files={"report": open(pdf_path, "rb")},
       headers={"Authorization": f"Bearer {MOCK_COURT_API_KEY}"},
       timeout=30,
   )
   resp.raise_for_status()
   data = resp.json()
   receipt_number = data["receipt_number"]
   ```

The pre-submission validation (analyst signature, supervisor sign-off, chain integrity, PDF hash) runs in both the mock and the real flow.

---

## 5. API reference (for integrators)

The console is also a JSON API. Useful endpoints:

| Method | Path | Purpose |
|--------|------|---------|
| `GET`  | `/api/dashboard/stats` | Dashboard counters |
| `GET`  | `/api/cases` | List cases (paginated) |
| `POST` | `/api/cases` | Create new case + intake ledger event |
| `GET`  | `/api/cases/{id}` | Case detail |
| `POST` | `/api/cases/{id}/run-pipeline` | Run mock ML pipeline |
| `POST` | `/api/cases/{id}/send-to-reviewer` | Move case to review queue |
| `GET`  | `/api/cases/{id}/analysis` | Latest analysis result |
| `GET`  | `/api/ledger` | Global ledger |
| `GET`  | `/api/ledger/{case_id}` | Per-case ledger |
| `POST` | `/api/ledger/verify` | Verify chain integrity |
| `POST` | `/api/haplotype/query` | Compute population-stratified LR |
| `POST` | `/api/reports/{id}/sign-analyst` | Record analyst signature |
| `POST` | `/api/reports/{id}/sign-supervisor` | Record supervisor sign-off |
| `POST` | `/api/reports/{id}/generate-pdf` | Build court-ready PDF |
| `GET`  | `/api/reports/{id}/download-pdf` | Download the PDF |
| `POST` | `/api/reports/{id}/submit-to-court` | File with court e-filing system |
| `POST` | `/api/field/capture` | Mobile field-strip sync endpoint |

Interactive API docs are auto-generated by FastAPI at **http://localhost:8000/docs**.

---

## 6. Troubleshooting

| Symptom | Fix |
|---------|-----|
| `ModuleNotFoundError: No module named 'fastapi'` | You forgot to activate `.venv`. Run the activate command again. |
| Port 8000 busy | `uvicorn app.main:app --reload --port 8001` |
| Database "already seeded" but you want fresh data | Delete `data/ystr.db` and restart |
| PDF download 404s | Click **Export as PDF** before **Download PDF** |
| Submit-to-court errors "supervisor sign-off required" | Click **Supervisor Sign-Off** first |
| Free Render service slow on first hit after idle | Expected on free tier; upgrade to Starter for always-on |

---

## 7. What's next (suggested additions)

- **OAuth2 authentication** with role-based access (Analyst, Supervisor, Field Officer) — the user model is already in place
- **Email/SMS notifications** when a case moves to "Awaiting Sign-off" or court receipt arrives
- **WebSocket live updates** for the AI Pipeline Status stepper (replace the current setTimeout demo)
- **Real-time evidence-tracking via QR codes** scanned at custody handoffs
- **Multi-tenant deployment** so each state forensic lab gets its own isolated DB
- **Mobile companion app** (Android, Kotlin) for the lateral-flow strip reader — currently the API endpoint exists; the UI is just the design mock

---

Built for iGEM 2026 — Y-TRACE INDIA, IIT Delhi.
