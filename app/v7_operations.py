"""Operational V7 endpoints, explicitly mounted only by the isolated lab."""
from datetime import date
from zoneinfo import ZoneInfo
from uuid import UUID
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictBool, StrictInt
from .db import connection
from .cashflow_v7_sqlite import compare_database
from . import db

router = APIRouter(prefix="/api/v7", tags=["V7 local"])

def today():
    from datetime import datetime
    return datetime.now(ZoneInfo("Europe/Paris")).date()

class Review(BaseModel):
    account_id: int = Field(gt=0)
    daily_cents: StrictInt = Field(ge=0, le=100_000_000)
    covered_until: date
    reconciled: StrictBool
    calendar_verified: StrictBool

@router.post("/projection")
def projection(payload: Review):
    if not payload.reconciled:
        return {"status": "unreconciled"}
    if not payload.calendar_verified:
        return {"status": "incomplete_calendar"}
    return compare_database(db.DB_PATH, account_id=payload.account_id, as_of=today(),
                            daily_cents=payload.daily_cents, reconciled=True,
                            covered_until=payload.covered_until)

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
