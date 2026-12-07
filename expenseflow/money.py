"""Money is stored as integer cents so that totals never pick up floating-point error."""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_CENTS = 100_000_000_00  # $100 million: well past any personal transaction


def parse_amount(raw):
    """Turn form input like '12.5' into 1250 cents; None if it is not a number."""
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite():
        return None
    return int((value * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def format_cents(cents):
    """1250 -> '12.50'; negative balances keep their sign."""
    cents = int(cents or 0)
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def format_usd(cents):
    """1250 -> '$12.50'; -500 -> '-$5.00'."""
    cents = int(cents or 0)
    return ("-$" if cents < 0 else "$") + format_cents(abs(cents))


def cents_to_input(cents):
    """Value for an <input type=number>: 1250 -> '12.50', no thousands separator."""
    return f"{cents / 100:.2f}"
