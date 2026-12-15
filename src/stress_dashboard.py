"""Streamlit presentation for the shared portfolio stress comparison."""
import pandas as pd
import streamlit as st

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


def render_portfolio_stress(scored: pd.DataFrame, currency: str) -> None:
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
