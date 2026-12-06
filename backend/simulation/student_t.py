"""La t di Student per gradi di liberta' qualunque, anche non interi (Welch).

La stessa del pannello (`frontend/.../simulation/studentT.ts`): il verdetto
dell'Experiment Runner e quello che il consulente vede nel workspace devono
venire dagli stessi numeri. Senza scipy nel backend: beta incompleta
regolarizzata (Numerical Recipes) e quantile per bisezione.
"""

from __future__ import annotations

from math import exp, isfinite, lgamma, log

_TINY = 1e-300


def _beta_continued_fraction(a: float, b: float, x: float) -> float:
    c = 1.0
    d = 1 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) >= _TINY else _TINY)
    h = d
    for m in range(1, 201):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((a + m2 - 1) * (a + m2)), -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) >= _TINY else _TINY)
            c = 1 + aa / c
            c = c if abs(c) >= _TINY else _TINY
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return h


def _regularized_beta(x: float, a: float, b: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = exp(lgamma(a + b) - lgamma(a) - lgamma(b) + a * log(x) + b * log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _beta_continued_fraction(a, b, x) / a
    return 1 - front * _beta_continued_fraction(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    """P(T <= t) con `df` gradi di liberta'."""
    if not isfinite(t):
        return 1.0 if t > 0 else 0.0
    tail = 0.5 * _regularized_beta(df / (df + t * t), df / 2, 0.5)
    return 1 - tail if t > 0 else tail


def t_quantile(p: float, df: float) -> float:
    """Il quantile `p` (0,5 < p < 1) della t con `df` gradi di liberta'."""
    low, high = 0.0, 1.0
    while t_cdf(high, df) < p and high < 1e6:
        high *= 2
    for _ in range(100):
        mid = (low + high) / 2
        if t_cdf(mid, df) < p:
            low = mid
        else:
            high = mid
    return (low + high) / 2
