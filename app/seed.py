"""Seed the database with realistic mock data for the demo."""
import hashlib
import random
from datetime import datetime, timedelta

from sqlmodel import Session, select

from .db import engine, init_db
from .models import User, Case, Analysis, LedgerEntry, Haplotype, Report, FieldCapture
from .services import ledger
from .services import ml_pipeline as ml


MOCK_USERS = [
    {"username": "asharma", "full_name": "Dr. Anika Sharma",
     "role": "Forensic Analyst", "lab": "CFSL Delhi", "email": "asharma@cfsl.gov.in"},
    {"username": "rkumar", "full_name": "Tech. Rajesh Kumar",
     "role": "Lab Technician", "lab": "CFSL Delhi", "email": "rkumar@cfsl.gov.in"},
    {"username": "pmehta", "full_name": "Dr. Priya Mehta",
     "role": "Lab Supervisor", "lab": "CFSL Delhi", "email": "pmehta@cfsl.gov.in"},
    {"username": "smurthy", "full_name": "Insp. S. Murthy",
     "role": "Field Officer", "lab": "Tamil Nadu State FSL", "email": "smurthy@tnfsl.gov.in"},
    {"username": "rsharma", "full_name": "Insp. R. Sharma",
     "role": "Collection Officer", "lab": "Delhi Police", "email": "rsharma@delhipolice.gov.in"},
]


MOCK_CASES = [
    {"case_id": "CFSL-DEL-2026-0418", "sample_type": "Blood",
     "evidence_type": "Vaginal Swab", "collection_officer": "Insp. R. Sharma",
     "pathway": "YSTR-SHERLOCK", "status": "Awaiting QC", "days_in_queue": 14,
     "received_offset_days": 14, "collection_offset_days": 16,
     "notes": "High-priority case. Mixed male-female sample expected."},
    {"case_id": "CFSL-MUM-2026-0892", "sample_type": "Saliva",
     "evidence_type": "Buccal swab", "collection_officer": "SI Patil",
     "pathway": "YBIOSENSE", "status": "In Analysis", "days_in_queue": 6,
     "received_offset_days": 6, "collection_offset_days": 7,
     "notes": "Reference sample from suspect."},
    {"case_id": "CFSL-KOL-2026-1105", "sample_type": "Touch DNA",
     "evidence_type": "Steering wheel swab", "collection_officer": "ASI Banerjee",
     "pathway": "YGUARD", "status": "Awaiting LR Computation", "days_in_queue": 4,
     "received_offset_days": 4, "collection_offset_days": 5,
     "notes": "Low-template DNA from carjacking suspect vehicle."},
    {"case_id": "CFSL-CHN-2026-0331", "sample_type": "FTA Card",
     "evidence_type": "Reference card", "collection_officer": "Insp. Krishnan",
     "pathway": "YSTR-SHERLOCK", "status": "Report Ready", "days_in_queue": 2,
     "received_offset_days": 2, "collection_offset_days": 3,
     "notes": "Reference for paternity dispute."},
    {"case_id": "CFSL-DEL-2026-0502", "sample_type": "Blood",
     "evidence_type": "Bloodstain on clothing", "collection_officer": "SI Verma",
     "pathway": "YBIOSENSE", "status": "Chain Verified", "days_in_queue": 1,
     "received_offset_days": 1, "collection_offset_days": 2,
     "notes": "Recent collection, sample in excellent condition."},
]


def seed():
    init_db()
    with Session(engine) as db:
        if db.exec(select(User)).first():
            print("Database already seeded; skipping.")
            return

        # Users
        users = {}
        for u in MOCK_USERS:
            user = User(**u)
            db.add(user)
            users[u["username"]] = user
        db.commit()
        for u in users.values():
            db.refresh(u)

        analyst = users["asharma"]
        technician = users["rkumar"]
        supervisor = users["pmehta"]

        now = datetime.utcnow()

        # Cases + ledger + analyses
        for cd in MOCK_CASES:
            received = now - timedelta(days=cd["received_offset_days"])
            collected = now - timedelta(days=cd["collection_offset_days"])
            case = Case(
                case_id=cd["case_id"],
                sample_type=cd["sample_type"],
                evidence_type=cd["evidence_type"],
                collection_officer=cd["collection_officer"],
                pathway=cd["pathway"],
                status=cd["status"],
                days_in_queue=cd["days_in_queue"],
                received_date=received,
                collection_date=collected,
                notes=cd["notes"],
                assigned_analyst_id=analyst.id,
                storage_condition="-20°C Vault",
            )
            db.add(case)
            db.commit()
            db.refresh(case)

            # Ledger events
            events = [
                ("Sample Received at Central Receiving", "Sealing", technician,
                 f"Vial received from {cd['collection_officer']}"),
                ("Sample Logged into System", "Sealing", technician,
                 "Barcode generated, sample sealed for transit"),
                ("Sealed for Transit to Analysis Lab", "Transfer", technician, ""),
                ("Extracted DNA from Sample", "Analysis", analyst,
                 "Differential lysis applied"),
                ("Quantitation Completed", "Analysis", analyst, ""),
                (f"{cd['pathway']} Reaction Initiated", "Analysis", analyst, ""),
            ]
            if cd["status"] in ("Awaiting LR Computation", "Report Ready", "Chain Verified"):
                events += [
                    ("Allele Calling Completed", "Analysis", analyst, ""),
                    ("Mixture Deconvolution Run", "Analysis", analyst, ""),
                ]
            if cd["status"] in ("Report Ready", "Chain Verified"):
                events += [
                    ("Likelihood Ratio Computed", "Analysis", analyst, ""),
                    ("Report Drafted", "Analysis", analyst, ""),
                ]
            if cd["status"] == "Chain Verified":
                events += [
                    ("Supervisor Sign-Off Obtained", "Analysis", supervisor, ""),
                    ("Chain Integrity Verified", "Analysis", analyst, ""),
                ]

            for i, (action, atype, actor, desc) in enumerate(events):
                ledger.append(
                    db,
                    case_id_str=case.case_id,
                    case_db_id=case.id,
                    actor_name=actor.full_name,
                    actor_role=actor.role,
                    actor_lab=actor.lab,
                    action=action,
                    action_type=atype,
                    description=desc,
                    evidence_item=cd["evidence_type"],
                    timestamp=received + timedelta(hours=i * 4),
                )

            # Analysis row for advanced cases
            if cd["status"] in ("Awaiting LR Computation", "Report Ready", "Chain Verified"):
                calls, conf = ml.call_alleles(case.case_id)
                noc, posterior = ml.estimate_noc(case.case_id)
                deconv = ml.deconvolve_mixture(case.case_id, noc)
                contribs = ml.build_contributor_profiles(case.case_id, noc)
                qc = ml.qc_gates(case.case_id)
                trace = ml.signal_trace(case.case_id)

                an = Analysis(
                    case_id=case.id,
                    pathway=cd["pathway"],
                    pipeline_version="Y-GEN v3.2.1",
                    status="Complete",
                    allele_call_confidence=conf,
                    noc_estimate=noc,
                    noc_posterior_top=posterior[noc],
                    population_reference="All India (National Composite)",
                    locus_data=calls,
                    qc_results=qc,
                    contributors=contribs,
                    noc_posterior=posterior,
                    deconvolution=deconv,
                    signal_trace=trace,
                    completed_at=datetime.utcnow(),
                )
                if cd["status"] in ("Report Ready", "Chain Verified"):
                    an.likelihood_ratio = 4.2e6
                    an.lr_ci_low = 3.8e6
                    an.lr_ci_high = 4.9e6
                db.add(an)

        db.commit()

        # Haplotype reference DB
        rng = random.Random(42)
        Y_LOCI = ["DYS390", "DYS389I", "DYS389II", "DYS19", "DYS391",
                  "DYS392", "DYS393", "DYS385a", "DYS385b"]
        for _ in range(300):
            region = rng.choice(["North", "South", "East", "West", "Central", "North-East"])
            lang = rng.choice(["Indo-Aryan", "Dravidian", "Tibeto-Burman", "Austroasiatic"])
            profile = {locus: rng.randint(*ml.LOCUS_RANGES.get(locus, (10, 20)))
                       for locus in Y_LOCI}
            phash = hashlib.md5(
                ",".join(f"{k}:{v}" for k, v in sorted(profile.items())).encode()
            ).hexdigest()
            db.add(Haplotype(
                region=region, language_group=lang, profile=profile,
                profile_hash=phash,
                haplotype_diversity=round(rng.uniform(0.92, 0.998), 4),
                sample_count=rng.randint(30, 200),
            ))
        db.commit()

        # Draft report for the "Report Ready" case
        report_case = db.exec(
            select(Case).where(Case.case_id == "CFSL-CHN-2026-0331")
        ).first()
        if report_case:
            blocks = list(db.exec(
                select(LedgerEntry).where(LedgerEntry.case_id == report_case.id)
                .order_by(LedgerEntry.block_height.asc())
            ))
            rep = Report(
                case_id=report_case.id,
                status="Pending Sign-off",
                analyst_signature="Dr. Anika Sharma",
                analyst_signed_at=datetime.utcnow() - timedelta(hours=2),
                methodology_text=(
                    "DNA extraction was performed using the automated EZ1 Advanced XL "
                    "system. Quantitation was conducted via Quantifiler Trio DNA "
                    "Quantification Kit. Y-STR amplification utilized the "
                    "YSTR-SHERLOCK (Cas12a) panel with India-stratified crRNA arrays "
                    "for 25 loci. Detection was performed via lateral flow strip "
                    "with smartphone image quantitation."
                ),
                interpretation_text=(
                    "The Y-STR profile obtained from the questioned sample is "
                    "approximately 4.2 million times more likely to occur if it "
                    "originated from the donor of the reference sample than from "
                    "an unrelated male in the All-India reference population. "
                    "This provides very strong support for the proposition that "
                    "the reference donor is a contributor to the questioned sample."
                ),
                checklist={
                    "manual_review_completed": True,
                    "qc_gates_passed": True,
                    "population_ref_verified": True,
                    "chain_of_custody_intact": True,
                    "supervisor_signoff": False,
                },
                block_range_start=blocks[0].block_height if blocks else None,
                block_range_end=blocks[-1].block_height if blocks else None,
            )
            db.add(rep)
            db.commit()

        # Field capture for mobile demo
        db.add(FieldCapture(
            capture_id="FC-2026-04-25-001",
            case_id_str="CFSL-DEL-2026-0502",
            device_id="FIELD-UNIT-04",
            officer_name="Insp. S. Murthy",
            location_district="South Delhi",
            detected_lines={
                "SRY (sex)": {"intensity": 0.92, "call": "positive"},
                "DYS390": {"intensity": 0.78, "call": "positive"},
                "DYS19": {"intensity": 0.85, "call": "positive"},
                "DYS391": {"intensity": 0.31, "call": "ambiguous"},
            },
            sync_status="synced",
        ))
        db.commit()

        print(f"Seeded {db.exec(select(User)).all().__len__()} users, "
              f"{db.exec(select(Case)).all().__len__()} cases, "
              f"{db.exec(select(LedgerEntry)).all().__len__()} ledger blocks, "
              f"{db.exec(select(Haplotype)).all().__len__()} haplotypes.")


if __name__ == "__main__":
    seed()
