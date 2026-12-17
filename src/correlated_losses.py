"""Portfolio loss distributions with independent and correlated defaults.

Both cases use the same borrower PDs, loss given default and exposure, so
expected loss (the sum of PD × LGD × EAD) is the same in each. Only the
dependence between defaults differs, which changes how often many borrowers
default in the same period and therefore the tail of the loss distribution.

Correlated defaults follow a one-factor Gaussian model (the Vasicek model behind
the Basel IRB formula): borrower i defaults when
``sqrt(rho) * Z + sqrt(1 - rho) * e_i < Phi^-1(PD_i)``, where ``Z`` is one shared
economic factor per simulated period and ``e_i`` is the borrower's own shock.
``rho = 0`` gives independent defaults. Both cases reuse the same random draws.
"""
import numpy as np
from scipy.stats import norm

from correlation_estimate import correlation_study

DEFAULT_RHO = 0.025  # rounded from correlation_study(); a test keeps the two in step
DEFAULT_SIMULATIONS = 20_000
MAX_SIMULATIONS = 50_000
SEED = 2026
TAIL = 0.99
CHUNK = 500

DEPENDENCE_NOTE = (
    "Asset correlation ρ is the share of each borrower's credit quality explained by one shared economic factor. "
    "ρ = 0 means defaults are independent. The starting value, ρ = 0.025, is rounded from an estimate based on U.S. "
    "credit-card charge-offs, not on the borrowers shown here. For comparison, the Basel IRB formula sets ρ = 0.04 for "
    "qualifying revolving retail exposures such as credit cards and 0.03–0.16 for other retail exposures."
)
METHOD = (
    "Monte Carlo simulation of one loss period at the PD horizon of the data. Each simulated period draws one "
    "shared economic factor and one shock per borrower. The independent and correlated cases use the same draws, "
    "PDs, loss given default and exposures, so their means both estimate the same expected loss. Loss given default "
    "and exposure are fixed, and recoveries do not fall when defaults rise. The 99th percentile is the loss "
    "exceeded in 1% of simulated periods."
)


def _summary(losses: np.ndarray) -> dict[str, float]:
    mean = float(losses.mean())
    tail = float(np.quantile(losses, TAIL))
    return {
        "mean": mean, "p99": tail, "p99_minus_mean": tail - mean,
        "std": float(losses.std(ddof=1)), "mean_standard_error": float(losses.std(ddof=1) / np.sqrt(len(losses))),
    }


def simulate_losses(pd_: np.ndarray, lgd: np.ndarray | float, ead: np.ndarray, rho: float = DEFAULT_RHO,
                    simulations: int = DEFAULT_SIMULATIONS, seed: int = SEED) -> dict[str, np.ndarray]:
    """Return simulated portfolio losses for independent (rho = 0) and correlated defaults."""
    p = np.asarray(pd_, float)
    weights = np.broadcast_to(np.asarray(lgd, float), p.shape) * np.asarray(ead, float)
    if p.ndim != 1 or len(p) == 0 or weights.shape != p.shape:
        raise ValueError("PD, LGD and exposure must describe the same non-empty list of borrowers.")
    if not (np.isfinite(p).all() and np.isfinite(weights).all()) or ((p < 0) | (p > 1)).any() or (weights < 0).any():
        raise ValueError("PDs must lie in [0, 1] and LGD × exposure must be finite and non-negative.")
    if not 0 <= rho < 1:
        raise ValueError("Asset correlation must be at least 0 and below 1.")
    if not 1_000 <= simulations <= MAX_SIMULATIONS:
        raise ValueError(f"Use between 1,000 and {MAX_SIMULATIONS:,} simulations.")

    threshold = norm.ppf(p)  # PD 0 → −inf (never defaults), PD 1 → +inf (always defaults)
    rng = np.random.default_rng(seed)
    independent, correlated = np.empty(simulations), np.empty(simulations)
    loading, own = np.sqrt(rho), np.sqrt(1 - rho)
    for start in range(0, simulations, CHUNK):
        size = min(CHUNK, simulations - start)
        factor = rng.standard_normal((size, 1))
        shock = rng.standard_normal((size, len(p)))
        independent[start:start + size] = (shock < threshold) @ weights
        correlated[start:start + size] = (loading * factor + own * shock < threshold) @ weights
    return {"independent": independent, "correlated": correlated}


def correlated_loss_study(pd_, lgd, ead, rho: float = DEFAULT_RHO, simulations: int = DEFAULT_SIMULATIONS,
                          seed: int = SEED, bins: int = 40) -> dict:
    """Summaries and a shared-bin histogram of the two simulated loss distributions."""
    losses = simulate_losses(pd_, lgd, ead, rho, simulations, seed)
    weights = np.broadcast_to(np.asarray(lgd, float), np.shape(pd_)) * np.asarray(ead, float)
    upper = max(float(max(values.max() for values in losses.values())), 1e-9)
    edges = np.linspace(0, upper, bins + 1)
    counts = {name: np.histogram(values, edges)[0] for name, values in losses.items()}
    return {
        "rho": rho, "simulations": simulations, "seed": seed, "borrowers": int(len(weights)),
        "expected_loss": float(np.sum(np.asarray(pd_, float) * weights)),
        "independent": _summary(losses["independent"]),
        "correlated": _summary(losses["correlated"]),
        "histogram": [
            {"from": float(edges[i]), "to": float(edges[i + 1]),
             "independent": int(counts["independent"][i]) / simulations,
             "correlated": int(counts["correlated"][i]) / simulations}
            for i in range(bins)
        ],
        "dependence_note": DEPENDENCE_NOTE,
        "method": METHOD,
    }


def large_portfolio_tail(pd_, lgd, ead, rho: float, quantile: float = TAIL) -> float:
    """Loss at a quantile of the shared factor, ignoring borrower-level luck (closed form, mixed PDs allowed)."""
    if not 0 <= rho < 1 or not 0 < quantile < 1:
        raise ValueError("Use a correlation in [0, 1) and a quantile between 0 and 1.")
    p = np.asarray(pd_, float)
    weights = np.broadcast_to(np.asarray(lgd, float), p.shape) * np.asarray(ead, float)
    conditional = norm.cdf((norm.ppf(p) + np.sqrt(rho) * norm.ppf(quantile)) / np.sqrt(1 - rho))
    return float(np.sum(conditional * weights))


def correlation_references(pd_, lgd, ead) -> list[dict]:
    """99th-percentile loss for the same borrowers at the estimated and regulatory correlations."""
    study = correlation_study()
    choices = [
        ("Estimate, low end of 95% interval", study["low"]),
        ("Estimate from U.S. card charge-offs", study["rho"]),
        ("Basel IRB, credit cards", study["basel_rho"]),
        ("Estimate, high end of 95% interval", study["high"]),
    ]
    return [{"label": label, "rho": rho, "p99": large_portfolio_tail(pd_, lgd, ead, rho)} for label, rho in choices]


def vasicek_tail_loss_rate(pd_: float, lgd: float, rho: float, quantile: float = TAIL) -> float:
    """Large-portfolio loss rate at a quantile for identical borrowers (closed form, for checks)."""
    return lgd * float(norm.cdf((norm.ppf(pd_) + np.sqrt(rho) * norm.ppf(quantile)) / np.sqrt(1 - rho)))
