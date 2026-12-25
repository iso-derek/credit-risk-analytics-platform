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

## One portfolio, three loss numbers

`src/loss_measures.py` measures the scenario's borrowers three ways. Each measure answers a different question:

| Measure | Question | Covers |
|---|---|---|
| IFRS 9 provision | What should be set aside now? | Expected losses |
| Basel IRB capital | What does the regulatory formula require? | Unexpected losses at 99.9% |
| Economic capital | What does our own model say? | Unexpected losses at 99.9% |

**Taiwan portfolio, illustrative downturn (×1.5 default odds, 50% LGD):**

| Measure | Amount | Share of exposure |
|---|---:|---:|
| IFRS 9 provision | NT$32.8M | 14.2% |
| Basel IRB capital | NT$20.5M | 8.9% |
| Economic capital | NT$16.2M | 7.0% |

### IFRS 9 provision

- **Stages** come from the months past due in September 2005 (`PAY_0`):
  - stage 1: on time or less than one month late;
  - stage 2: one or two months late. IFRS 9 5.5.11 presumes a significant increase in credit risk beyond 30 days past due;
  - stage 3: three or more months late. B5.5.37 presumes default no later than 90 days past due.
- **Stage 1** gets 12 months of expected loss. **Stage 2** gets expected loss over a remaining life of three years, with a constant annual PD. **Stage 3** is treated as defaulted, so its loss is LGD × exposure.
- Losses are discounted at 15% a year, with defaults falling mid-year (B5.5.44 requires the effective interest rate).
- **Bridge from expected loss (NT$29.7M):** +NT$0.7M for loans counted as defaulted, +NT$5.6M for lifetime losses in stage 2, −NT$3.1M for discounting.
- German Credit and the synthetic data have no arrears field, so all their loans are stage 1.

### Basel IRB capital

- Retail risk-weight functions (CRE31.15–31.16) at 99.9% confidence with no maturity adjustment. Taiwan cards use the qualifying revolving retail correlation of 0.04; German Credit and the synthetic loans use the other-retail formula.
- Floors from CRE32.58: PD at least 0.1% (credit cards) or 0.05% (other retail), and unsecured LGD at least 50% (credit cards) or 30% (other retail).
- Defaulted loans need max(0, LGD − best estimate of loss) (CRE31.3). With one fixed LGD, that is zero.
- A test reproduces the published risk weights in CRE99 to within 0.01 percentage points.

### Economic capital

- The 99.9th percentile of the loss distribution minus its mean, under the one-factor model with our estimated ρ = 0.025.
- For a given state of the economy, defaults are independent, so the total loss is close to normal. Averaging over states of the economy gives the quantile without simulation noise. A test matches it to Monte Carlo within 3%; on the Taiwan downturn, a 50,000-period simulation gave NT$16.30M against NT$16.17M.
- **Bridge from Basel (NT$20.5M):** the floors do not bind at 50% LGD; Basel's higher correlation adds NT$4.7M; the portfolio's finite size (individual luck) takes back NT$0.4M.

### What moves the numbers

| Assumption | Provision | Basel capital | Economic capital |
|---|---:|---:|---:|
| As shown above | NT$32.8M | NT$20.5M | NT$16.2M |
| Remaining life of 1 year for late loans | NT$28.5M | NT$20.5M | NT$16.2M |
| Remaining life of 5 years for late loans | NT$33.3M | NT$20.5M | NT$16.2M |
| Stage 2 from 2 months late, not 1 | NT$30.9M | NT$20.5M | NT$16.2M |
| Discount rate 5%, not 15% | NT$34.8M | NT$20.5M | NT$16.2M |
| Correlation at the low end of our interval (0.014) | NT$32.8M | NT$20.5M | NT$12.0M |
| Correlation at the high end of our interval (0.100) | NT$32.8M | NT$20.5M | NT$34.9M |
| One-month default risk repeated for 12 months | NT$93.5M | NT$10.0M | NT$8.8M |

The last row matters most. The Taiwan label is default in the next month, but every measure needs a 12-month PD. Treating the model's PD as a 12-month PD is the generous end. Repeating the one-month risk every month is the other extreme: provisions nearly triple, while capital falls because most defaults become near-certain, and so expected rather than unexpected.

**Limits:**
- The 12-month PD horizon is assumed, as described above.
- The stage 2 remaining life and the discount rate are illustrative.
- Staging uses arrears only. IFRS 9 also compares current credit risk with credit risk at origination, and requires forward-looking scenarios.
- Exposure is the statement balance. Real EAD includes part of the undrawn limit, and it does not amortise here.
- LGD is fixed, so recoveries do not fall in a crisis.
- This is a teaching comparison, not a regulatory or accounting calculation.

## Reverse stress test

A normal stress test asks "what happens in this scenario?". A reverse stress test asks "what scenario would break us?". `src/reverse_stress.py` works backwards from the **buffer**: the IFRS 9 provision plus Basel IRB capital, both measured before any stress.

**Two answers:**
1. **Default shock:** the multiplier on every borrower's default odds at which one year's expected loss equals the buffer. It uses the same odds shift as the stress sliders, so moving the slider to it reproduces the buffer (a test checks this through the API).
2. **Breaking year:** in the one-factor model, the state of the shared economic factor at which the large-portfolio loss equals the buffer. It is measured in standard deviations below average, and its probability gives a return period. The answer is given for each correlation, because the correlation decides how many borrowers a bad year hits at once.

A test anchors the method: at Basel's own correlation, expected loss plus Basel capital breaks in exactly a 1-in-1,000-year year, because that is how the Basel formula is built.

**Taiwan portfolio, 50% loss given default:**
- Buffer: NT$25.1M provision + NT$18.3M Basel capital = NT$43.4M.
- Default shock that uses it up: ×3.12 default odds (mean PD 21.7% → 40.7%).

| Correlation | ρ | Breaking year | About once every | A year like 2009? |
|---|---:|---:|---:|---|
| Low end of our interval | 0.014 | 5.46 SD | more than 1,000,000 years | Survives |
| Our estimate | 0.026 | 4.05 SD | 39,000 years | Survives |
| Basel's credit-card correlation | 0.040 | 3.25 SD | 1,700 years | Survives |
| High end of our interval | 0.100 | 2.09 SD | 54 years | Breaks it |

2009 was the worst year in U.S. card charge-offs since 1985, about 2.9 standard deviations below average on our estimate.

**What it shows:** the size of the shock is clear, but how likely it is is not. Across the plausible range of correlations, the answer moves from "once in 54 years" to "more than once in a million". Any claim about how safe the buffer is rests on the correlation, which 41 years of data pin down only loosely.

**Limits:**
- Exposure and loss given default stay fixed, and no income or new lending offsets losses.
- The large-portfolio formula leaves out individual borrowers' luck, which makes breaking slightly more likely.
- A bell-curve factor makes extreme years rare. The correlation estimate found 2009–10 more extreme than that model expects, so the return periods are probably too long.
- The 12-month PD assumption from the three-loss-number comparison applies here too.
- The 2009 comparison uses U.S. card data for every dataset, including German Credit.

