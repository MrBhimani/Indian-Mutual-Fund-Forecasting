"""Step 1 - clean the raw NAV file (5 GB, 35 M rows) and the macro workbook into parquet.

Keeps open-ended growth plans with a positive NAV, one row per scheme-date, and
chain-links face-value changes (e.g. NAV re-based from 10 to 1000) so returns stay correct.
Run:  python mf_01_prepare.py
"""
import numpy as np
import pandas as pd
import polars as pl

from mf_config import (RAW_NAV, MACRO_XLSX, DATA, PLAN, JUMP_LOG, GROWTH_RE, NOT_GROWTH_RE,
                       broad_class, fund_family)

DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d-%b-%Y", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d")

# ---------------------------------------------------------------- 1. NAV file (streamed with polars)
print(f"Reading {RAW_NAV} ...")
name = pl.col("scheme_name")
lf = (
    pl.scan_csv(RAW_NAV, infer_schema_length=0)   # every column as text; parsed below
    .with_columns(
        pl.coalesce([pl.col("date").str.strip_chars().str.strptime(pl.Date, f, strict=False)
                     for f in DATE_FORMATS]).alias("date"),
        pl.col("nav").str.replace_all(",", "").cast(pl.Float64, strict=False).alias("nav"),
        *[pl.col(c).str.strip_chars() for c in ("scheme_code", "scheme_name", "fund_house",
                                                "scheme_type", "scheme_category")],
    )
    .filter(pl.col("nav") > 0, pl.col("date").is_not_null(),
            pl.col("scheme_type") == "Open Ended Schemes",
            name.str.contains(GROWTH_RE), ~name.str.contains(NOT_GROWTH_RE))
)
if PLAN == "regular":
    lf = lf.filter(~name.str.contains("(?i)direct"))
elif PLAN == "direct":
    lf = lf.filter(name.str.contains("(?i)direct"))
try:
    nav = lf.collect(engine="streaming").to_pandas()
except TypeError:                      # polars < 1.23
    nav = lf.collect(streaming=True).to_pandas()
print(f"  kept {len(nav):,} rows for {nav.scheme_code.nunique():,} schemes")

nav = (nav.sort_values(["scheme_code", "date"])
          .drop_duplicates(["scheme_code", "date"], keep="last"))
nav["date"] = pd.to_datetime(nav["date"])

# scheme metadata = latest label of each scheme
meta = nav.groupby("scheme_code").agg(
    scheme_name=("scheme_name", "last"), fund_house=("fund_house", "last"),
    scheme_category=("scheme_category", "last"), first_date=("date", "min"),
    last_date=("date", "max"), n_obs=("nav", "size")).reset_index()
meta["broad_class"] = meta.scheme_category.map(broad_class)
meta["plan"] = np.where(meta.scheme_name.str.contains("direct", case=False), "Direct", "Regular")
meta["family"] = [fund_family(n, h) for n, h in zip(meta.scheme_name, meta.fund_house)]
meta = meta[meta.broad_class != "Other"]

# chain-link face-value changes: prior NAVs are rescaled to the new unit basis
lr = np.log(nav["nav"]).groupby(nav["scheme_code"]).diff().fillna(0.0)
jump = lr.abs() > JUMP_LOG
log_f = lr.where(jump, 0.0)
after = log_f.groupby(nav["scheme_code"]).transform("sum") - log_f.groupby(nav["scheme_code"]).cumsum()
nav["nav"] = nav["nav"] * np.exp(after)
jumps = nav.loc[jump, ["scheme_code", "date"]].assign(log_change=lr[jump])
print(f"  chain-linked {len(jumps):,} face-value jumps in {jumps.scheme_code.nunique():,} schemes")

nav = nav[nav.scheme_code.isin(meta.scheme_code)][["scheme_code", "date", "nav"]]
nav.to_parquet(DATA / "nav_clean.parquet", index=False)
meta.to_csv(DATA / "scheme_meta.csv", index=False)
jumps.to_csv(DATA / "qa_face_value_jumps.csv", index=False)

# ---------------------------------------------------------------- 2. macro indicators (daily, gap-free)
print(f"Reading {MACRO_XLSX} ...")
macro = pd.read_excel(MACRO_XLSX, sheet_name="Data")
macro["date"] = pd.to_datetime(macro["date"])
macro = macro.set_index("date").sort_index()
macro = macro.reindex(pd.date_range(macro.index.min(), macro.index.max(), freq="D")).ffill()
macro.index.name = "date"
macro.to_parquet(DATA / "macro_daily.parquet")

summary = meta.groupby("broad_class").agg(schemes=("scheme_code", "size"),
                                          families=("family", "nunique"))
print(summary.to_string())
print("Done ->", DATA)
