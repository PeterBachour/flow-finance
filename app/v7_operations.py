"""Operational V7 endpoints, shared by the application and the isolated lab."""
from datetime import date
from zoneinfo import ZoneInfo
from uuid import UUID
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictBool, StrictInt
from .db import connection
from .cashflow_v7_sqlite import compare_database
from . import db

router = APIRouter(prefix="/api/v7", tags=["V7"])

@router.get("/dashboard")
def decision_dashboard(account_id: int):
    """Small, explainable read-only cockpit for one active EUR account."""
    from datetime import timedelta
    with connection() as conn:
        account = conn.execute("""SELECT id,name,current_balance_cents,balance_as_of
            FROM accounts WHERE id=? AND is_active=1 AND currency='EUR'""", (account_id,)).fetchone()
        if not account:
            raise HTTPException(404, "Compte actif en euros introuvable.")
        as_of = today()
        end = as_of + timedelta(days=31)
        planned = [dict(r) for r in conn.execute("""SELECT due_date,amount_cents,label,kind
            FROM planned_transactions WHERE account_id=? AND status IN ('planned','matched')
            AND due_date BETWEEN ? AND ? ORDER BY due_date,id""", (account_id,as_of.isoformat(),end.isoformat()))]
        recurring = [dict(r) for r in conn.execute("""SELECT label,amount_cents,day_of_month
            FROM recurring_transactions WHERE account_id=? AND is_active=1 AND amount_cents<0
            AND validation_status IN ('confirmed','validated','active','accepted')""", (account_id,))]
        horizon_debits = sum(-r['amount_cents'] for r in planned if r['amount_cents'] < 0)
        horizon_debits += sum(-r['amount_cents'] for r in recurring)
        balance = int(account['current_balance_cents'] or 0)
        return {"as_of": as_of.isoformat(), "account": dict(account),
                "available_before_living_cents": balance-horizon_debits,
                "balance_cents": balance, "planned_count": len(planned),
                "planned": planned[:12], "recurring_monthly_cents": sum(-r['amount_cents'] for r in recurring),
                "recurring": recurring[:12], "explanation": "Solde observé moins les échéances connues sur 31 jours et les récurrences validées. Le budget de vie quotidien reste à déduire."}

@router.get("/calendar")
def financial_calendar(account_id: int, days: int = 60):
    from calendar import monthrange
    from datetime import timedelta
    if not 1 <= days <= 366:
        raise HTTPException(400, "Horizon compris entre 1 et 366 jours.")
    with connection() as conn:
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND is_active=1 AND currency='EUR'", (account_id,)).fetchone():
            raise HTTPException(404, "Compte actif en euros introuvable.")
        start, end = today(), today() + timedelta(days=days)
        events = [dict(r, source="planned") for r in conn.execute("""SELECT due_date,date(due_date) AS event_date,
            amount_cents,label,kind FROM planned_transactions WHERE account_id=?
            AND status IN ('planned','matched') AND due_date BETWEEN ? AND ? ORDER BY due_date,id""",
            (account_id, start.isoformat(), end.isoformat()))]
        for r in conn.execute("""SELECT label,amount_cents,day_of_month,frequency FROM recurring_transactions
            WHERE account_id=? AND is_active=1 AND amount_cents<0 AND frequency='monthly'
            AND validation_status IN ('confirmed','validated','active','accepted')""", (account_id,)):
            month = start.replace(day=1)
            while month <= end:
                due = month.replace(day=min(r['day_of_month'], monthrange(month.year, month.month)[1]))
                if start <= due <= end:
                    events.append({"event_date": due.isoformat(), "amount_cents": r['amount_cents'],
                                   "label": r['label'], "kind": "recurring", "source": "recurring"})
                month = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        events.sort(key=lambda e: (e['event_date'], e['source'], e['label']))
        return {"start": start.isoformat(), "end": end.isoformat(), "events": events}

def today():
    from datetime import datetime
    return datetime.now(ZoneInfo("Europe/Paris")).date()

class ScopeConfirmation(BaseModel):
    account_id: int = Field(gt=0)
    confirmed: StrictBool


@router.post("/projection-account")
def select_initial_account(payload: ScopeConfirmation):
    """Only initialize an empty scope. Never reassign existing global reserves."""
    if not payload.confirmed:
        raise HTTPException(400, "Confirmation requise.")
    with connection() as conn:
        changed = conn.execute("""UPDATE accounts SET include_in_safe_to_spend=1
            WHERE id=? AND is_active=1 AND currency='EUR' AND kind='checking'
            AND NOT EXISTS (SELECT 1 FROM accounts WHERE include_in_safe_to_spend=1)""",
            (payload.account_id,))
        if changed.rowcount != 1:
            raise HTTPException(409, "Compte non éligible ou périmètre déjà défini.")
    return {"account_id": payload.account_id}


class Review(BaseModel):
    account_id: int = Field(gt=0)
    daily_cents: StrictInt = Field(ge=0, le=100_000_000)
    covered_until: date
    reconciled: StrictBool
    calendar_verified: StrictBool
    manual_id: int | None = Field(default=None, gt=0)
    manual_first_due: date | None = None
    manual_ended: StrictBool = False

@router.post("/projection")
def projection(payload: Review):
    if not payload.reconciled:
        return {"status": "unreconciled"}
    if not payload.calendar_verified:
        return {"status": "incomplete_calendar"}
    review = None
    if payload.manual_id is not None:
        if payload.manual_ended == (payload.manual_first_due is not None):
            raise HTTPException(400, "Indiquer la première échéance ou confirmer la fin, pas les deux.")
        review = (payload.manual_id, payload.manual_first_due)
    elif payload.manual_first_due is not None or payload.manual_ended:
        raise HTTPException(400, "Identifier la mensualité manuelle.")
    return compare_database(db.DB_PATH, account_id=payload.account_id, as_of=today(),
                            daily_cents=payload.daily_cents, reconciled=True,
                            covered_until=payload.covered_until, manual=review)

class Expense(BaseModel):
    account_id: int = Field(gt=0)
    amount_cents: StrictInt = Field(gt=0, le=100_000_000_000)
    booking_date: date
    label: str = Field(min_length=1, max_length=180)
    category: str = Field(min_length=1, max_length=80)
    request_id: UUID
    posted_confirmed: StrictBool

@router.post("/expenses", status_code=201)
def record_expense(payload: Expense):
    if not payload.posted_confirmed or payload.booking_date > today():
        raise HTTPException(400, "Confirmer le débit déjà comptabilisé par la banque.")
    if not payload.label.strip() or payload.category in ("Transfert interne", "Épargne", "Investissement"):
        raise HTTPException(400, "Cette saisie concerne uniquement une dépense de consommation.")
    key = f"v7-expense:{payload.request_id}"
    target = (payload.account_id, payload.booking_date.isoformat(), -payload.amount_cents,
              payload.label.strip(), payload.category)
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id,account_id,booking_date,amount_cents,label,category FROM transactions WHERE source_key=?", (key,)).fetchone()
        if row:
            if tuple(row)[1:] != target:
                raise HTTPException(409, "Identifiant déjà utilisé pour une autre opération.")
            return {"id": row["id"], "status": "already_recorded"}
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND is_active=1 AND currency='EUR'", (payload.account_id,)).fetchone():
            raise HTTPException(404, "Compte EUR actif introuvable.")
        if not conn.execute("SELECT 1 FROM categories WHERE name=? AND is_active=1", (payload.category,)).fetchone():
            raise HTTPException(400, "Catégorie inconnue.")
        # Do not silently duplicate a possible imported payment.
        if conn.execute("SELECT 1 FROM transactions WHERE account_id=? AND booking_date=? AND amount_cents=? AND status='confirmed'", target[:3]).fetchone():
            raise HTTPException(409, "Débit identique possible : vérifier le mouvement existant.")
        cursor = conn.execute("""INSERT INTO transactions(account_id,booking_date,amount_cents,label,category,
            transaction_type,status,source_type,source_status,source_key)
            VALUES(?,?,?,?,?,'expense','confirmed','manual','confirmed',?)""", (*target, key))
        # The independently observed balance already includes posted debits.
        return {"id": cursor.lastrowid, "status": "recorded"}

class BalanceObservation(BaseModel):
    account_id: int = Field(gt=0)
    balance_cents: StrictInt = Field(ge=-100_000_000_000, le=100_000_000_000)
    bank_date: date
    bank_confirmed: StrictBool

@router.post("/balance")
def observe_balance(payload: BalanceObservation):
    if not payload.bank_confirmed or payload.bank_date != today():
        raise HTTPException(400, "Confirmer le solde comptabilisé du jour.")
    from .financial_routes import update_current_balance, BalanceSnapshotIn
    return update_current_balance(payload.account_id, BalanceSnapshotIn(
        current_balance_cents=payload.balance_cents, balance_as_of=payload.bank_date))

class Plan(BaseModel):
    account_id: int = Field(gt=0)
    amount_cents: StrictInt = Field(ge=-100_000_000_000, le=100_000_000_000)
    due_date: date
    label: str = Field(min_length=1, max_length=180)
    kind: str
    request_id: UUID
    confirmed: StrictBool

@router.post("/plans", status_code=201)
def record_plan(payload: Plan):
    """Reserve a future dated flow once, independently of the bank ledger."""
    debit_kinds = {"commitment", "saving", "investment", "transfer"}
    credit_kinds = {"salary", "replacement", "exceptional", "refund", "transfer"}
    if (not payload.confirmed or not payload.label.strip() or payload.due_date < today()
            or payload.amount_cents == 0
            or payload.kind not in (debit_kinds if payload.amount_cents < 0 else credit_kinds)):
        raise HTTPException(400, "Échéance, sens et nature du flux à confirmer.")
    key = f"v7-plan:{payload.request_id}"
    target = (payload.account_id, payload.due_date.isoformat(), payload.amount_cents,
              payload.label.strip(), payload.kind)
    with connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT id,account_id,due_date,amount_cents,label,kind FROM planned_transactions WHERE source_key=?", (key,)).fetchone()
        if row:
            if tuple(row)[1:] != target:
                raise HTTPException(409, "Identifiant déjà utilisé.")
            return {"id": row["id"], "status": "already_recorded"}
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND is_active=1 AND currency='EUR'", (payload.account_id,)).fetchone():
            raise HTTPException(404, "Compte EUR actif introuvable.")
        if conn.execute("SELECT 1 FROM planned_transactions WHERE account_id=? AND due_date=? AND amount_cents=? AND status IN ('planned','matched')", target[:3]).fetchone():
            raise HTTPException(409, "Échéance similaire à vérifier avant toute nouvelle réservation.")
        cursor = conn.execute("""INSERT INTO planned_transactions(account_id,due_date,amount_cents,label,kind,
            certainty,status,source_type,source_status,source_key)
            VALUES(?,?,?,?,?,'confirmed','planned','manual','confirmed',?)""", (*target, key))
        return {"id": cursor.lastrowid, "status": "recorded"}

class ReviewSelection(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=80)
    transaction_type: str
    fingerprint: str | None = None

@router.post("/review-selection")
def review_selection(payload: ReviewSelection):
    """Preview and commit exactly the same pending rows, not evolving groups."""
    import hashlib
    import json
    from .imports import ensure_import_schema, refresh_review_counts
    ids = sorted(set(payload.ids))
    if len(ids) != len(payload.ids) or min(ids) <= 0 or payload.transaction_type not in {"expense", "income", "refund", "transfer"}:
        raise HTTPException(400, "Sélection ou nature invalide.")
    if (payload.category == "Transfert interne") != (payload.transaction_type == "transfer"):
        raise HTTPException(400, "Choisir ensemble la nature et la catégorie transfert.")
    with connection() as conn:
        ensure_import_schema(conn)
        conn.commit()  # additive schema only; start the complete preview/commit transaction afterwards
        conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM categories WHERE name=? AND is_active=1", (payload.category,)).fetchone():
            raise HTTPException(400, "Catégorie inconnue.")
        placeholders = ",".join("?" for _ in ids)
        rows = [dict(row) for row in conn.execute(f"""
            SELECT t.id,t.account_id,t.booking_date,t.label,t.amount_cents,t.category,t.transaction_type,t.is_internal_transfer
            FROM transactions t JOIN transaction_import_meta m ON m.transaction_id=t.id
            WHERE m.review_status='needs_review' AND t.id IN ({placeholders}) ORDER BY t.id
            """, ids)]
        if len(rows) != len(ids):
            raise HTTPException(409, "La sélection a changé ; relancer la revue.")
        if ((payload.transaction_type == "expense" and any(r["amount_cents"] >= 0 for r in rows))
            or (payload.transaction_type in {"income", "refund"} and any(r["amount_cents"] <= 0 for r in rows))):
            raise HTTPException(400, "Séparer les débits et crédits avant de valider.")
        token = hashlib.sha256(json.dumps([rows, payload.category, payload.transaction_type], sort_keys=True).encode()).hexdigest()
        if payload.fingerprint is None:
            return {"status": "preview", "rows": rows, "fingerprint": token}
        if token != payload.fingerprint:
            raise HTTPException(409, "La sélection ou la classification a changé ; relancer la revue.")
        conn.execute(f"UPDATE transactions SET category=?,transaction_type=?,is_internal_transfer=? WHERE id IN ({placeholders})",
                     (payload.category,payload.transaction_type,int(payload.transaction_type=="transfer"),*ids))
        conn.execute(f"UPDATE transaction_import_meta SET review_status='accepted' WHERE transaction_id IN ({placeholders})",ids)
        conn.execute("""CREATE TABLE IF NOT EXISTS v7_review_examples(
            fingerprint TEXT PRIMARY KEY, category TEXT NOT NULL, kind TEXT NOT NULL)""")
        conn.executemany("""INSERT OR REPLACE INTO v7_review_examples
            SELECT fingerprint,?,? FROM transaction_import_meta WHERE transaction_id=?""",
            [(payload.category, payload.transaction_type, i) for i in ids])
        refresh_review_counts(conn)
        return {"status": "reviewed", "count": len(ids)}

@router.get("/manual-recurrence")
def manual_recurrences(account_id: int = 0):
    with connection() as conn:
        return [dict(row) for row in conn.execute(
            """SELECT id,label,amount_cents,day_of_month FROM recurring_transactions
               WHERE account_id=? AND is_active=1 AND amount_cents<0
               AND frequency='monthly' AND lower(detection_status)='manual'
               AND lower(COALESCE(source_type,'')) NOT IN ('history','auto','detected') ORDER BY id""",
            (account_id,))]

class ScenarioFlow(BaseModel):
    id: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=180)
    kind: str
    amount_cents: StrictInt = Field(ge=-100_000_000_000, le=100_000_000_000)
    start: date
    end: date

class ScenarioRequest(BaseModel):
    start: date
    months: StrictInt = Field(ge=1, le=36)
    opening_cents: StrictInt = Field(ge=-100_000_000_000, le=100_000_000_000)
    reserve_cents: StrictInt = Field(ge=0, le=100_000_000_000)
    flows: list[ScenarioFlow] = Field(max_length=100)

@router.post("/scenarios/monthly")
def monthly_scenario(payload: ScenarioRequest):
    from .v7_long_range import MonthlyFlow, project_months
    try:
        return project_months(payload.start, payload.months, payload.opening_cents,
                              payload.reserve_cents,
                              tuple(MonthlyFlow(**flow.model_dump()) for flow in payload.flows))
    except (ValueError, OverflowError) as exc:
        raise HTTPException(400, str(exc)) from exc

def _editable_expense(conn, transaction_id: int):
    row = conn.execute("""SELECT id,account_id,booking_date,amount_cents,label,category,source_key
        FROM transactions WHERE id=? AND source_key LIKE 'v7-expense:%'
        AND status='confirmed' AND transaction_type='expense' AND is_internal_transfer=0""",
        (transaction_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Dépense manuelle V7 introuvable.")
    from .safe_to_spend import _table_exists
    if conn.execute("SELECT 1 FROM planned_transaction_matches WHERE transaction_id=?", (transaction_id,)).fetchone():
        raise HTTPException(409, "Dépense rapprochée d'une échéance : correction par le parcours de rapprochement.")
    if _table_exists(conn, "transaction_import_meta") and conn.execute(
        "SELECT 1 FROM transaction_import_meta WHERE transaction_id=?", (transaction_id,)).fetchone():
        raise HTTPException(409, "Dépense liée à un import : utiliser le parcours de revue.")
    return dict(row)

def _revision(row):
    import hashlib, json
    return hashlib.sha256(json.dumps(row,sort_keys=True).encode()).hexdigest()

@router.get("/expenses")
def own_expenses(account_id: int):
    with connection() as conn:
        return [dict(row) for row in conn.execute("""SELECT id,label,booking_date,amount_cents
            FROM transactions WHERE account_id=? AND source_key LIKE 'v7-expense:%'
            ORDER BY booking_date DESC,id DESC LIMIT 100""", (account_id,))]

@router.get("/expenses/{transaction_id}")
def get_expense(transaction_id: int):
    with connection() as conn:
        row = _editable_expense(conn,transaction_id)
        return {"row": row, "revision": _revision(row)}

class ExpenseCorrection(BaseModel):
    amount_cents: StrictInt = Field(gt=0, le=100_000_000_000)
    booking_date: date
    label: str = Field(min_length=1,max_length=180)
    category: str = Field(min_length=1,max_length=80)
    revision: str
    confirmed: StrictBool

@router.patch("/expenses/{transaction_id}")
def correct_expense(transaction_id: int, payload: ExpenseCorrection):
    if (not payload.confirmed or payload.booking_date > today() or not payload.label.strip()
            or payload.category in ("Transfert interne","Épargne","Investissement")):
        raise HTTPException(400,"Vérifier la correction auprès de la banque.")
    from .v3_migrations import ensure_v3_schema
    with connection() as conn:
        ensure_v3_schema(conn)
        conn.commit()
        conn.execute("BEGIN IMMEDIATE")
        row = _editable_expense(conn,transaction_id)
        if _revision(row) != payload.revision:
            raise HTTPException(409,"La dépense a changé ; recharger avant correction.")
        if not conn.execute("SELECT 1 FROM categories WHERE name=? AND is_active=1",(payload.category,)).fetchone():
            raise HTTPException(400,"Catégorie inconnue.")
        if conn.execute("""SELECT 1 FROM transactions WHERE account_id=? AND id<>? AND booking_date=?
            AND amount_cents=? AND status='confirmed'""",(row["account_id"],transaction_id,payload.booking_date.isoformat(),-payload.amount_cents)).fetchone():
            raise HTTPException(409,"Débit identique possible.")
        conn.execute("UPDATE transactions SET booking_date=?,amount_cents=?,label=?,category=? WHERE id=?",
                     (payload.booking_date.isoformat(),-payload.amount_cents,payload.label.strip(),payload.category,transaction_id))
        conn.execute("INSERT INTO activity_log(event_type,title,details,entity_type,entity_id) VALUES(?,?,?,?,?)",
                     ("movement_edit","Dépense V7 corrigée","Correction vérifiée, solde observé inchangé","transaction",str(transaction_id)))
        return {"status":"corrected","id":transaction_id}


class SuggestionRequest(BaseModel):
    ids: list[StrictInt] = Field(min_length=1, max_length=100)


@router.post("/review-suggestions")
def review_suggestions(payload: SuggestionRequest):
    """Read-only. Never train from automatic import decisions."""
    from collections import defaultdict
    from .transfer_intelligence import _looks_like_transfer

    def key(row):
        return row["account_id"], " ".join(row["label"].casefold().split())

    with connection() as conn:
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='v7_review_examples'").fetchone():
            return []
        marks = ",".join("?" for _ in payload.ids)
        rows = conn.execute(f"""
            SELECT t.id,t.account_id,t.label,t.booking_date,t.transaction_type,t.category,
                   t.is_internal_transfer,t.destination_account_id,t.transfer_pair_id,
                   m.review_status,e.category AS chosen,e.kind,c.is_active
            FROM transactions t JOIN transaction_import_meta m ON m.transaction_id=t.id
            JOIN accounts a ON a.id=t.account_id
            LEFT JOIN v7_review_examples e ON e.fingerprint=m.fingerprint
            LEFT JOIN categories c ON c.name=e.category
            WHERE t.status='confirmed' AND t.amount_cents<0 AND t.exclude_from_analytics=0
              AND a.is_active=1 AND a.currency='EUR'
              AND ((m.review_status='accepted' AND e.fingerprint IS NOT NULL)
                OR (m.review_status='needs_review' AND t.id IN ({marks})))
        """, payload.ids)
        history = defaultdict(set)
        dates = defaultdict(set)
        pending = []
        for row in rows:
            k = key(row)
            if len(k[1]) < 4 or _looks_like_transfer(row["label"]):
                continue
            eligible = (row["transaction_type"] == "expense" and not row["is_internal_transfer"]
                        and row["destination_account_id"] is None and row["transfer_pair_id"] is None
                        and row["category"] not in {"Épargne", "Investissement", "Transfert interne",
                                                    "Remboursement", "Salaire"})
            if row["review_status"] == "needs_review":
                if eligible:
                    pending.append((row["id"], k))
                continue
            valid = (eligible and row["is_active"] and row["kind"] == "expense"
                     and row["category"] == row["chosen"])
            history[k].add(row["chosen"] if valid else None)
            try:
                dates[k].add(date.fromisoformat(row["booking_date"]))
            except (TypeError, ValueError):
                history[k].add(None)
        return [{"id": i, "category": next(iter(history[k])), "days": len(dates[k])}
                for i, k in pending if len(dates[k]) >= 2 and len(history[k]) == 1 and None not in history[k]]


@router.get("/debit-review")
def debit_review(account_id: int):
    from .v7_debits import inspect_debits
    with connection() as conn:
        conn.execute("BEGIN")
        if not conn.execute("SELECT 1 FROM accounts WHERE id=? AND is_active=1 AND currency='EUR'",
                            (account_id,)).fetchone():
            raise HTTPException(404, "Compte actif en euros introuvable.")
        return inspect_debits(conn, account_id, today())
