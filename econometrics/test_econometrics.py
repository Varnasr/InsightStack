"""
Checks for the two scripts here whose arithmetic cannot be judged by eye.

    python econometrics/test_econometrics.py

Expected values come from closed forms or from another implementation, never
from the code under test.
"""

import os
import sys

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import instrumental_variables as iv
import sensitivity_analysis as sens

failures = []


def check(name, condition, detail=""):
    print(f"  {'ok  ' if condition else 'FAIL'}  {name}{'' if condition else ': ' + str(detail)}")
    if not condition:
        failures.append(name)


def simulated(n=400, seed=7):
    rng = np.random.default_rng(seed)
    z, x, hidden = rng.normal(size=(3, n))
    d = 0.6 * z + 0.3 * x + hidden + rng.normal(size=n)
    y = 2.0 * d + 0.5 * x + 1.5 * hidden + rng.normal(size=n)
    return pd.DataFrame({"y": y, "d": d, "z": z, "x": x})


def main():
    print("two-stage least squares")
    df = simulated()
    first, second = iv.two_stage_least_squares(df, "y", "d", "z", covariates=[])
    cov = np.cov(df[["z", "d", "y"]].T)
    wald = cov[0, 2] / cov[0, 1]
    check("with no covariates the estimate is cov(z,y)/cov(z,d)",
          np.isclose(second.loc["d", "coef"], wald), second.loc["d", "coef"])
    # Textbook variance: s^2 / (n var(d) r^2), with s from the structural residuals.
    a = df["y"].mean() - wald * df["d"].mean()
    s2 = ((df["y"] - a - wald * df["d"]) ** 2).sum() / (len(df) - 2)
    r2 = np.corrcoef(df["z"], df["d"])[0, 1] ** 2
    se = np.sqrt(s2 / (((df["d"] - df["d"].mean()) ** 2).sum() * r2))
    check("its standard error matches the textbook formula",
          np.isclose(second.loc["d", "std_err"], se), (second.loc["d", "std_err"], se))

    first, second = iv.two_stage_least_squares(df, "y", "d", "z", covariates=["x"])
    from statsmodels.sandbox.regression.gmm import IV2SLS
    ones = np.ones(len(df))
    other = IV2SLS(df["y"].values, np.column_stack([df["d"], df["x"], ones]),
                   np.column_stack([df["z"], df["x"], ones])).fit()
    check("with a covariate both match statsmodels' IV2SLS",
          np.allclose(second["coef"], other.params) and np.allclose(second["std_err"], other.bse),
          second)
    restricted = np.linalg.lstsq(np.column_stack([df["x"], ones]), df["d"], rcond=None)[1][0]
    partial_f = (restricted - first.ssr) / (first.ssr / first.df_resid)
    check("the first-stage F is the partial F on the instrument",
          np.isclose(iv.first_stage_ftest(first, "z")["f_statistic"], partial_f, atol=0.01))

    print("Rosenbaum bounds")
    rng = np.random.default_rng(3)
    t, c = rng.normal(0.5, 1, 15), rng.normal(0, 1, 15)
    b = sens.rosenbaum_bounds(t, c, [1.0])["bounds"].iloc[0]
    exact = stats.wilcoxon(t, c, alternative="greater", method="exact").pvalue
    check("at gamma 1 both bounds are the exact Wilcoxon p-value",
          np.isclose(b["p_lower"], exact) and np.isclose(b["p_upper"], exact), (b.to_dict(), exact))
    n, gammas = 8, [1.0, 2.0, 6.0]
    b = sens.rosenbaum_bounds(np.arange(1, n + 1), np.zeros(n), gammas)["bounds"]
    check("when every pair favours treatment the bound is (gamma/(1+gamma))^n",
          np.allclose(b["p_upper"], [(g / (1 + g)) ** n for g in gammas]), b)
    b = sens.rosenbaum_bounds([3, 1, 2, 2, 5], [1, 2, 2, 0, 3], [1.0, 1.5, 3.0])["bounds"]
    check("the bounds widen as gamma rises, with ties and a zero difference",
          b["p_upper"].is_monotonic_increasing and b["p_lower"].is_monotonic_decreasing, b)
    try:
        sens.rosenbaum_bounds([1, 2, 3], [1, 2])
        check("unmatched groups are refused", False)
    except ValueError:
        check("unmatched groups are refused", True)

    print()
    print(f"FAIL: {', '.join(failures)}" if failures else "8 checks, all passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
