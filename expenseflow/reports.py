"""Reports controller: monthly summary, spending by category, CSV export."""
import csv
import io
from datetime import date

from flask import Blueprint, Response, g, render_template

from . import db
from .auth import login_required
from .money import cents_to_input

bp = Blueprint("reports", __name__, url_prefix="/reports")


@bp.route("/")
@login_required
def summary():
    months = db.monthly_summary(g.user["id"])
    categories = db.expense_by_category(g.user["id"])
    chart = {
        "months": [m["month"] for m in reversed(months)],
        "income": [m["income"] / 100 for m in reversed(months)],
        "expense": [m["expense"] / 100 for m in reversed(months)],
        "categories": [c["category"] for c in categories],
        "category_totals": [c["total"] / 100 for c in categories],
    }
    return render_template("reports.html", months=months, categories=categories, chart=chart)


@bp.route("/export.csv")
@login_required
def export_csv():
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["date", "type", "category", "description", "amount"])
    for t in reversed(db.list_transactions(g.user["id"])):
        writer.writerow(
            [
                t["transaction_date"].isoformat(),
                t["transaction_type"],
                _csv_safe(t["category"]),
                _csv_safe(t["description"] or ""),
                cents_to_input(t["amount_cents"]),
            ]
        )
    filename = f"expenseflow-{date.today().isoformat()}.csv"
    return Response(
        buffer.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _csv_safe(text):
    """Stop spreadsheet formula injection: a cell starting with = + - @ is read as text."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text
