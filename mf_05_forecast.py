"""Step 5 - deployment: fit the paper's meta-model on all labelled history and forecast every live fund.

The meta-model is the Top-3 Average: the three models that mf_03 picked on the latest training years
of its last test fold, refitted here on every snapshot whose outcome is already known.
Volatility and CAGR are forecast as values; Sharpe and excess return as the fund's expected percentile
within its peer group. 10-year forecasts use the 5-year set-up, the one tested out-of-time in mf_03,
and the 10-year sheet also shows each fund's trailing value, which did as well out-of-time.
Run:  python mf_05_forecast.py
"""
import glob
import json

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from mf_config import DATA, RES, PAPER, HORIZONS, TARGETS, TARGET_KIND, TRANSFER_FROM, WINSOR, SEED
from mf_models import CATS, Design, base_models, fit_predict, numeric_features

panel = pd.read_parquet(DATA / "panel.parquet")
for c in CATS:
    panel[c] = panel[c].astype("category")
NUM = numeric_features(panel)
now = panel.date.max()
live = panel[panel.date == now].copy()
print(f"Forecasting {len(live):,} funds as of {now.date()}")
(MODELS := RES / "final_models").mkdir(exist_ok=True)

sheets = {}
for h in HORIZONS:
    res = live[["scheme_code", "scheme_name", "fund_house", "scheme_category", "broad_class", "peer_group"]].copy()
    for t in TARGETS:
        src = TRANSFER_FROM if h > TRANSFER_FROM else h
        col = f"y_{t}_{src}"
        d = panel[panel[col].notna()].sort_values("date")
        lo, hi = d[col].quantile(WINSOR[0]), d[col].quantile(WINSOR[1])
        if TARGET_KIND[t] == "rank":
            yy, lo, hi = (d.groupby(["date", "peer_group"])[col].rank(pct=True) - 0.5).values, -0.5, 0.5
        else:
            yy = d[col].clip(lo, hi).values
        metas = sorted(glob.glob(str(RES / f"meta_H{src}_{t}_oot_*.json")))
        top3 = json.load(open(metas[-1]))["top3"] if metas else ["LightGBM", "CatBoost", "XGBoost"]
        zoo = base_models(len(d))
        tuned = sorted(glob.glob(str(RES / f"optuna_H{src}_{t}_oot.json")))
        if tuned:
            zoo["LightGBM-Optuna"] = ("df", LGBMRegressor(**json.load(open(tuned[0])), random_state=SEED, verbose=-1))
        top3 = [m for m in top3 if m in zoo] or ["LightGBM"]
        dz = Design(d, NUM)
        preds = [np.clip(fit_predict(zoo[m][0], zoo[m][1], dz, d, live, yy), lo, hi) for m in top3]
        p = np.mean(preds, axis=0)
        if TARGET_KIND[t] == "rank":
            res[f"{t}_peer_percentile"] = (p + 0.5).round(3)
        else:
            res[f"pred_{t}"] = p
        if h > TRANSFER_FROM:   # at 10 years persistence did as well as the models out-of-time: show it too
            trail = {"vol": "vol_y3", "cagr": "ret_y5", "mdd": "mdd_y3", "sharpe": "rank_sharpe_y1",
                     "excess": "rank_ret_y3"}[t]
            res[f"{t}_persistence"] = live[trail].round(3).values
        joblib.dump({"models": {m: zoo[m][1] for m in top3}, "design": dz, "target": col,
                     "kind": TARGET_KIND[t], "clip": (lo, hi)}, MODELS / f"final_H{h}_{t}.joblib")
        print(f"  H={h}y {t}: top-3 = {', '.join(top3)}; trained on {len(d):,} rows ({col})")
    key = "sharpe_peer_percentile" if "sharpe_peer_percentile" in res else res.columns[-1]
    sheets[f"{h}-year"] = res.sort_values(["broad_class", "peer_group", key], ascending=[True, True, False])

with pd.ExcelWriter(PAPER / f"forecasts_{now.date()}.xlsx") as xw:
    for k, v in sheets.items():
        v.to_excel(xw, sheet_name=k, index=False)
print("Saved ->", PAPER / f"forecasts_{now.date()}.xlsx", "| models ->", MODELS)
