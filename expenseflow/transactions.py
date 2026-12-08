"""Transaction controller: dashboard, add, edit, delete."""
from datetime import date

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import db
from .auth import login_required
from .money import MAX_CENTS, cents_to_input, parse_amount

bp = Blueprint("transactions", __name__)

TYPES = {"income", "expense"}


def read_form(form):
    """Validate a submitted transaction. Returns (values, error)."""
    amount_cents = parse_amount(form.get("amount", ""))
    transaction_type = form.get("transaction_type", "expense")
    category = form.get("category", "").strip()
    description = form.get("description", "").strip()
    raw_date = form.get("transaction_date", "").strip()

    if amount_cents is None or amount_cents <= 0:
        return None, "Amount must be greater than 0."
    if amount_cents > MAX_CENTS:
        return None, "Amount is too large."
    if transaction_type not in TYPES:
        return None, "Please choose a valid transaction type."
    if not category:
        return None, "Category cannot be empty."
    if len(category) > 60 or len(description) > 200:
        return None, "Category is limited to 60 characters and description to 200."
    if not raw_date:
        return None, "Date is required."
    try:
        transaction_date = date.fromisoformat(raw_date)
    except ValueError:
        return None, "Date must be in YYYY-MM-DD format."

    return {
        "amount_cents": amount_cents,
        "transaction_type": transaction_type,
        "category": category,
        "description": description,
        "transaction_date": transaction_date,
    }, None


@bp.route("/")
@login_required
def index():
    filter_type = request.args.get("type", "").strip()
    if filter_type not in TYPES:
        filter_type = ""
    filter_category = request.args.get("category", "").replace("\x00", "").strip()
    filter_account = request.args.get("account", "").replace("\x00", "").strip()

    user_id = g.user["id"]
    sums = db.totals(user_id, filter_type, filter_category, filter_account)
    return render_template(
        "index.html",
        transactions=db.list_transactions(user_id, filter_type, filter_category, filter_account),
        income=sums["income"],
        expense=sums["expense"],
        balance=sums["income"] - sums["expense"],
        today=date.today().isoformat(),
        categories=db.categories(user_id),
        filter_type=filter_type,
        filter_category=filter_category,
        accounts=[a["name"] for a in db.accounts(user_id)],
        filter_account=filter_account,
    )


@bp.route("/transactions", methods=["POST"])
@login_required
def add_transaction():
    values, error = read_form(request.form)
    if error:
        flash(error, "danger")
    else:
        db.add_transaction(g.user["id"], values)
    return redirect(url_for("transactions.index"))


@bp.route("/transactions/<int:transaction_id>/delete", methods=["POST"])
@login_required
def delete_transaction(transaction_id):
    db.delete_transaction(g.user["id"], transaction_id)
    return redirect(url_for("transactions.index"))


@bp.route("/transactions/<int:transaction_id>/edit", methods=["GET", "POST"])
@login_required
def edit_transaction(transaction_id):
    transaction = db.get_transaction(g.user["id"], transaction_id)
    if transaction is None:
        return redirect(url_for("transactions.index"))

    if request.method == "POST":
        values, error = read_form(request.form)
        if error:
            flash(error, "danger")
        else:
            db.update_transaction(g.user["id"], transaction_id, values)
            return redirect(url_for("transactions.index"))

    return render_template(
        "edit.html", transaction=transaction, amount_input=cents_to_input(transaction["amount_cents"])
    )
