"""Simulate 41-year charge-off histories with a known correlation to test the estimator and its interval.

Run: python scripts/check_correlation_coverage.py   (about three minutes)
"""
import sys
from pathlib import Path

import numpy as np
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from correlation_estimate import fit_correlation  # noqa: E402

YEARS, HISTORIES, PERSISTENCE, DEFAULT_RATE, SEED = 41, 500, 0.75, 0.055, 2026


def main() -> None:
    rng = np.random.default_rng(SEED)
    print("true rho | median estimate | interval covers | true value above interval | below")
    for rho in (0.025, 0.04, 0.10):
        fits = []
        for _ in range(HISTORIES):
            factor = np.empty(YEARS)
            factor[0] = rng.standard_normal()
            for year in range(1, YEARS):
                factor[year] = PERSISTENCE * factor[year - 1] + np.sqrt(1 - PERSISTENCE ** 2) * rng.standard_normal()
            rates = norm.cdf((norm.ppf(DEFAULT_RATE) - np.sqrt(rho) * factor) / np.sqrt(1 - rho))
            fits.append(fit_correlation(rates, lgd=1.0))
        low, high = (np.array([fit[key] for fit in fits]) for key in ("low", "high"))
        print(f"{rho:8.3f} | {np.median([fit['rho'] for fit in fits]):15.4f} | {np.mean((low <= rho) & (rho <= high)):15.1%} | "
              f"{np.mean(rho > high):25.1%} | {np.mean(rho < low):5.1%}")


if __name__ == "__main__":
    main()
