"""Reverse stress test: how bad would a year have to be to use up the loss-absorbing buffer?

The buffer is what the bank holds before the stress: the IFRS 9 provision plus Basel IRB capital, both
measured at baseline. The test works backwards from that buffer in two ways:

1. Default shock. The multiplier on every borrower's default odds at which one year's expected loss equals the
   buffer. It uses the same odds shift as the stress sliders, so moving the slider to it reproduces the buffer.
2. State of the economy. In the one-factor model, losses in a year depend on the shared factor. The breaking
   severity is the factor value, in standard deviations below average, at which the large-portfolio loss
   equals the buffer. Its probability depends on the correlation, which is why the answer is given for each one.
"""
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

from correlated_losses import DEFAULT_RHO
from correlation_estimate import correlation_study
from loss_measures import assign_stages, basel_capital, expected_credit_loss

RHO_CURVE = np.round(np.arange(0.005, 0.2001, 0.005), 3)
MAX_SEVERITY = 12.0
MAX_RETURN_PERIOD = 1_000_000  # longer return periods are shown as "more than a million years"
METHOD = (
    "The buffer is the IFRS 9 provision plus Basel IRB capital, both at baseline. The default shock is the multiplier "
    "on every borrower's default odds at which one year's expected loss equals the buffer. The breaking year is the "
    "state of the shared economic factor at which the large-portfolio loss equals the buffer, and its probability "
    "follows from the one-factor model."
)
LIMITS = [
    "Exposure and loss given default stay fixed through the stress, and no new lending or income offsets losses.",
    "Losses use the large-portfolio formula, which leaves out individual borrowers' luck. That luck makes the true "
    "probability of breaking a little higher.",
    "The one-factor model with a bell-curve factor makes extreme years rare. The correlation estimate itself found "
    "2009–10 more extreme than that model expects, so the return periods are probably too long.",
    "The breaking odds treat the model's default probabilities as 12-month probabilities, the same assumption as the "
    "provision and capital figures.",
]


def buffer(scored: pd.DataFrame, spec: dict) -> dict[str, float]:
    """IFRS 9 provision plus Basel IRB capital at baseline (no stress, baseline loss given default)."""
    p, e, lgd = scored.probability_default.to_numpy(float), scored.ead.to_numpy(float), float(scored.lgd.iloc[0])
    stage = assign_stages(scored, spec)
    provision = float(expected_credit_loss(p, lgd, e, stage).sum())
    capital = float(basel_capital(p, lgd, e, stage, spec["basel_class"]).sum())
    return {"provision": provision, "capital": capital, "total": provision + capital, "lgd": lgd}


def _stressed(p: np.ndarray, odds: float) -> np.ndarray:
    return p * odds / (1 - p + p * odds)


def breaking_odds(pd_, lgd: float, ead, target: float) -> float | None:
    """Default-odds multiplier at which expected loss equals the target, or None if even certain default falls short."""
    p, weights = np.asarray(pd_, float), lgd * np.asarray(ead, float)
    loss = lambda odds: float(_stressed(p, odds) @ weights) - target  # noqa: E731
    if loss(1.0) >= 0:
        return 1.0
    if loss(1e9) < 0:
        return None
    return float(brentq(loss, 1.0, 1e9, xtol=1e-10, rtol=1e-12))


def conditional_loss(pd_, lgd: float, ead, rho: float, severity: float) -> float:
    """Large-portfolio loss when the shared factor is `severity` standard deviations below average."""
    p, weights = np.asarray(pd_, float), lgd * np.asarray(ead, float)
    return float(norm.cdf((norm.ppf(p) + np.sqrt(rho) * severity) / np.sqrt(1 - rho)) @ weights)


def breaking_severity(pd_, lgd: float, ead, rho: float, target: float) -> float | None:
    """Factor severity at which the large-portfolio loss equals the target, or None if no plausible year does it."""
    if not 0 < rho < 1:
        raise ValueError("Use a correlation strictly between 0 and 1.")
    gap = lambda severity: conditional_loss(pd_, lgd, ead, rho, severity) - target  # noqa: E731
    if gap(MAX_SEVERITY) < 0:
        return None
    if gap(-MAX_SEVERITY) >= 0:
        return -MAX_SEVERITY
    return float(brentq(gap, -MAX_SEVERITY, MAX_SEVERITY, xtol=1e-10))


def _odds_of(severity: float | None) -> dict:
    if severity is None:
        return {"severity": None, "annual_probability": 0.0, "return_period_years": None, "beyond_max": True}
    probability = float(norm.cdf(-severity))
    period = 1 / probability if probability > 0 else np.inf
    return {"severity": severity, "annual_probability": probability,
            "return_period_years": float(min(period, MAX_RETURN_PERIOD)), "beyond_max": bool(period > MAX_RETURN_PERIOD)}


def reverse_stress_study(scored: pd.DataFrame, spec: dict, lgd: float) -> dict:
    """Breaking shock and breaking year for the baseline buffer, with the stress loss given default `lgd`."""
    if not 0 < lgd <= 1:
        raise ValueError("Loss given default must be above 0 and at most 1.")
    held = buffer(scored, spec)
    p, e = scored.probability_default.to_numpy(float), scored.ead.to_numpy(float)
    odds = breaking_odds(p, lgd, e, held["total"])
    study = correlation_study()
    worst = min(study["annual"], key=lambda row: row["factor"])
    choices = [
        ("Estimate, low end of 95% interval", study["low"]),
        ("Estimate from U.S. card charge-offs", study["rho"]),
        ("Basel IRB credit-card correlation", study["basel_rho"]),
        ("Estimate, high end of 95% interval", study["high"]),
    ]
    rows = []
    for label, rho in choices:
        severity = breaking_severity(p, lgd, e, rho, held["total"])
        rows.append({"label": label, "rho": rho, **_odds_of(severity),
                     "worst_year_breaks": severity is not None and -worst["factor"] >= severity})
    curve = [{"rho": float(rho), **_odds_of(breaking_severity(p, lgd, e, float(rho), held["total"]))} for rho in RHO_CURVE]
    return {
        "buffer": held, "stress_lgd": lgd, "exposure": float(e.sum()), "expected_loss": float(p @ (lgd * e)),
        "breaking_odds": odds, "breaking_mean_pd": None if odds is None else float(_stressed(p, odds).mean()),
        "baseline_mean_pd": float(p.mean()), "correlations": rows, "curve": curve,
        "worst_year": {"year": worst["year"], "severity": -worst["factor"]}, "default_rho": DEFAULT_RHO,
        "max_return_period": MAX_RETURN_PERIOD,
        "method": METHOD, "limits": LIMITS,
    }
