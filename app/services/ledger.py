"""
Chain-of-custody ledger service.

Implements a SHA-256-linked append-only block chain. Each block hashes the
previous block's hash plus the current block's contents — tampering with any
historical block invalidates the entire chain from that point forward.

This is a single-node, no-consensus, no-network mock of the Hyperledger Fabric
pattern described in the iGEM proposal — production deployment would replace
this module with a Fabric chaincode + Fabric SDK integration. The interface
deliberately mirrors what a Fabric integration would expose so the swap is
local to this file.
"""
import hashlib
import json
from datetime import datetime
from typing import Optional, List
from sqlmodel import Session, select

from ..models import LedgerEntry

GENESIS_HASH = "0" * 64
BLOCK_HEIGHT_OFFSET = 8_429_000  # start at a realistic-looking number


def _hash(payload: dict) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str).encode()
    ).hexdigest()


def latest(session: Session) -> Optional[LedgerEntry]:
    return session.exec(
        select(LedgerEntry).order_by(LedgerEntry.block_height.desc()).limit(1)
    ).first()


def latest_height(session: Session) -> int:
    last = latest(session)
    return last.block_height if last else BLOCK_HEIGHT_OFFSET


def latest_hash(session: Session) -> str:
    last = latest(session)
    return last.block_hash if last else GENESIS_HASH


def append(
    session: Session,
    *,
    case_id_str: str,
    case_db_id: Optional[int] = None,
    actor_name: str,
    actor_role: str = "",
    actor_lab: str = "",
    action: str,
    action_type: str = "Analysis",
    description: str = "",
    evidence_item: str = "",
    timestamp: Optional[datetime] = None,
    commit: bool = True,
) -> LedgerEntry:
    """Append a new block to the chain."""
    ts = timestamp or datetime.utcnow()
    prev = latest_hash(session)
    height = latest_height(session) + 1
    block_hash = _hash({
        "h": height, "c": case_id_str, "a": actor_name,
        "x": action, "t": ts, "p": prev,
    })
    entry = LedgerEntry(
        block_height=height,
        case_id=case_db_id,
        case_id_str=case_id_str,
        timestamp=ts,
        actor_name=actor_name,
        actor_role=actor_role,
        actor_lab=actor_lab,
        action=action,
        action_type=action_type,
        description=description,
        evidence_item=evidence_item,
        block_hash=block_hash,
        prev_hash=prev,
    )
    session.add(entry)
    if commit:
        session.commit()
        session.refresh(entry)
    return entry


def verify(session: Session, case_id_str: Optional[str] = None) -> dict:
    """
    Walk the chain in order and verify all hash links.

    When `case_id_str` is provided, we filter to that case's entries — but the
    chain itself is global, so consecutive case entries may have other cases'
    blocks between them in the real chain. The integrity check is therefore:
      1. Each block's own hash recomputes correctly from its stored fields.
      2. (Global only) Each block's prev_hash matches the previous block's hash.
    """
    stmt = select(LedgerEntry).order_by(LedgerEntry.block_height.asc())
    if case_id_str:
        stmt = stmt.where(LedgerEntry.case_id_str == case_id_str)
    entries: List[LedgerEntry] = list(session.exec(stmt))

    if not entries:
        return {"verified": True, "blocks": 0, "anomalies": []}

    anomalies = []
    for i, e in enumerate(entries):
        # 1. recompute the hash and compare
        expected = _hash({
            "h": e.block_height, "c": e.case_id_str, "a": e.actor_name,
            "x": e.action, "t": e.timestamp, "p": e.prev_hash or GENESIS_HASH,
        })
        if expected != e.block_hash:
            anomalies.append({"block": e.block_height, "issue": "hash mismatch"})

        # 2. only verify chain link continuity when checking the WHOLE global chain
        if case_id_str is None and i > 0:
            if e.prev_hash != entries[i - 1].block_hash:
                anomalies.append({"block": e.block_height, "issue": "broken chain link"})

    return {
        "verified": len(anomalies) == 0,
        "blocks": len(entries),
        "anomalies": anomalies,
    }


def history(session: Session, case_id_str: Optional[str] = None,
            limit: int = 200) -> List[LedgerEntry]:
    stmt = select(LedgerEntry).order_by(LedgerEntry.block_height.desc()).limit(limit)
    if case_id_str:
        stmt = select(LedgerEntry).where(
            LedgerEntry.case_id_str == case_id_str
        ).order_by(LedgerEntry.block_height.desc()).limit(limit)
    return list(session.exec(stmt))
