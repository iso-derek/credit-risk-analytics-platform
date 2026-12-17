"""Estimate the one-factor default correlation from U.S. credit-card charge-off history.

In a very large portfolio of similar borrowers, the Vasicek model says the default rate in year t
depends only on the shared factor Z_t:

    DR_t = Phi((Phi^-1(p) - sqrt(rho) * Z_t) / sqrt(1 - rho))

so y_t = Phi^-1(DR_t) is normal with variance rho / (1 - rho). The long-run variance v of y
therefore identifies the correlation: rho = v / (1 + v).

Credit conditions persist from year to year, so y is modelled as a stationary Gaussian AR(1) and v is
its unconditional variance. The interval is a profile-likelihood interval for rho.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq, minimize
from scipy.stats import chi2, norm

DATA_PATH = Path(__file__).resolve().parent / "reference_data" / "fed_card_chargeoff_rates.csv"
SOURCE = ("Board of Governors of the Federal Reserve System, charge-off rate on credit card loans, all commercial "
          "banks, seasonally adjusted (FRED series CORCCACBS). U.S. public domain.")
SOURCE_URL = "https://fred.stlouisfed.org/series/CORCCACBS"
BASELINE_LGD = 0.75
LGD_GRID = (0.45, 0.60, 0.75, 0.90, 1.00)
BASEL_QRRE_RHO = 0.04
CRISIS_YEARS = (2009, 2010)
METHOD = (
    "Each year's average charge-off rate is divided by an assumed loss given default to approximate a default rate, "
    "then mapped through the inverse normal. Under the Vasicek model the variance v of that series gives ρ = v / (1 + v). "
    "The series is modelled as an AR(1) because good and bad credit years cluster, and the 95% interval comes from the "
    "profile likelihood."
)
LIMITS = [
    "The interval is approximate. In simulated 41-year histories it covered the true value 91–93% of the time, and the "
    "typical estimate ran about 20% low, so the true correlation is more likely to be understated than overstated.",
    "Charge-offs are a proxy for defaults: they are net of recoveries, arrive months after the missed payments, and need "
    "an assumed loss given default.",
    "Any change over time counts as correlation here, including lending standards, bankruptcy law and pandemic support.",
    "The model assumes a bell-curve credit factor. On that assumption 2009 and 2010 were each about 2.9 standard deviations "
    "worse than average, roughly a 1-in-500-year result, so real crises are probably more common or more severe than it implies.",
    "The estimate uses annual rates. The Taiwan card data measures default over one month, so applying it there is an "
    "approximation.",
    "The series covers all U.S. commercial banks together. One bank's less diversified portfolio could be more correlated, "
    "and other countries and loan types can differ.",
]


def annual_rates(path: Path = DATA_PATH) -> pd.Series:
    """Average charge-off rate, as a fraction, for each calendar year with all four quarters."""
    frame = pd.read_csv(path, parse_dates=["quarter_start"])
    if frame.quarter_start.duplicated().any() or not frame.charge_off_rate_percent.between(0, 100).all():
        raise ValueError("Charge-off rates must be unique by quarter and lie between 0% and 100%.")
    by_year = frame.groupby(frame.quarter_start.dt.year).charge_off_rate_percent
    rates = by_year.mean()[by_year.size() == 4] / 100
    if len(rates) < 20 or not (np.diff(rates.index) == 1).all():
        raise ValueError("At least 20 consecutive complete years are needed.")
    return rates.rename_axis("year")


def _probits(rates, lgd: float) -> np.ndarray:
    if not 0 < lgd <= 1:
        raise ValueError("Loss given default must be above 0 and at most 1.")
    default_rates = np.asarray(rates, float) / lgd
    if not np.isfinite(default_rates).all() or (default_rates <= 0).any() or (default_rates >= 1).any():
        raise ValueError("Implied default rates must lie strictly between 0 and 1.")
    return norm.ppf(default_rates)


def moment_correlation(rates, lgd: float = BASELINE_LGD) -> float:
    """Estimate that treats years as independent: closed form, used for checks and subsets of years."""
    variance = float(np.var(_probits(rates, lgd)))
    return variance / (1 + variance)


def _negative_log_likelihood(mean: float, log_sd: float, atanh_phi: float, y: np.ndarray) -> float:
    phi, variance = np.tanh(atanh_phi), np.exp(2 * log_sd)
    innovation = variance * (1 - phi ** 2)
    if not innovation > 0:
        return np.inf
    errors = y[1:] - mean - phi * (y[:-1] - mean)
    return float(0.5 * (np.log(2 * np.pi * variance) + (y[0] - mean) ** 2 / variance)
                 + 0.5 * np.sum(np.log(2 * np.pi * innovation) + errors ** 2 / innovation))


def fit_correlation(rates, lgd: float = BASELINE_LGD, confidence: float = 0.95) -> dict[str, float]:
    """Maximum-likelihood correlation under AR(1) credit conditions, with a profile-likelihood interval."""
    y = _probits(rates, lgd)
    if len(y) < 20 or y.std() == 0:
        raise ValueError("At least 20 years with some variation are needed.")
    options = {"maxiter": 8_000, "xatol": 1e-7, "fatol": 1e-9}
    best = minimize(lambda t: _negative_log_likelihood(*t, y), [y.mean(), np.log(y.std()), 0.8],
                    method="Nelder-Mead", options=options)
    mean, log_sd, atanh_phi = best.x
    allowance = chi2.ppf(confidence, 1) / 2

    def excess(candidate: float) -> float:
        nuisance = minimize(lambda t: _negative_log_likelihood(t[0], candidate, t[1], y), [mean, atanh_phi],
                            method="Nelder-Mead", options=options)
        return nuisance.fun - best.fun - allowance

    def bound(direction: int) -> float:
        inner = log_sd
        for distance in np.arange(0.1, 4.01, 0.1):
            outer = log_sd + direction * distance
            if excess(outer) > 0:
                return brentq(excess, *sorted((inner, outer)), xtol=1e-5)
            inner = outer
        return direction * np.inf

    def correlation(value: float) -> float:
        return float(1 / (1 + np.exp(-2 * value)))

    return {"rho": correlation(log_sd), "low": correlation(bound(-1)), "high": correlation(bound(1)),
            "persistence": float(np.tanh(atanh_phi)), "lgd": lgd, "mean_probit": float(mean),
            "sd_probit": float(np.exp(log_sd))}


@lru_cache(maxsize=1)
def correlation_study() -> dict:
    rates = annual_rates()
    baseline = fit_correlation(rates)
    factor = (baseline["mean_probit"] - _probits(rates, BASELINE_LGD)) / baseline["sd_probit"]
    without_crisis = rates[~rates.index.isin(CRISIS_YEARS)]
    return {
        "rho": baseline["rho"], "low": baseline["low"], "high": baseline["high"], "persistence": baseline["persistence"],
        "lgd": BASELINE_LGD, "basel_rho": BASEL_QRRE_RHO,
        "first_year": int(rates.index[0]), "last_year": int(rates.index[-1]), "years": len(rates),
        "annual": [{"year": int(year), "charge_off_rate": float(rate), "factor": float(z)}
                   for (year, rate), z in zip(rates.items(), factor)],
        "lgd_sensitivity": [{key: fit[key] for key in ("lgd", "rho", "low", "high")}
                            for fit in (baseline if lgd == BASELINE_LGD else fit_correlation(rates, lgd) for lgd in LGD_GRID)],
        "crisis": {"years": list(CRISIS_YEARS), "all_years": moment_correlation(rates),
                   "excluded": moment_correlation(without_crisis)},
        "method": METHOD, "limits": LIMITS, "source": SOURCE, "source_url": SOURCE_URL,
    }
