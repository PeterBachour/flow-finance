"""Build a local read-only page from the masked V7 replay. Dry run by default."""
from __future__ import annotations

import argparse
from datetime import date
import json
import os
from pathlib import Path

from app.v7_page import project_view, render_html
from .replay_cashflow_v7 import replay

KINDS = {
    "salary": "Salaire", "transfer": "Virement", "saving": "Épargne",
    "investment": "Investissement", "commitment": "Charge", "refund": "Remboursement",
    "replacement": "Revenu de remplacement", "exceptional": "Entrée ponctuelle",
}
ORIGINS = {"planned": "Planification", "cycle": "Cycle", "recurring": "Récurrence"}


def _display(snapshot, report):
    view = project_view(snapshot)
    if view["status"] != "available":
        raise ValueError
    events = []
    end = len(view["curve"])
    for item in sorted(snapshot.occurrences, key=lambda e: e.on):
        if item.state != "planned":
            continue
        day = (item.on - snapshot.as_of).days + 1
        if day > end or (day < 1 and item.amount_cents > 0):
            continue
        # The UI only sees positions, relative days, controlled enums and synthetic cents.
        origin = ORIGINS[item.source_id.split(":")[0]]
        events.append([f"flow{len(events)}", KINDS[item.kind], item.kind, max(1, day),
                       item.amount_cents, origin, day < 1])
    if sum(-e[4] for e in events if e[4] < 0) != view["due"]:
        raise ValueError
    if sum(e[4] for e in events if e[4] > 0 and e[3] <= view["monthDays"]) != (
            view["closing"] - view["without"]):
        raise ValueError
    return {
        "snapshot": {"stale": report.get("backup_status") == "stale_balance",
                     "reviewed": "manual_schedule" in report,
                     "observed": report["mode"] == "synthetic_with_local_observation",
                     "dayBudget": snapshot.daily_cents},
        "initial": view, "events": events, "cases": None,
    }


def preview(backup: Path, as_of: date, *, observe_balance=False, review_manual=False):
    captured = []
    report = replay(backup, as_of, observe_balance=observe_balance,
                    review_manual=review_manual, on_checked=captured.append)
    if report["status"] != "compared":
        return report, None
    if (len(captured) != 1 or report.get("bridge") != "balanced"
            or report.get("daily_balances") != "checked"):
        return {"status": "incomplete_comparison"}, None
    try:
        page = render_html(_display(captured[0], report))
    except (ValueError, KeyError, TypeError, OSError):
        return {"status": "preview_unavailable"}, None
    return report, page


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backup", required=True, type=Path)
    parser.add_argument("--as-of", required=True, type=date.fromisoformat)
    parser.add_argument("--observe-balance", action="store_true")
    parser.add_argument("--review-manual", action="store_true")
    parser.add_argument("--apply", action="store_true", help="Create one new private HTML file only")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.apply and (not args.output or args.output.suffix != ".html"):
        parser.error("--apply requires --output FILE.html")
    report, page = preview(args.backup, args.as_of, observe_balance=args.observe_balance,
                           review_manual=args.review_manual)
    report["preview"] = "blocked" if page is None else "dry_run"
    if page is not None and args.apply:
        try:
            fd = os.open(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as dest:
                dest.write(page)
            report["preview"] = "created"
        except FileExistsError:
            report["preview"] = "output_exists"
        except OSError:
            report["preview"] = "output_error"
    print(json.dumps(report, sort_keys=True))
    return 0 if report["preview"] in ("dry_run", "created") else 1


if __name__ == "__main__":
    raise SystemExit(main())
