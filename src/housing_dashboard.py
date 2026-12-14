"""Streamlit presentation for the hypothetical mortgage scenario."""
import pandas as pd
import streamlit as st

from housing_stress import MORTGAGE_INPUTS, housing_stress


def render_housing_stress() -> None:
    st.subheader("Housing Stress Lab")
    st.caption("Compare monthly payments and loan-to-value for one hypothetical mortgage.")
    fields = list(MORTGAGE_INPUTS.items())
    values = {}
    for start in (0, 3):
        for column, (key, field) in zip(st.columns(3), fields[start:start + 3], strict=True):
            values[key] = column.number_input(
                field.label, min_value=field.minimum, max_value=field.maximum,
                value=field.default, step=field.step, key=f"housing_{key}",
            )
    result = housing_stress(**values)
    before, after, change = result["before"], result["after"], result["change"]
    payment, collateral = st.columns(2)
    with payment:
        st.metric(
            "Monthly principal & interest after reset", f"${after['monthly_payment']:,.2f}",
            delta=f"{change['monthly_payment']:+,.2f} USD per month", delta_color="inverse",
        )
        st.caption(f"Before the reset: ${before['monthly_payment']:,.2f} per month.")
        st.bar_chart(
            pd.DataFrame({"Scenario": ["Before", "After"], "Payment (USD)": [before["monthly_payment"], after["monthly_payment"]]}),
            x="Scenario", y="Payment (USD)", sort=False, height=180,
            alt="Monthly principal and interest before and after the mortgage rate reset",
        )
    with collateral:
        st.metric(
            "Loan-to-value after price decline", f"{after['ltv']:.1%}",
            delta=f"{change['ltv'] * 100:+.1f} percentage points", delta_color="inverse",
        )
        st.caption(
            f"Before the decline: {before['ltv']:.1%}. Home value: ${before['home_value']:,.0f} → ${after['home_value']:,.0f}."
        )
        st.bar_chart(
            pd.DataFrame({"Scenario": ["Before", "After"], "LTV (%)": [before["ltv"] * 100, after["ltv"] * 100]}),
            x="Scenario", y="LTV (%)", sort=False, height=180,
            alt="Loan-to-value before and after the home-price decline at the same mortgage balance",
        )
    equity = f"Home equity: ${before['equity']:,.0f} → ${after['equity']:,.0f}.".replace("$-", "−$")
    if after["equity"] < 0:
        st.warning(f"{equity} The outstanding balance exceeds the stressed home value.")
    else:
        st.caption(equity)
    st.caption(result["assumptions"])
