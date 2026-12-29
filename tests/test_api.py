"""Contract tests for the JSON API behind the React web app (synthetic data only)."""
import unittest

import pandas as pd

from fastapi.testclient import TestClient

from api.main import app


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def get(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_meta_describes_every_model_input_in_plain_english(self):
        meta = self.get("/api/meta")
        self.assertTrue(meta["synthetic"])
        self.assertEqual(meta["currency"], "USD")
        self.assertEqual([band["letter"] for band in meta["bands"]], list("ABCDE"))
        for field in meta["fields"]:
            self.assertNotIn("_", field["label"], field)

    def test_overview_totals_match_bands(self):
        overview = self.get("/api/overview")
        kpis = overview["kpis"]
        self.assertEqual(sum(band["applicants"] for band in overview["bands"]), kpis["applicants"])
        self.assertAlmostEqual(sum(band["expected_loss"] for band in overview["bands"]), kpis["expected_loss"], places=4)
        histogram_total = sum(row[letter] for row in overview["histogram"] for letter in "ABCDE")
        self.assertEqual(histogram_total, kpis["applicants"])

    def test_segments_reject_unknown_fields(self):
        self.assertEqual(self.client.get("/api/segments?by=application_id").status_code, 400)
        rows = self.get("/api/segments?by=loan_purpose")["rows"]
        self.assertAlmostEqual(sum(row["expected_loss_share"] for row in rows), 1.0, places=9)

    def test_applicant_list_filters_sorts_and_pages(self):
        page = self.get("/api/applicants?band=E&sort=risk&limit=5")
        risks = [row["probability_default"] for row in page["rows"]]
        self.assertEqual(risks, sorted(risks, reverse=True))
        self.assertTrue(all(row["credit_score_band"].startswith("E") for row in page["rows"]))
        self.assertLessEqual(len(page["rows"]), 5)

    def test_applicant_profile_has_readable_drivers(self):
        first = self.get("/api/applicants?limit=1")["rows"][0]["application_id"]
        profile = self.get(f"/api/applicants/{first}")
        self.assertGreater(len(profile["drivers"]), 0)
        for driver in profile["drivers"]:
            self.assertNotIn("_", driver["label"])
        self.assertEqual(self.client.get("/api/applicants/NOT-AN-ID").status_code, 404)

    def test_neutral_scenario_matches_baseline_and_stress_raises_loss(self):
        neutral = self.get("/api/scenario?odds=1&lgd=0.45&exposure=1")
        self.assertAlmostEqual(neutral["change"], 0.0, places=6)
        stressed = self.get("/api/scenario?odds=2&lgd=0.6&exposure=1.1")
        self.assertGreater(stressed["change"], 0)
        self.assertEqual(self.client.get("/api/scenario?odds=0").status_code, 422)

    def test_stress_attribution_reconciles_to_the_same_portfolio(self):
        stress = self.get("/api/scenario?by=loan_purpose&odds=1.5&lgd=0.5&exposure=1")
        attribution = stress["attribution"]
        rows = attribution["rows"]
        self.assertEqual(attribution["by"], "loan_purpose")
        self.assertEqual(stress["assumptions"], self.get("/api/meta")["illustrative_downturn"])
        changes = [row["change"] for row in rows]
        self.assertEqual(changes, sorted(changes, reverse=True))
        self.assertGreater(changes[0], 0)
        for basis in ("baseline", "scenario"):
            self.assertAlmostEqual(sum(row[f"{basis}_expected_loss"] for row in rows),
                                   stress[basis]["expected_loss"], places=4)
        self.assertAlmostEqual(sum(changes), stress["change"], places=4)
        self.assertAlmostEqual(sum(row["exposure_share"] for row in rows), 1.0)
        self.assertAlmostEqual(sum(row["share_of_increases"] for row in rows), 1.0)
        self.assertEqual(self.client.get("/api/scenario?by=application_id").status_code, 400)

        neutral = self.get("/api/scenario")["attribution"]["rows"]
        self.assertTrue(all(row["change"] == 0 and row["share_of_increases"] is None for row in neutral))

    def test_only_the_taiwan_data_carries_period_context(self):
        import numpy as np
        from data_sources import public_credit_dataset  # noqa: E402

        self.assertIsNone(self.get("/api/meta")["period"])  # synthetic data has no historical period
        rng = np.random.default_rng(0)
        raw = pd.DataFrame({f"X{i}": rng.integers(0, 3, 300) for i in range(1, 24)})
        raw.insert(0, "ID", range(1, 301))
        raw["Y"] = np.r_[np.ones(60, int), np.zeros(240, int)]
        _, spec = public_credit_dataset(raw)
        self.assertIn("April to September 2005", spec["period_context"])
        self.assertIn("CRE36.82", spec["period_implication"])
        self.assertTrue(spec["context_source_url"].startswith("https://www.bis.org/"))

    def test_loss_measures_start_from_the_scenario_expected_loss(self):
        query = "odds=1.5&lgd=0.5&exposure=1"
        stress = self.get(f"/api/scenario?{query}")
        result = self.get(f"/api/loss-measures?{query}")
        self.assertEqual([row["key"] for row in result["measures"]], ["ifrs9", "basel", "economic"])
        self.assertAlmostEqual(result["provision_bridge"][0]["total"], stress["scenario"]["expected_loss"], places=4)
        self.assertFalse(result["has_arrears"])  # the synthetic data has no days-past-due field
        self.assertEqual(result["basel_class"], "other retail")
        self.assertTrue(all(row["value"] > 0 for row in result["measures"]))
        self.assertEqual(self.client.get("/api/loss-measures?lgd=2").status_code, 422)

    def test_reverse_stress_breaking_odds_match_the_scenario_endpoint(self):
        result = self.get("/api/reverse-stress?lgd=0.5")
        self.assertAlmostEqual(result["buffer"]["total"], result["buffer"]["provision"] + result["buffer"]["capital"])
        odds = result["breaking_odds"]
        stressed = self.get(f"/api/scenario?odds={odds}&lgd=0.5&exposure=1")
        self.assertAlmostEqual(stressed["scenario"]["expected_loss"], result["buffer"]["total"], delta=1e-6 * result["buffer"]["total"])
        self.assertEqual(len(result["correlations"]), 4)
        self.assertEqual(self.client.get("/api/reverse-stress?lgd=0").status_code, 422)

    def test_correlated_losses_share_expected_loss_with_the_stress_scenario(self):
        query = "odds=1.5&lgd=0.5&exposure=1"
        stress = self.get(f"/api/scenario?{query}")
        result = self.get(f"/api/correlated-losses?{query}&rho=0.1&simulations=5000")
        self.assertAlmostEqual(result["expected_loss"], stress["scenario"]["expected_loss"], places=4)
        self.assertEqual(result["assumptions"], {"odds": 1.5, "lgd": 0.5, "exposure": 1.0})
        self.assertGreater(result["correlated"]["p99_minus_mean"], result["independent"]["p99_minus_mean"])
        for case in ("independent", "correlated"):
            self.assertLess(abs(result[case]["mean"] - result["expected_loss"]), 4 * result[case]["mean_standard_error"])
        self.assertIn("U.S. credit-card charge-offs", result["dependence_note"])
        tails = [row["p99"] for row in result["references"]]
        self.assertEqual(tails, sorted(tails))
        self.assertEqual(self.get(f"/api/correlated-losses?{query}&simulations=1000")["rho"], 0.025)
        estimate = self.get("/api/correlation-estimate")
        self.assertTrue(estimate["low"] < estimate["basel_rho"] < estimate["high"])
        self.assertEqual(estimate["rho"], result["references"][1]["rho"])
        self.assertEqual(self.client.get("/api/correlated-losses?rho=0.9").status_code, 422)
        self.assertEqual(self.client.get("/api/correlated-losses?simulations=10").status_code, 422)

    def test_housing_stress_rate_reset_and_negative_equity(self):
        result = self.get("/api/housing-stress")
        self.assertAlmostEqual(result["before"]["monthly_payment"], 1689.08, places=2)
        self.assertAlmostEqual(result["after"]["monthly_payment"], 2160.66, places=2)
        self.assertEqual(result["change"]["monthly_payment"], 471.58)
        self.assertAlmostEqual(result["before"]["ltv"], 0.80)
        self.assertAlmostEqual(result["after"]["ltv"], 320_000 / 300_000)
        self.assertEqual(result["after"]["home_value"], 300_000)
        self.assertEqual(result["after"]["equity"], -20_000)
        self.assertEqual(len(result["inputs"]), 6)

    def test_housing_shocks_are_independent_and_zero_rate_amortizes(self):
        rate_only = self.get("/api/housing-stress?reset_rate_pct=0&price_decline_pct=0")
        self.assertEqual(rate_only["after"]["monthly_payment"], 1066.67)
        self.assertEqual(rate_only["change"]["ltv"], 0)

        price_only = self.get("/api/housing-stress?reset_rate_pct=4&price_decline_pct=20")
        self.assertEqual(price_only["change"]["monthly_payment"], 0)
        self.assertEqual(price_only["after"]["ltv"], 1)
        self.assertEqual(price_only["after"]["equity"], 0)

    def test_housing_stress_validates_term_rates_and_collateral(self):
        for query in ("remaining_months=0", "remaining_months=12.5", "reset_rate_pct=inf",
                      "current_rate_pct=-1", "home_value=0", "price_decline_pct=100"):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(f"/api/housing-stress?{query}").status_code, 422)

    def test_models_drift_and_fairness_respond(self):
        models = self.get("/api/models")
        self.assertEqual(sum(model["selected"] for model in models["models"]), 1)
        error = next(metric for metric in models["metrics"] if metric["label"] == "Expected-loss error")
        self.assertEqual((error["key"], error["kind"], error["better"]), ("loss_proxy_error_share", "signed_percent", "zero"))
        self.assertTrue(all(abs(model["loss_proxy_error_share"]) < 1 for model in models["models"]))
        drift = self.get("/api/drift")
        self.assertIn("psi", drift["score"])
        fairness = self.get("/api/fairness?group=employment_status&second=home_ownership")
        self.assertTrue(fairness["rows"])
        self.assertEqual(self.client.get("/api/fairness?group=application_id").status_code, 400)

    def test_downloads(self):
        response = self.client.get("/api/downloads/scenario?odds=1.5")
        self.assertEqual(response.status_code, 200)
        self.assertIn("scenario_expected_loss", response.text.splitlines()[0])


if __name__ == "__main__":
    unittest.main()
