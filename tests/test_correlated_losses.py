"""Correlated-default loss simulation: same expected loss, wider tail."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from correlated_losses import correlated_loss_study, simulate_losses, vasicek_tail_loss_rate  # noqa: E402


class CorrelatedLossTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(7)
        cls.pd = rng.uniform(0.01, 0.4, 800)
        cls.ead = rng.uniform(1_000, 50_000, 800)
        cls.study = correlated_loss_study(cls.pd, 0.5, cls.ead, rho=0.15, simulations=20_000)

    def test_expected_loss_is_unchanged_by_dependence(self):
        expected = float(np.sum(self.pd * 0.5 * self.ead))
        self.assertAlmostEqual(self.study["expected_loss"], expected, places=6)
        for case in ("independent", "correlated"):
            summary = self.study[case]
            self.assertLess(abs(summary["mean"] - expected), 4 * summary["mean_standard_error"], case)

    def test_correlation_widens_the_tail(self):
        independent, correlated = self.study["independent"], self.study["correlated"]
        self.assertGreater(correlated["p99"], independent["p99"])
        self.assertGreater(correlated["p99_minus_mean"], 2 * independent["p99_minus_mean"])
        self.assertAlmostEqual(correlated["p99_minus_mean"], correlated["p99"] - correlated["mean"])

    def test_zero_correlation_reproduces_independent_case_with_same_draws(self):
        losses = simulate_losses(self.pd, 0.5, self.ead, rho=0.0, simulations=2_000)
        np.testing.assert_array_equal(losses["independent"], losses["correlated"])

    def test_seed_makes_runs_reproducible_and_histogram_sums_to_one(self):
        again = correlated_loss_study(self.pd, 0.5, self.ead, rho=0.15, simulations=20_000)
        self.assertEqual(again["correlated"], self.study["correlated"])
        for case in ("independent", "correlated"):
            self.assertAlmostEqual(sum(bin_[case] for bin_ in self.study["histogram"]), 1.0)

    def test_large_homogeneous_portfolio_matches_vasicek_tail(self):
        borrowers = 5_000
        study = correlated_loss_study(np.full(borrowers, 0.05), 0.45, np.ones(borrowers), rho=0.10, simulations=20_000)
        analytic = vasicek_tail_loss_rate(0.05, 0.45, 0.10)
        self.assertAlmostEqual(study["correlated"]["p99"] / borrowers, analytic, delta=0.05 * analytic)

    def test_certain_and_impossible_defaults_and_invalid_inputs(self):
        losses = simulate_losses(np.array([0.0, 1.0]), 1.0, np.array([10.0, 20.0]), rho=0.3, simulations=1_000)
        self.assertTrue((losses["correlated"] == 20).all() and (losses["independent"] == 20).all())
        for kwargs in ({"rho": 1.0}, {"rho": -0.1}, {"simulations": 10}):
            with self.assertRaises(ValueError):
                simulate_losses(self.pd, 0.5, self.ead, **kwargs)
        with self.assertRaises(ValueError):
            simulate_losses(np.array([1.2]), 0.5, np.array([1.0]), simulations=1_000)


if __name__ == "__main__":
    unittest.main()
