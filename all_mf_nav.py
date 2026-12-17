"""
Download full historical NAV data for ALL Indian mutual fund schemes.

Source: mfapi.in (wraps AMFI's official NAV data, but gives clean
per-scheme JSON with complete history since inception, instead of
AMFI's raw date-range text dumps).

Output:
    raw_json/<scheme_code>.json   - one file per scheme (safe checkpoint)
    all_schemes_nav.csv           - combined long-format table:
                                    scheme_code, scheme_name, fund_house,
                                    scheme_type, scheme_category, date, nav

Run:
    pip install requests pandas tqdm --break-system-packages
    python download_all_mf_nav.py
"""

import json
import time
from pathlib import Path

import pandas as pd
import requests
from tqdm import tqdm

BASE = "https://api.mfapi.in/mf"
OUT_DIR = Path("raw_json")
OUT_DIR.mkdir(exist_ok=True)
FINAL_CSV = Path("all_schemes_nav.csv")

SESSION = requests.Session()
MAX_RETRIES = 3
SLEEP_BETWEEN_CALLS = 0.15  # be polite to the free API


def get_all_scheme_codes():
    """Step 1: get the master list of every scheme code + name."""
    resp = SESSION.get(BASE, timeout=30)
    resp.raise_for_status()
    return resp.json()  # list of {"schemeCode": ..., "schemeName": ...}


def fetch_scheme_history(scheme_code):
    """Step 2: get full NAV history for one scheme. Returns parsed dict or None."""
    url = f"{BASE}/{scheme_code}"
    for attempt in range(MAX_RETRIES):
        try:
            resp = SESSION.get(url, timeout=20)
            if resp.status_code == 200:
                return resp.json()
        except requests.RequestException:
            pass
        time.sleep(1 + attempt)  # backoff
    return None


def download_all(resume=True):
    """Step 3: loop through all schemes, save each as JSON checkpoint."""
    schemes = get_all_scheme_codes()
    print(f"Found {len(schemes)} schemes total.")

    for s in tqdm(schemes, desc="Downloading schemes"):
        code = s["schemeCode"]
        out_path = OUT_DIR / f"{code}.json"

        if resume and out_path.exists():
            continue  # already downloaded, skip (safe to re-run script)

        data = fetch_scheme_history(code)
        if data is None:
            continue  # failed after retries, will retry next run

        with open(out_path, "w") as f:
            json.dump(data, f)

        time.sleep(SLEEP_BETWEEN_CALLS)


def combine_to_csv():
    """Step 4: combine all per-scheme JSON files into one long-format CSV."""
    rows = []
    json_files = list(OUT_DIR.glob("*.json"))
    print(f"Combining {len(json_files)} scheme files...")

    for jf in tqdm(json_files, desc="Combining"):
        with open(jf) as f:
            data = json.load(f)

        meta = data.get("meta", {})
        nav_history = data.get("data", [])
        if not nav_history:
            continue

        for point in nav_history:
            rows.append({
                "scheme_code": meta.get("scheme_code"),
                "scheme_name": meta.get("scheme_name"),
                "fund_house": meta.get("fund_house"),
                "scheme_type": meta.get("scheme_type"),
                "scheme_category": meta.get("scheme_category"),
                "date": point.get("date"),
                "nav": point.get("nav"),
            })

    df = pd.DataFrame(rows)
    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    df["nav"] = pd.to_numeric(df["nav"], errors="coerce")
    df = df.dropna(subset=["date", "nav"])
    df = df.sort_values(["scheme_code", "date"])
    df.to_csv(FINAL_CSV, index=False)
    print(f"Saved combined dataset: {FINAL_CSV} ({len(df):,} rows, "
          f"{df['scheme_code'].nunique():,} schemes)")


if __name__ == "__main__":
    download_all(resume=True)
    combine_to_csv()
