"""Loss sensitivity and paired, applicant-level probability comparisons."""
import io
import json
import zipfile
import numpy as np
import pandas as pd
from monitoring import feature_drift_table, score_drift_summary


ILLUSTRATIVE_DOWNTURN = {"odds": 1.5, "lgd": 0.50, "exposure": 1.0}
STRESS_METHOD = (
    "Expected loss is the sum of default probability × loss given default × exposure at default "
    "for the same borrowers. The baseline uses the fitted probabilities and the study's loss "
    "and exposure assumptions. The scenario multiplies default odds, sets loss given default, "
    "and scales exposure. The common shock illustrates conditional expected loss. Joint default "
    "probabilities and tail losses require a separate dependence model."
)
STRESS_SHARE_NOTE = (
    "Share of increases divides a segment's added loss by the sum of positive changes. "
    "Segment decreases offset the portfolio total and contribute zero to that share."
)
NO_STRESS_INCREASE = "No segment has a higher expected loss under these assumptions."


def loss_scenarios(scored, odds_multiplier=1., lgd=.45, exposure_multiplier=1.):
    if not np.isfinite([odds_multiplier,lgd,exposure_multiplier]).all() or odds_multiplier<=0 or not 0<=lgd<=1 or exposure_multiplier<0:
        raise ValueError('Use positive odds, non-negative exposure and LGD in [0,1].')
    p=scored.probability_default.to_numpy(float); exposure=scored.ead.to_numpy(float)
    if not np.isfinite(p).all() or ((p<0)|(p>1)).any() or not np.isfinite(exposure).all() or (exposure<0).any():
        raise ValueError('Invalid probability or exposure.')
    stressed=p*odds_multiplier/(1-p+p*odds_multiplier)
    return pd.DataFrame({'application_id':scored.application_id.to_numpy(),'baseline_pd':p,'scenario_pd':stressed,
                         'scenario_exposure':exposure*exposure_multiplier,'scenario_expected_loss':stressed*exposure*exposure_multiplier*lgd})


def stress_segment_summary(scored: pd.DataFrame, scenario: pd.DataFrame, group: str) -> pd.DataFrame:
    """Rank unchanged baseline segments by scenario minus baseline expected loss."""
    paired = scored[["application_id", group, "ead", "expected_loss"]].merge(
        scenario[["application_id", "scenario_expected_loss"]],
        on="application_id", how="outer", validate="one_to_one",
    )
    if paired.empty or not np.isfinite(paired[["ead", "expected_loss", "scenario_expected_loss"]].to_numpy(float)).all():
        raise ValueError("Baseline and scenario must cover the same applicants with finite loss and exposure.")
    paired[group] = paired[group].astype("string").fillna("Missing")
    segments = paired.groupby(group, as_index=False).agg(
        applicants=("application_id", "size"),
        exposure=("ead", "sum"),
        baseline_expected_loss=("expected_loss", "sum"),
        scenario_expected_loss=("scenario_expected_loss", "sum"),
    ).rename(columns={group: "segment"})
    segments["change"] = segments.scenario_expected_loss - segments.baseline_expected_loss
    total_exposure = segments.exposure.sum()
    segments["exposure_share"] = segments.exposure / total_exposure if total_exposure else 0.0
    increases = segments.change.clip(lower=0)
    positive_total = increases.sum()
    segments["share_of_increases"] = increases / positive_total if positive_total else np.nan
    return segments.sort_values(["change", "segment"], ascending=[False, True], ignore_index=True)


def compare_selections(result, draws=1000):
    if draws<100: raise ValueError('Use at least 100 bootstrap draws.')
    y=result['scored_data'].default.to_numpy()
    names=[result['best_model_name'],result['ranking_model_name']]
    a,b=[result['test_probabilities'][name] for name in names]
    delta=(a-y)**2-(b-y)**2
    rng=np.random.default_rng(result['seed'])
    boot=np.array([rng.choice(delta,len(delta),replace=True).mean() for _ in range(draws)])
    return {'probability_choice':names[0],'ranking_choice':names[1],'brier_difference':float(delta.mean()),
            'lower_95':float(np.quantile(boot,.025)),'upper_95':float(np.quantile(boot,.975)),
            'test_applicants':len(y),'note':'Negative favours probability choice. Conditional on fixed models; iid borrower resampling, not retraining uncertainty.'}


def result_bundle(result):
    stream=io.BytesIO(); rows=[]
    for split,metrics in [('validation',result['validation']),('test',result['models'])]:
        for name,values in metrics.items(): rows.append({'split':split,'model':name,**{k:v for k,v in values.items() if np.isscalar(v)}})
    predictions=pd.DataFrame(result['test_probabilities'])
    predictions.insert(0,'default',result['scored_data'].default.to_numpy())
    predictions.insert(0,'application_id',result['scored_data'].application_id.to_numpy())
    drift=feature_drift_table(result['reference_X'],result['scored_data'],result['spec']['numeric'],result['spec']['categorical'])
    score_drift=score_drift_summary(result['reference_scores'],result['scored_data'].probability_default)
    metadata={'seed':result['seed'],'data_sha256':result['data_sha256'],'dataset':result['spec'],
              'selection_rule':'validation log loss','lgd':float(result['scored_data'].lgd.iloc[0]),
              'comparison':compare_selections(result),'score_drift':score_drift}
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for name,frame in [('metrics',pd.DataFrame(rows)),('splits',result['split_manifest']),('test_predictions',predictions),
                           ('heldout_portfolio',result['scored_data']),('reliability',result['reliability']),('feature_drift',drift)]:
            z.writestr(name+'.csv',frame.to_csv(index=False))
        z.writestr('settings.json',json.dumps(metadata,indent=2))
    return stream.getvalue()
