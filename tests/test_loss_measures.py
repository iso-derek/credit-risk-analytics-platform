"""IFRS 9 provision, Basel IRB capital and economic capital for one portfolio."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from correlated_losses import simulate_losses, vasicek_tail_loss_rate  # noqa: E402
from loss_measures import (assign_stages, basel_capital, economic_capital, expected_credit_loss,  # noqa: E402
                           loss_measures_study)

# Basel Framework CRE99, Table 1: illustrative risk weights (%) by PD for the two retail classes used here.
CRE99 = {
    0.0005: {("other", 0.45): 6.63, ("other", 0.85): 12.52, ("qrre", 0.50): 1.68, ("qrre", 0.85): 2.86},
    0.01: {("other", 0.45): 45.77, ("other", 0.85): 86.46, ("qrre", 0.50): 19.14, ("qrre", 0.85): 32.53},
    0.05: {("other", 0.45): 66.42, ("other", 0.85): 125.45, ("qrre", 0.50): 60.83, ("qrre", 0.85): 103.41},
    0.20: {("other", 0.45): 100.28, ("other", 0.85): 189.41, ("qrre", 0.50): 131.09, ("qrre", 0.85): 222.86},
}


class BaselTests(unittest.TestCase):
    def test_reproduces_the_published_risk_weights(self):
        for pd_, cases in CRE99.items():
            for (basel_class, lgd), weight in cases.items():
                capital = basel_capital([pd_], lgd, [1.0], np.array([1]), basel_class, floors=False)[0]
                self.assertAlmostEqual(1250 * capital, weight, delta=0.01, msg=(pd_, basel_class, lgd))

    def test_floors_and_defaulted_loans(self):
        stage = np.array([1, 1, 3])
        floored = basel_capital([0.0001, 0.05, 0.9], 0.40, [1.0, 1.0, 1.0], stage, "qrre")
        self.assertAlmostEqual(floored[0], basel_capital([0.001], 0.50, [1.0], stage[:1], "qrre", floors=False)[0])
        self.assertAlmostEqual(floored[1], basel_capital([0.05], 0.50, [1.0], stage[:1], "qrre", floors=False)[0])
        self.assertEqual(floored[2], 0.0)


class ProvisionTests(unittest.TestCase):
    def test_stage_rules(self):
        frame = pd.DataFrame({"late": ["-2", "-1", "0", "1", "2", "3", "8"]})
        np.testing.assert_array_equal(assign_stages(frame, {"months_past_due": "late"}), [1, 1, 1, 2, 2, 3, 3])
        np.testing.assert_array_equal(assign_stages(frame, {"months_past_due": "late"}, 2), [1, 1, 1, 1, 2, 3, 3])
        np.testing.assert_array_equal(assign_stages(frame, {}), np.ones(7))

    def test_hand_calculation(self):
        loss = expected_credit_loss([0.2, 0.2, 0.2], 0.5, [100.0, 100.0, 100.0], np.array([1, 2, 3]),
                                    life_years=2, discount_rate=0.10)
        self.assertAlmostEqual(loss[0], 0.2 * 50 / 1.1 ** 0.5)
        self.assertAlmostEqual(loss[1], 0.2 * 50 / 1.1 ** 0.5 + 0.8 * 0.2 * 50 / 1.1 ** 1.5)
        self.assertAlmostEqual(loss[2], 50.0)
        one_year = expected_credit_loss([0.2], 0.5, [100.0], np.array([2]), life_years=1, discount_rate=0.10)
        self.assertAlmostEqual(one_year[0], loss[0])
        with self.assertRaises(ValueError):
            expected_credit_loss([1.2], 0.5, [1.0], np.array([1]))


class EconomicCapitalTests(unittest.TestCase):
    def test_matches_simulation(self):
        rng = np.random.default_rng(11)
        pds, eads = rng.uniform(0.01, 0.3, 1_500), rng.uniform(1_000, 9_000, 1_500)
        stage = np.ones(1_500, dtype=int)
        result = economic_capital(pds, 0.5, eads, stage, rho=0.05, confidence=0.99)
        losses = simulate_losses(pds, 0.5, eads, rho=0.05, simulations=50_000)["correlated"]
        simulated = np.quantile(losses, 0.99) - losses.mean()
        self.assertAlmostEqual(result["capital"], simulated, delta=0.03 * simulated)

    def test_large_identical_portfolio_matches_the_closed_form_and_exceeds_it_when_small(self):
        stage = np.ones(20_000, dtype=int)
        large = economic_capital(np.full(20_000, 0.05), 0.45, np.ones(20_000), stage, rho=0.10)
        closed_form = 20_000 * (vasicek_tail_loss_rate(0.05, 0.45, 0.10, 0.999) - 0.05 * 0.45)
        self.assertAlmostEqual(large["capital"], closed_form, delta=0.02 * closed_form)
        small = economic_capital(np.full(200, 0.05), 0.45, np.ones(200), np.ones(200, dtype=int), rho=0.10)
        self.assertGreater(small["capital"] / 200, closed_form / 20_000)

    def test_defaulted_loans_add_no_uncertainty(self):
        with_defaulted = economic_capital([0.1, 0.9], 0.5, [100.0, 1e6], np.array([1, 3]), rho=0.1)
        alone = economic_capital([0.1], 0.5, [100.0], np.array([1]), rho=0.1)
        self.assertAlmostEqual(with_defaulted["capital"], alone["capital"])


class StudyTests(unittest.TestCase):
    @staticmethod
    def portfolio(arrears=True, borrowers=600):
        rng = np.random.default_rng(4)
        late = rng.choice(["-1", "0", "1", "2", "3"], borrowers, p=[0.2, 0.5, 0.15, 0.1, 0.05])
        scored = pd.DataFrame({"PAY_0": late})
        scenario = pd.DataFrame({"scenario_pd": rng.uniform(0.02, 0.6, borrowers),
                                 "scenario_exposure": rng.uniform(1_000, 50_000, borrowers)})
        spec = {"basel_class": "qrre", "months_past_due": "PAY_0" if arrears else None, "pd_months": 1}
        return scored, scenario, spec

    def test_bridges_add_up_to_each_measure(self):
        scored, scenario, spec = self.portfolio()
        study = loss_measures_study(scored, scenario, 0.5, spec)
        values = {row["key"]: row["value"] for row in study["measures"]}
        for bridge, start, end in (("provision_bridge", None, "ifrs9"), ("capital_bridge", "basel", "economic")):
            rows = study[bridge]
            self.assertAlmostEqual(rows[-1]["total"], values[end])
            if start:
                self.assertAlmostEqual(rows[0]["total"], values[start])
            self.assertAlmostEqual(rows[0]["total"] + sum(row["change"] for row in rows[1:]), rows[-1]["total"])
        self.assertAlmostEqual(sum(row["provision"] for row in study["stages"]), values["ifrs9"])
        self.assertEqual(sum(row["borrowers"] for row in study["stages"]), len(scored))
        self.assertAlmostEqual(study["risk_weighted_assets"], 12.5 * values["basel"])
        self.assertEqual(study["sensitivity"][0]["ifrs9"], values["ifrs9"])
        self.assertIn("One-month default risk repeated for 12 months", [row["label"] for row in study["sensitivity"]])

    def test_without_arrears_every_loan_is_stage_one(self):
        scored, scenario, spec = self.portfolio(arrears=False)
        study = loss_measures_study(scored, scenario, 0.5, spec)
        self.assertFalse(study["has_arrears"])
        self.assertEqual(study["stages"][0]["borrowers"], len(scored))
        self.assertEqual(len(study["provision_bridge"]), 2)


if __name__ == "__main__":
    unittest.main()
