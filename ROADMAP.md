# InsightStack Roadmap

What was planned and where it stands. The repository is Stable, so the open
items are ideas and carry no date.

---

## Phase 1: Foundation, complete

- [x] Directory structure for calculators, KM tools, learning layers, and field tools
- [x] README with ecosystem links and badges
- [x] Sample files, templates, and curated learning library
- [x] Zenodo DOI registration (10.5281/zenodo.15245182)
- [x] GitHub Pages site

## Phase 2: Content expansion

- [x] Observable notebooks, Taguette coding, Open Data Editor, and other field tools
- [x] SPSS scripts for survey analysis (17 syntax files)
- [x] Vensim system dynamics models (8 models)
- [x] Network effects and peer analysis tools
- [x] Data validation scripts (Python, R, Stata)
- [x] Six calculators, including block-level development, population projection and environmental change
- [ ] Worked examples under learning_layers/ with diagrams
- [ ] Full KM tools documentation (SOPs, tagging taxonomies)

## Phase 3: Econometrics and causal inference

- [x] DiD and PSM in Python and R, IV in Python; Stata versions are in `stata_snippets/`
- [x] Regression discontinuity designs
- [x] Sensitivity analysis for causal claims
- [ ] Endogeneity correction methods
- [ ] Connect with Stata impact evaluation snippets already in the repo

## Phase 4: Testing and CI

- [ ] Expand synthetic datasets for all calculators
- [x] The data starters and the replication package run in Python and R in CI; Stata has no free runtime
- [ ] Notebook rendering workflows (Quarto, Observable)
- [x] CI runs the data starters, four Python packages and the published-page checks

## Phase 5: Community

- [ ] Blog post on building open knowledge repositories
- [ ] Invite contributions from development researchers
- [x] The DHS loader feeds worked examples in FieldStack and EquityStack

---

For suggestions, open an [issue](https://github.com/Varnasr/InsightStack/issues) or start a [discussion](https://github.com/Varnasr/InsightStack/discussions).
