"""Size a single purchase per symbol, including USD fees on Canadian stocks."""

from dataclasses import dataclass
from math import fsum, isclose, isfinite


@dataclass(frozen=True)
class FeeSchedule:
    cap_usd_per_stock: float
    usd_per_share: float

    def __post_init__(self):
        for amount in (self.cap_usd_per_stock, self.usd_per_share):
            if not isfinite(amount) or amount < 0:
                raise ValueError("Fees must be finite and nonnegative")

    def usd(self, shares):
        if not isfinite(shares) or shares < 0:
            raise ValueError("Invalid number of shares")
        return min(self.cap_usd_per_stock, self.usd_per_share * shares)

    def cad(self, shares, usd_to_cad):
        if not isfinite(usd_to_cad) or usd_to_cad <= 0:
            raise ValueError("Expected a positive CAD price for one USD")
        return self.usd(shares) * usd_to_cad


@dataclass(frozen=True)
class Allocation:
    shares: dict
    values_cad: dict
    fees_cad: dict

    @property
    def purchases(self):
        return fsum(self.values_cad.values())

    @property
    def fees(self):
        return fsum(self.fees_cad.values())

    @property
    def total(self):
        return self.purchases + self.fees


def allocate(weights, prices_cad, budget, usd_to_cad, schedule):
    """Maximize stock purchases subject to the all-in CAD budget at fixed weights.

    Each trial scales all positions together. The aggregate cost increases
    monotonically even as individual fees reach their caps. Keep the affordable
    side of the bisection interval and compute fees from unrounded shares.
    """
    if not isfinite(budget) or budget <= 0:
        raise ValueError("A positive finite budget is required")
    if not weights or any(not isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError("Expected finite long-only weights")
    total_weight = fsum(weights.values())
    if not isclose(total_weight, 1, rel_tol=0, abs_tol=1e-8):
        raise ValueError("Target weights must sum to one")
    active = {s: w / total_weight for s, w in weights.items() if w > 0}
    for symbol in active:
        price = prices_cad.get(symbol)
        if price is None or not isfinite(price) or price <= 0:
            raise ValueError(f"Missing or invalid CAD price for {symbol}")

    def size(capital):
        shares = {s: capital * w / prices_cad[s] for s, w in active.items()}
        values = {s: q * prices_cad[s] for s, q in shares.items()}
        fees = {s: schedule.cad(q, usd_to_cad) for s, q in shares.items()}
        return Allocation(shares, values, fees)

    low, high = 0.0, float(budget)
    best = size(low)
    # Leave less than a micro-dollar for floating-point and CSV round trips.
    limit = budget - min(1e-7, budget * 1e-10)
    for _ in range(80):
        mid = (low + high) / 2
        if mid == low or mid == high:
            break
        proposal = size(mid)
        if proposal.total <= limit:
            best, low = proposal, mid
        else:
            high = mid
    if not 0 <= budget - best.total < 0.01 or best.purchases <= 0:
        raise ArithmeticError("Unable to reconcile the allocation to within one cent")
    return best
