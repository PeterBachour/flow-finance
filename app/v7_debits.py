"""Read-only evidence for monthly debit review in the isolated lab."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from .financial_engine_v2 import VALID_RECURRING_STATUSES
from .imports import _import_arithmetic_is_valid
from .transfer_intelligence import _looks_like_transfer


def key(label):
    return " ".join(label.casefold().split())


def previous(month):
    return (month - timedelta(days=1)).replace(day=1)


def inspect_debits(conn, account, today):
    month = today.replace(day=1)
    start = previous(previous(previous(month)))
    coverage = set()
    uncertain = set()
    for r in conn.execute("""SELECT * FROM imports WHERE account_id=? AND status='completed'
            AND period_end>=?""", (account, start.isoformat())):
        try:
            first = max(start, date.fromisoformat(r["period_start"]))
            last = min(today, date.fromisoformat(r["period_end"]))
            days = range(first.toordinal(), last.toordinal()+1)
            if r["quality_status"] in ("verified", "ok") and _import_arithmetic_is_valid(r):
                coverage.update(days)
            else:
                uncertain.update(days)
        except (ValueError, TypeError):
            continue

    coverage.difference_update(uncertain)
    observed = defaultdict(list)
    for r in conn.execute("""SELECT t.label,t.booking_date,t.amount_cents,t.transaction_type,
            t.is_internal_transfer,t.exclude_from_analytics,t.destination_account_id FROM transactions t
            JOIN transaction_import_meta m ON m.transaction_id=t.id
            JOIN imports i ON i.id=m.import_id AND i.account_id=t.account_id
            WHERE t.account_id=? AND t.status='confirmed' AND t.amount_cents<0
            AND i.status='completed' AND t.booking_date BETWEEN ? AND ?
""",
            (account, start.isoformat(), today.isoformat())):
        try:
            booked = date.fromisoformat(r["booking_date"])
        except ValueError:
            continue
        if not _looks_like_transfer(r["label"]):
            eligible = (not r["is_internal_transfer"] and r["transaction_type"] == "expense"
                        and not r["exclude_from_analytics"] and r["destination_account_id"] is None)
            observed[key(r["label"])].append((booked, -r["amount_cents"] if eligible else None, r["label"]))

    schedules = defaultdict(list)
    known = set()
    for row in conn.execute("SELECT * FROM recurring_transactions WHERE account_id=? AND amount_cents<0", (account,)):
        r = dict(row)
        name = key(r["label"])
        known.add(name)
        if (r["is_active"] and r["frequency"] == "monthly"
                and r["validation_status"] in VALID_RECURRING_STATUSES
                and (r.get("detection_status") or "accepted") == "accepted"
                and not _looks_like_transfer(r["label"])
                and r["category"] != "Transfert interne"):
            schedules[name].append(r)

    alerts = []
    checked = 0
    for name, rules in schedules.items():
        r = rules[0]
        day = r.get("usual_day") or r["day_of_month"]
        if len(rules) != 1 or not 1 <= day <= 31:
            alerts.append(dict(label=r["label"], status="ambiguous"))
            continue

        def due(m):
            return m.replace(day=min(day, monthrange(m.year, m.month)[1]))

        def check(d):
            n = d.toordinal()
            if not coverage.issuperset(range(n-3, n+4)):
                return "incomplete", None
            hits = [v for dt,v,_ in observed[name] if abs((dt-d).days)<=3]
            if len(hits)>1 or None in hits:
                return "ambiguous", None
            if not hits:
                return "missing", None
            return ("changed" if abs(hits[0]+r["amount_cents"]) > r["tolerance_cents"] else "ok"), hits[0]

        m = month if due(month)+timedelta(days=3)<=today else previous(month)
        d = due(m)
        status, amount = check(d)
        if status == "missing" and check(due(previous(m)))[0] == "missing":
            status = "possibly_stopped"
        if status == "ok":
            checked += 1
        else:
            alerts.append(dict(label=r["label"], status=status, due=d.isoformat(),
                               expected=-r["amount_cents"], actual=amount))

    for name, entries in observed.items():
        if name in known or not name.startswith(("prlv ", "prelevement ", "prélèvement ")):
            continue
        months = [previous(month), previous(previous(month)), start]
        groups = [[x for x in entries if x[0].replace(day=1)==m] for m in months]
        if all(len(g)==1 and g[0][1] is not None for g in groups) and coverage.issuperset(range(start.toordinal(),month.toordinal())):
            days = [g[0][0].day for g in groups]
            if max(days)-min(days)<=6:
                alerts.append(dict(label=entries[0][2], status="unplanned"))
    return dict(alerts=alerts, matched=checked, monthly_rules=sum(map(len,schedules.values())))
