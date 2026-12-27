"""Conservative, user-confirmed links on the disposable V7 lab only."""
from collections import defaultdict
from datetime import date
import hashlib
import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StrictBool

from .db import connection
from .imports import refresh_review_counts
from .transfer_intelligence import _looks_like_transfer

router = APIRouter(prefix="/api/v7")


def proposals(conn):
    used = {value for r in conn.execute(
        "SELECT debit_transaction_id,credit_transaction_id FROM internal_transfer_matches")
            for value in r}
    rows = conn.execute("""
        SELECT t.id,t.account_id,a.name AS account,t.booking_date,t.amount_cents,t.label,
               t.transaction_type,t.category,m.review_status
        FROM transactions t JOIN accounts a ON a.id=t.account_id
        LEFT JOIN transaction_import_meta m ON m.transaction_id=t.id
        WHERE a.is_active=1 AND a.currency='EUR' AND t.status='confirmed'
          AND t.destination_account_id IS NULL AND t.transfer_pair_id IS NULL
          AND NOT EXISTS (SELECT 1 FROM internal_transfer_candidates x WHERE x.transaction_id=t.id AND x.status<>'review')
          AND t.exclude_from_analytics=0 AND t.amount_cents<>0
          AND t.transaction_type IN ('expense','income','transfer')
          AND COALESCE(t.category,'') NOT IN ('Épargne','Investissement','Remboursement')
          AND (m.review_status='needs_review' OR t.is_internal_transfer=1)
        ORDER BY t.booking_date DESC,t.id DESC
    """)
    credits = defaultdict(list)
    debits = []
    for row in rows:
        if row["id"] in used or not _looks_like_transfer(row["label"]):
            continue
        try:
            day = date.fromisoformat(row["booking_date"]).toordinal()
        except (ValueError, TypeError):
            continue
        if row["amount_cents"] > 0:
            credits[row["amount_cents"], day].append(dict(row))
        else:
            debits.append((day, dict(row)))
    candidates = []
    counts = defaultdict(int)
    for day, debit in debits:
        for delta in range(-3, 4):
            for credit in credits[-debit["amount_cents"], day+delta]:
                if debit["account_id"] == credit["account_id"]:
                    continue
                candidates.append((debit, credit, abs(delta)))
                counts[debit["id"]] += 1
                counts[credit["id"]] += 1
    pairs = []
    ambiguous = set()
    for debit, credit, gap in candidates:
        if counts[debit["id"]] != 1 or counts[credit["id"]] != 1:
            ambiguous.update((debit["id"], credit["id"]))
            continue
        revision = hashlib.sha256(json.dumps([debit, credit], sort_keys=True).encode()).hexdigest()
        pairs.append(dict(debit=debit, credit=credit, gap=gap, revision=revision))
    return {"pairs": pairs, "ambiguous_rows": len(ambiguous)}


@router.get("/transfer-pairs")
def preview_pairs():
    with connection() as conn:
        conn.execute("BEGIN")
        return proposals(conn)


class Confirmation(BaseModel):
    revision: str
    confirmed: StrictBool


@router.post("/transfer-pairs")
def confirm_pair(payload: Confirmation):
    if not payload.confirmed:
        raise HTTPException(400, "Confirmation requise.")
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        pair = next((p for p in proposals(conn)["pairs"] if p["revision"] == payload.revision), None)
        if not pair:
            raise HTTPException(409, "Proposition modifiée ou déjà traitée. Relance la détection.")
        d, c = pair["debit"], pair["credit"]
        conn.execute("""INSERT INTO internal_transfer_matches
           (debit_transaction_id,credit_transaction_id,amount_cents,day_gap,confidence,status,match_reason)
           VALUES(?,?,?,?,1,'confirmed','V7 manual pair confirmation')""",
                     (d["id"], c["id"], c["amount_cents"], pair["gap"]))
        for row, other in ((d, c), (c, d)):
            conn.execute("""UPDATE transactions SET is_internal_transfer=1,transaction_type='transfer',
                         category='Transfert interne',destination_account_id=? WHERE id=?""",
                         (other["account_id"], row["id"]))
            conn.execute("""UPDATE transaction_import_meta SET review_status='accepted'
                         WHERE transaction_id=? AND review_status='needs_review'""", (row["id"],))
            conn.execute("DELETE FROM internal_transfer_candidates WHERE transaction_id=?", (row["id"],))
        refresh_review_counts(conn)
    return {"status": "linked"}
