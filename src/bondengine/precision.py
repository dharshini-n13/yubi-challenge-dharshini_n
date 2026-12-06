"""Single source of truth for decimal arithmetic.

A dedicated ``Context`` (50 significant digits, round-half-even) is used for every money or
rate calculation so results do not depend on the caller's global ``decimal`` state and are
identical across threads, processes and platforms.
"""
from decimal import Context, ROUND_HALF_EVEN, Decimal, localcontext

PREC = 50
CTX = Context(prec=PREC, rounding=ROUND_HALF_EVEN)

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)
BP = Decimal("0.0001")


def D(x) -> Decimal:
    """Convert to Decimal without ever going through a binary float for str/int/Decimal."""
    if isinstance(x, Decimal):
        return x
    if isinstance(x, float):
        return Decimal(repr(x))  # shortest round-trip repr, not the 50-digit binary expansion
    return Decimal(x)


def quote(x: Decimal, places: int = 6) -> Decimal:
    """Round a price/yield for *display or settlement* (never used internally)."""
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)


def exact(fn):
    """Decorator: run ``fn`` inside the engine's private decimal context."""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **k):
        with localcontext(CTX):
            return fn(*a, **k)

    return wrapper
