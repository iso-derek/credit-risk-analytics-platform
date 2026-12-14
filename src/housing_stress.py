"""Immediate rate and collateral shocks for a hypothetical, fully amortizing mortgage."""
from math import expm1, isfinite, log1p
from typing import NamedTuple


class MortgageInput(NamedTuple):
    label: str
    default: float | int
    minimum: float | int
    maximum: float | int
    step: float | int


MORTGAGE_INPUTS = {
    "loan_balance": MortgageInput("Outstanding mortgage balance ($)", 320_000.0, 0.0, 100_000_000.0, 1_000.0),
    "home_value": MortgageInput("Current home value ($)", 400_000.0, 1.0, 100_000_000.0, 1_000.0),
    "remaining_months": MortgageInput("Remaining term (months)", 300, 1, 480, 1),
    "current_rate_pct": MortgageInput("Current annual interest rate (%)", 4.0, 0.0, 30.0, 0.25),
    "reset_rate_pct": MortgageInput("Reset annual interest rate (%)", 6.5, 0.0, 30.0, 0.25),
    "price_decline_pct": MortgageInput("Home-price decline (%)", 25.0, 0.0, 95.0, 1.0),
}

ASSUMPTIONS = (
    "Illustrative USD amounts. The loan balance and remaining term stay the same at the reset. "
    "Both payments fully amortize the balance at the stated annual rate divided by 12. "
    "Payments cover principal and interest only. Taxes, insurance, fees, rate caps, "
    "and later resets are excluded. Loan-to-value (LTV) is balance divided by home value. "
    "The example is separate from the borrower default model."
)


def housing_stress(
    *, loan_balance: float, home_value: float, remaining_months: int,
    current_rate_pct: float, reset_rate_pct: float, price_decline_pct: float,
) -> dict:
    """Compare the estimated payment and collateral immediately before and after the shocks."""
    values = (loan_balance, home_value, remaining_months, current_rate_pct, reset_rate_pct, price_decline_pct)
    for value, field in zip(values, MORTGAGE_INPUTS.values(), strict=True):
        if not isfinite(value) or not field.minimum <= value <= field.maximum:
            raise ValueError(f"{field.label} must be between {field.minimum:g} and {field.maximum:g}.")
    if int(remaining_months) != remaining_months:
        raise ValueError("Remaining term must be a whole number of months.")

    def snapshot(annual_rate_pct: float, value: float) -> dict[str, float]:
        monthly_rate = annual_rate_pct / 1200
        if monthly_rate == 0:
            payment = loan_balance / remaining_months
        else:
            # log1p and expm1 avoid subtracting almost equal values near a zero rate.
            denominator = -expm1(-remaining_months * log1p(monthly_rate))
            payment = loan_balance * (monthly_rate / denominator)
        return {
            "monthly_payment": round(payment, 2),
            "home_value": value,
            "ltv": loan_balance / value,
            "equity": value - loan_balance,
        }

    before = snapshot(current_rate_pct, home_value)
    stressed_value = home_value - home_value * price_decline_pct / 100
    after = snapshot(reset_rate_pct, stressed_value)
    change = {key: after[key] - before[key] for key in before}
    change["monthly_payment"] = round(change["monthly_payment"], 2)
    return {
        "before": before,
        "after": after,
        "change": change,
        "assumptions": ASSUMPTIONS,
    }
