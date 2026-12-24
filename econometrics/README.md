# Econometrics

Causal inference and regression methods for development research, implemented in Python and R.

## Contents

| Script | Method | Language |
|--------|--------|----------|
| `difference_in_differences.py` | DiD with a comparison of the groups before treatment | Python |
| `propensity_score_matching.py` | PSM with nearest-neighbour matching within a caliper | Python |
| `regression_discontinuity.py` | Sharp RDD by local linear regression, over the whole range or a bandwidth you give | Python |
| `instrumental_variables.py` | 2SLS with corrected standard errors and the F-statistic on the instrument | Python |
| `sensitivity_analysis.py` | Exact Rosenbaum bounds for matched pairs, placebo and permutation tests | Python |
| `did_analysis.R` | DiD with a plot of the group means | R |
| `psm_analysis.R` | PSM using MatchIt package | R |

## Sample Data

`sample_program_data.csv` contains simulated data for a development program evaluation:
- 20 rows: 5 treatment and 5 control units, each before and after
- Pre/post periods with outcome, covariates, and treatment assignment
- Includes a running variable for RDD examples

## Usage

`test_econometrics.py` checks the 2SLS estimates and the Rosenbaum bounds against
closed forms.

```bash
# Python
pip install pandas numpy statsmodels scipy matplotlib
python difference_in_differences.py

# R
Rscript did_analysis.R
```

For Stata implementations, see `stata_snippets/stata_impact_evaluation/`.
