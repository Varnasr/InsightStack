"""
Instrumental Variables (2SLS) Estimation
Uses an external instrument to address endogeneity.

Usage:
    python instrumental_variables.py

Requires: pandas, numpy, statsmodels, scipy
"""

import pandas as pd
import numpy as np
import statsmodels.api as sm
from scipy import stats
from pathlib import Path


def load_data(path=None):
    """Load data and create a simulated instrument (distance to program office)."""
    if path is None:
        path = Path(__file__).parent / "sample_program_data.csv"
    df = pd.read_csv(path)
    df = df[df["post"] == 1].copy()

    # Simulate instrument: distance to program office (related to the outcome only through treatment, by construction)
    np.random.seed(42)
    df["distance_km"] = np.where(
        df["treatment"] == 1,
        np.random.uniform(1, 15, len(df)),
        np.random.uniform(10, 30, len(df)),
    )
    return df


def two_stage_least_squares(df, outcome="outcome", endogenous="treatment",
                             instrument="distance_km", covariates=None):
    """
    2SLS with one instrument and one endogenous variable.
    Stage 1: Regress endogenous variable on instrument + covariates
    Stage 2: Regress outcome on predicted endogenous + covariates

    Returns the first-stage results and a table of second-stage estimates. The
    standard errors use residuals computed with the endogenous variable itself.
    Running OLS on the fitted values and reading its standard errors gives the
    right coefficients and the wrong standard errors, because its residuals
    contain the first-stage error as well.
    """
    if covariates is None:
        covariates = ["age", "female", "education_years"]

    y = df[outcome].astype(float)
    exog = df[list(covariates)].astype(float).assign(const=1.0)

    # First stage
    X_first = exog.assign(**{instrument: df[instrument]})
    first_stage = sm.OLS(df[endogenous].astype(float), X_first).fit()

    # Second stage
    X_hat = exog.assign(**{endogenous: first_stage.fittedvalues})
    X = exog.assign(**{endogenous: df[endogenous]})
    beta = sm.OLS(y, X_hat).fit().params
    resid = y - X @ beta
    dof = len(y) - X.shape[1]
    se = np.sqrt(np.diag(np.linalg.inv(X_hat.T @ X_hat)) * (resid @ resid) / dof)
    t = beta / se
    second_stage = pd.DataFrame({
        "coef": beta, "std_err": se, "t": t, "p_value": 2 * stats.t.sf(np.abs(t), dof),
    }).loc[[endogenous] + list(covariates) + ["const"]]

    return first_stage, second_stage


def first_stage_ftest(first_stage_model, instrument="distance_km"):
    """
    Check instrument strength with the F-statistic on the instrument alone.

    With one instrument that is its squared t. The F for the whole first-stage
    regression also counts the covariates, so it can pass a weak instrument.
    F > 10 is a common rule of thumb and a low bar.
    """
    f_stat = first_stage_model.tvalues[instrument] ** 2
    return {
        "f_statistic": round(f_stat, 2),
        "passes_rule_of_thumb": bool(f_stat > 10),
        "instrument_coef": round(first_stage_model.params[instrument], 4),
        "instrument_pvalue": round(first_stage_model.pvalues[instrument], 4),
    }


if __name__ == "__main__":
    df = load_data()

    print("=== 2SLS Estimation ===")
    first, second = two_stage_least_squares(df)

    print("\nFirst Stage (Treatment ~ Distance + Covariates):")
    print(first.summary().tables[1])

    print("\nFirst Stage Diagnostics:")
    diag = first_stage_ftest(first)
    for k, v in diag.items():
        print(f"  {k}: {v}")

    print("\nSecond Stage (Outcome ~ Treatment + Covariates):")
    print(second.round(4).to_string())
    print(f"\n  IV Estimate (treatment): {second.loc['treatment', 'coef']:.2f}")
