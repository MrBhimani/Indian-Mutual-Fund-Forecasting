#!/usr/bin/env python3
r"""Combine the 20 daily macroeconomic indicators into two Excel files for mutual fund NAV prediction.

Reads the 20 indicator CSVs made by all_indicators_daily.py (one folder, see BASE_DIR and INDICATORS
below), puts them on one daily calendar from 1990-01-01 to 2026-11-30 and writes two files into OUT_DIR:

  1. consolidated_indicators_full.xlsx      every column of all 20 indicators, one row per date
  2. consolidated_indicators_minimal.xlsx   one key feature per indicator (20 features), one row per date

How missing days are filled (only from the past, never from a later date):
  * Saturday and Sunday take the last trading day's values (normally Friday's).
  * A holiday, meaning a gap of at most MAX_HOLIDAY_WORKDAYS working days that ends with a new value,
    takes the previous trading day's values.
  * Everything else stays blank: dates before an indicator starts, and longer gaps in the source data.
  In the full file, the column NN_filled_from shows the date each filled value was copied from.

Run on Windows (Python 3.9+):
    py combine_indicators_to_excel.py
    py combine_indicators_to_excel.py --base-dir "E:\other\all_indicators_daily" --out-dir "E:\other\excel"
Needs pandas, plus xlsxwriter (faster) or openpyxl:  py -m pip install pandas xlsxwriter
"""

import argparse
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------------------------
# Locations: the folder holding the 20 indicator CSVs, and where the two Excel files are saved
# ---------------------------------------------------------------------------------------------
BASE_DIR = Path(r"D:\MutualFundData\micro_economic_data\All_microeconomic_indicators_MF\all_indicators_daily")
OUT_DIR = BASE_DIR / "consolidated"
FULL_XLSX = "consolidated_indicators_full.xlsx"
MINIMAL_XLSX = "consolidated_indicators_minimal.xlsx"
START, END = "1990-01-01", "2026-11-30"
MAX_HOLIDAY_WORKDAYS = 2          # longer runs of missing working days are data gaps, left blank

# Indicator -> (title, CSV file inside BASE_DIR, main value column). A date without a main value
# is a non-trading day for that indicator, e.g. for 01 the full path is
# D:\MutualFundData\micro_economic_data\All_microeconomic_indicators_MF\all_indicators_daily\01_usd_inr_daily_1990_01_to_2026_11.csv
INDICATORS = {
    "01": ("USD/INR exchange rate", "01_usd_inr_daily_1990_01_to_2026_11.csv", "usd_inr_inr_per_usd"),
    "02": ("Brent crude oil price", "02_brent_crude_daily_1990_01_to_2026_11.csv", "brent_spot_usd_per_barrel"),
    "03": ("Gold price", "03_gold_daily_1990-01-01_to_2026-11-30.csv", "gold_usd_per_troy_ounce_daily"),
    "04": ("Silver price", "04_silver_daily_1990-01-01_to_2026-11-30.csv", "silver_usd_per_troy_ounce_daily"),
    "05": ("India call money rate", "05_india_call_money_rate_daily.csv", "call_money_rate_pct"),
    "06": ("US effective fed funds rate", "06_us_fed_funds_effective_rate_daily.csv", "us_fed_funds_effective_rate_pct"),
    "07": ("India 10-year G-Sec yield", "07_india_10y_gsec_yield_daily.csv", "india_10y_gsec_yield_pct"),
    "08": ("US VIX", "08_us_vix_daily.csv", "us_vix_index"),
    "09": ("India CPI", "09_india_cpi_daily.csv", "india_cpi_mospi_2024_100"),
    "10": ("US 10-year Treasury yield", "10_us_10y_treasury_yield_daily.csv", "us_10y_treasury_yield_pct"),
    "11": ("India share prices (SENSEX)", "11_india_share_price_index_daily.csv", "bse_sensex_level"),
    "12": ("US stock indices (NASDAQ Composite)", "12_us_stock_indices_daily.csv", "us_nasdaq_composite_index"),
    "13": ("US nonfarm payrolls", "13_us_nonfarm_payrolls_daily.csv", "us_total_nonfarm_payroll_thousands_persons"),
    "14": ("US 3-month Treasury yield", "14_us_3m_treasury_yield_daily.csv", "us_3m_treasury_constant_maturity_yield_pct"),
    "15": ("US headline CPI", "15_us_headline_cpi_daily.csv", "us_headline_cpi_nsa_index"),
    "16": ("India RBI policy rates", "16_india_rbi_policy_rates_daily.csv", "india_rbi_repo_rate_pct"),
    "17": ("India IIP", "17_india_iip_daily.csv", "mospi_general_iip"),
    "18": ("India WPI", "18_india_wpi_daily.csv", "wpi_all_commodities"),
    "19": ("India M3 money supply", "19_india_m3_money_supply_daily.csv", "m3_crore"),
    "20": ("India merchandise trade", "20_india_merchandise_trade_daily.csv", "exports_usd_billion"),
}

# Minimal file: one feature per indicator -> (source column, feature name, unit, timing for NAV prediction)
DAILY = "Daily close, known at or after Indian NAV time: to predict a day's NAV, use the previous day's value"
POINT_IN_TIME = "Monthly, point-in-time: each figure starts the day after its release, so same-day use is safe"
US_RELEASE = "Monthly, as first published; released 6-7 PM IST, so use the previous day's value"
FEATURES = {
    "01": ("usd_inr_inr_per_usd", "usd_inr", "INR per USD", DAILY),
    "02": ("brent_spot_usd_per_barrel", "brent_usd_per_barrel", "USD per barrel", DAILY),
    "03": ("gold_usd_per_troy_ounce_daily", "gold_usd_per_oz", "USD per troy ounce", DAILY),
    "04": ("silver_usd_per_troy_ounce_daily", "silver_usd_per_oz", "USD per troy ounce", DAILY),
    "05": ("call_money_rate_pct", "india_call_money_rate_pct", "% per year", DAILY),
    "06": ("us_fed_funds_effective_rate_pct", "us_fed_funds_rate_pct", "% per year", DAILY),
    "07": ("india_10y_gsec_yield_pct", "india_10y_gsec_yield_pct", "% per year", DAILY),
    "08": ("us_vix_index", "us_vix", "index points", DAILY),
    "09": ("india_cpi_mospi_yoy_pct", "india_cpi_inflation_yoy_pct", "% year-on-year", POINT_IN_TIME),
    "10": ("us_10y_treasury_yield_pct", "us_10y_treasury_yield_pct", "% per year", DAILY),
    "11": ("bse_sensex_level", "bse_sensex", "index points", DAILY),
    "12": ("us_nasdaq_composite_index", "us_nasdaq_composite", "index points", DAILY),
    "13": ("us_payroll_monthly_change_thousands_persons", "us_nonfarm_payrolls_change_k", "thousand jobs, month-on-month", US_RELEASE),
    "14": ("us_3m_treasury_constant_maturity_yield_pct", "us_3m_treasury_yield_pct", "% per year", DAILY),
    "15": ("us_headline_cpi_nsa_yoy_pct", "us_cpi_inflation_yoy_pct", "% year-on-year", US_RELEASE),
    "16": ("india_rbi_repo_rate_pct", "india_repo_rate_pct", "% per year", "Policy rate in force on that date"),
    "17": ("mospi_preopen_yoy_pct", "india_iip_growth_yoy_pct", "% year-on-year", POINT_IN_TIME),
    "18": ("wpi_all_commodities_yoy_pct", "india_wpi_inflation_yoy_pct", "% year-on-year", POINT_IN_TIME),
    "19": ("m3_yoy_pct", "india_m3_growth_yoy_pct", "% year-on-year",
           "Fortnightly, as published from the RBI release day; to be safe, use the previous day's value"),
    "20": ("trade_balance_usd_billion", "india_trade_balance_usd_bn", "USD billion per month (exports - imports)", POINT_IN_TIME),
}

FULL_DATE = r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}$"     # 02-01-1990 or 02/01/1990 (CSV saved by Excel)


def to_dates(text, dayfirst=None):
    """Parse ISO dates or Excel-style dd-mm-yyyy / mm-dd-yyyy; return (dates, dayfirst)."""
    text = text.astype(str).str.strip()
    if text.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        return pd.to_datetime(text, format="%Y-%m-%d"), dayfirst
    parts = text.str.extract(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})$").astype(float)
    if parts.isna().any().any():
        raise ValueError(f"unrecognised date, e.g. {text[parts.isna().any(axis=1)].iloc[0]!r}")
    if dayfirst is None:
        dayfirst = bool((parts[0] > 12).any() or not (parts[1] > 12).any())
    day, month = (parts[0], parts[1]) if dayfirst else (parts[1], parts[0])
    return pd.to_datetime(pd.DataFrame({"year": parts[2], "month": month, "day": day})), dayfirst


def read_indicator(path, main):
    """One CSV -> DataFrame on its own dates: numbers as numbers, every date column as yyyy-mm-dd text."""
    try:
        raw = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="utf-8-sig")
    except UnicodeDecodeError:
        raw = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""], encoding="cp1252")
    raw.columns = [c.strip() for c in raw.columns]
    dates, dayfirst = to_dates(raw.iloc[:, 0])
    if dates.duplicated().any():
        raise ValueError(f"duplicate date {dates[dates.duplicated()].iloc[0].date()}")
    if main not in raw.columns:
        raise ValueError(f"main column {main!r} not found")
    df = raw.iloc[:, 1:].set_axis(pd.DatetimeIndex(dates, name="date")).sort_index()
    for col in df.columns:
        values = df[col].dropna()
        numbers = pd.to_numeric(values, errors="coerce")
        if len(values) and numbers.notna().all():
            df[col] = pd.to_numeric(df[col])
        elif len(values) and values.str.fullmatch(FULL_DATE).all():
            df.loc[values.index, col] = to_dates(values, dayfirst)[0].dt.strftime("%Y-%m-%d").to_numpy()
    return df


def fill_weekends_and_holidays(df, main):
    """Copy the last trading day's values into weekend and holiday gaps; return each filled row's source date."""
    days = df.index
    weekend = days.dayofweek.to_numpy() >= 5
    observed = np.flatnonzero(df[main].notna().to_numpy())
    target, source = [], []
    for prev, nxt in zip(observed, list(observed[1:]) + [len(days)]):
        gap = np.arange(prev + 1, nxt)
        if not len(gap):
            continue
        if nxt < len(days) and (~weekend[gap]).sum() <= MAX_HOLIDAY_WORKDAYS:
            take = gap                                            # weekend and/or holiday
        else:
            workday = np.flatnonzero(~weekend[gap])               # data gap: only the weekend right after
            take = gap[:workday[0]] if len(workday) else gap      # the last value, never the working days
        target.extend(take)
        source.extend([prev] * len(take))
    filled_from = pd.Series(np.nan, index=days, dtype=object)
    if target:
        df.update(df.iloc[source].set_axis(days[target]).where(df.iloc[target].isna().to_numpy()))
        filled_from.iloc[target] = days[source].strftime("%Y-%m-%d")
    return filled_from


def write_sheets(path, sheets, widths):
    """Write {sheet: DataFrame} with frozen headers, filters and readable column widths."""
    engine = "xlsxwriter" if importlib.util.find_spec("xlsxwriter") else "openpyxl"
    with pd.ExcelWriter(path, engine=engine, datetime_format="yyyy-mm-dd", date_format="yyyy-mm-dd") as xl:
        for name, frame in sheets.items():
            frame.to_excel(xl, sheet_name=name, index=False, freeze_panes=(1, 1))
            sheet = xl.sheets[name]
            for i, width in enumerate(widths[name](frame)):
                if engine == "xlsxwriter":
                    sheet.set_column(i, i, width)
                else:
                    from openpyxl.utils import get_column_letter
                    sheet.column_dimensions[get_column_letter(i + 1)].width = width
            if engine == "xlsxwriter":
                sheet.autofilter(0, 0, len(frame), len(frame.columns) - 1)


def main():
    cli = argparse.ArgumentParser(description="Combine the 20 indicator CSVs into a full and a minimal Excel file.")
    cli.add_argument("--base-dir", type=Path, default=BASE_DIR, help="folder with the 20 indicator CSVs (default: %(default)s)")
    cli.add_argument("--out-dir", type=Path, default=OUT_DIR, help="folder for the two Excel files (default: %(default)s)")
    args = cli.parse_args()
    base_dir = args.base_dir.expanduser().resolve()
    out_dir = args.out_dir.expanduser().resolve()

    paths = {code: base_dir / name for code, (_, name, _) in INDICATORS.items()}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        sys.exit("These indicator files were not found:\n  " + "\n  ".join(missing))

    calendar = pd.date_range(START, END, freq="D", name="date")
    blocks, report = [], []
    for code, (title, _, main) in INDICATORS.items():
        try:
            df = read_indicator(paths[code], main)
        except (ValueError, KeyError) as exc:
            sys.exit(f"[{code}] {paths[code]}: {exc}")
        df = df.reindex(calendar)
        filled_from = fill_weekends_and_holidays(df, main)
        values = df[main].dropna()
        report.append({
            "indicator": code, "title": title, "source_file": str(paths[code]), "main_column": main,
            "first_date_with_value": values.index.min().date() if len(values) else None,
            "last_date_with_value": values.index.max().date() if len(values) else None,
            "days_filled_weekend_or_holiday": int(filled_from.notna().sum()),
            "days_blank": int(df[main].isna().sum()),
        })
        df.columns = [f"{code}_{c}" for c in df.columns]
        if filled_from.notna().any():
            df[f"{code}_filled_from"] = filled_from
        blocks.append(df)
        r = report[-1]
        print(f"[{code}] {title:<36} filled {r['days_filled_weekend_or_holiday']:>5} days, "
              f"blank {r['days_blank']:>5} days  <- {paths[code]}")

    full = pd.concat(blocks, axis=1).reset_index()
    minimal = pd.DataFrame({"date": calendar})
    guide = []
    for code, (column, feature, unit, timing) in FEATURES.items():
        series = full[f"{code}_{column}"]
        minimal[feature] = series.to_numpy()
        guide.append({"feature": feature, "indicator": code, "title": INDICATORS[code][0],
                      "source_column": column, "unit": unit, "timing": timing,
                      "first_date_with_value": full.loc[series.notna(), "date"].min().date() if series.notna().any() else None,
                      "days_blank": int(series.isna().sum()), "source_file": str(paths[code])})

    notes = pd.DataFrame({"indicator": ["", "Note", "Note", "Note"], "title": [
        "", f"Calendar {START} to {END}, one row per day; column NN_xxx comes from indicator NN.",
        f"Weekends take the last trading day's value; holidays (gaps of up to {MAX_HOLIDAY_WORKDAYS} working "
        "days) take the previous day's value; NN_filled_from shows the copied date.",
        "Blank means no value: before the indicator starts, or a longer gap in the source data."]})
    out_dir.mkdir(parents=True, exist_ok=True)
    print("\nWriting Excel files (the full file takes a minute or two)...")
    try:
        write_sheets(out_dir / FULL_XLSX, {"Data": full, "Indicators": pd.concat([pd.DataFrame(report), notes])},
                     {"Data": lambda f: [11] + [max(10, min(len(c) + 2, 28)) for c in f.columns[1:]],
                      "Indicators": lambda f: [10, 36, 95, 42, 22, 22, 30, 12]})
        write_sheets(out_dir / MINIMAL_XLSX, {"Data": minimal, "Columns": pd.DataFrame(guide)},
                     {"Data": lambda f: [11] + [max(10, len(c) + 2) for c in f.columns[1:]],
                      "Columns": lambda f: [30, 10, 36, 42, 36, 90, 22, 12, 95]})
    except PermissionError as exc:
        sys.exit(f"Cannot save {exc.filename}. Close it in Excel and run again.")
    print(f"Full:    {out_dir / FULL_XLSX}  ({len(full):,} dates x {len(full.columns) - 1} columns)")
    print(f"Minimal: {out_dir / MINIMAL_XLSX}  ({len(minimal):,} dates x {len(minimal.columns) - 1} features)")


if __name__ == "__main__":
    main()
