"""Step 3 - model ladder for every horizon and target (version 2).

Baseline -> Linear (OLS, Ridge, Lasso, ElasticNet) -> Trees (DT, RF, ET) -> Boosting (HistGB,
XGBoost, LightGBM, CatBoost) -> Neural net (MLP) -> Optuna-tuned LightGBM -> Meta-models
(Top-3 average, NNLS stack, LightGBM stack).

Targets (mf_config.TARGET_KIND)
  level : volatility, CAGR - the value itself
  rank  : Sharpe, excess return - the fund's percentile within its peer group on that date

Validation
  oot      : walk-forward by calendar year; every training outcome ends before the test year (1, 3, 5 y)
  transfer : 10 y. No 10-year outcome ends before 2016, so models learn from 5-year outcomes that ended
             before the test year and are scored on realised 10-year outcomes (honest out-of-time test)
  group    : appendix only. Family-grouped CV shares calendar periods between train and test, so it
             overstates skill; never report it as forecasting accuracy.

Run:  python mf_03_models.py                       # all horizons and targets
      python mf_03_models.py --horizons 1 3 --targets vol excess --fast
"""
import argparse
import json
import time
import warnings

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.base import clone
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import GroupKFold, GroupShuffleSplit

from mf_config import (DATA, RES, HORIZONS, TARGETS, TARGET_KIND, TRANSFER_FROM, WINSOR, MIN_TRAIN_YEARS,
                       MIN_TRANSFER_YEARS, MAX_FOLDS, N_GROUP_FOLDS, SEED, peer_rank_ic)
from mf_models import CATS, Design, base_models, codes_np, fit_predict, numeric_features

warnings.filterwarnings("ignore")
ap = argparse.ArgumentParser()
ap.add_argument("--horizons", type=int, nargs="+", default=HORIZONS)
ap.add_argument("--targets", nargs="+", default=TARGETS)
ap.add_argument("--schemes", default="auto", choices=["auto", "oot", "transfer", "group"])
ap.add_argument("--trials", type=int, default=30, help="Optuna trials for the tuned LightGBM (0 = skip)")
ap.add_argument("--fast", action="store_true", help="skip the slowest models, 4 folds")
ap.add_argument("--max_train_rows", type=int, default=250_000, help="row cap for RF/ET bagging")
args = ap.parse_args()

panel = pd.read_parquet(DATA / "panel.parquet")
DATA_END = panel.date.max()
for c in CATS:
    panel[c] = panel[c].astype("category")
NUM = numeric_features(panel)
GROUPS = {  # feature blocks for the ablation study and grouped SHAP importance
    "Fund history": [c for c in NUM if not c.startswith(("peer_", "rel_", "rank_", "mac_"))],
    "Category": CATS,
    "Peer-relative": [c for c in NUM if c.startswith(("peer_", "rel_", "rank_"))],
    "Macro": [c for c in NUM if c.startswith("mac_")],
}
FEATS = CATS + NUM
PERSIST = {  # persistence baseline: the trailing value (level) or trailing peer rank (rank) of the target
    "cagr": {1: ["ret_y1"], 3: ["ret_y3", "ret_y1"], 5: ["ret_y5", "ret_y3", "ret_y1"],
             10: ["ret_y5", "ret_y3", "ret_y1"]},
    "vol": {h: ["vol_y3", "vol_y1"] for h in HORIZONS},
    "mdd": {h: ["mdd_y3", "mdd_y1"] for h in HORIZONS},
    "excess": {1: ["rank_ret_y1"], 3: ["rank_ret_y3", "rank_ret_y1"], 5: ["rank_ret_y3", "rank_ret_y1"],
               10: ["rank_ret_y3", "rank_ret_y1"]},
    "sharpe": {h: ["rank_sharpe_y1"] for h in HORIZONS},
}
META_BASE = ["Ridge", "Lasso", "ElasticNet", "Random Forest", "Extra Trees", "Gradient Boosting", "XGBoost",
             "LightGBM", "CatBoost", "MLP", "LightGBM-Optuna"]


# ---------------------------------------------------------------- folds: (name, train mask, test mask)
def make_folds(d, h, scheme, tcol):
    has_t = d[tcol].notna().values
    first = d.date[has_t].min()
    out = []
    if scheme in ("oot", "transfer"):
        src = h if scheme == "oot" else TRANSFER_FROM
        min_years = MIN_TRAIN_YEARS if scheme == "oot" else MIN_TRANSFER_YEARS
        for y in sorted(d.date.dt.year.unique()):
            cut = pd.Timestamp(y - src, 1, 1) - pd.Timedelta(days=7)    # training outcomes end before year y
            tr = has_t & (d.date < cut).values
            te = (d.date.dt.year == y).values
            if (cut - first).days / 365.25 >= min_years and d[f"y_lab"][te].sum() >= 50 and tr.sum() >= 500:
                out.append((str(y), tr, te))
        return out[-(4 if args.fast else MAX_FOLDS):]
    gkf = GroupKFold(n_splits=N_GROUP_FOLDS)
    idx = np.arange(len(d))
    return [(f"G{k + 1}", np.isin(idx, tr) & has_t, np.isin(idx, te))
            for k, (tr, te) in enumerate(gkf.split(d, groups=d.family.astype(str)))]


def model_target(df, col, kind, lo=None, hi=None):
    """Target in model space: peer percentile minus 0.5 (rank) or the winsorised value (level)."""
    if kind == "rank":
        return (df.groupby(["date", "peer_group"], observed=True)[col].rank(pct=True) - 0.5).values
    return df[col].clip(lo, hi).values


# ---------------------------------------------------------------- Optuna tuning of LightGBM
def tune_lgbm(tr, ytr, src_h, scheme, n_trials):
    import optuna
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    if scheme in ("oot", "transfer"):    # last 20 % of training dates, purged by the training horizon
        dates = np.sort(tr.date.unique())
        v0 = dates[int(len(dates) * 0.8)]
        iv = (tr.date >= v0).values
        it = (tr.date < pd.Timestamp(v0) - pd.DateOffset(years=src_h)).values
        if it.sum() < 300:
            it = ~iv
    else:
        it_idx, iv_idx = next(GroupShuffleSplit(1, test_size=0.2, random_state=SEED)
                              .split(tr, groups=tr.family.astype(str)))
        it, iv = np.isin(np.arange(len(tr)), it_idx), np.isin(np.arange(len(tr)), iv_idx)
    xt, xv, yt, yv = tr[FEATS][it], tr[FEATS][iv], ytr[it], ytr[iv]

    def objective(trial):
        p = dict(n_estimators=trial.suggest_int("n_estimators", 200, 1500, step=100),
                 learning_rate=trial.suggest_float("learning_rate", 0.01, 0.1, log=True),
                 num_leaves=trial.suggest_int("num_leaves", 15, 255, log=True),
                 min_child_samples=trial.suggest_int("min_child_samples", 20, 400, log=True),
                 subsample=trial.suggest_float("subsample", 0.5, 1.0), subsample_freq=1,
                 colsample_bytree=trial.suggest_float("colsample_bytree", 0.3, 1.0),
                 reg_lambda=trial.suggest_float("reg_lambda", 1e-3, 30, log=True),
                 reg_alpha=trial.suggest_float("reg_alpha", 1e-3, 10, log=True))
        mdl = LGBMRegressor(**p, random_state=SEED, verbose=-1).fit(xt, yt)
        return float(np.sqrt(np.mean((mdl.predict(xv) - yv) ** 2)))

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=SEED))
    study.optimize(objective, n_trials=n_trials)
    return study.best_params | {"subsample_freq": 1}


def meta_split(tr, src_h, scheme):
    if scheme in ("oot", "transfer"):
        dates = np.sort(tr.date.unique())
        h0 = pd.Timestamp(dates[int(len(dates) * 0.75)])
        ho = np.where((tr.date >= h0).values)[0]
        inner = np.where((tr.date < h0 - pd.DateOffset(years=src_h)).values)[0]
        if len(inner) >= 0.3 * len(tr) and len(ho) >= 300:
            return inner, ho
    return next(GroupShuffleSplit(1, test_size=0.25, random_state=SEED).split(tr, groups=tr.family.astype(str)))


# ---------------------------------------------------------------- one horizon x target x scheme
def run(h, target, scheme):
    kind = TARGET_KIND[target]
    ycol = f"y_{target}_{h}"
    src_h = TRANSFER_FROM if scheme == "transfer" else h
    tcol = f"y_{target}_{src_h}"
    # rows: anything with a training outcome, plus every snapshot whose H-year window has closed
    # (funds that closed inside the window stay in, unlabelled, for the survivorship check)
    ended = (panel.date + pd.DateOffset(years=h)) <= DATA_END
    d = panel[panel[tcol].notna() | ended].reset_index(drop=True)
    d["y_lab"] = d[ycol].notna()
    folds = make_folds(d, h, scheme, tcol)
    if len(folds) < 2:
        print(f"  [{scheme}] H={h} {target}: not enough history for this scheme - skipped")
        return False
    print(f"\n=== H={h}y  target={target} ({kind})  scheme={scheme}  folds={len(folds)}")
    tuned, preds, fold_rows, abl_rows = None, [], [], []
    for k, (name, trm, tem) in enumerate(folds):
        t0 = time.time()
        tr, te = d[trm].sort_values("date"), d[tem]
        lab = te.y_lab.values
        lo, hi = tr[tcol].quantile(WINSOR[0]), tr[tcol].quantile(WINSOR[1])
        ytr = model_target(tr, tcol, kind, lo, hi)
        plo, phi = (-0.5, 0.5) if kind == "rank" else (lo, hi)
        dz = Design(tr, NUM)
        out = te[["date", "scheme_code", "family", "broad_class", "scheme_category", "peer_group"]].copy()
        out["fold"], out["labelled"], out["y_raw"], out["train_mean"] = name, lab, te[ycol].values, ytr.mean()
        out["y"] = np.nan
        out.loc[lab, "y"] = model_target(te[lab], ycol, kind, lo, hi)

        base = pd.Series(np.nan, index=te.index)
        for c in PERSIST[target][h]:
            base = base.fillna(te[c])
        base = base - 0.5 if kind == "rank" else base
        out["Historical (persistence)"] = np.clip(base.fillna(ytr.mean()).values, plo, phi)

        # hold-out for the meta-learners: the latest 25 % of training dates, with the inner training rows
        # purged so their outcomes end before the hold-out starts (the stack learns which models generalise
        # forward in time). Falls back to a fund-family split when too little early history is left.
        hi_idx, ho_idx = meta_split(tr, src_h, scheme)
        tr_in, tr_ho = tr.iloc[hi_idx], tr.iloc[ho_idx]
        y_in = model_target(tr_in, tcol, kind, lo, hi)
        y_ho = model_target(tr_ho, tcol, kind, lo, hi)
        ho = pd.DataFrame(index=tr_ho.index)
        dz_in = Design(tr_in, NUM)

        models = base_models(len(tr), args.fast, args.max_train_rows)
        if args.trials > 0:
            if tuned is None:
                tuned = tune_lgbm(tr, ytr, src_h, scheme, args.trials)
                json.dump(tuned, open(RES / f"optuna_H{h}_{target}_{scheme}.json", "w"), indent=1)
            models["LightGBM-Optuna"] = ("df", LGBMRegressor(**tuned, random_state=SEED, verbose=-1))
        for mname, (mkind, mdl) in models.items():
            ts = time.time()
            out[mname] = np.clip(fit_predict(mkind, mdl, dz, tr, te, ytr), plo, phi)
            if mname in META_BASE:
                ho[mname] = np.clip(fit_predict(mkind, clone(mdl), dz_in, tr_in, tr_ho, y_in), plo, phi)
            fold_rows.append({"model": mname, "fit_seconds": round(time.time() - ts, 1)})
            if mname.startswith("LightGBM") and k == len(folds) - 1:
                last_lgbm = (mdl, te[lab], dz.feats)

        # meta-models (weights learned on the hold-out only)
        mb = [c for c in META_BASE if c in ho.columns]
        rmse_ho = {c: np.sqrt(np.mean((ho[c] - y_ho) ** 2)) for c in mb}
        top3 = sorted(rmse_ho, key=rmse_ho.get)[:3]
        out["Meta: Top-3 Average"] = out[top3].mean(axis=1)
        nnls = LinearRegression(positive=True).fit(ho[mb], y_ho)
        out["Meta: NNLS Stack"] = np.clip(nnls.predict(out[mb]), plo, phi)
        ctx = ["vol_y1", "ret_y1", "age_y"]
        xm_ho = pd.concat([ho[mb], tr_ho[ctx]], axis=1).assign(cls=tr_ho.broad_class.cat.codes)
        xm_te = pd.concat([out[mb], te[ctx]], axis=1).assign(cls=te.broad_class.cat.codes)
        lgb_meta = LGBMRegressor(n_estimators=300, learning_rate=0.03, num_leaves=15, min_child_samples=50,
                                 random_state=SEED, verbose=-1).fit(xm_ho, y_ho)
        out["Meta: LightGBM Stack"] = np.clip(lgb_meta.predict(xm_te), plo, phi)
        json.dump({"fold": name, "nnls_weights": dict(zip(mb, nnls.coef_.round(4))),
                   "top3": top3}, open(RES / f"meta_H{h}_{target}_{scheme}_{name}.json", "w"))

        # ablation: LightGBM on nested feature blocks, scored on labelled test rows
        blocks, cols, tl = ["Fund history", "Category", "Peer-relative", "Macro"], [], te[lab]
        yl = out.loc[lab, "y"].values
        for b in blocks:
            cols = cols + GROUPS[b]
            p = LGBMRegressor(n_estimators=300, learning_rate=0.06, num_leaves=63, min_child_samples=50,
                              subsample=0.8, subsample_freq=1, colsample_bytree=0.7, random_state=SEED,
                              verbose=-1).fit(tr[cols], ytr).predict(tl[cols])
            abl_rows.append({"horizon": h, "target": target, "scheme": scheme, "fold": name,
                             "feature_set": " + ".join(blocks[:blocks.index(b) + 1]),
                             "rmse": np.sqrt(np.mean((p - yl) ** 2)),
                             "r2_os": 1 - np.sum((p - yl) ** 2) / np.sum((yl - ytr.mean()) ** 2),
                             "peer_ic": peer_rank_ic(tl.assign(p=p), "p", ycol).mean()})
        preds.append(out)
        print(f"  fold {name}: train {len(tr):,}  test {lab.sum():,} (+{(~lab).sum():,} closed)  "
              f"{time.time() - t0:.0f}s")

    pr = pd.concat(preds, ignore_index=True)
    pr.to_parquet(RES / f"preds_H{h}_{target}_{scheme}.parquet", index=False)
    pd.DataFrame(abl_rows).to_csv(RES / f"ablation_H{h}_{target}_{scheme}.csv", index=False)
    pd.DataFrame(fold_rows).groupby("model").fit_seconds.mean().to_csv(
        RES / f"fit_time_H{h}_{target}_{scheme}.csv")

    # exact TreeSHAP from LightGBM's native contributions (last fold's model)
    mdl, te, cols = last_lgbm
    xs = te[cols].sample(min(3000, len(te)), random_state=SEED)
    contrib = mdl.predict(xs, pred_contrib=True)[:, :-1]
    np.savez_compressed(RES / f"shap_H{h}_{target}_{scheme}.npz", values=contrib.astype("float32"),
                        features=np.array(cols), data=codes_np(xs, cols).values.astype("float32"))
    return True


json.dump(GROUPS, open(RES / "feature_groups.json", "w"), indent=1)
for h in args.horizons:
    for t in args.targets:
        if args.schemes in ("auto", "oot") and run(h, t, "oot"):
            continue
        if args.schemes in ("auto", "transfer") and h > TRANSFER_FROM:
            run(h, t, "transfer")
        if args.schemes == "group":
            run(h, t, "group")
print("\nAll runs finished ->", RES)
