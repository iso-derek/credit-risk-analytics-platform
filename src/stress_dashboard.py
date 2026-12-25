"""Streamlit presentation for the shared portfolio stress comparison."""
import altair as alt
import pandas as pd
import streamlit as st

from correlated_losses import DEFAULT_RHO, correlated_loss_study, correlation_references
from correlation_estimate import correlation_study
from loss_measures import loss_measures_study
from reverse_stress import reverse_stress_study

from analytics import portfolio_segment_fields
from research import (
    ILLUSTRATIVE_DOWNTURN,
    NO_STRESS_INCREASE,
    STRESS_METHOD,
    STRESS_SHARE_NOTE,
    loss_scenarios,
    stress_segment_summary,
)
from table_labels import readable, table_config


def render_portfolio_stress(scored: pd.DataFrame, currency: str, spec: dict | None = None) -> None:
    st.subheader("Portfolio stress testing")
    st.caption(
        f"The illustrative downturn starts at {ILLUSTRATIVE_DOWNTURN['odds']:.2f}× default odds "
        f"and {ILLUSTRATIVE_DOWNTURN['lgd']:.0%} loss given default, with unchanged exposure."
    )
    odds_col, lgd_col, exposure_col = st.columns(3)
    odds = odds_col.slider("Default odds multiplier", .25, 4., ILLUSTRATIVE_DOWNTURN["odds"], .25, key="scenario_odds")
    lgd = lgd_col.slider(
        "Loss given default", 0., 1., ILLUSTRATIVE_DOWNTURN["lgd"], .05, key="scenario_lgd",
        help="Share of exposure lost after a default.",
    )
    exposure = exposure_col.slider(
        "Exposure multiplier", 0., 2., ILLUSTRATIVE_DOWNTURN["exposure"], .1, key="scenario_exposure",
        help="Scales each borrower's exposure proxy.",
    )
    scenario = loss_scenarios(scored, odds, lgd, exposure)
    baseline_loss = scored.expected_loss.sum()
    scenario_loss = scenario.scenario_expected_loss.sum()
    change = scenario_loss - baseline_loss

    baseline, stressed, difference = st.columns(3)
    baseline.metric("Baseline expected loss", f"{currency} {baseline_loss:,.0f}", border=True)
    stressed.metric("Scenario expected loss", f"{currency} {scenario_loss:,.0f}", border=True)
    difference.metric("Loss change", f"{currency} {change:+,.0f}" if change else f"{currency} 0", border=True)
    st.caption(
        f"Baseline assumed loss given default {scored.lgd.iloc[0]:.0%} · "
        f"Mean default probability {scored.probability_default.mean():.1%} → {scenario.scenario_pd.mean():.1%}"
    )

    st.subheader("Loss drivers by borrower segment")
    segment = st.selectbox("Group by", portfolio_segment_fields(scored), format_func=readable, key="scenario_segment")
    table = stress_segment_summary(scored, scenario, segment)
    largest = table.iloc[0]
    if largest.change > 0:
        st.write(
            f"**{largest.segment}** has the largest increase of {currency} {largest.change:,.0f}. "
            f"It accounts for {largest.share_of_increases:.1%} of increases and {largest.exposure_share:.1%} of baseline exposure."
        )
    else:
        st.write(NO_STRESS_INCREASE)
    display = table[[
        "segment", "applicants", "baseline_expected_loss", "scenario_expected_loss",
        "change", "share_of_increases", "exposure_share",
    ]]
    st.dataframe(
        display, hide_index=True,
        alt="Baseline and scenario expected loss by borrower segment, ranked by loss change",
        column_config=table_config(display, {
            "applicants": st.column_config.NumberColumn("Borrowers", format="localized"),
            "baseline_expected_loss": st.column_config.NumberColumn(f"Baseline loss ({currency})", format="localized"),
            "scenario_expected_loss": st.column_config.NumberColumn(f"Scenario loss ({currency})", format="localized"),
            "change": st.column_config.NumberColumn(f"Loss change ({currency})", format="localized"),
            "exposure_share": st.column_config.NumberColumn("Baseline exposure share", format="percent"),
        }),
    )
    st.caption(STRESS_SHARE_NOTE)
    st.caption(STRESS_METHOD)
    st.download_button("Download scenario", scenario.to_csv(index=False), "credit_scenario.csv", "text/csv")
    if spec is not None:
        render_loss_measures(scored, scenario, lgd, spec, currency)
        render_reverse_stress(scored, spec, lgd, currency)
    render_correlated_losses(scenario, lgd, currency)


@st.cache_data(show_spinner="Simulating loss distributions…")
def _correlated_study(pd_values, lgd, exposures, rho):
    return correlated_loss_study(pd_values, lgd, exposures, rho)


def render_correlated_losses(scenario: pd.DataFrame, lgd: float, currency: str) -> None:
    st.subheader("Losses when borrowers default together")
    st.caption(
        "Same default probabilities, loss given default and exposures as the scenario above. "
        "Only the dependence between defaults changes."
    )
    rho = st.slider(
        "Asset correlation (ρ)", 0., .5, DEFAULT_RHO, .005, format="%.3f", key="correlation_rho",
        help="Share of each borrower's credit quality driven by one shared economic factor. 0 means independent defaults.",
    )
    result = _correlated_study(scenario.scenario_pd.to_numpy(), lgd, scenario.scenario_exposure.to_numpy(), rho)
    summary = pd.DataFrame([
        {"Default dependence": label, "Mean loss": result[key]["mean"], "99th-percentile loss": result[key]["p99"],
         "99th percentile − mean": result[key]["p99_minus_mean"]}
        for key, label in [("independent", "Independent defaults"), ("correlated", f"Correlated defaults (ρ = {rho:.3f})")]
    ])
    st.dataframe(
        summary, hide_index=True, alt="Simulated loss summary for independent and correlated defaults",
        column_config={column: st.column_config.NumberColumn(f"{column} ({currency})", format="localized")
                       for column in summary.columns[1:]},
    )
    st.caption(
        f"Expected loss (sum of PD × LGD × exposure): {currency} {result['expected_loss']:,.0f}. "
        f"Both simulated means estimate it; the gap is Monte Carlo noise "
        f"(standard error {currency} {result['correlated']['mean_standard_error']:,.0f} for the correlated case)."
    )
    bins = pd.DataFrame(result["histogram"]).assign(mid=lambda frame: (frame["from"] + frame["to"]) / 2)
    long = bins.melt(id_vars=["mid"], value_vars=["independent", "correlated"], var_name="case", value_name="share")
    long["case"] = long.case.map({"independent": "Independent defaults", "correlated": "Correlated defaults"})
    areas = alt.Chart(long).mark_area(interpolate="step-after", opacity=.45).encode(
        x=alt.X("mid:Q", title=f"Simulated portfolio loss ({currency})"),
        y=alt.Y("share:Q", title="Share of simulated periods", axis=alt.Axis(format="%"), stack=None),
        color=alt.Color("case:N", legend=alt.Legend(title=None, orient="top")),
    )
    markers = alt.Chart(pd.DataFrame({
        "loss": [result["expected_loss"], result["correlated"]["p99"]],
        "marker": ["Expected loss", "99th percentile (correlated)"],
    })).mark_rule(strokeDash=[4, 4]).encode(x="loss:Q", tooltip=["marker:N", alt.Tooltip("loss:Q", format=",.0f")])
    st.altair_chart(
        (areas + markers).properties(height=260),
        alt="Distribution of simulated portfolio losses for independent and correlated defaults",
    )
    st.caption(result["dependence_note"])
    st.caption(f"{result['method']} {result['simulations']:,} simulated periods · seed {result['seed']}.")
    render_correlation_estimate(scenario, lgd, currency)


def render_correlation_estimate(scenario: pd.DataFrame, lgd: float, currency: str) -> None:
    study = correlation_study()
    st.subheader("What correlation does history imply?")
    st.markdown(
        f"U.S. credit-card charge-offs, {study['first_year']}–{study['last_year']}, imply **ρ ≈ {study['rho']:.3f}** "
        f"(95% interval {study['low']:.3f} to {study['high']:.3f}). Basel uses {study['basel_rho']:.2f} for credit cards. "
        f"On a simpler estimate that ignores how good and bad years cluster, leaving out 2009 and 2010 lowers ρ from "
        f"{study['crisis']['all_years']:.3f} to {study['crisis']['excluded']:.3f}."
    )
    references = pd.DataFrame(correlation_references(
        scenario.scenario_pd.to_numpy(), lgd, scenario.scenario_exposure.to_numpy())).round({"p99": 0})
    st.dataframe(
        references, hide_index=True, alt="99th-percentile loss at the estimated and Basel correlations",
        column_config={
            "label": st.column_config.TextColumn("Correlation"), "rho": st.column_config.NumberColumn("ρ", format="%.3f"),
            "p99": st.column_config.NumberColumn(f"99th-percentile loss ({currency})", format="localized"),
        },
    )
    st.caption("Large-portfolio formula, so it leaves out the small effect of individual borrowers' luck.")
    with st.expander("How this is estimated, and its limits"):
        st.markdown(study["method"])
        st.markdown("\n".join(f"- {limit}" for limit in study["limits"]))
        st.caption(f"Source: [{study['source']}]({study['source_url']})")


@st.cache_data(show_spinner="Calculating provision and capital…")
def _loss_measures(_scored, _scenario, lgd, spec, key):
    return loss_measures_study(_scored, _scenario, lgd, spec)


def render_loss_measures(scored: pd.DataFrame, scenario: pd.DataFrame, lgd: float, spec: dict, currency: str) -> None:
    key = (len(scored), float(scenario.scenario_pd.sum()), float(scenario.scenario_exposure.sum()))
    study = _loss_measures(scored, scenario, lgd, spec, key)
    st.subheader("One portfolio, three loss numbers")
    st.caption(
        "Same borrowers, default probabilities and loss given default as the scenario above. The provision covers expected "
        "losses; both capital figures cover unexpected losses."
    )
    measures = pd.DataFrame(study["measures"])[["label", "value", "share_of_exposure"]].round({"value": 0})
    st.dataframe(
        measures, hide_index=True, alt="IFRS 9 provision, Basel IRB capital and economic capital for the scenario",
        column_config={
            "label": st.column_config.TextColumn("Measure"),
            "value": st.column_config.NumberColumn(f"Amount ({currency})", format="localized"),
            "share_of_exposure": st.column_config.NumberColumn("Share of exposure", format="percent"),
        },
    )
    bridges = pd.DataFrame(
        [{"bridge": "Provision", **row} for row in study["provision_bridge"]]
        + [{"bridge": "Capital", **row} for row in study["capital_bridge"]]
    ).round({"change": 0, "total": 0})
    st.dataframe(
        bridges, hide_index=True, alt="Steps from expected loss to the provision, and from Basel to economic capital",
        column_config={
            "bridge": st.column_config.TextColumn("Bridge"), "label": st.column_config.TextColumn("Step"),
            "change": st.column_config.NumberColumn(f"Change ({currency})", format="localized"),
            "total": st.column_config.NumberColumn(f"Running total ({currency})", format="localized"),
        },
    )
    sensitivity = pd.DataFrame(study["sensitivity"]).round({"ifrs9": 0, "basel": 0, "economic": 0})
    st.dataframe(
        sensitivity, hide_index=True, alt="How the three loss numbers change with each assumption",
        column_config={
            "label": st.column_config.TextColumn("Assumption"),
            "ifrs9": st.column_config.NumberColumn(f"Provision ({currency})", format="localized"),
            "basel": st.column_config.NumberColumn(f"Basel capital ({currency})", format="localized"),
            "economic": st.column_config.NumberColumn(f"Economic capital ({currency})", format="localized"),
        },
    )
    with st.expander("Method and limits"):
        st.markdown(
            f"Basel class: {study['basel_class']}. Both capital figures cover unexpected loss at "
            f"{study['confidence']:.1%} confidence. Economic capital uses ρ = {study['rho']:.3f}."
        )
        st.markdown("\n".join(f"- {limit}" for limit in study["limits"]))


@st.cache_data(show_spinner="Working back from the buffer…")
def _reverse_stress(_scored, spec, lgd, key):
    return reverse_stress_study(_scored, spec, lgd)


def render_reverse_stress(scored: pd.DataFrame, spec: dict, lgd: float, currency: str) -> None:
    study = _reverse_stress(scored, spec, lgd, (len(scored), float(scored.probability_default.sum())))
    held = study["buffer"]
    st.subheader("Reverse stress test: what would use up the buffer?")
    st.markdown(
        f"Buffer: IFRS 9 provision {currency} {held['provision']:,.0f} plus Basel capital {currency} {held['capital']:,.0f} "
        f"= **{currency} {held['total']:,.0f}**, measured before any stress."
    )
    if study["breaking_odds"] is None:
        st.markdown(f"At {lgd:.0%} loss given default, even certain default on every loan would not use up the buffer.")
    else:
        st.markdown(
            f"At {lgd:.0%} loss given default, one year's expected loss uses up the buffer when default odds rise "
            f"**×{study['breaking_odds']:.2f}** (mean default probability {study['baseline_mean_pd']:.1%} → "
            f"{study['breaking_mean_pd']:.1%})."
        )
    rows = pd.DataFrame(study["correlations"])
    rows["return_period"] = [
        "Never in this model" if row.return_period_years is None or pd.isna(row.return_period_years)
        else "More than 1,000,000" if row.beyond_max else f"{row.return_period_years:,.0f}"
        for row in rows.itertuples()
    ]
    rows = rows[["label", "rho", "severity", "return_period", "worst_year_breaks"]].round({"severity": 2})
    worst = study["worst_year"]
    st.dataframe(
        rows, hide_index=True, alt="How bad a year must be to use up the buffer at each correlation",
        column_config={
            "label": st.column_config.TextColumn("Correlation"), "rho": st.column_config.NumberColumn("ρ", format="%.3f"),
            "severity": st.column_config.NumberColumn("Breaking year (SD below average)", format="%.2f"),
            "return_period": st.column_config.TextColumn("About once every … years"),
            "worst_year_breaks": st.column_config.CheckboxColumn(f"Would a year like {worst['year']} break it?"),
        },
    )
    st.caption(
        f"For comparison, {worst['year']} was the worst year in U.S. card charge-offs since 1985, about "
        f"{worst['severity']:.1f} standard deviations below average on our estimate."
    )
    with st.expander("Method and limits"):
        st.markdown(study["method"])
        st.markdown("\n".join(f"- {limit}" for limit in study["limits"]))

