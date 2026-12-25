"""Reverse stress test: the shock and the year that use up the buffer."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from loss_measures import basel_capital  # noqa: E402
from research import loss_scenarios  # noqa: E402
from reverse_stress import breaking_odds, breaking_severity, conditional_loss, reverse_stress_study  # noqa: E402


class ReverseStressTests(unittest.TestCase):
    def test_breaking_odds_reproduce_the_target_on_the_stress_slider(self):
        rng = np.random.default_rng(2)
        scored = pd.DataFrame({"application_id": range(500), "probability_default": rng.uniform(0.01, 0.4, 500),
                               "ead": rng.uniform(1_000, 9_000, 500)})
        target = 2.5 * float(scored.probability_default @ (0.5 * scored.ead))
        odds = breaking_odds(scored.probability_default, 0.5, scored.ead, target)
        loss = loss_scenarios(scored, odds, 0.5, 1.0).scenario_expected_loss.sum()
        self.assertAlmostEqual(loss, target, delta=1e-6 * target)
        self.assertIsNone(breaking_odds(scored.probability_default, 0.5, scored.ead, 0.6 * scored.ead.sum()))
        self.assertEqual(breaking_odds(scored.probability_default, 0.5, scored.ead, 1.0), 1.0)

    def test_identical_borrowers_match_the_closed_form(self):
        pd_, lgd, rho, n = 0.05, 0.45, 0.10, 1_000
        target = 0.06 * n
        expected = (np.sqrt(1 - rho) * norm.ppf(target / (lgd * n)) - norm.ppf(pd_)) / np.sqrt(rho)
        found = breaking_severity(np.full(n, pd_), lgd, np.ones(n), rho, target)
        self.assertAlmostEqual(found, expected, places=6)
        self.assertAlmostEqual(conditional_loss(np.full(n, pd_), lgd, np.ones(n), rho, found), target, places=6)

    def test_basel_buffer_breaks_once_in_a_thousand_years_at_basel_correlation(self):
        # Expected loss plus Basel capital is, by construction, the loss in a 1-in-1,000 year at rho = 0.04.
        n, pd_, lgd = 2_000, 0.03, 0.6
        pds, ones, stage = np.full(n, pd_), np.ones(n), np.ones(n, dtype=int)
        held = pd_ * lgd * n + basel_capital(pds, lgd, ones, stage, "qrre", floors=False).sum()
        severity = breaking_severity(pds, lgd, ones, 0.04, held)
        self.assertAlmostEqual(severity, norm.ppf(0.999), places=6)

    def test_lower_correlation_makes_the_breaking_year_rarer(self):
        pds, ones = np.full(100, 0.05), np.ones(100)
        severities = [breaking_severity(pds, 0.5, ones, rho, 6.0) for rho in (0.02, 0.05, 0.1, 0.2)]
        self.assertEqual(severities, sorted(severities, reverse=True))
        self.assertIsNone(breaking_severity(pds, 0.5, ones, 0.01, 49.0))
        with self.assertRaises(ValueError):
            breaking_severity(pds, 0.5, ones, 0.0, 6.0)

    def test_study_on_a_small_portfolio(self):
        rng = np.random.default_rng(8)
        scored = pd.DataFrame({"probability_default": rng.uniform(0.02, 0.5, 400), "ead": rng.uniform(500, 20_000, 400),
                               "lgd": 0.45, "PAY_0": rng.choice(["0", "1", "3"], 400, p=[0.8, 0.15, 0.05])})
        spec = {"basel_class": "qrre", "months_past_due": "PAY_0"}
        study = reverse_stress_study(scored, spec, 0.5)
        self.assertAlmostEqual(study["buffer"]["total"], study["buffer"]["provision"] + study["buffer"]["capital"])
        self.assertGreater(study["breaking_odds"], 1)
        periods = [row["return_period_years"] for row in study["correlations"]]
        self.assertEqual(periods, sorted(periods, reverse=True))  # rows run from low to high correlation
        self.assertEqual(len(study["curve"]), 40)
        self.assertTrue(all(point["return_period_years"] is None or point["return_period_years"] <= 1_000_000
                            for point in study["curve"]))
        self.assertTrue(study["curve"][0]["beyond_max"])
        with self.assertRaises(ValueError):
            reverse_stress_study(scored, spec, 0.0)


if __name__ == "__main__":
    unittest.main()
