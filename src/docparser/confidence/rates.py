"""Measured rates (spec 6.9): the exact lower bound of how often values with an evidence pattern were right."""

import math


def _tail(right: int, total: int, p: float) -> float:
    """P(X >= right) for X ~ Binomial(total, p), summed in log space."""
    if p <= 0.0:
        return 0.0 if right > 0 else 1.0
    if p >= 1.0:
        return 1.0
    log_p, log_q = math.log(p), math.log1p(-p)
    terms = [
        math.lgamma(total + 1)
        - math.lgamma(k + 1)
        - math.lgamma(total - k + 1)
        + k * log_p
        + (total - k) * log_q
        for k in range(right, total + 1)
    ]
    top = max(terms)
    return math.exp(top) * sum(math.exp(t - top) for t in terms)


def lower_bound(right: int, total: int, confidence: float = 0.95) -> float:
    """The exact one-sided Clopper-Pearson lower bound on the right share: the p at which `right` or more right out of
    `total` has probability 1 - confidence. 0.0 when total == 0 or nothing was right."""
    if total <= 0 or right <= 0:
        return 0.0
    alpha = 1.0 - confidence
    low, high = 0.0, right / total
    for _ in range(100):
        middle = (low + high) / 2
        if _tail(right, total, middle) < alpha:
            low = middle
        else:
            high = middle
    return low
