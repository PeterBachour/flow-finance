"""Private, read-only validation on a closed backup. No export or V6 startup."""
from __future__ import annotations

import argparse
import calendar
from datetime import date, datetime, timedelta
import getpass
import json
from pathlib import Path
import re
import sqlite3
import sys
import warnings
from zoneinfo import ZoneInfo

from app.cashflow_v7_sqlite import ReviewRequired, _snapshot
from app.safe_to_spend import DEFAULT_HORIZON_DAYS
from app.v7_page import render_html
from .preview_cashflow_v7 import _display, KINDS
from .replay_cashflow_v7 import closed_backup, _check_recurrences, _read_observation, _review_manual


def today():
    return datetime.now(ZoneInfo("Europe/Paris")).date()


def _say(message):
    print(message, file=sys.stderr, flush=True)


def _money(cents):
    return f"{'-' if cents < 0 else ''}{abs(cents)//100},{abs(cents)%100:02d} €"


def _budget():
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        raw = getpass.getpass("Budget de vie courante par jour en euros (saisie masquée) ")
    parts = re.fullmatch(r"([0-9]{1,6})(?:[.,]([0-9]{1,2}))?", raw.strip())
    if not parts:
        raise ReviewRequired("invalid_daily_budget")
    return int(parts[1])*100 + int((parts[2] or "").ljust(2, "0"))


def _check_path(snapshot, view):
    """Check all daily balances independently from the displayed totals."""
    start = snapshot.as_of
    current = snapshot.balance_cents
    spent = sum(-e.amount_cents for e in snapshot.occurrences
                if e.state == "posted" and e.kind == "variable" and e.on == start)
    flows = {}
    for e in snapshot.occurrences:
        if e.state == "planned":
            flows.setdefault(max(0, (e.on-start).days), []).append(e.amount_cents)
    total = snapshot.balance_cents
    lowest = total
    closing = None
    for i, amount in enumerate(view["curve"]):
        day = start + timedelta(days=i)
        out = sum(min(0, n) for n in flows.get(i, ()))
        credit = sum(max(0, n) for n in flows.get(i, ()))
        cost = snapshot.daily_cents if i else max(0, snapshot.daily_cents - spent)
        before = current + out - cost
        total += out - cost
        lowest = min(before, lowest)
        current = before + credit
        if view["before"][i] != before or amount != current:
            raise ReviewRequired("daily_check_failed")
        if day.day == calendar.monthrange(day.year, day.month)[1] and day.month == start.month:
            closing = current
    if (closing != view["closing"] or lowest != view["low"]
            or total - snapshot.reserve_cents != view["margin"]
            or max(0, total - snapshot.reserve_cents) != view["extra"]):
        raise ReviewRequired("totals_check_failed")


def _prepare(db, day):
    db.row_factory = sqlite3.Row
    accounts = db.execute("SELECT id,currency,balance_as_of FROM accounts "
                          "WHERE is_active=1 AND include_in_safe_to_spend=1").fetchall()
    if len(accounts) != 1:
        raise ReviewRequired("account_scope")
    account, currency, previous = accounts[0]
    if currency != "EUR":
        raise ReviewRequired("unsupported_currency")
    if previous and date.fromisoformat(previous) > day:
        raise ReviewRequired("future_balance")
    if db.execute("SELECT 1 FROM transactions WHERE account_id=? AND status='confirmed' "
                  "AND booking_date>? LIMIT 1", (account, day.isoformat())).fetchone():
        raise ReviewRequired("future_posting")
    check = _check_recurrences(db, account, day)
    decision = None
    if check["blocked"] == check["reasons"]["manual_review"] == 1:
        row = db.execute("SELECT amount_cents,day_of_month FROM recurring_transactions "
                         "WHERE account_id=? AND is_active=1 AND amount_cents<0 "
                         "AND lower(detection_status)='manual'", (account,)).fetchone()
        _say(f"Mensualité manuelle de {_money(row[0])}, jour habituel {row[1]}.")
        decision = _review_manual(db, account, day)
    elif check["blocked"]:
        raise ReviewRequired("unverified_recurrence")

    _say(f"Date de référence à Paris {day}. Le solde enregistré dans la copie ne sera pas utilisé.")
    observation = _read_observation(day, local_today=day)
    daily = _budget()
    minimum = max(day.replace(day=calendar.monthrange(day.year, day.month)[1]),
                  day + timedelta(days=DEFAULT_HORIZON_DAYS - 1))
    _say("Jusqu'à quelle date as-tu vérifié toutes les échéances (AAAA-MM-JJ) ?")
    _say(f"Minimum requis {minimum}, prolongé si le prochain revenu structurant est plus tardif.")
    try:
        until = date.fromisoformat(input().strip())
    except ValueError:
        raise ReviewRequired("incomplete_calendar") from None
    if until < minimum:
        raise ReviewRequired("incomplete_calendar")
    _say("Le solde inclut exactement une fois tous les mouvements comptabilisés.")
    _say("Tape RAPPROCHE uniquement si tu l'as vérifié auprès de la banque. Sinon Entrée.")
    if input().strip() != "RAPPROCHE":
        raise ReviewRequired("unreconciled")
    snap = _snapshot(db, account_id=account, as_of=day, daily_cents=daily, reconciled=True,
                     covered_until=until, distinct_plans=(), observation=observation, manual=decision)
    data = _display(snap, {"mode": "private"})
    view = data["initial"]
    _check_path(snap, view)
    dates = [day + timedelta(days=i) for i in range(len(view["curve"]))]
    data["snapshot"] = {"private": True, "reviewed": decision is not None, "dayBudget": daily,
                        "asOf": day.strftime("%d/%m/%Y"),
                        "dates": [d.strftime("%d/%m") for d in dates]}
    _say(f"Contrôle privé du {day} au {dates[-1]} inclus. Réserve {_money(snap.reserve_cents)}.")
    for e in sorted(snap.occurrences, key=lambda x: x.on):
        if e.state == "planned":
            due = " (en retard)" if e.on < day else ""
            _say(f"{e.on}{due}  {KINDS[e.kind]}  {_money(e.amount_cents)}")
    remaining_today = view["living"] - daily * (len(dates) - 1)
    _say(f"Vie courante encore prévue aujourd'hui {_money(remaining_today)}.")
    _say("Vérifie aussi impôts, paiements fractionnés, fins de séries, revenus, virements,")
    _say("opérations depuis la copie, omissions et doublons. Tape VALIDE si tout est exact.")
    if input().strip() != "VALIDE":
        raise ReviewRequired("schedule_not_confirmed")
    if day != today():
        raise ReviewRequired("observation_date_mismatch")
    return data


def _summary(data):
    v = data["initial"]
    dates = data["snapshot"]["dates"]
    _say("Projection conditionnelle en lecture seule · Les revenus futurs restent incertains.")
    for label, key in (("Solde saisi", "balance"), ("Sorties réservées", "due"),
                       ("Réserve", "reserve"), ("Reste avant vie courante", "remaining"),
                       ("Vie courante prévue", "living"), ("Plafond hors revenus futurs", "extra"),
                       ("Fin du mois sans entrées", "without"), ("Fin du mois estimée", "closing")):
        _say(f"{label}  {_money(v[key])}")
    if v["margin"] < 0:
        _say("Manque pour protéger la réserve  " + _money(-v["margin"]))
    _say(f"Point bas au {dates[v['lowDay']-1]}  {_money(v['low'])}")
    if v["overdraft"]:
        _say("Premier découvert estimé le " + dates[v["overdraft"]-1])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--web", action="store_true", help="One local browser view via SSH forwarding")
    args = parser.parse_args(argv)
    result = {"mode": "local_read_only"}
    if not all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr)):
        print(json.dumps({**result, "status": "terminal_required"}))
        return 1
    try:
        _say("\033[?1049h\033[2J\033[HFlow V7 · écran privé. Ne partage ni les saisies ni cet écran.")
        with closed_backup(args.backup) as db:
            data = _prepare(db, today())
        _summary(data)
        if args.web:
            from .private_view_v7 import serve_once
            serve_once(render_html(data), _say)
        _say("Entrée pour fermer la vue privée et revenir au diagnostic sans montants.")
        input()
        result.update(status="reviewed", daily_balances="checked", schedule="user_attested")
    except ReviewRequired as error:
        result["status"] = error.args[0]
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        result["status"] = "cancelled"
    except (OSError, sqlite3.Error):
        result["status"] = "local_io_error"
    except (ValueError, KeyError, IndexError, AttributeError, TypeError, OverflowError):
        result["status"] = "invalid_source_data"
    finally:
        _say("\033[2J\033[H\033[?1049l")
    print(json.dumps(result, sort_keys=True))
    return 0 if result["status"] == "reviewed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
