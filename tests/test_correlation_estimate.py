"""Default correlation estimated from U.S. credit-card charge-off history."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from correlated_losses import (DEFAULT_RHO, correlation_references, large_portfolio_tail, simulate_losses,  # noqa: E402
                               vasicek_tail_loss_rate)
from correlation_estimate import annual_rates, correlation_study, fit_correlation, moment_correlation  # noqa: E402


def simulated_rates(rho, persistence, years, pd_=0.05, seed=3):
    rng = np.random.default_rng(seed)
    factor = np.empty(years)
    factor[0] = rng.standard_normal()
    for year in range(1, years):
        factor[year] = persistence * factor[year - 1] + np.sqrt(1 - persistence ** 2) * rng.standard_normal()
    return norm.cdf((norm.ppf(pd_) - np.sqrt(rho) * factor) / np.sqrt(1 - rho))


class EstimatorTests(unittest.TestCase):
    def test_recovers_a_known_correlation_and_persistence_from_a_long_history(self):
        for rho in (0.025, 0.10):
            fit = fit_correlation(simulated_rates(rho, 0.6, 4_000), lgd=1.0)
            self.assertAlmostEqual(fit["rho"], rho, delta=0.1 * rho)
            self.assertAlmostEqual(fit["persistence"], 0.6, delta=0.05)
            self.assertTrue(fit["low"] < rho < fit["high"])

    def test_closed_form_matches_hand_calculation(self):
        # Probits of +/-0.5 have variance 0.25, so rho = 0.25 / 1.25 = 0.2.
        self.assertAlmostEqual(moment_correlation(norm.cdf([-0.5, 0.5] * 10), lgd=1.0), 0.2)

    def test_persistence_widens_the_interval(self):
        calm = fit_correlation(simulated_rates(0.04, 0.0, 60), lgd=1.0)
        sticky = fit_correlation(simulated_rates(0.04, 0.85, 60), lgd=1.0)
        self.assertGreater(sticky["high"] / sticky["rho"], calm["high"] / calm["rho"])

    def test_invalid_inputs_are_rejected(self):
        rates = simulated_rates(0.04, 0.5, 40)
        for bad in (dict(lgd=0.0), dict(lgd=1.2), dict(lgd=0.001)):
            with self.assertRaises(ValueError):
                fit_correlation(rates, **bad)
        with self.assertRaises(ValueError):
            fit_correlation(rates[:10], lgd=1.0)


class ChargeOffDataTests(unittest.TestCase):
    def test_only_complete_calendar_years_are_used(self):
        rates = annual_rates()
        self.assertEqual(rates.index[0], 1985)
        self.assertTrue(rates.between(0.01, 0.12).all())
        self.assertEqual(rates.idxmax(), 2009)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rates.csv"
            rows = [f"{year}-{month:02d}-01,{4 + month / 10}" for year in range(1990, 2012) for month in (1, 4, 7, 10)]
            path.write_text("quarter_start,charge_off_rate_percent\n" + "\n".join(rows[:-1]) + "\n", encoding="utf-8")
            partial = annual_rates(path)
        self.assertEqual(partial.index[-1], 2010)
        self.assertAlmostEqual(partial.loc[1990], 0.0455)

    def test_study_reports_the_estimate_its_interval_and_its_sensitivity(self):
        study = correlation_study()
        self.assertTrue(0 < study["low"] < study["rho"] < study["high"] < 0.2)
        self.assertEqual(study["years"], len(study["annual"]))
        by_lgd = [row["rho"] for row in study["lgd_sensitivity"]]
        self.assertEqual(by_lgd, sorted(by_lgd, reverse=True))
        self.assertLess(study["crisis"]["excluded"], study["crisis"]["all_years"])
        self.assertEqual(min(study["annual"], key=lambda row: row["factor"])["year"], 2009)

    def test_app_default_is_the_rounded_estimate(self):
        self.assertAlmostEqual(DEFAULT_RHO, round(correlation_study()["rho"] / 0.005) * 0.005)


class LargePortfolioTailTests(unittest.TestCase):
    def test_matches_the_single_pd_formula_and_the_simulation(self):
        self.assertAlmostEqual(large_portfolio_tail(np.full(10, 0.05), 0.45, np.ones(10), 0.1) / 10,
                               vasicek_tail_loss_rate(0.05, 0.45, 0.1))
        rng = np.random.default_rng(5)
        pds, eads = rng.uniform(0.01, 0.4, 3_000), rng.uniform(1_000, 5_000, 3_000)
        simulated = np.quantile(simulate_losses(pds, 0.5, eads, 0.04)["correlated"], 0.99)
        self.assertAlmostEqual(large_portfolio_tail(pds, 0.5, eads, 0.04), simulated, delta=0.03 * simulated)

    def test_references_rise_with_correlation(self):
        rows = correlation_references(np.full(100, 0.05), 0.5, np.ones(100))
        self.assertEqual([row["p99"] for row in rows], sorted(row["p99"] for row in rows))
        self.assertEqual(rows[2]["rho"], 0.04)


if __name__ == "__main__":
    unittest.main()
