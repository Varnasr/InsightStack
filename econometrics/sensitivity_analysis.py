"""
Sensitivity Analysis for Causal Claims
Rosenbaum bounds and placebo tests to assess robustness.

Usage:
    python sensitivity_analysis.py

Requires: pandas, numpy, scipy
"""

import pandas as pd
import numpy as np
from scipy import stats
from pathlib import Path


def load_data(path=None):
    if path is None:
        path = Path(__file__).parent / "sample_program_data.csv"
    return pd.read_csv(path)


def rosenbaum_bounds(treated_outcomes, control_outcomes, gamma_range=None):
    """
    Rosenbaum bounds for matched pairs, from the Wilcoxon signed-rank test.

    The two arrays are matched pairs in the same order: treated_outcomes[i] was
    matched to control_outcomes[i]. For groups that were never matched there is
    no pair for a hidden confounder to act on, and these bounds do not apply.

    Gamma is how many times more likely one member of a pair could have been to
    be treated than the other because of something unobserved. Gamma of 1 means
    no hidden bias. For a larger gamma the chance that a pair's difference is
    positive lies between 1/(1+gamma) and gamma/(1+gamma) when the treatment does
    nothing, and p_lower and p_upper are the one-sided p-values at those two
    ends. They are computed exactly, without the normal approximation, and test
    for a positive effect. Swap the arrays to test for a negative one.
    """
    if gamma_range is None:
        gamma_range = [1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0]
    treated = np.asarray(treated_outcomes, dtype=float)
    control = np.asarray(control_outcomes, dtype=float)
    if treated.shape != control.shape:
        raise ValueError("Rosenbaum bounds need matched pairs, so both arrays must "
                         "have the same length and order.")
    if min(gamma_range) < 1:
        raise ValueError("gamma cannot be below 1")

    diff = treated - control
    kept = diff[diff != 0]
    if len(kept) == 0:
        raise ValueError("Every pair has a difference of zero.")
    # Doubled so that the half ranks ties produce are whole numbers.
    ranks = np.rint(2 * stats.rankdata(np.abs(kept))).astype(int)
    observed = int(ranks[kept > 0].sum())

    def upper_tail(p):
        dist = np.array([1.0])
        for r in ranks:
            step = np.zeros(len(dist) + r)
            step[:len(dist)] += dist * (1 - p)
            step[r:] += dist * p
            dist = step
        return min(1.0, dist[observed:].sum())

    results = []
    for gamma in gamma_range:
        p_upper = upper_tail(gamma / (1 + gamma))
        results.append({
            "gamma": gamma,
            "p_lower": upper_tail(1 / (1 + gamma)),
            "p_upper": p_upper,
            "significant_at_05": p_upper < 0.05,
        })

    return {
        "n_pairs": len(diff),
        "observed_diff": round(diff.mean(), 3),
        "signed_rank": observed / 2,
        "bounds": pd.DataFrame(results),
    }


def placebo_test(df, outcome="outcome", treatment="treatment",
                 placebo_var="education_years"):
    """
    Placebo test: Check if treatment predicts a variable it shouldn't.
    If treatment is randomly assigned, it should not predict pre-treatment covariates.
    """
    treated = df[df[treatment] == 1][placebo_var]
    control = df[df[treatment] == 0][placebo_var]

    t_stat, p_value = stats.ttest_ind(treated, control)
    return {
        "placebo_variable": placebo_var,
        "treated_mean": round(treated.mean(), 3),
        "control_mean": round(control.mean(), 3),
        "t_statistic": round(t_stat, 3),
        "p_value": round(p_value, 4),
        "passes": p_value > 0.05,  # No significant difference is good
    }


def permutation_test(treated_outcomes, control_outcomes, n_permutations=1000):
    """
    Permutation test for the treatment effect.
    Randomly reassigns treatment labels and computes the test statistic
    to build a null distribution.
    """
    observed_diff = treated_outcomes.mean() - control_outcomes.mean()
    combined = np.concatenate([treated_outcomes, control_outcomes])
    n_t = len(treated_outcomes)

    np.random.seed(42)
    null_diffs = []
    for _ in range(n_permutations):
        perm = np.random.permutation(combined)
        null_diffs.append(perm[:n_t].mean() - perm[n_t:].mean())

    null_diffs = np.array(null_diffs)
    p_value = (np.abs(null_diffs) >= np.abs(observed_diff)).mean()

    return {
        "observed_diff": round(observed_diff, 3),
        "permutation_p_value": round(p_value, 4),
        "n_permutations": n_permutations,
    }


if __name__ == "__main__":
    df = load_data()
    post = df[df["post"] == 1]
    treated = post[post["treatment"] == 1]["outcome"].values
    control = post[post["treatment"] == 0]["outcome"].values

    # Pair each treated household with the control whose outcome was closest to
    # its own before the programme, by lining both groups up in that order.
    print("=== Rosenbaum Bounds ===")
    by_baseline = post.sort_values("baseline_outcome")
    bounds = rosenbaum_bounds(by_baseline.loc[by_baseline["treatment"] == 1, "outcome"],
                              by_baseline.loc[by_baseline["treatment"] == 0, "outcome"])
    print(f"  Matched pairs: {bounds['n_pairs']}")
    print(f"  Mean difference: {bounds['observed_diff']}")
    print(bounds["bounds"].round(4).to_string(index=False))

    print("\n=== Placebo Tests ===")
    pre = df[df["post"] == 0]
    for var in ["age", "female", "education_years", "income_baseline"]:
        result = placebo_test(pre, placebo_var=var)
        status = "PASS" if result["passes"] else "FAIL"
        print(f"  {var}: p={result['p_value']} [{status}]")

    print("\n=== Permutation Test ===")
    perm = permutation_test(treated, control)
    print(f"  Observed diff: {perm['observed_diff']}")
    print(f"  Permutation p-value: {perm['permutation_p_value']}")
