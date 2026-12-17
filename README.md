# Forecasting Long-Term Performance of Indian Mutual Funds - pipeline (version 2)

Seven files turn the AMFI NAV file and the macro workbook into every table and figure
for the Results section, for 1, 3, 5 and 10-year horizons.

## What changed in version 2
- Asset class checked against each fund's return behaviour (AMFI's legacy "Income" label hides equity funds).
- One canonical SEBI category per label; mixed categories use risk-matched peer groups (5+ funds).
- Non-investable pools (unclaimed redemption, investor education, segregated assets) dropped.
- Sharpe and excess return are forecast as peer percentiles and scored with the peer rank IC.
- Linear models and the MLP use rank-gaussian features capped at +/-3; Ridge penalty chosen forward in time.
- Meta-models pick their models on the latest part of each training fold (purged); the Top-3 Average is primary.
- mf_models.py holds the model code shared by steps 3 and 5; step 5 refits the same Top-3 meta-model.
- 10 years: horizon-transfer test (train on 5-year outcomes that ended before the test year).
- t-statistics use one value per test year; Model Confidence Set added; closures tracked by forecast quintile.

## Setup
1. `pip install -r requirements.txt`
2. Check the three paths at the top of `mf_config.py` (or set MF_RAW, MF_MACRO, MF_OUT).

## Run order
| Step | Command | Output |
|---|---|---|
| 1 | `python mf_01_prepare.py` (skip if ml_output\data already exists) | data/nav_clean.parquet, scheme_meta.csv, macro_daily.parquet |
| 2 | `python mf_02_features.py` | data/panel.parquet, universe_by_horizon.csv, qa_reclassified_schemes.csv |
| 3 | `python mf_03_models.py` | results/ (delete the old results folder first) |
| 4 | `python mf_04_results.py` | paper/tables, paper/figures, paper/Results_Tables.xlsx (delete the old paper folder first) |
| 5 | `python mf_05_forecast.py` | paper/forecasts_<date>.xlsx, results/final_models |

Options for step 3: `--horizons 1 3`, `--targets vol sharpe excess cagr mdd`, `--schemes auto|oot|transfer|group`,
`--trials 30`, `--fast` (12 faster models, 4 folds).
