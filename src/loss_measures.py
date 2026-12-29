"""Three loss numbers for one portfolio: IFRS 9 provision, Basel IRB capital and economic capital.

They answer different questions about the same borrowers:

* IFRS 9 expected credit loss: what should be set aside now for losses we expect?
* Basel IRB capital: what does the regulatory formula require for unexpected losses?
* Economic capital: what does our own one-factor model say about unexpected losses?

Rules used (checked against the source texts):

* IFRS 9 5.5.11: credit risk is presumed to have risen significantly beyond 30 days past due (stage 2).
  B5.5.37: default is presumed no later than 90 days past due (stage 3). B5.5.44: losses are discounted at the
  effective interest rate.
* Basel Framework CRE31.15-31.16 (retail risk weights), CRE31.3 (defaulted exposures), CRE32.58 (PD and LGD
  floors). Tests reproduce the published risk weights in CRE99.

This is a teaching comparison, not a regulatory or accounting calculation.
"""
import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.stats import norm

from correlated_losses import DEFAULT_RHO
from correlation_estimate import BASEL_QRRE_RHO, correlation_study

CONFIDENCE = 0.999
STAGE_2_LIFE_YEARS = 3
DISCOUNT_RATE = 0.15
STAGE_2_MONTHS, STAGE_3_MONTHS = 1, 3
BASEL_CLASSES = {
    "qrre": {"label": "qualifying revolving retail (credit cards)", "pd_floor": 0.001, "lgd_floor": 0.50},
    "other": {"label": "other retail", "pd_floor": 0.0005, "lgd_floor": 0.30},
}
MEASURES = [
    ("ifrs9", "IFRS 9 provision", "What should we set aside now for losses we expect?"),
    ("basel", "Basel IRB capital", "What does the regulatory formula require for unexpected losses?"),
    ("economic", "Economic capital", "What does our own model say about unexpected losses?"),
]


def assign_stages(scored: pd.DataFrame, spec: dict, stage_2_months: int = STAGE_2_MONTHS) -> np.ndarray:
    """IFRS 9 stage per borrower from months past due; everyone is stage 1 when arrears are not recorded."""
    field = spec.get("months_past_due")
    if field is None:
        return np.ones(len(scored), dtype=int)
    months = pd.to_numeric(scored[field], errors="coerce").fillna(0).to_numpy()
    return np.select([months >= STAGE_3_MONTHS, months >= stage_2_months], [3, 2], default=1)


def _validate(pd_, lgd, ead) -> tuple[np.ndarray, float, np.ndarray]:
    p, e = np.asarray(pd_, float), np.asarray(ead, float)
    if p.ndim != 1 or len(p) == 0 or p.shape != e.shape:
        raise ValueError("PD and exposure must describe the same non-empty list of borrowers.")
    if not (np.isfinite(p).all() and np.isfinite(e).all()) or ((p < 0) | (p > 1)).any() or (e < 0).any() or not 0 <= lgd <= 1:
        raise ValueError("PD and LGD must lie in [0, 1] and exposure must be finite and non-negative.")
    return p, float(lgd), e


def expected_credit_loss(pd_, lgd, ead, stage, life_years: int = STAGE_2_LIFE_YEARS,
                         discount_rate: float = DISCOUNT_RATE) -> np.ndarray:
    """Expected credit loss per borrower: 12 months (stage 1), remaining life (stage 2), already defaulted (stage 3).

    The annual PD is held constant, defaults fall mid-year, and exposure does not amortise.
    """
    p, lgd, e = _validate(pd_, lgd, ead)
    if life_years < 1 or discount_rate < 0:
        raise ValueError("Use a life of at least one year and a non-negative discount rate.")
    years = np.arange(1, life_years + 1)
    default_in_year = p[:, None] * (1 - p[:, None]) ** (years - 1)
    discounted = default_in_year / (1 + discount_rate) ** (years - 0.5)
    factor = np.select([stage == 1, stage == 2], [discounted[:, 0], discounted.sum(axis=1)], default=1.0)
    return factor * lgd * e


def basel_correlation(pd_, basel_class: str) -> np.ndarray:
    p = np.asarray(pd_, float)
    if basel_class == "qrre":
        return np.full(p.shape, BASEL_QRRE_RHO)
    weight = (1 - np.exp(-35 * p)) / (1 - np.exp(-35))
    return 0.03 * weight + 0.16 * (1 - weight)


def _unexpected_loss_rate(p, lgd, rho) -> np.ndarray:
    return lgd * (norm.cdf((norm.ppf(p) + np.sqrt(rho) * norm.ppf(CONFIDENCE)) / np.sqrt(1 - rho)) - p)


def basel_capital(pd_, lgd, ead, stage, basel_class: str, floors: bool = True) -> np.ndarray:
    """Basel IRB retail capital per borrower (8% of risk-weighted assets; no maturity adjustment for retail).

    Defaulted loans need max(0, LGD - best estimate of loss). With one fixed LGD the two are equal, so it is zero.
    """
    p, lgd, e = _validate(pd_, lgd, ead)
    rules = BASEL_CLASSES[basel_class]
    if floors:
        p, lgd = np.maximum(p, rules["pd_floor"]), max(lgd, rules["lgd_floor"])
    rate = _unexpected_loss_rate(p, lgd, basel_correlation(p, basel_class))
    return np.where(stage == 3, 0.0, rate) * e


def economic_capital(pd_, lgd, ead, stage, rho: float = DEFAULT_RHO, confidence: float = CONFIDENCE) -> dict[str, float]:
    """Loss quantile minus mean loss under the one-factor model, including individual borrowers' luck.

    For a given state of the economy, defaults are independent, so the total loss is close to normal. Averaging
    over states of the economy gives the loss distribution without simulation noise.
    """
    p, lgd, e = _validate(pd_, lgd, ead)
    if not 0 <= rho < 1 or not 0.5 < confidence < 1:
        raise ValueError("Use a correlation in [0, 1) and a confidence level between 0.5 and 1.")
    live = stage != 3  # defaulted loans are a certain loss, so they add no uncertainty
    p, weights = p[live], lgd * e[live]
    mean = float(np.sum(p * weights))
    if mean == 0:
        return {"mean": 0.0, "quantile": 0.0, "capital": 0.0}
    z = np.linspace(-8, 8, 801)
    density = norm.pdf(z)
    density /= density.sum()
    conditional = norm.cdf((norm.ppf(p)[:, None] + np.sqrt(rho) * z) / np.sqrt(1 - rho))
    centre = weights @ conditional
    spread = np.maximum(np.sqrt(weights ** 2 @ (conditional * (1 - conditional))), 1e-12 * weights.sum())
    quantile = brentq(lambda x: density @ norm.cdf((x - centre) / spread) - confidence, 0, 2 * weights.sum())
    return {"mean": mean, "quantile": quantile, "capital": quantile - mean}


def _totals(p, lgd, e, stage, basel_class, life=STAGE_2_LIFE_YEARS, rate=DISCOUNT_RATE, rho=DEFAULT_RHO) -> dict[str, float]:
    return {
        "ifrs9": float(expected_credit_loss(p, lgd, e, stage, life, rate).sum()),
        "basel": float(basel_capital(p, lgd, e, stage, basel_class).sum()),
        "economic": economic_capital(p, lgd, e, stage, rho)["capital"],
    }


def _steps(points: list[tuple[str, float]]) -> list[dict]:
    """Turn running totals into a start, the change at each step, and an end."""
    rows, previous = [], 0.0
    for index, (label, value) in enumerate(points):
        rows.append({"label": label, "change": None if index == 0 else value - previous, "total": value})
        previous = value
    return rows


def loss_measures_study(scored: pd.DataFrame, scenario: pd.DataFrame, lgd: float, spec: dict) -> dict:
    """All three measures for one scenario, the reasons they differ, and how far the assumptions move them."""
    p, lgd, e = _validate(scenario.scenario_pd, lgd, scenario.scenario_exposure)
    basel_class = spec["basel_class"]
    rules = BASEL_CLASSES[basel_class]
    stage = assign_stages(scored, spec)
    has_arrears = spec.get("months_past_due") is not None
    totals = _totals(p, lgd, e, stage, basel_class)
    loss = expected_credit_loss(p, lgd, e, stage)
    study = correlation_study()

    certain = np.where(stage == 3, 1.0, p)
    expected = float(np.sum(p * lgd * e))
    provision_points = [("Expected loss: PD × LGD × exposure", expected)]
    if has_arrears:
        lifetime = expected_credit_loss(p, lgd, e, stage, discount_rate=0.0).sum()
        provision_points += [("Count loans 3+ months late as already defaulted", float(np.sum(certain * lgd * e))),
                             ("Count losses over the remaining life for loans 1–2 months late", float(lifetime))]
    provision_points.append(("Discount future losses to today", totals["ifrs9"]))

    unfloored = basel_capital(p, lgd, e, stage, basel_class, floors=False).sum()
    live = stage != 3
    own_rho = float(np.sum(_unexpected_loss_rate(p[live], lgd, DEFAULT_RHO) * e[live]))
    capital_points = [
        ("Basel IRB capital", totals["basel"]),
        (f"Remove Basel's floors (LGD at least {rules['lgd_floor']:.0%}, PD at least {rules['pd_floor']:.2%})", float(unfloored)),
        (f"Use our estimated correlation ({DEFAULT_RHO:.3f}) instead of Basel's", own_rho),
        ("Allow for individual borrowers' luck in a portfolio this size", totals["economic"]),
    ]

    sensitivity = [("As shown above", totals)]
    if has_arrears:
        sensitivity += [
            ("Remaining life of 1 year for late loans", _totals(p, lgd, e, stage, basel_class, life=1)),
            ("Remaining life of 5 years for late loans", _totals(p, lgd, e, stage, basel_class, life=5)),
            ("Stage 2 from 2 months late, not 1", _totals(p, lgd, e, assign_stages(scored, spec, 2), basel_class)),
        ]
    sensitivity += [
        ("Discount rate 5%, not 15%", _totals(p, lgd, e, stage, basel_class, rate=0.05)),
        (f"Correlation at the low end of our interval ({study['low']:.3f})", _totals(p, lgd, e, stage, basel_class, rho=study["low"])),
        (f"Correlation at the high end of our interval ({study['high']:.3f})", _totals(p, lgd, e, stage, basel_class, rho=study["high"])),
    ]
    if spec.get("pd_months") == 1:
        sensitivity.append(("One-month default risk repeated for 12 months",
                            _totals(1 - (1 - p) ** 12, lgd, e, stage, basel_class)))

    limits = [
        "Every measure treats the model's default probability as a 12-month probability. " + (
            "The Taiwan data only records default in the next month, so this is an assumption. The last sensitivity row shows "
            "the other extreme, where the one-month risk repeats every month." if spec.get("pd_months") == 1 else
            "The data does not state a 12-month horizon, so this is an assumption."),
        "The stage 2 remaining life (3 years) and the 15% discount rate are illustrative. The data contains neither."
        if has_arrears else "The 15% discount rate is illustrative.",
        "Staging uses days past due only. IFRS 9 also requires a comparison with credit risk when the loan was granted, and "
        "forward-looking scenarios." if has_arrears else
        "This dataset does not record arrears, so every loan is treated as stage 1. A real portfolio would have some in stages 2 and 3.",
        "Basel capital uses the scenario's loss given default. A bank needs supervisory approval, a downturn estimate and an "
        "exposure estimate that includes undrawn limits.",
        "Loss given default is fixed, so neither capital figure allows for recoveries falling in a crisis.",
    ]
    if spec.get("period_implication"):
        limits.insert(0, spec["period_implication"])
    return {
        "measures": [{"key": key, "label": label, "question": question, "value": totals[key],
                      "share_of_exposure": totals[key] / e.sum() if e.sum() else 0.0} for key, label, question in MEASURES],
        "exposure": float(e.sum()), "risk_weighted_assets": 12.5 * totals["basel"],
        "has_arrears": has_arrears, "basel_class": rules["label"], "rho": DEFAULT_RHO, "confidence": CONFIDENCE,
        "stages": [{"stage": number, "label": label, "borrowers": int((stage == number).sum()),
                    "exposure": float(e[stage == number].sum()), "provision": float(loss[stage == number].sum())}
                   for number, label in [(1, "On time, or less than 1 month late"), (2, "1–2 months late"), (3, "3+ months late")]],
        "provision_bridge": _steps(provision_points), "capital_bridge": _steps(capital_points),
        "sensitivity": [{"label": label, **values} for label, values in sensitivity],
        "limits": limits,
    }
