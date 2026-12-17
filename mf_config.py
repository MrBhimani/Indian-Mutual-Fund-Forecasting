"""Shared settings for the Indian mutual fund long-horizon forecasting pipeline.

Edit the three paths below (or set the environment variables MF_RAW, MF_MACRO, MF_OUT).
"""
import os
import re
from pathlib import Path

# ---------------------------------------------------------------- paths
RAW_NAV = Path(os.getenv("MF_RAW", r"D:\Research\Mutual_fund\all_schemes_nav.csv"))
MACRO_XLSX = Path(os.getenv("MF_MACRO", r"D:\Research\Mutual_fund\consolidated_indicators_minimal.xlsx"))
OUT = Path(os.getenv("MF_OUT", r"D:\Research\Mutual_fund\ml_output"))

DATA = OUT / "data"          # cleaned parquet files
RES = OUT / "results"        # model outputs (metrics, predictions, shap)
PAPER = OUT / "paper"        # final tables and figures for the manuscript
for _d in (DATA, RES, PAPER / "tables", PAPER / "figures"):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- study design
HORIZONS = [1, 3, 5, 10]                      # forecast horizons in years
TARGETS = ["vol", "sharpe", "excess", "cagr"]  # see TARGET_LABELS
TARGET_LABELS = {
    "cagr": "Forward CAGR",
    "excess": "Forward CAGR relative to peers",
    "vol": "Forward annualised volatility",
    "sharpe": "Forward Sharpe ratio",
    "mdd": "Forward maximum drawdown",
}
# "level": models predict the value itself (scored with R2 out-of-sample).
# "rank":  models predict the fund's percentile within its peer group (scored with peer rank IC);
#          the ranking is what an investor uses, and ranks are robust to outliers.
TARGET_KIND = {"vol": "level", "cagr": "level", "mdd": "level", "sharpe": "rank", "excess": "rank"}
TRANSFER_FROM = 5           # 10-year forecasts are trained on the longest horizon already observed
BDAYS = 261                 # weekdays per year (NAVs sit on a Mon-Fri grid, holidays carried forward)
FFILL_LIMIT = 7             # business days a missing NAV may be carried forward
JUMP_LOG = 0.40             # |log daily change| above this = face-value change, chain-linked
PLAN = "regular"            # "regular", "direct" or "both" (twin plans share a portfolio)
SNAPSHOT_MONTHS = [3, 6, 9, 12]   # quarter-end snapshots; use list(range(1, 13)) for monthly
MIN_PEERS = 5               # smallest peer group; smaller groups fall back to a risk bucket, then the class
WINSOR = (0.005, 0.995)     # target winsorisation, quantiles taken from the training fold
MIN_TRAIN_YEARS = 4         # out-of-time folds need this many years of training snapshots
MIN_TRANSFER_YEARS = 1.5    # the 10-year transfer test can only start from 2006, so it needs less
MAX_FOLDS = 8               # keep the latest N out-of-time folds
N_GROUP_FOLDS = 5           # cross-sectional folds (appendix only: same-period data leaks, see paper)
SEED = 42

# ---------------------------------------------------------------- category helpers
def broad_class(category: str) -> str:
    c = str(category).lower()
    if "index" in c or "etf" in c:
        return "Passive"
    if "fof" in c or "fund of funds" in c:
        return "FoF"
    if "elss" in c or c.startswith("equity") or c == "growth":
        return "Equity"
    if "hybrid" in c or "balanced" in c or "arbitrage" in c:
        return "Hybrid"
    if "solution" in c:
        return "Solution"
    if (c.startswith("debt") or c.startswith("income") or "liquid" in c or "gilt" in c
            or "money market" in c or "overnight" in c or "floater" in c):
        return "Debt"
    return "Other"


# AMFI uses two label versions for the same SEBI category (e.g. "Debt Scheme - Liquid Fund" and
# "Income/Debt Oriented Schemes - Liquid Fund") plus pre-2018 labels ("Income", "Growth").
# Each label maps to one canonical category; the first matching pattern wins.
CANON = [
    (r"ultra short to short", "Low Duration"), (r"liquid", "Liquid"), (r"overnight", "Overnight"),
    (r"money market", "Money Market"), (r"ultra short", "Ultra Short Duration"),
    (r"low duration", "Low Duration"), (r"medium to long", "Medium to Long Duration"),
    (r"short duration|short term fund", "Short Duration"), (r"medium duration|medium term", "Medium Duration"),
    (r"long duration|long term fund", "Long Duration"), (r"dynamic bond|dynamic term", "Dynamic Bond"),
    (r"corporate bond", "Corporate Bond"), (r"credit risk", "Credit Risk"), (r"banking and psu", "Banking and PSU"),
    (r"floater|floating", "Floater"), (r"10 year|10-year", "Gilt 10y Constant"), (r"gilt", "Gilt"),
    (r"arbitrage", "Arbitrage"), (r"equity savings", "Equity Savings"), (r"multi asset", "Multi Asset Allocation"),
    (r"balanced advantage|dynamic asset", "Balanced Advantage"), (r"conservative hybrid", "Conservative Hybrid"),
    (r"aggressive hybrid", "Aggressive Hybrid"), (r"balanced hybrid", "Balanced Hybrid"),
    (r"retirement", "Retirement"), (r"children", "Children"), (r"elss", "ELSS"),
    (r"large & mid|large and mid", "Large & Mid Cap"), (r"large cap", "Large Cap"), (r"mid cap", "Mid Cap"),
    (r"small cap", "Small Cap"), (r"multi cap", "Multi Cap"), (r"flexi cap", "Flexi Cap"), (r"focus", "Focused"),
    (r"value", "Value"), (r"contra", "Contra"), (r"dividend yield", "Dividend Yield"),
    (r"sectoral|thematic", "Sectoral/Thematic"), (r"gold", "Gold"), (r"index|etf", "Index/ETF"),
    (r"overseas", "FoF Overseas"), (r"fof|fund of funds", "FoF Domestic"),
]
# categories whose members are too different to be peers: these use risk-matched peers instead
MIXED_PEERS = {"LEGACY", "Sectoral/Thematic", "Index/ETF", "Gold", "FoF Overseas", "FoF Domestic"}
EQUITY_NAME = (r"(?i)equity|\bcap\b|cap fund|opportunit|contra|tax|elss|pharma|health|tech|infra|bank|fmcg|"
               r"consum|value|dividend yield|emerging|leaders|nifty|sensex|global|asean|world|commodit|"
               r"natural resources|energy|services|momentum|focus")


def canon_category(label: str) -> str:
    c = str(label).lower()
    for pat, name in CANON:
        if re.search(pat, c):
            return name
    return "LEGACY"


GROWTH_RE = r"(?i)(growth|cumulative|accumulat|\bgr\b)"
# not investable: unclaimed-redemption / investor-education pools and segregated side pockets
EXCLUDE_RE = r"(?i)unclaimed|investor education|segregated asset"
NOT_GROWTH_RE = r"(?i)(dividend|idcw|income distribution|bonus|payout|reinvest|\bdiv\b)"


def fund_family(name: str, house: str) -> str:
    """Portfolio key: Direct/Regular/Retail/Institutional twins map to one family."""
    n = str(name).lower()
    n = re.sub(r"\(.*?\)", " ", n)
    n = re.sub(r"\b(direct|regular|plan|growth|option|retail|institutional|inst|super|"
               r"premium|cumulative|gr|reinvestment)\b", " ", n)
    n = re.sub(r"[^a-z0-9]+", " ", n)
    return f"{house}|{' '.join(n.split())}"


# ---------------------------------------------------------------- shared metric
def peer_rank_ic(df, pcol, ycol, min_group=MIN_PEERS):
    """Fund-selection skill: on each date, correlate within-peer percentile ranks of forecast and outcome.
    Returns the per-date series (index = date); its mean is the 'peer IC' reported in the paper."""
    import pandas as pd
    x = df[["date", "peer_group", pcol, ycol]].dropna()
    x = x[x.groupby(["date", "peer_group"])[ycol].transform("size") >= min_group]
    if x.empty:
        return pd.Series(dtype=float)
    g = x.groupby(["date", "peer_group"])
    x = x.assign(rp=g[pcol].rank(pct=True), ry=g[ycol].rank(pct=True))
    return x.groupby("date").apply(lambda z: z.rp.corr(z.ry) if len(z) >= 20 else float("nan"),
                                   include_groups=False).dropna()


# ---------------------------------------------------------------- plotting palette (validated default)
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
CLASS_ORDER = ["Equity", "Debt", "Hybrid", "Passive", "FoF", "Solution"]
CLASS_COLOR = dict(zip(CLASS_ORDER, SERIES))
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
MUTED = "#b6d5f8"           # non-highlighted bars
