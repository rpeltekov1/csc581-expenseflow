"""Statement import controller: upload a bank or card statement, manage merchant rules."""
from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from . import db
from .auth import login_required
from .statements import (
    BUILTIN_RULES,
    UNCATEGORIZED,
    StatementError,
    categorize,
    matches,
    normalize_pattern,
    parse_statement,
)

bp = Blueprint("importer", __name__)


def user_rules(user_id):
    return [(r["pattern"], r["category"]) for r in db.list_rules(user_id)]


@bp.route("/import")
@login_required
def page():
    user_id = g.user["id"]
    return render_template(
        "import.html",
        accounts=db.accounts(user_id),
        rules=db.list_rules(user_id),
        builtin_rules=BUILTIN_RULES,
        uncategorized=len(db.list_by_category(user_id, UNCATEGORIZED)),
    )


@bp.route("/import", methods=["POST"])
@login_required
def upload():
    user_id = g.user["id"]
    account = " ".join(request.form.get("account", "").replace("\x00", "").split())[:60]
    upload = request.files.get("statement")
    if not account:
        flash("Name the account this statement belongs to, for example Visa card.", "danger")
        return redirect(url_for("importer.page"))
    if upload is None or not upload.filename:
        flash("Choose a statement file to import.", "danger")
        return redirect(url_for("importer.page"))
    try:
        lines, unreadable, payments = parse_statement(
            upload.read(), upload.filename, request.form.get("charges") != "positive"
        )
    except StatementError as error:
        flash(str(error), "danger")
        return redirect(url_for("importer.page"))

    rules = user_rules(user_id)
    # Counts, not a set: two identical lines in one statement (two coffees on the same day) are
    # both real, and each existing row only accounts for one line of a re-imported file.
    existing = db.transaction_keys(user_id)
    added = duplicates = uncategorized = 0
    for line in lines:
        key = (line["transaction_date"], line["amount_cents"], line["transaction_type"], line["description"], account)
        if existing[key] > 0:
            existing[key] -= 1
            duplicates += 1
            continue
        category = categorize(line["description"], rules, line["hint"])
        uncategorized += category == UNCATEGORIZED
        added += 1
        db.add_transaction(
            user_id,
            {
                "transaction_date": line["transaction_date"],
                "amount_cents": line["amount_cents"],
                "transaction_type": line["transaction_type"],
                "description": line["description"],
                "category": category,
                "account": account,
            },
        )

    notes = []
    if duplicates:
        notes.append(f"{plural(duplicates, 'line')} already imported")
    if payments:
        notes.append(f"{plural(payments, 'card payment')} skipped")
    if unreadable:
        notes.append(f"{plural(unreadable, 'unreadable line')} skipped")
    message = f"Imported {plural(added, 'transaction')} into {account}."
    if notes:
        message += " " + "; ".join(notes) + "."
    if uncategorized:
        message += f" {uncategorized} need a category: add a merchant rule on the Import page."
    flash(message, "success" if added else "warning")
    return redirect(url_for("transactions.index", account=account))


def plural(count, noun):
    return f"{count} {noun}" + ("" if count == 1 else "s")


@bp.route("/rules", methods=["POST"])
@login_required
def add_rule():
    user_id = g.user["id"]
    pattern = normalize_pattern(request.form.get("pattern", "").replace("\x00", ""))
    category = " ".join(request.form.get("category", "").replace("\x00", "").split())[:60]
    if not pattern or not category:
        flash("A rule needs both the merchant text and a category.", "danger")
        return redirect(url_for("importer.page"))
    db.save_rule(user_id, pattern, category)
    moved = [t["id"] for t in db.list_by_category(user_id, UNCATEGORIZED) if matches(pattern, t["description"] or "")]
    db.set_category(user_id, moved, category)
    flash(
        f"Rule saved: {pattern} goes to {category}."
        + (f" {plural(len(moved), 'transaction')} moved out of {UNCATEGORIZED}." if moved else ""),
        "success",
    )
    return redirect(url_for("importer.page"))


@bp.route("/rules/<int:rule_id>/delete", methods=["POST"])
@login_required
def delete_rule(rule_id):
    db.delete_rule(g.user["id"], rule_id)
    return redirect(url_for("importer.page"))
