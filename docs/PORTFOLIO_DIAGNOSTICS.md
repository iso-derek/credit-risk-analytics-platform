# Portfolio diagnostics

The Portfolio tab describes data coverage and concentration in the untouched
final-test cohort. These views do not refit the model or influence model selection.

## Held-out data coverage

Missing counts and rates are calculated on retained raw predictor fields before the
fitted preprocessing pipeline applies median or most-frequent-value imputation.
This makes imputation dependence visible instead of presenting model-ready values as
complete source data. Zero missingness does not prove accuracy, freshness or
representativeness.

## Segment exposure and expected loss

Supported segment views reconcile applicant count, exposure and expected loss to the
held-out portfolio totals. Each view reports mean predicted PD, observed default rate,
and applicant, exposure and expected-loss shares.

The concentration cards show the largest segment shares and a Herfindahl-Hirschman
Index (HHI), calculated as the sum of squared segment shares. Values near zero are
more diffuse and one means a single segment holds the entire amount. The dashboard
does not assign a risk appetite limit or regulatory interpretation.

Expected loss remains conditional on the displayed exposure proxy and assumed 45%
LGD. It is not realised loss, an accounting impairment estimate or a forecast.

## Portfolio stress testing

The React What-if scenarios page and Streamlit Loss scenarios tab compare baseline
and stressed expected loss for the same held-out applicants. Baseline loss sums
`PD × LGD × EAD` across borrower records with the study's exposure proxy and
assumed LGD. In the illustrative downturn, default odds increase by 1.5×,
LGD rises from 45% to 50%, and exposure stays at 1.0×.

The displayed odds multiplier `m` transforms each baseline probability `p` to
`m × p / (1 − p + m × p)`. The scenario multiplies that probability by the
selected LGD and scaled exposure. Segment membership stays fixed at baseline,
so comparing risk bands measures loss pressure on the same borrowers.

Segments are ranked by scenario loss minus baseline loss. A reviewer can compare
each segment's share of increases with its share of baseline exposure to identify
where a downturn concentrates additional loss. Share of increases uses the sum of
positive segment changes as its denominator. Decreases still offset the portfolio's
net change, and shares are blank when no segment's loss rises.

The shared shock shows sensitivity to a common downturn. The model estimates
conditional expected loss. Joint default probabilities, tail losses and capital
adequacy require additional models and evidence.

## Correlated-default losses

Stressed expected loss answers "how much do we expect to lose?". The correlated-default view answers a different question: "how much can losses rise in a bad period when borrowers default together?"

Both cases use the PDs, LGD and exposures of the selected stress scenario. Summing `PD × LGD × EAD` does not depend on how defaults relate to one another, so expected loss is identical in both cases. Only the shape of the loss distribution changes.

- **Independent defaults:** each borrower defaults with probability `PD` on their own draw.
- **Correlated defaults:** a one-factor Gaussian model (Vasicek), the structure behind the Basel IRB capital formula. Borrower *i* defaults when `√ρ·Z + √(1−ρ)·εᵢ < Φ⁻¹(PDᵢ)`. Here `Z` is one shared economic factor per simulated period, and `ρ` is the asset correlation.

`src/correlated_losses.py` simulates 20,000 periods (seed 2026) and uses the same draws for both cases. Each view reports:
- mean loss, which estimates expected loss up to Monte Carlo error, shown as a standard error;
- the 99th-percentile loss;
- the gap between them, an unexpected-loss measure.

A test checks the simulation against the closed-form Vasicek tail for a large portfolio of identical borrowers.

**Limits:**
- The default `ρ = 0.025` is rounded from the U.S. estimate below, not estimated from these borrowers. Basel IRB uses `ρ = 0.04` for qualifying revolving retail exposures and 0.03–0.16 for other retail exposures.
- LGD and exposure are fixed. Recoveries don't worsen when defaults cluster, so the tail is likely understated.
- The horizon is the PD horizon of the dataset: one month for the Taiwan credit-card data.
- This is not a capital calculation. Tranching is left for a later pass.

## Estimating the correlation

`src/correlation_estimate.py` estimates `ρ` from the Federal Reserve Board's credit-card charge-off rate, 1985–2025.

**Why swings in losses reveal `ρ`:** in a very large portfolio, individual luck averages out, so the default rate moves only with the shared factor. Under the Vasicek model, `y = Φ⁻¹(default rate)` is then normal with variance `v = ρ / (1 − ρ)`, so `ρ = v / (1 + v)`. Bigger swings between good and bad years mean a higher `ρ`.

**Steps:**
1. Average the four quarterly rates in each complete calendar year (41 years).
2. Divide by an assumed loss given default (75%) to approximate a default rate, then apply `Φ⁻¹`.
3. Fit a stationary AR(1) by maximum likelihood, because good and bad credit years cluster (estimated persistence 0.75). Its long-run variance is `v`.
4. Take the 95% interval from the profile likelihood.

| Assumed LGD | Estimated ρ | 95% interval |
|---|---:|---:|
| 45% | 0.033 | 0.018 to 0.125 |
| 60% | 0.028 | 0.015 to 0.110 |
| **75%** | **0.026** | **0.014 to 0.100** |
| 90% | 0.024 | 0.013 to 0.094 |
| 100% | 0.023 | 0.012 to 0.090 |

**Limits:**
- The interval is approximate and the estimate tends to run low. `scripts/check_correlation_coverage.py` measures both on simulated histories where the true `ρ` is known: coverage was 91–93%, and the median estimate was about 20% below the true value.
- Charge-offs are a proxy for defaults: net of recoveries, delayed, and dependent on the LGD assumption. A constant LGD also attributes any swing in recoveries to `ρ`.
- Every change over time counts as correlation, including lending standards, bankruptcy law and pandemic support.
- A normal factor makes 2009 and 2010 about 2.9-standard-deviation years, roughly 1 in 500. Real crises are probably more common or more severe than the model implies.
- The series covers all U.S. banks and annual rates. A single bank, another country, or the one-month Taiwan default window may differ.
