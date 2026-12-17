"""Step 2 - build the fund x quarter-end panel.

Features use only data up to the snapshot date t; targets use only (t, t + H years].
Run:  python mf_02_features.py
"""
import numpy as np
import pandas as pd
from joblib import Parallel, delayed

from mf_config import (DATA, BDAYS, FFILL_LIMIT, HORIZONS, SNAPSHOT_MONTHS, MIN_PEERS, MIXED_PEERS,
                       EQUITY_NAME, EXCLUDE_RE, canon_category)

nav = pd.read_parquet(DATA / "nav_clean.parquet")
meta = pd.read_csv(DATA / "scheme_meta.csv", dtype={"scheme_code": str}, parse_dates=["first_date"])
nav["scheme_code"] = nav["scheme_code"].astype(str)
meta = meta[~meta.scheme_name.str.contains(EXCLUDE_RE)]          # drop non-investable pools
nav = nav[nav.scheme_code.isin(meta.scheme_code)]
macro = pd.read_parquet(DATA / "macro_daily.parquet")

# weekday grid (holidays carried forward) -> BDAYS weekdays per year
GRID = pd.bdate_range(nav.date.min(), max(nav.date.max(), macro.index.max()))
MKT = np.log(macro["bse_sensex"].reindex(GRID).ffill()).diff()           # same-day market return
RF = macro["india_call_money_rate_pct"].reindex(GRID).ffill().bfill() / 100 / BDAYS
W = {"m1": BDAYS // 12, "m3": BDAYS // 4, "m6": BDAYS // 2, "y1": BDAYS, "y3": 3 * BDAYS, "y5": 5 * BDAYS}


def window_mdd(v, start, end):
    """Max drawdown of v[start:end] (inclusive), NaN if the window is incomplete."""
    if start < 0 or end >= len(v):
        return np.nan
    w = v[start:end + 1]
    if np.isnan(w).mean() > 0.2:
        return np.nan
    w = w[~np.isnan(w)]
    return float(np.min(w / np.maximum.accumulate(w) - 1.0))


def one_fund(code, s):
    s = s.set_index("date")["nav"]
    grid = GRID[(GRID >= s.index[0]) & (GRID <= s.index[-1])]
    if len(grid) < W["y1"] + 5:
        return None
    nv = s.reindex(s.index.union(grid)).ffill(limit=FFILL_LIMIT).reindex(grid)
    lr = np.log(nv).diff()
    mkt, rf = MKT.reindex(grid), RF.reindex(grid)
    roll = lambda x, w: x.rolling(w, min_periods=int(0.8 * w))

    f = pd.DataFrame(index=grid)
    for k in ("m1", "m3", "m6", "y1"):
        f[f"ret_{k}"] = nv / nv.shift(W[k]) - 1
    for k, yrs in (("y3", 3), ("y5", 5)):
        f[f"ret_{k}"] = (nv / nv.shift(W[k])) ** (1 / yrs) - 1
    for k in ("m3", "y1", "y3"):
        f[f"vol_{k}"] = roll(lr, W[k]).std() * np.sqrt(BDAYS)
    f["dvol_y1"] = np.sqrt(roll(lr.clip(upper=0) ** 2, W["y1"]).mean() * BDAYS)
    rf1, rf3 = rf.rolling(W["y1"]).mean() * BDAYS, rf.rolling(W["y3"]).mean() * BDAYS
    f["sharpe_y1"] = (f.ret_y1 - rf1) / f.vol_y1.clip(lower=1e-3)
    f["sharpe_y3"] = (f.ret_y3 - rf3) / f.vol_y3.clip(lower=1e-3)
    f["sortino_y1"] = (f.ret_y1 - rf1) / f.dvol_y1.clip(lower=1e-3)
    f["beta_y1"] = roll(lr, W["y1"]).cov(mkt) / roll(mkt, W["y1"]).var()
    f["corr_y1"] = roll(lr, W["y1"]).corr(mkt)
    f["skew_y1"] = roll(lr, W["y1"]).skew()
    f["kurt_y1"] = roll(lr, W["y1"]).kurt()
    f["zero_ret_share_y1"] = (lr == 0).astype(float).rolling(W["y1"]).mean()
    f["log_nav"] = np.log(nv)

    # month-end series -> share of positive months in the last year
    me_all = pd.DatetimeIndex(pd.Series(grid, index=grid).groupby(grid.to_period("M")).max().values)
    mret = nv.reindex(me_all).pct_change()
    pos = (mret > 0).astype(float).where(mret.notna()).rolling(12, min_periods=10).mean()

    # snapshot dates: last weekday of the chosen months, with a live NAV
    snaps = [d for d in me_all if d.month in SNAPSHOT_MONTHS and pd.notna(nv.get(d))]
    if not snaps:
        return None
    out = f.reindex(snaps)
    out["pos_month_share_y1"] = pos.reindex(snaps).values
    out["age_y"] = [(d - s.index[0]).days / 365.25 for d in snaps]
    pos_idx = grid.get_indexer(snaps)
    v = nv.values
    out["mdd_y1"] = [window_mdd(v, p - W["y1"], p) for p in pos_idx]
    out["mdd_y3"] = [window_mdd(v, p - W["y3"], p) for p in pos_idx]

    # forward targets for every horizon
    for h in HORIZONS:
        wh = h * BDAYS
        cagr = (nv.shift(-wh) / nv) ** (1 / h) - 1
        vol = roll(lr, wh).std().shift(-wh) * np.sqrt(BDAYS)
        rf_f = rf.rolling(wh).mean().shift(-wh) * BDAYS
        out[f"y_cagr_{h}"] = cagr.reindex(snaps).values
        out[f"y_vol_{h}"] = vol.reindex(snaps).values
        out[f"y_sharpe_{h}"] = ((cagr - rf_f) / vol.clip(lower=1e-3)).clip(-10, 10).reindex(snaps).values
        out[f"y_mdd_{h}"] = [window_mdd(v, p, p + wh) for p in pos_idx]
    out.index.name = "date"
    return out.reset_index().assign(scheme_code=code)


groups = [(c, g[["date", "nav"]]) for c, g in nav.groupby("scheme_code", sort=False)]
print(f"Building features for {len(groups):,} schemes ...")
parts = Parallel(n_jobs=-1, batch_size=16, verbose=5)(delayed(one_fund)(c, g) for c, g in groups)
panel = pd.concat([p for p in parts if p is not None], ignore_index=True)
for c in ["sharpe_y1", "sharpe_y3", "sortino_y1"]:
    panel[c] = panel[c].clip(-10, 10)
panel = panel.merge(meta[["scheme_code", "scheme_name", "fund_house", "scheme_category",
                          "broad_class", "plan", "family"]], on="scheme_code", how="inner")

# ---------------------------------------------------------------- asset class checked against return behaviour
# AMFI's pre-2018 "Income" label holds hundreds of equity and hybrid funds. A fund's mandate shows in its
# returns, so the label is corrected when the fund's median 1-year volatility and Sensex beta disagree with it.
fb = panel.groupby("scheme_code").agg(label=("broad_class", "first"), sname=("scheme_name", "first"),
                                      med_vol=("vol_y1", "median"), med_beta=("beta_y1", "median"))
beh = pd.Series(np.select([(fb.med_beta >= 0.6) | ((fb.med_vol >= 0.12) & (fb.med_beta >= 0.3)),
                           (fb.med_vol < 0.04) & (fb.med_beta.abs() < 0.15)], ["Equity", "Debt"], "Mixed"),
                index=fb.index)
fb["asset_class"] = fb.label
fb.loc[(fb.label == "Debt") & (beh == "Equity"), "asset_class"] = "Equity"
mixed_debt = (fb.label == "Debt") & (beh == "Mixed")
fb.loc[mixed_debt, "asset_class"] = np.where(fb.sname[mixed_debt].str.contains(EQUITY_NAME), "Equity", "Hybrid")
fb.loc[(fb.label == "Equity") & (beh == "Debt"), "asset_class"] = "Debt"
fb[fb.asset_class != fb.label].assign(behaviour=beh).to_csv(DATA / "qa_reclassified_schemes.csv")
print(f"  asset class corrected for {(fb.asset_class != fb.label).sum():,} schemes")
panel["label_class"], panel["amfi_category"] = panel.broad_class, panel.scheme_category
panel["broad_class"] = panel.scheme_code.map(fb.asset_class)
panel["scheme_category"] = panel.amfi_category.map(canon_category)

# ---------------------------------------------------------------- peer groups and peer-relative features
# Peers = same canonical SEBI category. Mixed categories (legacy labels, sector, index, FoF) and corrected
# funds use risk-matched peers: the tercile of 1-year volatility within the asset class on that date.
tert = panel.groupby(["date", "broad_class"]).vol_y1.transform(
    lambda v: pd.qcut(v.rank(method="first"), 3, labels=False) if v.notna().sum() >= 9 else 0)
risk_peer = panel.broad_class + " | risk " + (tert.fillna(1).astype(int) + 1).astype(str)
mixed = panel.scheme_category.isin(MIXED_PEERS) | (panel.broad_class != panel.label_class)
panel["peer_group"] = np.where(mixed, risk_peer, panel.broad_class + " | " + panel.scheme_category)
for fallback in (risk_peer, "ALL " + panel.broad_class):
    small = panel.groupby(["date", "peer_group"]).scheme_code.transform("size") < MIN_PEERS
    panel.loc[small, "peer_group"] = fallback[small]
peer = panel.groupby(["date", "peer_group"])
panel["peer_n_log"] = np.log(peer.scheme_code.transform("size"))
for c in ["ret_m6", "ret_y1", "ret_y3", "vol_y1", "sharpe_y1", "mdd_y1"]:
    panel[f"rel_{c}"] = panel[c] - peer[c].transform("median")
    panel[f"rank_{c}"] = peer[c].rank(pct=True)
for h in HORIZONS:   # peer-relative target: CAGR minus the peer median of funds with a realised outcome
    y = panel[f"y_cagr_{h}"]
    med = y.groupby([panel.date, panel.peer_group]).transform("median")
    cnt = y.groupby([panel.date, panel.peer_group]).transform("count")
    panel[f"y_excess_{h}"] = (y - med).where(cnt >= MIN_PEERS)

# ---------------------------------------------------------------- macro features (values known the day before)
m = macro.shift(1)
yr, yr3 = 365, 3 * 365
mac = pd.DataFrame(index=m.index)
for c in ["india_call_money_rate_pct", "india_repo_rate_pct", "india_10y_gsec_yield_pct",
          "us_fed_funds_rate_pct", "us_10y_treasury_yield_pct", "us_3m_treasury_yield_pct",
          "india_cpi_inflation_yoy_pct", "india_wpi_inflation_yoy_pct", "india_iip_growth_yoy_pct",
          "india_m3_growth_yoy_pct", "india_trade_balance_usd_bn", "us_cpi_inflation_yoy_pct",
          "us_nonfarm_payrolls_change_k", "us_vix"]:
    mac[c] = m[c]
for c in ["india_repo_rate_pct", "india_10y_gsec_yield_pct", "us_10y_treasury_yield_pct"]:
    mac[f"{c}_chg_1y"] = m[c] - m[c].shift(yr)
for c in ["bse_sensex", "us_nasdaq_composite", "usd_inr", "brent_usd_per_barrel", "gold_usd_per_oz"]:
    mac[f"{c}_ret_1y"] = m[c] / m[c].shift(yr) - 1
mac["bse_sensex_ret_3y"] = (m.bse_sensex / m.bse_sensex.shift(yr3)) ** (1 / 3) - 1
sx = np.log(m.bse_sensex).diff()
mac["bse_sensex_vol_1y"] = sx.where(sx != 0).rolling(yr, min_periods=200).std() * np.sqrt(BDAYS)
mac["sensex_drawdown"] = m.bse_sensex / m.bse_sensex.rolling(yr3, min_periods=1).max() - 1
mac["us_vix_avg_3m"] = m.us_vix.rolling(91, min_periods=60).mean()
mac["india_term_spread"] = m.india_10y_gsec_yield_pct - m.india_repo_rate_pct
mac["india_real_repo"] = m.india_repo_rate_pct - m.india_cpi_inflation_yoy_pct
mac["us_term_spread"] = m.us_10y_treasury_yield_pct - m.us_3m_treasury_yield_pct
mac["india_us_rate_gap"] = m.india_call_money_rate_pct - m.us_fed_funds_rate_pct
mac.columns = ["mac_" + c for c in mac.columns]
panel = panel.merge(mac, left_on="date", right_index=True, how="left")

num = panel.select_dtypes("float64").columns
panel[num] = panel[num].astype("float32")
panel = panel.sort_values(["date", "scheme_code"]).reset_index(drop=True)
panel.to_parquet(DATA / "panel.parquet", index=False)

# ---------------------------------------------------------------- universe table (Table 1 of the paper)
rows, data_end = [], nav.date.max()
for h in HORIZONS:
    d = panel[panel[f"y_cagr_{h}"].notna()]
    due = panel[panel.date + pd.DateOffset(years=h) <= data_end - pd.Timedelta(days=10)]
    rec = {"horizon_y": h, "observations": len(d), "schemes": d.scheme_code.nunique(),
           "families": d.family.nunique(), "first_snapshot": d.date.min().date(),
           "last_snapshot": d.date.max().date(),
           # survivorship: snapshots whose window had ended by the data end but have no outcome
           "lost_to_closure_pct": round(100 * due[f"y_cagr_{h}"].isna().mean(), 1),
           "peer_groups_per_date": round(d.groupby("date").peer_group.nunique().mean(), 1)}
    rec.update(d.groupby("broad_class").scheme_code.nunique().add_prefix("schemes_").to_dict())
    rows.append(rec)
pd.DataFrame(rows).to_csv(DATA / "universe_by_horizon.csv", index=False)
print(pd.DataFrame(rows).to_string(index=False))
print(f"Panel: {panel.shape[0]:,} rows x {panel.shape[1]} columns -> {DATA / 'panel.parquet'}")
