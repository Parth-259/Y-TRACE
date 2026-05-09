"""SQLModel database schema for Y-TRACE INDIA."""
from datetime import datetime
from typing import Optional, List
from sqlmodel import SQLModel, Field, Relationship, Column, JSON


class User(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)
    full_name: str
    role: str  # Forensic Analyst, Lab Supervisor, Lab Technician, Field Officer
    lab: str
    email: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Case(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: str = Field(unique=True, index=True)
    sample_type: str  # Blood, Saliva, Touch DNA, FTA Card
    evidence_type: Optional[str] = None
    collection_officer: Optional[str] = None
    collection_date: Optional[datetime] = None
    received_date: datetime = Field(default_factory=datetime.utcnow)
    storage_condition: str = "-20°C Vault"
    pathway: Optional[str] = None  # YSTR-SHERLOCK, YBIOSENSE, YGUARD
    status: str = "Awaiting QC"
    days_in_queue: int = 0
    notes: Optional[str] = None
    assigned_analyst_id: Optional[int] = Field(default=None, foreign_key="user.id")
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Analysis(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="case.id")
    pathway: str
    pipeline_version: str = "Y-GEN v3.2.1"
    status: str = "In Progress"  # In Progress, Complete, Flagged
    allele_call_confidence: Optional[float] = None
    noc_estimate: Optional[int] = None
    noc_posterior_top: Optional[float] = None
    likelihood_ratio: Optional[float] = None
    lr_ci_low: Optional[float] = None
    lr_ci_high: Optional[float] = None
    population_reference: str = "All India (National Composite)"
    locus_data: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    qc_results: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    contributors: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    noc_posterior: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    deconvolution: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    signal_trace: Optional[List[dict]] = Field(default=None, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None


class LedgerEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    block_height: int = Field(unique=True, index=True)
    case_id: Optional[int] = Field(default=None, foreign_key="case.id")
    case_id_str: str = Field(index=True)
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    actor_name: str
    actor_role: Optional[str] = None
    actor_lab: Optional[str] = None
    action: str
    action_type: str = "Analysis"  # Sealing, Analysis, Transfer, Court
    description: Optional[str] = None
    evidence_item: Optional[str] = None
    block_hash: str
    prev_hash: Optional[str] = None


class Haplotype(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    region: str = Field(index=True)
    language_group: str = Field(index=True)
    profile: dict = Field(sa_column=Column(JSON))
    profile_hash: str = Field(index=True)
    haplotype_diversity: float = 0.0
    sample_count: int = 1


class Report(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="case.id")
    status: str = "Draft"  # Draft, Pending Sign-off, Submitted to Court
    analyst_signature: Optional[str] = None
    analyst_signed_at: Optional[datetime] = None
    supervisor_signature: Optional[str] = None
    supervisor_signed_at: Optional[datetime] = None
    methodology_text: Optional[str] = None
    interpretation_text: Optional[str] = None
    checklist: Optional[dict] = Field(default=None, sa_column=Column(JSON))
    block_range_start: Optional[int] = None
    block_range_end: Optional[int] = None
    pdf_path: Optional[str] = None
    court_receipt_number: Optional[str] = None
    court_filed_at: Optional[datetime] = None
    court_endpoint: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


class FieldCapture(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    capture_id: str = Field(unique=True, index=True)
    case_id_str: str = Field(index=True)
    device_id: str
    officer_name: str
    captured_at: datetime = Field(default_factory=datetime.utcnow)
    location_district: Optional[str] = None
    detected_lines: dict = Field(sa_column=Column(JSON))
    sync_status: str = "synced"
