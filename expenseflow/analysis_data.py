"""What the Analysis page sends to a language model, and the cached sample answer.

build_payload returns exactly the JSON document that becomes the user message. By default
it holds only aggregates: monthly totals, category totals, top merchants and account names.
Individual transactions are added only when the user ticks the opt-in box, and then every
run of four or more digits (card, account and reference numbers) is replaced by '#'.
Category, merchant and account names are masked the same way wherever they appear.
No ids, email address or user id ever go in.
"""
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from . import db
from .money import format_usd

CURRENCY = "USD"
WINDOW_MONTHS = 12
TOP_MERCHANTS = 10
MAX_RAW_ROWS = 500
UNASSIGNED = "Unassigned"
DEFAULT_QUESTION = "Where did my money go this month and what should I cut?"
PRESET_QUESTIONS = [
    DEFAULT_QUESTION,
    "Which categories grew the most over the last few months?",
    "Which subscriptions and small recurring purchases add up the most?",
    "How much could I realistically save each month, and where would it come from?",
]
MAX_QUESTION = 1000

_LONG_DIGITS = re.compile(r"\d{4,}")
_MERCHANT_CUT = re.compile(r"[#*]|\d")

# Categories most people can trim, with the share a first cut could reasonably take.
DISCRETIONARY = {
    "Dining": (0.30, "cook at home a few more nights or set a weekly eating-out budget"),
    "Entertainment": (0.25, "drop a streaming service or event you use least"),
    "Shopping": (0.25, "wait 48 hours before non-essential orders"),
    "Transport": (0.15, "combine trips and swap some rides for transit"),
    "Groceries": (0.10, "plan meals and shop from a list"),
}
GENERIC_TIPS = [
    "Set a monthly cap for each category above and check it on the dashboard every week.",
    "Move a fixed amount to savings on payday, before spending starts.",
    "Review subscriptions and recurring charges once a quarter and cancel the unused ones.",
]


def mask_digits(text):
    """CARD 1234567890 -> CARD ##########; shorter numbers such as store #127 stay."""
    return _LONG_DIGITS.sub(lambda m: "#" * len(m.group()), text or "")


def merchant_key(description):
    """TRADER JOE'S #127 LOS ANGELES CA -> TRADER JOE'S; AMAZON MKTPL*2K4L19 -> AMAZON MKTPL."""
    text = " ".join(str(description).upper().split())
    match = _MERCHANT_CUT.search(text)
    head = text[: match.start()].strip() if match else text
    return mask_digits(head or text)


def window_start(today):
    """First day of the calendar month 11 months before `today`: 12 calendar months in all."""
    year, month = today.year, today.month - (WINDOW_MONTHS - 1)
    while month < 1:
        month += 12
        year -= 1
    return date(year, month, 1)


def dollars(cents):
    """1234 -> '12.34', exact (no floating point)."""
    cents = int(cents)
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def build_payload(user_id, question, include_rows, today=None):
    today = today or date.today()
    since = window_start(today)

    months = {}
    for row in db.monthly_by_category(user_id, since, today):
        m = months.setdefault(row["month"], {"income": 0, "spending": 0, "by_category": defaultdict(int)})
        if row["type"] == "income":
            m["income"] += row["total"]
        else:
            m["spending"] += row["total"]
            # Category is free text too, so a card number typed into it is masked like the rest.
            m["by_category"][mask_digits(row["category"])] += row["total"]

    merchants = defaultdict(lambda: [0, 0])
    for row in db.expense_by_description(user_id, since, today):
        if not (row["description"] or "").strip():
            continue
        entry = merchants[merchant_key(row["description"])]
        entry[0] += row["total"]
        entry[1] += row["count"]
    top = sorted(merchants.items(), key=lambda item: (-item[1][0], item[0]))[:TOP_MERCHANTS]

    names = db.account_names_since(user_id, since, today)
    accounts = sorted({mask_digits(n) for n in names if n}) + ([UNASSIGNED] if None in names else [])

    payload = {
        "question": question,
        "currency": CURRENCY,
        "generated_on": today.isoformat(),
        "months": [
            {
                "month": key,
                "income": dollars(m["income"]),
                "spending": dollars(m["spending"]),
                "by_category": {
                    cat: dollars(total)
                    for cat, total in sorted(m["by_category"].items(), key=lambda kv: (-kv[1], kv[0]))
                },
            }
            for key, m in sorted(months.items())
        ],
        "top_merchants": [
            {"merchant": name, "spending": dollars(total), "count": count} for name, (total, count) in top
        ],
        "accounts": accounts,
    }
    if include_rows:
        rows = db.rows_since(user_id, since, MAX_RAW_ROWS + 1, today)
        payload["raw_rows_cap"] = MAX_RAW_ROWS
        payload["raw_rows_truncated"] = len(rows) > MAX_RAW_ROWS
        payload["raw_rows"] = [
            {
                "date": r["transaction_date"].isoformat(),
                "type": r["transaction_type"],
                "amount": dollars(r["amount_cents"]),
                "category": mask_digits(r["category"]),
                "account": mask_digits(r["account"]) if r["account"] else UNASSIGNED,
                "description": mask_digits(r["description"]),
            }
            for r in rows[:MAX_RAW_ROWS]
        ]
    return payload


def _cents(text):
    return int(Decimal(text) * 100)


def _share(part, whole):
    return round(100 * part / whole) if whole else 0


def sample_answer(payload):
    """A deterministic answer built from the payload's aggregates, for when no model answers."""
    months = payload.get("months") or []
    if not months:
        return (
            "There are no transactions in the last 12 months yet, so there is nothing to analyse. "
            "Add some on the dashboard or import a statement, then ask again."
        )
    count = len(months)
    income = sum(_cents(m["income"]) for m in months)
    spending = sum(_cents(m["spending"]) for m in months)
    categories = defaultdict(int)
    for m in months:
        for cat, amount in m["by_category"].items():
            categories[cat] += _cents(amount)
    ranked = sorted(categories.items(), key=lambda kv: (-kv[1], kv[0]))
    span = "month" if count == 1 else f"{count} months"

    lines = []
    if income:
        rate = round(100 * (income - spending) / income)
        verdict = "saved" if income >= spending else "overspent by"
        lines.append(
            f"Across the {span} of data you spent {format_usd(spending)} against {format_usd(income)} "
            f"of income, so you {verdict} about {abs(rate)}% of what came in."
        )
    else:
        lines.append(
            f"Across the {span} of data you spent {format_usd(spending)}. No income was recorded, "
            "so a savings rate cannot be worked out."
        )
    if ranked and spending:
        top_cat, top_total = ranked[0]
        lines.append(
            f"The largest share of spending is {top_cat}, about {_share(top_total, spending)}% "
            f"({format_usd(top_total)}, roughly {format_usd(top_total // count)} a month)."
        )
        lines.append(
            "Top categories: " + ", ".join(f"{cat} {format_usd(total)}" for cat, total in ranked[:3]) + "."
        )
    merchants = payload.get("top_merchants") or []
    if merchants:
        lines.append(
            "Top merchants: "
            + ", ".join(
                f"{m['merchant']} {format_usd(_cents(m['spending']))} ({m['count']} "
                f"purchase{'' if m['count'] == 1 else 's'})"
                for m in merchants[:3]
            )
            + "."
        )

    tips = []
    for cat, total in ranked:
        if cat in DISCRETIONARY and len(tips) < 3:
            share, how = DISCRETIONARY[cat]
            monthly = total // count
            tips.append(
                f"{cat}: about {format_usd(monthly)} a month; {how}. A {round(share * 100)}% cut "
                f"frees about {format_usd(round(monthly * share))} a month."
            )
    for tip in GENERIC_TIPS:
        if len(tips) < 3:
            tips.append(tip)
    lines.append("Three places to start:\n" + "\n".join(f"- {tip}" for tip in tips))
    return "\n\n".join(lines)
