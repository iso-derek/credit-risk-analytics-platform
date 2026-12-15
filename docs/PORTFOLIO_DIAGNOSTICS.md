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
- The default `ρ = 0.10` is illustrative, not estimated from these borrowers. Basel IRB uses `ρ = 0.04` for qualifying revolving retail exposures and 0.03–0.16 for other retail exposures.
- LGD and exposure are fixed. Recoveries don't worsen when defaults cluster, so the tail is likely understated.
- The horizon is the PD horizon of the dataset: one month for the Taiwan credit-card data.
- This is not a capital calculation. Tranching is left for a later pass.
