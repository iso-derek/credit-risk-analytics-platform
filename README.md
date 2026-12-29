# Credit Risk Studio

**How much could a credit portfolio lose, and how much of that answer rests on assumptions the data cannot pin down?**

Credit Risk Studio estimates borrower default probabilities on real public credit data. It turns them into portfolio losses, then stresses the assumptions behind those losses: default odds, loss given default, exposure and default correlation. Every portfolio figure comes from applicants the model never saw during training or model selection.

> Educational and research project. It is not a lending decision engine and makes no regulatory-compliance claim. See the [model card](docs/MODEL_CARD.md).

## What it does today

| Area | What is implemented | Where |
|---|---|---|
| Default probability (PD) | Logistic regression and random forest, each raw and sigmoid-calibrated. Four disjoint partitions: 55% train, 15% calibration, 15% model selection, 15% final test. The model is chosen on validation log loss before the test set is used. | `src/modelling.py`, [research protocol](docs/RESEARCH_PROTOCOL.md) |
| Model evidence | ROC AUC, PR AUC, Brier score, log loss, reliability curve, and a paired bootstrap comparing the probability-based and ranking-based model choices. Expected-loss error is shown as a share of observed loss. | Model quality page, [recorded results](docs/RESEARCH_RESULTS.md) |
| Expected loss | PD × LGD × EAD by applicant, risk band and segment, with concentration measures that reconcile to the total | `src/analytics.py`, [portfolio diagnostics](docs/PORTFOLIO_DIAGNOSTICS.md) |
| Stress testing | Shifts in default odds, LGD and exposure, with the loss increase split by segment and by driver (PD vs LGD) | `src/research.py`, What-if scenarios page |
| Correlated defaults | One-factor Gaussian (Vasicek) Monte Carlo comparing independent and correlated defaults on the same PDs, LGDs and exposures: mean, 99th percentile and the gap between them, checked against the closed-form Vasicek tail | `src/correlated_losses.py` |
| Three loss numbers | IFRS 9 provision (stages from days past due, lifetime loss for stage 2, discounting), Basel IRB retail capital with its floors, and economic capital from the one-factor model, with step-by-step bridges between them | `src/loss_measures.py` |
| Reverse stress test | Works back from the baseline provision plus Basel capital to the default shock that would use it up, and how often a year that bad comes at each correlation | `src/reverse_stress.py` |
| Default correlation estimate | Maximum likelihood on the one-factor model with persistent credit conditions, a profile-likelihood interval, and sensitivity to the assumed loss given default | `src/correlation_estimate.py` |
| Housing stress | Mortgage payment after a rate reset, and loan-to-value after a house-price fall | Housing stress panel |
| Fairness check | Calibration, discrimination and threshold errors by group on the final test set, with bootstrap intervals and suppression of small groups. Protected characteristics are **never** model inputs. | [subgroup diagnostics](docs/SUBGROUP_DIAGNOSTICS.md) |
| Drift monitoring | Population stability index (PSI) for predictors and scores against a fixed training reference | [drift monitoring](docs/DRIFT_MONITORING.md) |

## Data

| Dataset | What it is | Licence |
|---|---|---|
| **Taiwan credit-card clients** (default) | 30,000 real clients in Taiwan, 2005. Target: default on next month's payment | [CC BY 4.0](https://doi.org/10.24432/C55S3H). Yeh, I. (2009), UCI |
| **German loans** | 1,000 real loan applications from southern Germany, 1970s | [CC BY 4.0](https://doi.org/10.24432/C5NC77). Hofmann, H. (1994), UCI |
| **Demo** | Simulated applicants, clearly labelled, for exploring the tools | — |

The real datasets are downloaded from UCI on demand and are not stored in this repository.

The correlation estimate uses the Federal Reserve Board's credit-card charge-off rate for all U.S. commercial banks, from 1985 ([FRED series CORCCACBS](https://fred.stlouisfed.org/series/CORCCACBS)). It is in the public domain, so a copy is stored in `src/reference_data/`. Refresh it with `python scripts/fetch_chargeoff_rates.py`.

**Known limits, stated on screen:**
- LGD is an assumption (45% by default), not observed recovery.
- Statement balance stands in for exposure at default.
- The Taiwan data covers one cohort from one period, so how well the results transfer to other periods or markets is not established.

**When the Taiwan data comes from.** It covers April to September 2005, with default measured the month after. That was the height of Taiwan's card-lending boom. Card and cash-card debt reached 9% of GDP in 2005, up from 5% in 2002, and the market turned to bust in 2006; card balances then fell by 30% over two years ([Kang & Ma (2007), BIS Quarterly Review](https://www.bis.org/publications/recent-episodes-credit-card-distress-asia_1.pdf)). This changes how the results should be read:
- the default rates describe one moment just before a crisis, not a full credit cycle;
- Basel asks for retail PDs to rest on at least five years of data with a mix of good and bad years (CRE36.82), so these PDs are closer to stressed PDs than long-run ones;
- the illustrative downturn applied on top may partly count the same stress twice.

## Results so far

- **Model choice on the Taiwan data:** calibrated random forest, with test ROC AUC 0.777, Brier score 0.136 and log loss 0.432. Choosing on probability accuracy rather than ranking improved the Brier score by 0.0007 (95% interval 0.00002 to 0.0013): real but small. See [recorded results](docs/RESEARCH_RESULTS.md).
- **Expected-loss accuracy:** the chosen model under-predicted the assumed loss by about 6%. That is the largest error of the four candidates, even though it has the best log loss. Better probability scores did not give the best currency-weighted loss estimate.
- **Correlation matters more than the average:** under the illustrative downturn on the Taiwan test portfolio, the expected loss is NT$29.7M whether defaults are independent or correlated. The 99th-percentile loss is NT$32.3M if defaults are independent, and NT$41.7M at an asset correlation of ρ = 0.025. The tail gap above the mean is about 4.5 times larger.
- **One portfolio, three loss numbers:** in the same downturn, the Taiwan portfolio needs an IFRS 9 provision of NT$32.8M (14.2% of exposure), Basel IRB capital of NT$20.5M (8.9%) and economic capital of NT$16.2M (7.0%). Most of the gap between the provision and expected loss comes from lifetime losses on loans one to two months late. Most of the gap between the two capital figures comes from Basel's higher correlation (0.04 against our 0.025). Every measure assumes the model's PDs are 12-month probabilities, which the data does not confirm. See [method and limits](docs/PORTFOLIO_DIAGNOSTICS.md#one-portfolio-three-loss-numbers).
- **What would use up the buffer?** The provision plus Basel capital comes to NT$43.4M. At 50% loss given default, one year's losses use it up if default odds rise about 3.1 times (mean PD from 21.7% to 40.7%). How often a year that bad comes depends almost entirely on the correlation: about once in 39,000 years at our estimate of 0.026, once in 1,700 years at Basel's 0.04, and once in 54 years at the top of our interval (0.10), where a year like 2009 would break it. See [method and limits](docs/PORTFOLIO_DIAGNOSTICS.md#reverse-stress-test).
- **How correlated are defaults?** 41 years of U.S. credit-card charge-offs imply ρ ≈ 0.026, with a wide 95% interval of 0.014 to 0.100. Basel's 0.04 for credit cards lies inside it. Across that interval, the 99th-percentile loss runs from NT$38.2M to NT$55.0M. Two years drive much of the result: on a simpler estimate, leaving out 2009 and 2010 cuts ρ from 0.025 to 0.016. See [method and limits](docs/PORTFOLIO_DIAGNOSTICS.md#estimating-the-correlation).

## Run it

Requires Python 3.12+ (and Node.js 20+ for the web app).

**Web app (main interface):** React and TypeScript on a FastAPI backend.

```bash
pip install -r requirements.txt
cd web && npm install && npm run build && cd ..
python -m uvicorn api.main:app --port 8000
```

Then open http://localhost:8000. For live reloading, run `python -m uvicorn api.main:app --reload --port 8000` and `cd web && npm run dev`, then open http://localhost:5173.

**Streamlit research view:** on Windows, double-click `Start.cmd` or run `py -3.13 launch.py`. Elsewhere, run `streamlit run app.py`. See the [quick start](docs/QUICKSTART.md).

**Tests and reproducible research runs:**

```bash
python -m unittest discover -s tests -v
python scripts/run_research.py --dataset uci --output outputs/uci_study.zip
```

## Architecture

```text
src/      shared, tested analysis code (models, losses, stress, fairness, drift)
api/      FastAPI endpoints that call src/ and serve the built React app
web/      React + TypeScript front end (the product interface)
app.py    Streamlit research view on the same src/ code
tests/    unit, API and Streamlit tests (run in CI on Linux and Windows, Python 3.12 and 3.13)
docs/     methods, assumptions, limits and recorded results
```

**Interface policy:** React is the product interface and gets every feature in full. Streamlit is a lean research view: it keeps its existing pages and shows new results as simple tables and charts.

## Methods and limits

- [Research protocol](docs/RESEARCH_PROTOCOL.md) and [recorded results](docs/RESEARCH_RESULTS.md)
- [Portfolio diagnostics, stress and correlated defaults](docs/PORTFOLIO_DIAGNOSTICS.md)
- [Subgroup diagnostics](docs/SUBGROUP_DIAGNOSTICS.md) and [drift monitoring](docs/DRIFT_MONITORING.md)
- [Model card](docs/MODEL_CARD.md), [security review](docs/SECURITY_REVIEW.md) and [development status](docs/DEVELOPMENT_STATUS.md)
- Operational material kept for reference, not under active development: [monitoring runbook](docs/MONITORING_RUNBOOK.md), [deployment rehearsal](docs/DEPLOYMENT_REHEARSAL.md), [release acceptance](docs/RELEASE_ACCEPTANCE.md)

## Roadmap

Next: framing the Taiwan data around its 2005 card-debt crisis. The cross-project roadmap and the record of which concepts have been learned and applied live in the [Fintech Research Lab hub](https://github.com/iso-derek/fintech-research-lab).

## Author

Derek Ohimai Isokpehi · [GitHub](https://github.com/iso-derek)
