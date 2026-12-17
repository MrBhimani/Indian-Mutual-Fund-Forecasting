"""Step 4 - publication tables (CSV, Excel, LaTeX) and figures (PNG 300 dpi + PDF), version 2.

Skill is measured the way an investor uses a forecast:
  level targets (volatility, CAGR): R2 out-of-sample against the training mean
  rank targets (Sharpe, excess):    peer IC = correlation of within-peer ranks of forecast and outcome
t-statistics use one value per test year (conservative: no overlap inflation).
Run:  python mf_04_results.py
"""
import glob
import json
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from matplotlib.colors import LinearSegmentedColormap
from scipy.stats import friedmanchisquare
from statsmodels.stats.multicomp import pairwise_tukeyhsd

from mf_config import (DATA, RES, PAPER, TARGET_LABELS, TARGET_KIND, SERIES, CLASS_ORDER, CLASS_COLOR,
                       INK, INK2, GRID, AXIS, MUTED, peer_rank_ic)

TAB, FIG = PAPER / "tables", PAPER / "figures"
PRIMARY_META = "Meta: Top-3 Average"   # equal-weight average of the 3 models best on the latest training years
BASELINE = "Historical (persistence)"
LADDER = [BASELINE, "Linear Regression", "Ridge", "Lasso", "ElasticNet", "Decision Tree", "Random Forest",
          "Extra Trees", "Gradient Boosting", "XGBoost", "LightGBM", "CatBoost", "MLP", "LightGBM-Optuna",
          "Meta: Top-3 Average", "Meta: NNLS Stack", "Meta: LightGBM Stack"]
FAMILY = {BASELINE: "Baseline", "Linear Regression": "Linear", "Ridge": "Linear", "Lasso": "Linear",
          "ElasticNet": "Linear", "Decision Tree": "Tree", "Random Forest": "Bagging", "Extra Trees": "Bagging",
          "Gradient Boosting": "Boosting", "XGBoost": "Boosting", "LightGBM": "Boosting", "CatBoost": "Boosting",
          "MLP": "Neural", "LightGBM-Optuna": "Tuned boosting", "Meta: Top-3 Average": "Meta-ensemble",
          "Meta: NNLS Stack": "Meta-ensemble", "Meta: LightGBM Stack": "Meta-ensemble"}
PRIMARY = {"level": "R2_OS", "rank": "Peer IC"}
PRIMARY_LABEL = {"R2_OS": "Out-of-sample R\u00b2", "Peer IC": "Peer rank IC"}
SEQ = LinearSegmentedColormap.from_list("seq", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"])
DIV = LinearSegmentedColormap.from_list("div", ["#ec4647", "#f5a3a3", "#efefef", "#84b9f3", "#1b64be"])

plt.rcParams.update({
    "font.family": "sans-serif", "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "axes.titlesize": 10, "axes.titlecolor": INK, "axes.titleweight": "bold", "xtick.color": INK2,
    "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "figure.dpi": 110, "savefig.dpi": 300, "savefig.bbox": "tight", "lines.linewidth": 2})


def save_fig(fig, name):
    for ext in ("png", "pdf"):
        fig.savefig(FIG / f"{name}.{ext}")
    plt.close(fig)


def lc(s):
    """Lower-case only the first letter, so acronyms such as CAGR keep their capitals."""
    return s[:1].lower() + s[1:]


def suptitle(fig, text):
    fig.suptitle(text, color=INK, fontweight="bold", x=0.01, ha="left", y=1.03)


def to_latex(df, name, caption):
    cols = list(df.columns)
    fmt = lambda v: ("" if isinstance(v, float) and np.isnan(v) else
                     f"{v:.3f}" if isinstance(v, (float, np.floating)) and abs(v) < 100 else
                     f"{v:,.0f}" if isinstance(v, (float, np.floating)) else str(v))
    esc = lambda s: re.sub(r"([&%_#$])", r"\\\1", str(s))
    body = "\n".join(" & ".join(esc(fmt(v)) for v in row) + r" \\" for row in df.itertuples(index=False))
    tex = (f"\\begin{{table}}[htbp]\n\\centering\n\\caption{{{esc(caption)}}}\n\\label{{tab:{name}}}\n"
           f"\\resizebox{{\\textwidth}}{{!}}{{\\begin{{tabular}}{{{'l' * 2 + 'r' * (len(cols) - 2)}}}\n\\toprule\n"
           + " & ".join(esc(c) for c in cols) + " \\\\\n\\midrule\n" + body
           + "\n\\bottomrule\n\\end{tabular}}\n\\end{table}\n")
    (TAB / f"{name}.tex").write_text(tex)


TABLES = {}


def table(df, name, caption):
    df.to_csv(TAB / f"{name}.csv", index=False)
    to_latex(df, name, caption)
    TABLES[name] = df


# ---------------------------------------------------------------- metrics
def yearly_t(s):
    """t-statistic from one average per calendar year (s is indexed by date)."""
    y = pd.Series(s).groupby(pd.DatetimeIndex(pd.Series(s).index).year).mean().dropna()
    return y.mean() / y.std(ddof=1) * np.sqrt(len(y)) if len(y) >= 3 and y.std() > 0 else np.nan


def within_peer(d, m, fn):
    x = d[["date", "peer_group", m, "y_raw"]].dropna()
    x = x[x.groupby(["date", "peer_group"]).y_raw.transform("size") >= 5]
    x["rp"] = x.groupby(["date", "peer_group"])[m].rank(pct=True)
    x["ry"] = x.groupby(["date", "peer_group"]).y_raw.rank(pct=True)
    return x.groupby("date").apply(fn, include_groups=False).dropna()


def scores(d, m, target):
    """d = labelled test rows of one run. Error metrics in model space, skill metrics on raw outcomes."""
    p, y = d[m].values, d.y.values
    e = p - y
    pic = peer_rank_ic(d, m, "y_raw")
    pooled = d.groupby("date").apply(lambda z: z[m].rank().corr(z.y_raw.rank()) if len(z) >= 20 else np.nan,
                                     include_groups=False).dropna()
    hit = within_peer(d, m, lambda z: ((z.rp > 0.5) == (z.ry > 0.5)).mean())
    q51 = within_peer(d, m, lambda z: z.y_raw[z.rp > 0.8].mean() - z.y_raw[z.rp <= 0.2].mean())
    out = {"RMSE": np.sqrt(np.mean(e ** 2)), "MAE": np.mean(np.abs(e)),
           "R2_OS": 1 - np.sum(e ** 2) / np.sum((y - d.train_mean.values) ** 2),
           "Peer IC": pic.mean(), "Peer IC t (years)": yearly_t(pic),
           "Years IC > 0 %": 100 * (pic.groupby(pic.index.year).mean() > 0).mean() if len(pic) else np.nan,
           "Pooled IC": pooled.mean(), "Peer hit rate": hit.mean(),
           "Q5-Q1 realised": q51.mean(), "Q5-Q1 t (years)": yearly_t(q51)}
    if target == "vol":                      # MAPE is unstable for near-zero volatility (liquid funds)
        ok = np.abs(y) >= 0.01
        out["MAPE % (vol>=1%)"] = 100 * np.mean(np.abs(e[ok] / y[ok]))
    return out


def dm_test(d, m, ref):
    """Diebold-Mariano on yearly mean squared-error differences (one value per test year)."""
    yr = d.date.dt.year
    dl = ((d[m] - d.y) ** 2 - (d[ref] - d.y) ** 2).groupby(yr).mean().dropna()
    if len(dl) < 4:
        return np.nan, np.nan
    r = sm.OLS(dl.values, np.ones(len(dl))).fit()
    return float(r.tvalues[0]), float(r.pvalues[0])


runs = []
for f in sorted(glob.glob(str(RES / "preds_H*_*.parquet"))):
    h, target, scheme = re.search(r"preds_H(\d+)_(\w+?)_(oot|group|transfer)\.parquet", f).groups()
    pr = pd.read_parquet(f)
    if "labelled" not in pr:
        raise SystemExit(f"{f} comes from version 1 of mf_03 - delete the results folder and rerun mf_03.")
    runs.append((int(h), target, scheme, pr))
if not runs:
    raise SystemExit("No prediction files found - run mf_03_models.py first.")
runs.sort(key=lambda r: (r[1], r[0]))
TARGETS_DONE = list(dict.fromkeys(t for _, t, _, _ in runs))
LAB = {(h, t, s): d[d.labelled] for h, t, s, d in runs}

# ---------------------------------------------------------------- Table 1: data universe
uni = pd.read_csv(DATA / "universe_by_horizon.csv")
table(uni, "T1_universe", "Study universe by forecast horizon (open-ended regular growth plans)")
qa = DATA / "qa_reclassified_schemes.csv"
if qa.exists():
    rq = pd.read_csv(qa)
    table(rq.groupby(["label", "asset_class"]).size().reset_index(name="schemes"), "T1b_reclassified",
          "Schemes whose AMFI label disagreed with their return behaviour (label -> corrected class)")

# ---------------------------------------------------------------- Table 2: model ladder
rows, fold_rows, stat_rows = [], [], []
for h, target, scheme, _ in runs:
    d = LAB[(h, target, scheme)]
    kind = TARGET_KIND[target]
    models = [m for m in LADDER if m in d.columns]
    base = scores(d, BASELINE, target)
    for m in models:
        s = scores(d, m, target)
        tm, pm = dm_test(d, m, PRIMARY_META) if m != PRIMARY_META else (np.nan, np.nan)
        tb, pb = dm_test(d, m, BASELINE) if m != BASELINE else (np.nan, np.nan)
        rows.append({"Horizon (y)": h, "Target": target, "Kind": kind, "Validation": scheme, "Family": FAMILY[m],
                     "Model": m, **s, "RMSE gain vs baseline %": 100 * (1 - s["RMSE"] / base["RMSE"]),
                     "Peer IC gain vs baseline": s["Peer IC"] - base["Peer IC"],
                     "DM t vs baseline": tb, "DM p vs baseline": pb, "DM t vs meta": tm, "DM p vs meta": pm})
        for fold, g in d.groupby("fold"):
            fold_rows.append({"Horizon (y)": h, "Target": target, "Validation": scheme, "fold": fold, "Model": m,
                              "RMSE": np.sqrt(np.mean((g[m] - g.y) ** 2)),
                              "Peer IC": peer_rank_ic(g, m, "y_raw").mean()})
    fr = pd.DataFrame([r for r in fold_rows if (r["Horizon (y)"], r["Target"], r["Validation"]) ==
                       (h, target, scheme)]).pivot(index="fold", columns="Model", values="RMSE").dropna(axis=1)
    if fr.shape[0] >= 3 and fr.shape[1] >= 3:
        st, pv = friedmanchisquare(*[fr[c] for c in fr.columns])
        stat_rows.append({"Horizon (y)": h, "Target": target, "Validation": scheme, "Test": "Friedman (fold RMSE)",
                          "Statistic": st, "p-value": pv, "Folds": fr.shape[0], "Models": fr.shape[1]})
main = pd.DataFrame(rows)
for (h, t, s), g in main.groupby(["Horizon (y)", "Target", "Validation"]):
    table(g.drop(columns=["Horizon (y)", "Target", "Kind", "Validation"]).round(4), f"T2_models_H{h}_{t}_{s}",
          f"Out-of-sample performance, {h}-year {lc(TARGET_LABELS[t])} ({s})")
main.round(5).to_csv(TAB / "T2_models_all.csv", index=False)
folds = pd.DataFrame(fold_rows)
folds.to_csv(TAB / "T2b_fold_metrics.csv", index=False)

# ---------------------------------------------------------------- Table 3: headline - one row per model, all horizons
for t in TARGETS_DONE:
    sub = main[main.Target == t]
    met = PRIMARY[TARGET_KIND[t]]
    wide = sub.pivot_table(index="Model", columns="Horizon (y)", values=met).reindex(
        [m for m in LADDER if m in sub.Model.values])
    wide.columns = [f"{met} {c}y" for c in wide.columns]
    table(wide.reset_index().round(4), f"T3_headline_{t}", f"{PRIMARY_LABEL[met]} by horizon - {TARGET_LABELS[t]}")

# ---------------------------------------------------------------- Table 4: significance
tk_rows, mcs_rows = [], []
for (h, t, s), g in folds.groupby(["Horizon (y)", "Target", "Validation"]):
    keep = [m for m in [BASELINE, "Ridge", "Random Forest", "XGBoost", "LightGBM", "CatBoost", "LightGBM-Optuna",
                        PRIMARY_META] if m in g.Model.values]
    g = g[g.Model.isin(keep)]
    if g.fold.nunique() >= 3:
        tk = pairwise_tukeyhsd(g.RMSE, g.Model, alpha=0.05)
        res = pd.DataFrame(tk.summary().data[1:], columns=tk.summary().data[0])
        tk_rows.append(res.assign(**{"Horizon (y)": h, "Target": t, "Validation": s}))
try:   # Model Confidence Set (Hansen, Lunde and Nason 2011) on date-level losses
    from arch.bootstrap import MCS
    for h, t, s, _ in runs:
        d = LAB[(h, t, s)]
        ms = [m for m in LADDER if m in d.columns]
        loss = pd.DataFrame({m: (d[m] - d.y) ** 2 for m in ms}).groupby(d.date.values).mean()
        if len(loss) >= 12:
            mcs = MCS(loss, size=0.10, reps=1000, block_size=max(2, min(4 * h, len(loss) // 3)), method="R", seed=1)
            mcs.compute()
            pv = mcs.pvalues.iloc[:, 0]
            for m in ms:
                mcs_rows.append({"Horizon (y)": h, "Target": t, "Validation": s, "Model": m,
                                 "MCS p-value": pv.get(m, np.nan), "In 90% MCS": m in mcs.included})
except ImportError:
    print("  (pip install arch to add the Model Confidence Set table)")
if stat_rows:
    table(pd.DataFrame(stat_rows).round(4), "T4a_friedman", "Friedman test of equal model RMSE across test years")
if tk_rows:
    table(pd.concat(tk_rows)[["Horizon (y)", "Target", "Validation", "group1", "group2", "meandiff", "p-adj",
                              "lower", "upper", "reject"]], "T4b_tukey_hsd", "Tukey HSD on test-year RMSE")
table(main[["Horizon (y)", "Target", "Validation", "Model", "DM t vs baseline", "DM p vs baseline",
            "DM t vs meta", "DM p vs meta"]].round(4), "T4c_diebold_mariano",
      "Diebold-Mariano tests on yearly losses (negative t = lower loss than the reference)")
if mcs_rows:
    table(pd.DataFrame(mcs_rows).round(4), "T4d_model_confidence_set", "90% Model Confidence Set")

# ---------------------------------------------------------------- Table 5: by asset class and category
cat_rows = []
for h, t, s, _ in runs:
    d = LAB[(h, t, s)]
    met = PRIMARY[TARGET_KIND[t]]
    sub = main[(main["Horizon (y)"] == h) & (main.Target == t) & (main.Validation == s)]
    best = sub[~sub.Family.isin(["Baseline", "Meta-ensemble"])].sort_values(met, ascending=False).Model.iloc[0]
    for level in ("broad_class", "scheme_category"):
        for cat, g in d.groupby(level, observed=True):
            if len(g) < 150:
                continue
            for m, role in ((BASELINE, "Baseline"), (best, "Best single model"), (PRIMARY_META, "Meta")):
                sc = scores(g, m, t)
                cat_rows.append({"Horizon (y)": h, "Target": t, "Validation": s, "Level": level, "Category": cat,
                                 "n": len(g), "Model": m, "Role": role, "R2_OS": sc["R2_OS"],
                                 "Peer IC": sc["Peer IC"], "Q5-Q1 realised": sc["Q5-Q1 realised"]})
cats = pd.DataFrame(cat_rows)
table(cats.round(4), "T5_category_performance", "Performance by asset class and SEBI category")

# ---------------------------------------------------------------- Table 6: ablation
abl = pd.concat([pd.read_csv(f) for f in glob.glob(str(RES / "ablation_*.csv"))])
abl = (abl.groupby(["horizon", "target", "scheme", "feature_set"], sort=False)[["rmse", "r2_os", "peer_ic"]]
          .mean().reset_index())
table(abl.round(4), "T6_ablation", "Ablation: LightGBM with nested feature blocks (mean over test years)")

# ---------------------------------------------------------------- Table 7: economic value and survivorship
panel = pd.read_parquet(DATA / "panel.parquet")
ycols = [c for c in panel.columns if c.startswith("y_")]
eco_rows = []
for h, t, s, d in runs:
    if TARGET_KIND[t] != "rank" and t != "cagr":
        continue
    x = d[["date", "scheme_code", "peer_group", "labelled", PRIMARY_META]].merge(
        panel[["date", "scheme_code"] + ycols], on=["date", "scheme_code"])
    x["Quintile"] = (x.groupby(["date", "peer_group"])[PRIMARY_META].rank(pct=True).mul(5).apply(np.ceil)
                      .clip(1, 5).astype(int))
    for q, g in x.groupby("Quintile"):
        gl = g[g.labelled]
        eco_rows.append({"Horizon (y)": h, "Ranked on": t, "Validation": s, "Quintile": f"Q{q}", "n": len(gl),
                         "Realised CAGR": gl[f"y_cagr_{h}"].mean(), "Realised excess CAGR": gl[f"y_excess_{h}"].mean(),
                         "Realised volatility": gl[f"y_vol_{h}"].mean(), "Realised Sharpe": gl[f"y_sharpe_{h}"].mean(),
                         "Realised max drawdown": gl[f"y_mdd_{h}"].mean(),
                         "Closed before horizon %": 100 * (~g.labelled).mean()})
    xl = x[x.labelled & x.Quintile.isin([1, 5])]
    sp = xl.groupby([xl.date.dt.year, "Quintile"])[f"y_excess_{h}"].mean().unstack()
    if {1, 5} <= set(sp.columns) and len(sp) >= 3:
        diff = (sp[5] - sp[1]).dropna()
        eco_rows.append({"Horizon (y)": h, "Ranked on": t, "Validation": s, "Quintile": "Q5-Q1", "n": len(diff),
                         "Realised excess CAGR": diff.mean(),
                         "t (years)": diff.mean() / diff.std(ddof=1) * np.sqrt(len(diff))})
eco = pd.DataFrame(eco_rows)
if len(eco):
    table(eco.round(4), "T7_economic_value", "Realised outcomes of funds sorted into quintiles of the meta-model "
          "forecast within their peer group, and the share that closed before the horizon")

# ---------------------------------------------------------------- Tables 8-10: tuning, meta weights, SHAP blocks
tp = [dict(json.load(open(f)), run=re.search(r"optuna_(.*)\.json", f).group(1))
      for f in glob.glob(str(RES / "optuna_*.json"))]
if tp:
    table(pd.DataFrame(tp).round(4), "T8_optuna_params", "Optuna-selected LightGBM hyper-parameters")
mw = []
for f in glob.glob(str(RES / "meta_*.json")):
    j = json.load(open(f))
    h, t, s = re.search(r"meta_H(\d+)_(\w+?)_(oot|group|transfer)_", f).groups()
    mw.append({"Horizon (y)": int(h), "Target": t, "Validation": s, **j["nnls_weights"]})
if mw:
    mw = pd.DataFrame(mw).groupby(["Horizon (y)", "Target", "Validation"]).mean().reset_index()
    table(mw.round(3), "T9_meta_weights", "Average NNLS stacking weights of the base models")
groups = json.load(open(RES / "feature_groups.json"))
g_of = {f: g for g, fs in groups.items() for f in fs}
shap_rows, shap_runs = [], {}
for f in sorted(glob.glob(str(RES / "shap_*.npz"))):
    h, t, s = re.search(r"shap_H(\d+)_(\w+?)_(oot|group|transfer)", f).groups()
    z = np.load(f, allow_pickle=True)
    imp = pd.Series(np.abs(z["values"]).mean(0), index=z["features"])
    shap_runs[(int(h), t, s)] = z
    for grp, v in imp.groupby(imp.index.map(g_of)).sum().items():
        shap_rows.append({"Horizon (y)": int(h), "Target": t, "Validation": s, "Feature block": grp,
                          "Share of |SHAP| %": 100 * v / imp.sum()})
shap_tab = pd.DataFrame(shap_rows)
table(shap_tab.round(2), "T10_shap_blocks", "Share of mean |SHAP| by feature block (LightGBM)")

with pd.ExcelWriter(PAPER / "Results_Tables.xlsx") as xw:
    for k, v in TABLES.items():
        v.to_excel(xw, sheet_name=k[:31], index=False)


# ======================================================================== FIGURES
def best_single(t, h):
    met = PRIMARY[TARGET_KIND[t]]
    sub = main[(main.Target == t) & (main["Horizon (y)"] == h) & ~main.Family.isin(["Baseline", "Meta-ensemble"])]
    return sub.sort_values(met, ascending=False).Model.iloc[0]


def bar_ladder(t):
    met = PRIMARY[TARGET_KIND[t]]
    sub = main[main.Target == t]
    hs = sorted(sub["Horizon (y)"].unique())
    order = [m for m in LADDER if m in sub.Model.values]
    fig, axes = plt.subplots(1, len(hs), figsize=(3.1 * len(hs), 4.6), sharey=True)
    for ax, h in zip(np.atleast_1d(axes), hs):
        g = sub[sub["Horizon (y)"] == h].drop_duplicates("Model").set_index("Model").reindex(order)
        colors = [SERIES[0] if m == PRIMARY_META else "#9c9c9c" if m == BASELINE else MUTED for m in g.index]
        v = g[met]
        floor = -0.5 if met == "R2_OS" else -0.2
        ax.barh(range(len(g)), v.clip(lower=floor), color=colors, height=0.6)
        ax.axvline(0, color=AXIS, lw=1)
        ax.set_xlim(left=max(floor, min(0, v.min()) - 0.02))
        for i, val in enumerate(v):
            if val < floor:
                ax.annotate(f"{val:.2f} \u25c0", (floor, i), xytext=(2, -3), textcoords="offset points",
                            fontsize=7, color=INK2)
        ax.axvline(v[BASELINE], color="#9c9c9c", lw=1, ls="--")
        ax.set_yticks(range(len(g)), g.index)
        ax.invert_yaxis()
        ax.set_title(f"{h}-year ({g.Validation.dropna().iloc[0]})")
        ax.set_xlabel(PRIMARY_LABEL[met])
        ax.grid(axis="y", visible=False)
        b = v.idxmax()
        ax.annotate(f"{v[b]:.3f}", (v[b], order.index(b)), xytext=(3, -3), textcoords="offset points",
                    color=INK, fontsize=8)
    suptitle(fig, f"Model ladder - {TARGET_LABELS[t]} (dashed line = persistence baseline)")
    save_fig(fig, f"F1_model_ladder_{t}")


def heat_gain(t):
    kind = TARGET_KIND[t]
    col, lab = (("RMSE gain vs baseline %", "RMSE reduction vs persistence (%)") if kind == "level" else
                ("Peer IC gain vs baseline", "Peer IC minus persistence peer IC"))
    sub = main[main.Target == t]
    w = sub.pivot_table(index="Model", columns="Horizon (y)", values=col).reindex(
        [m for m in LADDER if m in sub.Model.values and m != BASELINE])
    fig, ax = plt.subplots(figsize=(1.2 * w.shape[1] + 3, 0.32 * len(w) + 1.2))
    lim = float(np.nanpercentile(np.abs(w.values), 90)) or 1.0
    im = ax.imshow(w.values, cmap=DIV, vmin=-lim, vmax=lim, aspect="auto")
    ax.set_xticks(range(w.shape[1]), [f"{c}y" for c in w.columns])
    ax.set_yticks(range(len(w)), w.index)
    ax.grid(False)
    for i in range(w.shape[0]):
        for j in range(w.shape[1]):
            v = w.values[i, j]
            if np.isfinite(v):
                ax.text(j, i, f"{v:.1f}" if kind == "level" else f"{v:+.3f}", ha="center", va="center",
                        fontsize=7.5, color="#ffffff" if abs(v) > 0.6 * lim else INK)
    fig.colorbar(im, ax=ax, shrink=0.8, label=lab)
    ax.set_title(f"Gain over the persistence baseline - {TARGET_LABELS[t]}", loc="left")
    save_fig(fig, f"F2_gain_heatmap_{t}")


def calibration(t):
    sel = [(h, s) for h, tt, s, _ in runs if tt == t]
    fig, axes = plt.subplots(1, len(sel), figsize=(3.2 * len(sel), 3.2))
    for ax, (h, s) in zip(np.atleast_1d(axes), sel):
        d = LAB[(h, t, s)]
        if TARGET_KIND[t] == "level":
            lo, hi = np.nanpercentile(np.r_[d.y, d[PRIMARY_META]], [1, 99])
            ax.hexbin(d.y, d[PRIMARY_META], gridsize=40, cmap=SEQ, mincnt=1, extent=(lo, hi, lo, hi), bins="log")
            ax.plot([lo, hi], [lo, hi], color=SERIES[1], lw=1.2)
            ax.set_xlabel("Realised")
            ax.set_ylabel("Forecast (meta-model)")
            ax.grid(False)
        else:   # mean realised peer percentile by forecast decile
            dec = pd.qcut(d[PRIMARY_META].rank(method="first"), 10, labels=False) + 1
            g = (d.y + 0.5).groupby(dec).mean()
            gb = (d.y + 0.5).groupby(pd.qcut(d[BASELINE].rank(method="first"), 10, labels=False) + 1).mean()
            ax.plot(gb.index, 100 * gb.values, marker="o", ms=4, color="#9c9c9c", label="Persistence")
            ax.plot(g.index, 100 * g.values, marker="o", ms=4, color=SERIES[0], label="Meta-model")
            ax.axhline(50, color=AXIS, lw=1)
            ax.set_xlabel("Forecast decile")
            ax.set_ylabel("Realised peer percentile")
            ax.legend(fontsize=7)
        ax.set_title(f"{h}-year ({s})")
    suptitle(fig, f"Calibration - {TARGET_LABELS[t]}")
    save_fig(fig, f"F3_calibration_{t}")


def ic_time(t):
    sub = folds[folds.Target == t]
    hs = sorted(sub["Horizon (y)"].unique())
    fig, axes = plt.subplots(1, len(hs), figsize=(3.4 * len(hs), 3), sharey=True)
    for ax, h in zip(np.atleast_1d(axes), hs):
        g = sub[sub["Horizon (y)"] == h]
        for m, col in ((BASELINE, "#9c9c9c"), (best_single(t, h), SERIES[1]), (PRIMARY_META, SERIES[0])):
            x = g[g.Model == m].sort_values("fold")
            ax.plot(x.fold, x["Peer IC"], marker="o", ms=4, color=col, label=m)
        ax.axhline(0, color=AXIS, lw=1)
        ax.set_title(f"{h}-year")
        ax.set_xlabel("Test year")
        ax.tick_params(axis="x", rotation=45)
        ax.legend(fontsize=6.5, loc="lower left")
    np.atleast_1d(axes)[0].set_ylabel("Peer rank IC")
    suptitle(fig, f"Peer rank IC by test year - {TARGET_LABELS[t]}")
    save_fig(fig, f"F4_ic_by_year_{t}")


def cat_heat(t):
    sub = cats[(cats.Target == t) & (cats.Level == "scheme_category") & (cats.Model == PRIMARY_META)]
    if sub.empty:
        return
    w = sub.pivot_table(index="Category", columns="Horizon (y)", values="Peer IC")
    w = w.loc[w.mean(axis=1).sort_values(ascending=False).index]
    fig, ax = plt.subplots(figsize=(1.1 * w.shape[1] + 4.5, 0.27 * len(w) + 1.2))
    im = ax.imshow(w.values, cmap=DIV, vmin=-0.6, vmax=0.6, aspect="auto")
    ax.set_xticks(range(w.shape[1]), [f"{c}y" for c in w.columns])
    ax.set_yticks(range(len(w)), [c[:40] for c in w.index], fontsize=7.5)
    ax.grid(False)
    for i in range(w.shape[0]):
        for j in range(w.shape[1]):
            if np.isfinite(w.values[i, j]):
                ax.text(j, i, f"{w.values[i, j]:.2f}", ha="center", va="center", fontsize=7, color=INK)
    fig.colorbar(im, ax=ax, shrink=0.6, label="Peer rank IC")
    ax.set_title(f"Peer rank IC of the meta-model by SEBI category - {TARGET_LABELS[t]}", loc="left")
    save_fig(fig, f"F5_category_ic_{t}")


def class_bars(t):
    met = "Peer IC"
    sub = cats[(cats.Target == t) & (cats.Level == "broad_class")]
    if sub.empty:
        return
    roles = ["Baseline", "Best single model", "Meta"]
    hs = sorted(sub["Horizon (y)"].unique())
    fig, axes = plt.subplots(1, len(hs), figsize=(3.3 * len(hs), 3.2), sharey=True)
    for ax, h in zip(np.atleast_1d(axes), hs):
        g = sub[sub["Horizon (y)"] == h].pivot_table(index="Category", columns="Role", values=met)
        g = g.reindex([c for c in CLASS_ORDER if c in g.index])
        x = np.arange(len(g))
        for k, (r, col) in enumerate(zip(roles, ["#9c9c9c", SERIES[1], SERIES[0]])):
            if r in g:
                ax.bar(x + (k - 1) * 0.26, g[r], width=0.24, color=col, label=r)
        ax.axhline(0, color=AXIS, lw=1)
        ax.set_xticks(x, g.index, rotation=30)
        ax.set_title(f"{h}-year")
        ax.grid(axis="x", visible=False)
    np.atleast_1d(axes)[0].set_ylabel("Peer rank IC")
    np.atleast_1d(axes)[0].legend(fontsize=7)
    suptitle(fig, f"Fund-selection skill by asset class - {TARGET_LABELS[t]}")
    save_fig(fig, f"F6_asset_class_ic_{t}")


def shap_plots(t):
    sel = {k: v for k, v in shap_runs.items() if k[1] == t}
    if not sel:
        return
    for (h, _, s), z in sel.items():
        vals, feats, data = z["values"], list(z["features"]), z["data"]
        order = np.argsort(np.abs(vals).mean(0))[::-1][:15]
        fig, ax = plt.subplots(figsize=(6.2, 4.8))
        rng = np.random.default_rng(0)
        for r, j in enumerate(order):
            v, x = vals[:, j], data[:, j]
            ok = np.isfinite(x)
            c = np.full(len(x), 0.5)
            if ok.sum() > 1:
                c[ok] = pd.Series(x[ok]).rank(pct=True).values
            ax.scatter(v, np.full(len(v), r) + rng.uniform(-0.3, 0.3, len(v)), c=c, cmap=DIV.reversed(), s=4,
                       alpha=0.6, linewidths=0)
        ax.set_yticks(range(len(order)), [feats[j] for j in order], fontsize=7.5)
        ax.invert_yaxis()
        ax.axvline(0, color=AXIS, lw=1)
        ax.set_xlabel("SHAP value (impact on forecast)")
        ax.set_title(f"SHAP summary, {h}-year {lc(TARGET_LABELS[t])} (red = high feature value)",
                     loc="left", fontsize=9)
        save_fig(fig, f"F7_shap_H{h}_{t}_{s}")
    blk = shap_tab[shap_tab.Target == t].pivot_table(index="Horizon (y)", columns="Feature block",
                                                      values="Share of |SHAP| %")
    blk = blk[[c for c in ["Fund history", "Category", "Peer-relative", "Macro"] if c in blk]]
    fig, ax = plt.subplots(figsize=(5.6, 2.6))
    left = np.zeros(len(blk))
    for k, c in enumerate(blk.columns):
        ax.barh([f"{h}y" for h in blk.index], blk[c], left=left, color=SERIES[k], label=c,
                edgecolor="#ffffff", linewidth=2, height=0.6)
        left += blk[c].values
    ax.set_xlabel("Share of mean |SHAP| (%)")
    ax.legend(ncol=4, fontsize=7, loc="upper left", bbox_to_anchor=(0, 1.25))
    ax.grid(axis="y", visible=False)
    save_fig(fig, f"F8_shap_blocks_{t}")


def ablation_plot(t):
    sub = abl[abl.target == t]
    if sub.empty:
        return
    col = "r2_os" if TARGET_KIND[t] == "level" else "peer_ic"
    fig, ax = plt.subplots(figsize=(5.8, 3.2))
    sets = list(dict.fromkeys(sub.feature_set))
    for k, h in enumerate(sorted(sub.horizon.unique())):
        g = sub[sub.horizon == h].set_index("feature_set").reindex(sets)
        ax.plot(range(len(sets)), g[col], marker="o", ms=5, color=SERIES[k], label=f"{h}-year")
    ax.set_xticks(range(len(sets)), ["Fund\nhistory", "+ Category", "+ Peer-\nrelative", "+ Macro"])
    ax.axhline(0, color=AXIS, lw=1)
    ax.set_ylabel(("Out-of-sample R\u00b2" if col == "r2_os" else "Peer rank IC") + " (LightGBM)")
    ax.legend(fontsize=7)
    ax.set_title(f"Ablation: value of each feature block - {TARGET_LABELS[t]}", loc="left")
    save_fig(fig, f"F9_ablation_{t}")


def quintile_plot():
    panels = [(t, col, lab) for t, col, lab in
              (("excess", "Realised excess CAGR", "Realised CAGR minus peer median (pp)"),
               ("sharpe", "Realised Sharpe", "Realised Sharpe ratio")) if t in eco["Ranked on"].values]
    if not panels:
        return
    fig, axes = plt.subplots(1, len(panels), figsize=(5.6 * len(panels), 3.4))
    for ax, (t, col, lab) in zip(np.atleast_1d(axes), panels):
        q = eco[(eco.Quintile != "Q5-Q1") & (eco["Ranked on"] == t)]
        hs = sorted(q["Horizon (y)"].unique())
        width = 0.8 / len(hs)
        for k, h in enumerate(hs):
            g = q[q["Horizon (y)"] == h]
            scale = 100 if t == "excess" else 1
            ax.bar(np.arange(5) + (k - (len(hs) - 1) / 2) * width, scale * g[col], width=width * 0.9,
                   color=SERIES[k], label=f"{h}-year")
        ax.set_xticks(range(5), ["Q1\n(lowest)", "Q2", "Q3", "Q4", "Q5\n(highest)"])
        ax.axhline(0, color=AXIS, lw=1)
        ax.set_ylabel(lab)
        ax.set_title(f"Funds ranked on forecast {lc(TARGET_LABELS[t])}")
        ax.grid(axis="x", visible=False)
        ax.legend(fontsize=7)
    suptitle(fig, "Realised outcomes by forecast quintile within peer groups")
    save_fig(fig, "F10_forecast_quintiles")


def survival_plot():
    q = eco[(eco.Quintile != "Q5-Q1") & (eco["Ranked on"] == "excess")]
    if q.empty:
        return
    fig, ax = plt.subplots(figsize=(5.6, 3.2))
    for k, h in enumerate(sorted(q["Horizon (y)"].unique())):
        g = q[q["Horizon (y)"] == h]
        ax.plot(range(1, 6), g["Closed before horizon %"], marker="o", ms=5, color=SERIES[k], label=f"{h}-year")
    ax.set_xticks(range(1, 6), ["Q1\n(lowest)", "Q2", "Q3", "Q4", "Q5\n(highest)"])
    ax.set_ylabel("Funds closed before the horizon (%)")
    ax.legend(fontsize=7)
    ax.set_title("Survivorship: closures by forecast quintile (excess return)", loc="left")
    save_fig(fig, "F11_closure_by_quintile")


def target_box():
    hs = sorted(main["Horizon (y)"].unique())
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.2))
    for ax, (col, lab) in zip(axes, [("cagr", "Forward CAGR (%)"), ("vol", "Forward volatility (%)")]):
        for k, cls in enumerate(CLASS_ORDER):
            data = [100 * panel.loc[panel.broad_class == cls, f"y_{col}_{h}"].dropna() for h in hs]
            pos = np.arange(len(hs)) + (k - 2.5) * 0.13
            bp = ax.boxplot(data, positions=pos, widths=0.11, showfliers=False, patch_artist=True)
            for b in bp["boxes"]:
                b.set(facecolor=CLASS_COLOR[cls], edgecolor=CLASS_COLOR[cls])
            for part in ("whiskers", "caps", "medians"):
                for ln in bp[part]:
                    ln.set(color=INK2 if part != "medians" else "#ffffff", linewidth=1)
        ax.set_xticks(range(len(hs)), [f"{h}y" for h in hs])
        ax.set_ylabel(lab)
        ax.grid(axis="x", visible=False)
    handles = [plt.Rectangle((0, 0), 1, 1, color=CLASS_COLOR[c]) for c in CLASS_ORDER]
    fig.legend(handles, CLASS_ORDER, ncol=6, loc="upper center", fontsize=7, bbox_to_anchor=(0.5, 1.04))
    save_fig(fig, "F0_target_distributions")


target_box()
for t in TARGETS_DONE:
    bar_ladder(t)
    heat_gain(t)
    calibration(t)
    ic_time(t)
    cat_heat(t)
    class_bars(t)
    shap_plots(t)
    ablation_plot(t)
if len(eco):
    quintile_plot()
    survival_plot()
print(f"Tables -> {TAB}\nFigures -> {FIG}\nWorkbook -> {PAPER / 'Results_Tables.xlsx'}")
