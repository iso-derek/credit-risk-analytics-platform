import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import io
import json
import zipfile
import unittest
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from data_sources import synthetic_dataset, public_credit_dataset, validate_dataset
from modelling import train_credit_models, split_applicants, applicant_sensitivity, probability_metrics
from research import loss_scenarios, compare_selections, result_bundle, stress_segment_summary

class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.df,cls.spec=synthetic_dataset(800,7)
        cls.parts=split_applicants(cls.df)
        cls.result=cls.fit(cls.df)
    @classmethod
    def fit(cls,df):
        return train_credit_models(df,cls.spec,models={'LR':LogisticRegression(max_iter=1500)},partitions=cls.parts)
    def test_test_labels_cannot_change_selection_or_predictions(self):
        changed=self.df.copy()
        changed.loc[self.parts['test'],'default']=1-changed.loc[self.parts['test'],'default']
        other=self.fit(changed)
        self.assertEqual(self.result['best_model_name'],other['best_model_name'])
        np.testing.assert_allclose(self.result['scored_data'].probability_default,other['scored_data'].probability_default)
        self.assertNotEqual(self.result['models'][self.result['best_model_name']]['log_loss'],other['models'][other['best_model_name']]['log_loss'])
    def test_splits_disjoint_and_predictions_only_holdout(self):
        all_rows=np.concatenate(list(self.parts.values()))
        self.assertEqual(len(np.unique(all_rows)),len(self.df))
        self.assertEqual(set(self.result['scored_data'].index),set(self.parts['test']))
        expected=set(self.df.iloc[self.parts['test']].application_id)
        self.assertEqual(set(self.result['scored_data'].application_id),expected)
        self.assertTrue(expected.isdisjoint(set(self.df.iloc[self.parts['train']].application_id)))
        self.assertTrue(expected.isdisjoint(set(self.df.iloc[self.parts['calibration']].application_id)))
        self.assertTrue(expected.isdisjoint(set(self.df.iloc[self.parts['validation']].application_id)))
    def test_overlapping_partitions_rejected(self):
        broken={k:v.copy() for k,v in self.parts.items()}
        broken['test'][0]=broken['train'][0]
        with self.assertRaisesRegex(ValueError,'overlap'): train_credit_models(self.df,self.spec,partitions=broken)
    def test_duplicate_applicants_rejected(self):
        df=self.df.copy(); df.loc[1,'application_id']=df.loc[0,'application_id']
        with self.assertRaisesRegex(ValueError,'unique'): self.fit(df)
    def test_scenario_math_and_boundaries(self):
        df=pd.DataFrame({'application_id':['a','b','c'],'probability_default':[0,.2,1.],'ead':[100,100,100]})
        scenario=loss_scenarios(df,2,.5,1)
        np.testing.assert_allclose(scenario.scenario_pd,[0,1/3,1])
        np.testing.assert_allclose(scenario.scenario_expected_loss,[0,50/3,50])
        with self.assertRaises(ValueError): loss_scenarios(df,lgd=1.1)
    def test_stress_attribution_pairs_borrowers_and_accounts_for_offsets(self):
        baseline = pd.DataFrame({
            "application_id": ["a", "b", "c"], "group": ["Retail", "Retail", None],
            "ead": [100., 100., 300.], "expected_loss": [10., 20., 30.],
        })
        scenario = pd.DataFrame({
            "application_id": ["c", "b", "a"], "scenario_expected_loss": [20., 25., 25.],
        })
        rows = stress_segment_summary(baseline, scenario, "group")
        self.assertEqual(rows.segment.tolist(), ["Retail", "Missing"])
        self.assertEqual(rows.change.tolist(), [20., -10.])
        self.assertEqual(rows.share_of_increases.tolist(), [1., 0.])
        self.assertEqual(rows.exposure_share.tolist(), [.4, .6])
        self.assertEqual(rows.change.sum(), 10.)
        with self.assertRaisesRegex(ValueError, "same applicants"):
            stress_segment_summary(baseline, scenario.iloc[:2], "group")
    def test_public_schema_keeps_currency_and_exposure_proxy(self):
        raw=pd.DataFrame({f'X{i}':np.ones(200)*100 for i in range(1,24)})
        raw['ID']=np.arange(200);raw['Y']=np.tile([0,1],100);raw.loc[0,'X12']=-5
        df,spec=public_credit_dataset(raw)
        self.assertEqual(spec['currency'],'TWD');self.assertEqual(df.exposure_proxy.iloc[0],0)
        self.assertNotIn('SEX',spec['numeric']+spec['categorical'])
    def test_model_sensitivity_and_research_exports(self):
        result=applicant_sensitivity(self.result,self.result['scored_data'].iloc[0])
        self.assertTrue(np.isfinite(result.pd_change).all())
        z=zipfile.ZipFile(io.BytesIO(result_bundle(self.result)))
        settings=json.loads(z.read('settings.json'))
        self.assertEqual(settings['data_sha256'],self.result['data_sha256'])
        self.assertIn('splits.csv',z.namelist())
        self.assertIn('feature_drift.csv',z.namelist())
        self.assertIn('score_drift',settings)
        self.assertEqual(compare_selections(self.result,100),compare_selections(self.result,100))
    def test_reliability_counts_cover_holdout(self):
        self.assertEqual(self.result['reliability'].applicants.sum(),len(self.result['scored_data']))

class LossErrorTests(unittest.TestCase):
    def test_expected_loss_error_is_relative_to_observed_loss(self):
        # Observed loss 0.45*(100+300)=180; predicted 0.45*(0.5*100+0.2*200+0.5*300)=108; error -40%.
        metrics=probability_metrics([1,0,1,0],[.5,.2,.5,.2],[100,200,300,0])
        self.assertAlmostEqual(metrics['loss_proxy_error'],-72)
        self.assertAlmostEqual(metrics['loss_proxy_error_share'],-.4)
        # Scaling exposures (e.g. TWD vs USD) must not change the share shown as a percent.
        scaled=probability_metrics([1,0,1,0],[.5,.2,.5,.2],[1e6,2e6,3e6,0])
        self.assertAlmostEqual(scaled['loss_proxy_error_share'],-.4)
        self.assertTrue(np.isnan(probability_metrics([0,1],[.1,.2],[100,0])['loss_proxy_error_share']))

class AppTests(unittest.TestCase):
    def test_dashboard_and_scenario_controls(self):
        from streamlit.testing.v1 import AppTest
        app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/'app.py')).run(timeout=60)
        self.assertFalse(app.exception)
        self.assertTrue(any('Predictor drift' in dataframe.proto.alt for dataframe in app.dataframe))
        self.assertEqual(app.selectbox(key='portfolio_segment').value,'credit_score_band')
        app.selectbox(key='portfolio_segment').select('loan_purpose').run(timeout=60)
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key='audit_group').value,'employment_status')
        app.toggle(key='audit_intersection_enabled').set_value(True).run(timeout=60)
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key='audit_second_group').value,'home_ownership')
        app.slider(key='audit_threshold').set_value(.30).run(timeout=60)
        self.assertFalse(app.exception)
        app.slider(key='scenario_odds').set_value(2.).run(timeout=60)
        self.assertFalse(app.exception)
        metrics_table=next(frame.value for frame in app.dataframe if frame.proto.alt=='Final-test metrics for each fitted probability model')
        self.assertNotIn('loss_proxy_error',metrics_table.columns)
        self.assertTrue(metrics_table['loss_proxy_error_share'].abs().lt(1).all())

    def test_housing_stress_updates_payment_and_ltv(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=60)
        self.assertFalse(app.exception)
        metrics = {metric.label: metric.value for metric in app.metric}
        self.assertEqual(metrics["Monthly principal & interest after reset"], "$2,160.66")
        self.assertEqual(metrics["Loan-to-value after price decline"], "106.7%")
        self.assertTrue(any("exceeds the stressed home value" in warning.value for warning in app.warning))

        app.number_input(key="housing_reset_rate_pct").set_value(4.0)
        app.number_input(key="housing_price_decline_pct").set_value(20.0)
        app.run(timeout=60)
        self.assertFalse(app.exception)
        metrics = {metric.label: metric.value for metric in app.metric}
        self.assertEqual(metrics["Monthly principal & interest after reset"], "$1,689.08")
        self.assertEqual(metrics["Loan-to-value after price decline"], "100.0%")
        self.assertFalse(any("exceeds the stressed home value" in warning.value for warning in app.warning))

    def test_portfolio_stress_shows_ranked_segments_and_neutral_baseline(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=60)
        self.assertFalse(app.exception)
        self.assertEqual(app.slider(key="scenario_odds").value, 1.5)
        self.assertEqual(app.slider(key="scenario_lgd").value, .50)
        app.selectbox(key="scenario_segment").select("loan_purpose").run(timeout=60)
        self.assertFalse(app.exception)
        table = next(item.value for item in app.dataframe if "ranked by loss change" in item.proto.alt)
        self.assertTrue(table.change.is_monotonic_decreasing)
        self.assertGreater(table.change.iloc[0], 0)
        app.slider(key="scenario_odds").set_value(1.)
        app.slider(key="scenario_lgd").set_value(.45)
        app.run(timeout=60)
        self.assertFalse(app.exception)
        table = next(item.value for item in app.dataframe if "ranked by loss change" in item.proto.alt)
        self.assertTrue(table.change.eq(0).all())

    def test_three_loss_numbers_in_streamlit(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=120)
        self.assertFalse(app.exception)
        measures = next(item.value for item in app.dataframe if "Basel IRB capital and economic capital" in item.proto.alt)
        self.assertEqual(measures.label.tolist(), ["IFRS 9 provision", "Basel IRB capital", "Economic capital"])
        self.assertTrue((measures.value > 0).all())

    def test_reverse_stress_in_streamlit(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=120)
        self.assertFalse(app.exception)
        table = next(item.value for item in app.dataframe if "use up the buffer at each correlation" in item.proto.alt)
        self.assertEqual(len(table), 4)
        self.assertTrue(table.severity.dropna().is_monotonic_decreasing)

    def test_correlated_losses_widen_the_tail_in_streamlit(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py")).run(timeout=120)
        self.assertFalse(app.exception)
        self.assertEqual(app.slider(key="correlation_rho").value, .025)
        references = next(item.value for item in app.dataframe if "Basel correlations" in item.proto.alt)
        self.assertTrue(references.p99.is_monotonic_increasing)
        summary = next(item.value for item in app.dataframe if "independent and correlated" in item.proto.alt)
        self.assertEqual(len(summary), 2)
        gaps = summary.iloc[:, 3].tolist()
        self.assertGreater(gaps[1], gaps[0])
        app.slider(key="correlation_rho").set_value(0.).run(timeout=120)
        self.assertFalse(app.exception)
        summary = next(item.value for item in app.dataframe if "independent and correlated" in item.proto.alt)
        self.assertEqual(summary.iloc[0, 1:].tolist(), summary.iloc[1, 1:].tolist())

if __name__=='__main__': unittest.main()
