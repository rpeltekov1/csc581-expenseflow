"""Reading bank and card statements, and filing each line under a category.

Every bank lets customers download transactions as CSV, and most also as OFX/QFX.
CSV layouts differ, so columns are found by their usual header names: a signed Amount
column, or separate Debit and Credit columns. Categories come from the user's merchant
rules first, then the statement's own Category column, then built-in rules for common
merchants, else "Uncategorized".
"""
import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .money import MAX_CENTS

UNCATEGORIZED = "Uncategorized"
MAX_ROWS = 5000

DATE_HEADERS = ["transaction date", "trans. date", "trans date", "date", "posting date", "posted date", "post date"]
DESCRIPTION_HEADERS = ["description", "payee", "merchant", "name", "details", "transaction description", "memo"]
AMOUNT_HEADERS = ["amount", "transaction amount", "amount (usd)"]
DEBIT_HEADERS = ["debit", "debit amount", "withdrawal", "withdrawals", "charge", "charges"]
CREDIT_HEADERS = ["credit", "credit amount", "deposit", "deposits", "payment", "payments"]
CATEGORY_HEADERS = ["category"]

DATE_FORMATS = ["%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%m-%d-%Y", "%Y/%m/%d", "%d %b %Y", "%b %d, %Y", "%Y%m%d"]

# Paying off a card moves money between the user's own accounts; counting it would
# double the spending already listed on the card, so these lines are skipped.
CARD_PAYMENT = re.compile(r"PAYMENT\s*-?\s*THANK YOU|AUTOPAY|PAYMENT RECEIVED|AUTOMATIC PAYMENT")

# Common merchants. The user's own rules always win over these.
BUILTIN_RULES = [
    ("TRADER JOE", "Groceries"), ("WHOLE FOODS", "Groceries"), ("SAFEWAY", "Groceries"),
    ("RALPHS", "Groceries"), ("VONS", "Groceries"), ("COSTCO", "Groceries"), ("KROGER", "Groceries"),
    ("ALDI", "Groceries"), ("STARBUCKS", "Dining"), ("MCDONALD", "Dining"), ("CHIPOTLE", "Dining"),
    ("DOORDASH", "Dining"), ("UBER EATS", "Dining"), ("GRUBHUB", "Dining"), ("UBER", "Transport"),
    ("LYFT", "Transport"), ("SHELL", "Transport"), ("CHEVRON", "Transport"), ("NETFLIX", "Entertainment"),
    ("SPOTIFY", "Entertainment"), ("HULU", "Entertainment"), ("CVS", "Health"), ("WALGREENS", "Health"),
    ("AMAZON", "Shopping"), ("AMZN", "Shopping"), ("TARGET", "Shopping"), ("WALMART", "Shopping"),
    ("COMCAST", "Utilities"), ("SPECTRUM", "Utilities"), ("EDISON", "Utilities"), ("VERIZON", "Utilities"),
    ("T-MOBILE", "Utilities"), ("AT&T", "Utilities"), ("PAYROLL", "Salary"), ("DIRECT DEP", "Salary"),
]


class StatementError(ValueError):
    """The file cannot be read as a statement; the message is shown to the user."""


def normalize_pattern(text):
    return " ".join(str(text).upper().split())[:60]


def matches(pattern, description):
    """True when `pattern` starts a word in `description`: SHELL matches SHELL OIL, not BOOKSHELL."""
    return re.search(r"(?<![A-Z0-9])" + re.escape(pattern), normalize_pattern(description)) is not None


def _best(rules, description):
    found = [(len(pattern), category) for pattern, category in rules if matches(pattern, description)]
    return max(found)[1] if found else None


def categorize(description, user_rules=(), hint=None):
    """user_rules: (pattern, category) pairs. The longest matching pattern wins, so UBER EATS beats UBER."""
    return _best(user_rules, description) or hint or _best(BUILTIN_RULES, description) or UNCATEGORIZED


def parse_amount(raw):
    """'$1,234.56', '(12.00)', '12.00-' -> Decimal; None when empty or not a number."""
    text = str(raw or "").strip().replace("$", "").replace(",", "").replace(" ", "")
    if not text:
        return None
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    elif text.endswith("-"):
        negative, text = True, text[:-1]
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    # Anything beyond a trillion is not a real amount, and huge exponents overflow Decimal arithmetic.
    if not value.is_finite() or value.adjusted() > 12:
        return None
    return -value if negative else value


def parse_date(raw):
    text = str(raw or "").strip()
    text = text.split("T")[0].split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2}[T ]", text) else text
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")) or data[:2000].count(b"\x00") > len(data[:2000]) // 4:
        # UTF-16 (Excel's "Unicode Text"): decoding it as cp1252 would shift columns silently.
        raise StatementError("The file is saved as UTF-16. Save or download it again as CSV (UTF-8) or OFX.")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            # PostgreSQL refuses NUL characters in text, so a stray one must not reach the database.
            return data.decode(encoding).replace("\x00", "")
        except UnicodeDecodeError:
            continue
    raise StatementError("The file is not text. Download the statement as CSV or OFX.")


def _find(header, names):
    for name in names:
        if name in header:
            return header.index(name)
    return None


def _line(when, value, description, hint=None, charges_negative=True):
    """One statement line as a transaction, or None if it should not be imported."""
    if when is None or value is None or value == 0:
        return None
    if abs(value) * 100 > MAX_CENTS:
        return None
    cents = int((abs(value) * 100).quantize(Decimal("1")))
    if cents == 0:
        return None
    is_charge = (value < 0) == charges_negative
    description = " ".join(str(description or "").split())[:200]
    hint = " ".join(str(hint or "").split())[:60] or None
    return {
        "transaction_date": when,
        "amount_cents": cents,
        "transaction_type": "expense" if is_charge else "income",
        "description": description,
        "hint": hint,
    }


def parse_csv(text, charges_negative=True):
    sample = text[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    try:
        # newline="" lets csv handle CR-only files (Excel's "CSV (Macintosh)") and quoted line breaks.
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
        rows = [row for row in reader if any(c.strip() for c in row)]
    except csv.Error:
        raise StatementError("The file could not be read as CSV. Download the statement again as CSV or OFX.") from None
    if not rows:
        raise StatementError("The file is empty.")

    header = [c.strip().lower() for c in rows[0]]
    if parse_date(rows[0][0]) is not None:
        # No header row (Wells Fargo style): date first, the first number is the amount,
        # and the last text column is the description.
        found, body = None, rows
    else:
        found, body = header, rows[1:]

    lines = []
    if found is not None:
        date_i = _find(found, DATE_HEADERS)
        desc_i = _find(found, DESCRIPTION_HEADERS)
        amount_i = _find(found, AMOUNT_HEADERS)
        debit_i = _find(found, DEBIT_HEADERS)
        credit_i = _find(found, CREDIT_HEADERS)
        category_i = _find(found, CATEGORY_HEADERS)
        if date_i is None or desc_i is None or (amount_i is None and debit_i is None):
            raise StatementError(
                "Could not find Date, Description and Amount (or Debit and Credit) columns in the header row."
            )

        def cell(row, i):
            return row[i] if i is not None and i < len(row) else ""

        for row in body:
            when = parse_date(cell(row, date_i))
            if amount_i is not None:
                value = parse_amount(cell(row, amount_i))
                line = _line(when, value, cell(row, desc_i), cell(row, category_i), charges_negative)
            else:
                debit, credit = parse_amount(cell(row, debit_i)), parse_amount(cell(row, credit_i))
                value = -abs(debit) if debit else (abs(credit) if credit else None)
                line = _line(when, value, cell(row, desc_i), cell(row, category_i), True)
            lines.append(line)
    else:
        for row in body:
            numbers = [parse_amount(c) for c in row[1:]]
            value = next((n for n in numbers if n is not None), None)
            texts = [c for c in row[1:] if c.strip() and parse_amount(c) is None and c.strip() != "*"]
            lines.append(_line(parse_date(row[0]), value, texts[-1] if texts else "", None, charges_negative))
    return lines


OFX_TRANSACTION = re.compile(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>)", re.S | re.I)


def _ofx_field(block, name):
    found = re.search(rf"<{name}>([^<\r\n]*)", block, re.I)
    return found.group(1).strip() if found else ""


def parse_ofx(text):
    """OFX and QFX: amounts are signed by the standard, negative for money going out."""
    blocks = OFX_TRANSACTION.findall(text)
    if not blocks:
        raise StatementError("No transactions found in the OFX file.")
    lines = []
    for block in blocks:
        when = parse_date(_ofx_field(block, "DTPOSTED")[:8])
        description = _ofx_field(block, "NAME") or _ofx_field(block, "MEMO")
        lines.append(_line(when, parse_amount(_ofx_field(block, "TRNAMT")), description))
    return lines


def parse_statement(data, filename="", charges_negative=True):
    """Returns (lines, unreadable, payments): lines to import, unreadable rows, card payments skipped."""
    text = _decode(data)
    if filename.lower().endswith((".ofx", ".qfx")) or "<OFX>" in text[:2000].upper():
        parsed = parse_ofx(text)
    else:
        parsed = parse_csv(text, charges_negative)
    if len(parsed) > MAX_ROWS:
        raise StatementError(f"Statements are limited to {MAX_ROWS} lines.")
    lines = [line for line in parsed if line is not None]
    unreadable = len(parsed) - len(lines)
    kept = [line for line in lines if not CARD_PAYMENT.search(normalize_pattern(line["description"]))]
    return kept, unreadable, len(lines) - len(kept)
