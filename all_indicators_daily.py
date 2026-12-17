#!/usr/bin/env python3
r"""All 20 daily macroeconomic indicators for mutual fund prediction, from one script.

This single script replaces the 20 separate download scripts (dataset_01 ... dataset_20).
Each indicator section below keeps its original script's code unchanged, so every CSV
holds the same data as before. Standard library only, Python 3.9 or newer.

Run (Windows):
    py all_indicators_daily.py                         all 20 indicators, one after another
    py all_indicators_daily.py --only 01 05 18         just these indicators
    py all_indicators_daily.py --out D:\MutualFundData\all_indicators_daily
    py all_indicators_daily.py --self-test             offline checks of all 20, no downloads
    py all_indicators_daily.py --list                  show the 20 indicators
    py all_indicators_daily.py --extra "07=--offline" --extra "01=--allow-single-source"
                                                       give one indicator its own options

Output folder (default: all_indicators_daily, beside this script):
    01_usd_inr_daily_1990_01_to_2026_11.csv ... 20_india_merchandise_trade_daily.csv
    run_summary.csv   one line per indicator: status, rows, seconds, note
    run_log.txt       everything printed during the last run
    _support\         one working folder per indicator (verification reports, original
                      source copies and download caches), reused on every rerun

Every indicator runs even if another one fails (for example, a website is down). A failed
indicator keeps its CSV from the last good run; rerun it alone with --only.

Your old per-indicator folders already hold download caches (such as .rbi_cache) and earlier
results. To reuse them, point --support-dir at the folder that contains dataset_01_usd_inr,
dataset_02_brent_crude and the others, for example:
    py all_indicators_daily.py --support-dir D:\MutualFundData\micro_economic_data
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
import traceback
from collections import Counter
from pathlib import Path

DEFAULT_OUT = Path(__file__).resolve().parent / "all_indicators_daily"
SUMMARY_FIELDS = ["indicator", "title", "status", "rows", "seconds", "csv_file", "note"]
REGISTRY = {}


def indicator(code, title, folder, csv_rel, self_test=True):
    """Register one indicator: its working folder and the CSV it writes inside that folder."""
    def register(build):
        REGISTRY[code] = dict(title=title, folder=folder, csv=csv_rel, build=build, self_test=self_test)
        return build
    return register


class Tee:
    """Write console output to the screen and to run_log.txt; remember the last full line."""

    def __init__(self, stream, log=None):
        self.stream, self.log, self.line, self.last = stream, log, "", ""

    def write(self, text):
        if self.log:
            self.log.write(text)
        *done, self.line = (self.line + text).split("\n")
        done = [line.strip() for line in done if line.strip()]
        if done:
            self.last = done[-1]
        return self.stream.write(text)

    def last_line(self):
        return self.line.strip() or self.last

    def flush(self):
        if self.log:
            self.log.flush()
        self.stream.flush()

    def __getattr__(self, name):
        return getattr(self.stream, name)


def run_one(code, support_dir, out_dir, options, self_test):
    """Run one indicator's original code; return (status, rows, csv_file, note)."""
    spec = REGISTRY[code]
    here = support_dir / spec["folder"]
    here.mkdir(parents=True, exist_ok=True)
    saved_argv = sys.argv
    sys.argv = [f"indicator_{code}", *options] + (["--self-test"] if self_test else [])
    sys.stderr.line = sys.stderr.last = ""
    status, note = ("PASS" if self_test else "OK"), ""
    try:
        spec["build"](here)()
    except SystemExit as exc:
        if exc.code == 130:
            raise KeyboardInterrupt from None
        if exc.code not in (None, 0):
            if not isinstance(exc.code, int):
                print(exc.code, file=sys.stderr)
            status, note = "FAILED", sys.stderr.last_line() or f"exit code {exc.code}"
    except Exception as exc:  # one broken indicator must not stop the others
        traceback.print_exc()
        status, note = "FAILED", f"{type(exc).__name__}: {exc}"
    finally:
        sys.argv = saved_argv
    if self_test or status == "FAILED":
        return status, "", "", note
    source = here / spec["csv"]
    if not source.is_file():
        return "FAILED", "", "", f"finished, but no CSV at {source}"
    target = out_dir / f"{code}_{source.name}"
    try:
        temp = target.with_name(target.name + ".tmp")
        shutil.copyfile(source, temp)
        os.replace(temp, target)
    except OSError as exc:
        with contextlib.suppress(OSError):
            temp.unlink()
        return "FAILED", "", "", f"could not save {target.name} (is it open in Excel?): {exc}"
    with target.open(encoding="utf-8-sig", newline="") as handle:
        rows = sum(1 for _ in csv.reader(handle)) - 1
    return status, rows, target.name, note


def parse_codes(cli, items):
    codes = []
    for item in items or REGISTRY:
        digits = re.sub(r"\D", "", item)
        code = f"{int(digits):02d}" if digits else item
        if code not in REGISTRY:
            cli.error(f"unknown indicator {item!r}; see --list")
        codes.append(code)
    return sorted(set(codes))


def parse_extra(cli, items):
    """'07=--offline --workers 2' -> {'07': ['--offline', '--workers', '2']}; Windows paths kept as typed."""
    extra = {}
    for item in items:
        code, sep, options = item.partition("=")
        code = f"{int(code):02d}" if code.strip().isdigit() else code.strip()
        if not sep or code not in REGISTRY:
            cli.error(f'--extra needs the form "NN=OPTIONS", got {item!r}')
        tokens = shlex.split(options, posix=False)
        extra.setdefault(code, []).extend(
            t[1:-1] if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'" else t for t in tokens)
    return extra


def run_all():
    cli = argparse.ArgumentParser(
        description="Build the 20 daily macroeconomic indicator CSVs into one folder.",
        epilog="Indicators: " + ", ".join(f"{c} {s['title']}" for c, s in REGISTRY.items()))
    cli.add_argument("--only", nargs="+", metavar="NN", help="run only these indicators, e.g. --only 01 05 18")
    cli.add_argument("--out", type=Path, default=DEFAULT_OUT, help="folder for the 20 CSVs (default: %(default)s)")
    cli.add_argument("--support-dir", type=Path, help="parent of the per-indicator working folders (default: OUT/_support)")
    cli.add_argument("--extra", action="append", default=[], metavar='"NN=OPTIONS"',
                     help='options for one indicator\'s original script, e.g. --extra "07=--offline" (repeatable)')
    cli.add_argument("--self-test", action="store_true", help="run each indicator's offline self-test; no downloads, nothing saved")
    cli.add_argument("--list", action="store_true", help="list the 20 indicators and exit")
    args = cli.parse_args()
    if args.list:
        for code, spec in REGISTRY.items():
            print(f"{code}  {spec['title']}")
        return 0
    codes, extra = parse_codes(cli, args.only), parse_extra(cli, args.extra)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")   # never crash on a character the console cannot show
    temp = tempfile.TemporaryDirectory() if args.self_test else None
    out = args.out.expanduser().resolve()
    support = Path(temp.name) if temp else (args.support_dir or out / "_support").expanduser().resolve()
    log = None
    if not args.self_test:
        out.mkdir(parents=True, exist_ok=True)
        log = (out / "run_log.txt").open("w", encoding="utf-8", errors="replace")
    saved = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = Tee(saved[0], log), Tee(saved[1], log)
    results, interrupted = [], False
    try:
        print(("Self-test of" if args.self_test else "Building") + f" {len(codes)} indicator(s)"
              + ("" if args.self_test else f" into {out}"))
        for code in codes:
            spec = REGISTRY[code]
            print(f"\n{'=' * 78}\n[{code}] {spec['title']}\n{'=' * 78}", flush=True)
            started = time.time()
            if args.self_test and not spec["self_test"]:
                result = ("SKIPPED", "", "", "the original script has no self-test")
            else:
                result = run_one(code, support, out, extra.get(code, []), args.self_test)
            status, rows, csv_file, note = result
            results.append(dict(indicator=code, title=spec["title"], status=status, rows=rows,
                                seconds=round(time.time() - started), csv_file=csv_file, note=note[:300]))
            print(f"[{code}] {status}" + (f": {note}" if status == "FAILED" else ""), flush=True)
            if not args.self_test:
                with (out / "run_summary.csv").open("w", newline="", encoding="utf-8") as handle:
                    writer = csv.DictWriter(handle, SUMMARY_FIELDS)
                    writer.writeheader()
                    writer.writerows(results)
    except KeyboardInterrupt:
        interrupted = True
        print("\nStopped by user. Finished indicators are saved.", file=sys.stderr)
    finally:
        print(f"\n{'=' * 78}\nSUMMARY" + ("" if args.self_test else f"  (CSV folder: {out})"))
        for r in results:
            rows = f"{r['rows']:,} rows" if r["rows"] != "" else ""
            print(f"  {r['indicator']}  {r['status']:<7} {rows:>12} {r['seconds']:>6} s  {r['title']}"
                  + (f"\n        -> {r['note']}" if r["status"] in ("FAILED", "SKIPPED") else ""))
        failed = [r["indicator"] for r in results if r["status"] == "FAILED"]
        counts = Counter(r["status"] for r in results)
        print("Result: " + (", ".join(f"{n} {status}" for status, n in counts.items()) or "nothing finished")
              + (f". Rerun the failed ones with: py {Path(sys.argv[0]).name} --only {' '.join(failed)}" if failed else ""))
        sys.stdout, sys.stderr = saved
        if log:
            log.close()
        if temp:
            temp.cleanup()
    return 130 if interrupted else 1 if failed else 0


# ================================================================================================
# 01  USD/INR exchange rate
#     original script: dataset_01_usd_inr/01_download_usd_inr_daily.py
# ================================================================================================
@indicator('01', 'USD/INR exchange rate', 'dataset_01_usd_inr', 'dataset_01_usd_inr/usd_inr_daily_1990_01_to_2026_11.csv')
def dataset_01_usd_inr(here):
    r"""Download and cross-check genuine daily USD/INR, FRED DEXINUS / Fed H.10.

    Run on Windows (Python 3.9+, standard library only):
        py 01_download_usd_inr_daily.py

    If either site blocks Python downloads, save these three source files in a browser:
        https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS
        https://www.federalreserve.gov/releases/h10/hist/dat96_in.txt
        https://www.federalreserve.gov/RELEASES/H10/hist/dat00_in.htm
    Then run:
        py 01_download_usd_inr_daily.py --fred-input FRED_DEXINUS.csv \
            --fed-1990s-input H10_India_1990s.txt --fed-input H10_India_2000s.htm

    The script requires FRED plus both Federal Reserve archive periods by default. To
    accept one verified host's direct download, specify --allow-single-source.
    Local files alone cannot prove provenance; inspect their browser origin.

    Outputs in dataset_01_usd_inr (or --output-dir):
        usd_inr_daily_1990_01_to_2026_11.csv
        FRED_DEXINUS_original.csv and two Fed source pages (when fetched)
        verification_daily.json

    Daily change compares consecutive *observed* exchange rates. Year-on-year
    change uses the most recent observation on/before the same prior-year calendar
    date, at most 7 days old; its reference date is included for audit. Weekends,
    holidays and unavailable rates get no invented observation rows. If H.10 has
    not published 30 November 2026, a separately labeled FBIL reference rate
    published by RBI fills that date. Its daily and YoY percentage changes are
    left blank because FBIL and H.10 are different benchmarks.

    H.10 weekly publication is after the Indian NAV cutoff. The availability
    column uses observation date + 10 calendar days as a conservative proxy, not
    historically verified release timestamps. Latest revised historical data are
    not point-in-time vintages.
    """


    import argparse
    import bisect
    import csv
    import hashlib
    import io
    import json
    import math
    import re
    import time
    from datetime import date, datetime, timedelta, timezone
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen


    SERIES = "DEXINUS"
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DEXINUS"
    FED_URL = "https://www.federalreserve.gov/RELEASES/H10/hist/dat00_in.htm"
    FED_1990S_URL = "https://www.federalreserve.gov/releases/h10/hist/dat96_in.txt"
    MSEI_URL = "https://www.msei.in/markets/currency/historical-data/rbireferenceratearchives"
    RBI_SOURCE_URL = "https://www.rbi.org.in/Scripts/ReferenceRateArchive.aspx"
    FBIL_NOV30_RATE = 92.5699  # RBI/FBIL 1:00 p.m. reference rate; confirmed with MSEI archive.
    FBIL_NOV30_DAY = date(2026, 11, 30)
    START, END = date(1990, 1, 1), date(2026, 11, 30)
    MAX_BYTES = 12_000_000
    DELAY_DAYS = 10
    OUTPUT_DIR = here / "dataset_01_usd_inr"


    class TextExtractor(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts: list[str] = []

        def handle_data(self, data: str) -> None:
            self.parts.append(data)


    def fetch(url: str) -> bytes:
        errors = []
        for attempt in range(1, 4):
            try:
                request = Request(url, headers={"User-Agent": "AcademicResearch/1.0", "Accept": "text/csv,text/html,*/*"})
                with urlopen(request, timeout=45) as response:
                    if response.geturl().split("/")[2].lower() not in (
                            "fred.stlouisfed.org", "www.federalreserve.gov", "www.msei.in", "msei.in"):
                        raise ValueError("Source redirected away from its official host")
                    body = response.read(MAX_BYTES + 1)
                    if len(body) > MAX_BYTES:
                        raise ValueError("Source response too large")
                    return body
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
                errors.append(f"{attempt}: {type(exc).__name__}: {exc}")
                if attempt < 3:
                    time.sleep(attempt)
        raise RuntimeError(f"Could not download {url}: " + "; ".join(errors))


    def numeric(raw: str, when: date) -> float | None:
        raw = raw.strip()
        if raw.upper() in ("", ".", "ND", "N/A"):
            return None
        try:
            value = float(raw)
        except ValueError as exc:
            raise ValueError(f"Non-numeric USD/INR on {when}: {raw!r}") from exc
        if not math.isfinite(value) or not 0 < value < 1000:
            raise ValueError(f"Implausible INR per USD on {when}: {value}")
        return value


    def parse_fred(body: bytes) -> dict[date, float]:
        text = body.decode("utf-8-sig")
        if "<html" in text[:500].lower() or "<!doctype" in text[:500].lower():
            raise ValueError("FRED returned HTML instead of a daily CSV")
        reader = csv.DictReader(io.StringIO(text))
        headers = {x.strip().upper(): x for x in reader.fieldnames or [] if x}
        day_col = headers.get("OBSERVATION_DATE") or headers.get("DATE")
        rate_col = headers.get(SERIES)
        if day_col is None or rate_col is None:
            raise ValueError(f"Wrong FRED CSV series/headers: {reader.fieldnames}. Expected DEXINUS.")
        values: dict[date, float] = {}
        seen: set[date] = set()
        for row in reader:
            when = date.fromisoformat(row[day_col].strip())
            if when in seen:
                raise ValueError(f"Duplicate FRED date {when}")
            seen.add(when)
            value = numeric(row[rate_col] or "", when)
            if value is not None:
                values[when] = value
        if not values:
            raise ValueError("FRED CSV has no observed exchange rates")
        return values


    def parse_fed(body: bytes) -> dict[date, float]:
        text = body.decode("utf-8-sig")
        if "Historical Rates for the Indian Rupee" not in text:
            raise ValueError("Fed HTML is not the Indian Rupee H.10 historical page")
        extractor = TextExtractor()
        extractor.feed(text)
        plain = " ".join(extractor.parts)
        pattern = re.compile(r"\b(\d{1,2}-[A-Z]{3}-\d{2})\s+(ND|\d+(?:\.\d+)?)\b", re.I)
        values: dict[date, float] = {}
        seen: set[date] = set()
        for day_text, raw_value in pattern.findall(plain):
            when = datetime.strptime(day_text, "%d-%b-%y").date()
            if when in seen:
                raise ValueError(f"Duplicate Fed date {when}")
            seen.add(when)
            value = numeric(raw_value, when)
            if value is not None:
                values[when] = value
        if not values:
            raise ValueError("No dated INR rates parsed from official Fed page")
        return values


    def parse_fed_1990s(body: bytes) -> dict[date, float]:
        text = body.decode("utf-8-sig")
        if "INDIA -- SPOT EXCHANGE RATE, RUPEES/US$" not in text:
            raise ValueError("Wrong Federal Reserve 1990–1999 India H.10 text file")
        pattern = re.compile(r"(?m)^\s*(\d{1,2}-[A-Za-z]{3}-\d{2})\s+(ND|\d+(?:\.\d+)?)\s*$", re.I)
        values: dict[date, float] = {}
        seen: set[date] = set()
        for day_text, raw_value in pattern.findall(text):
            when = datetime.strptime(day_text, "%d-%b-%y").date()
            if when in seen:
                raise ValueError(f"Duplicate Fed 1990s date {when}")
            seen.add(when)
            value = numeric(raw_value, when)
            if value is not None:
                values[when] = value
        if not values:
            raise ValueError("No observed India rates in Fed 1990s text file")
        return values


    def validate(values: dict[date, float], source: str, anchors: dict[date, float],
                 window_start: date, window_end: date, minimum_count: int) -> None:
        for when, expected in anchors.items():
            actual = values.get(when)
            if actual is None or abs(actual - expected) > 0.01:
                raise ValueError(f"{source}: official rate check failed for {when}: {actual!r}, expected {expected}")
        study = [d for d in values if window_start <= d <= window_end]
        if len(study) < minimum_count:
            raise ValueError(f"{source}: only {len(study)} daily rates for {window_start}–{window_end}")
        ordered = sorted(study)
        if max((b - a).days for a, b in zip(ordered, ordered[1:])) > 14:
            raise ValueError(f"{source}: unusually long gap between observed rates")


    def compare(fred: dict[date, float], fed: dict[date, float]) -> int:
        overlap = set(fred) & set(fed) & {d for d in fred if START <= d <= END}
        if len(overlap) < 8500:
            raise ValueError(f"Official source overlap too small: {len(overlap)} daily rates")
        mismatches = [(d, fred[d], fed[d]) for d in sorted(overlap) if abs(fred[d] - fed[d]) > 0.00005]
        if mismatches:
            raise ValueError(f"FRED and Fed disagree on {len(mismatches)} dates; first five: {mismatches[:5]}")
        common_cutoff = min(max(fred), max(fed))
        for source_name, source, other in (("FRED", fred, fed), ("Fed", fed, fred)):
            study_missing = sorted(d for d in other if START <= d <= common_cutoff and d not in source)
            if study_missing:
                raise ValueError(f"{source_name} missing {len(study_missing)} non-trailing rates present in the other source; first: {study_missing[:5]}")
        return len(overlap)


    def prior_year_day(when: date) -> date:
        try:
            return when.replace(year=when.year - 1)
        except ValueError:  # February 29
            return when.replace(year=when.year - 1, day=28)


    def build_rows(values: dict[date, float]) -> list[list[str]]:
        days = sorted(values)
        rows = []
        for i, when in enumerate(days):
            if not START <= when <= END:
                continue
            last = days[i - 1] if i else None
            day_change = (100 * (values[when] / values[last] - 1)
                          if last and (when - last).days <= 7 else None)
            anniversary = prior_year_day(when)
            j = bisect.bisect_right(days, anniversary) - 1
            yoy_day = days[j] if j >= 0 and (anniversary - days[j]).days <= 7 else None
            yoy_change = 100 * (values[when] / values[yoy_day] - 1) if yoy_day else None
            rows.append([
                when.isoformat(), f"{values[when]:.4f}",
                "" if day_change is None else f"{day_change:.8f}",
                "" if yoy_change is None else f"{yoy_change:.8f}",
                "" if not last or day_change is None else last.isoformat(),
                "" if not yoy_day else yoy_day.isoformat(),
                (when + timedelta(days=DELAY_DAYS)).isoformat(), SERIES,
            ])
        return rows


    def add_fbil_nov30(rows: list[list[str]], msei_input: Path | None) -> tuple[str, bytes | None]:
        """Supply an explicitly different benchmark only if H.10 lacks Nov 30."""
        if rows[-1][0] == FBIL_NOV30_DAY.isoformat():
            return "H10_OBSERVED_ON_CUTOFF", None
        if date.fromisoformat(rows[-1][0]) >= FBIL_NOV30_DAY:
            raise ValueError("Unexpected source date after the requested cutoff")
        body = None
        status = "RBI_PUBLISHED_VALUE_VERIFIED_WITH_MSEI_ARCHIVE_AT_SCRIPT_CREATION"
        try:
            body = msei_input.read_bytes() if msei_input else fetch(MSEI_URL)
            text = body.decode("utf-8-sig")
            extractor = TextExtractor()
            extractor.feed(text)
            visible = " ".join(extractor.parts).replace("\xa0", " ")
            match = re.search(r"30-Nov-2026\s+([0-9]+\.[0-9]+)", visible, re.I)
            if not match:
                raise ValueError("30-Nov-2026 row absent from MSEI archive page")
            if abs(float(match.group(1)) - FBIL_NOV30_RATE) > 0.00005:
                raise SystemExit(f"MSEI and RBI published values disagree: {match.group(1)}")
            status = "RBI_PUBLISHED_VALUE_AND_MSEI_ARCHIVE_CHECKED_THIS_RUN"
        except (OSError, UnicodeError, RuntimeError, ValueError) as exc:
            # The primary RBI value was separately verified. The MSEI website's
            # rolling date window may no longer include 30 November when rerun.
            status += f"; MSEI recheck unavailable: {exc}"
            body = None
        rows.append([FBIL_NOV30_DAY.isoformat(), f"{FBIL_NOV30_RATE:.4f}", "", "", "", "",
                     (FBIL_NOV30_DAY + timedelta(days=1)).isoformat(), "FBIL_RBI_REF_USDINR"])
        return status, body


    def main() -> None:
        cli = argparse.ArgumentParser(description=dataset_01_usd_inr.__doc__)
        cli.add_argument("--fred-input", type=Path, help="Manually downloaded FRED DEXINUS CSV")
        cli.add_argument("--fed-input", type=Path, help="Manually downloaded Fed H.10 India HTML")
        cli.add_argument("--fed-1990s-input", type=Path, help="Manually downloaded Fed 1990–1999 India TXT")
        cli.add_argument("--msei-input", type=Path, help="Optional saved MSEI reference-rate archive HTML to recheck 30 November")
        cli.add_argument("--allow-single-source", action="store_true", help="Allow one official host if the other is inaccessible")
        cli.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
        cli.add_argument("--self-test", action="store_true")
        args = cli.parse_args()
        if args.self_test:
            fred = parse_fred(b"observation_date,DEXINUS\n2016-06-30,67.5100\n2016-07-01,67.2400\n2016-07-04,.\n2016-07-05,67.4000\n")
            fed = parse_fed(b"<html><body>Historical Rates for the Indian Rupee<table><tr><td>30-JUN-16</td><td>67.5100</td></tr><tr><td>1-JUL-16</td><td>67.2400</td></tr><tr><td>4-JUL-16</td><td>ND</td></tr><tr><td>5-JUL-16</td><td>67.4000</td></tr></table></body></html>")
            assert fred == fed and len(build_rows(fred)) == 3
            old = parse_fed_1990s(b"INDIA -- SPOT EXCHANGE RATE, RUPEES/US$\n 1-Jan-90 ND\n 2-Jan-90 16.9600\n")
            assert old == {date(1990, 1, 2): 16.96}
            assert build_rows(fred)[1][2] == f"{100*(67.24/67.51-1):.8f}"
            assert date(2026, 6, 30) == prior_year_day(date(2027, 6, 30))
            print("Parser and change calculation self-tests passed (not a live download).")
            return

        raw, parsed, failures = {}, {}, {}
        for label, path, url, parser in (("fred", args.fred_input, FRED_URL, parse_fred),
                                         ("fed_1990s", args.fed_1990s_input, FED_1990S_URL, parse_fed_1990s),
                                         ("fed", args.fed_input, FED_URL, parse_fed)):
            try:
                body = path.read_bytes() if path else fetch(url)
                observations = parser(body)
                if label == "fred":
                    validate(observations, label,
                             {date(1990, 1, 2): 16.96, date(2016, 7, 1): 67.24, date(2026, 6, 30): 94.66},
                             START, END, 8500)
                elif label == "fed_1990s":
                    validate(observations, label, {date(1990, 1, 2): 16.96},
                             START, date(1999, 12, 31), 2300)
                else:
                    validate(observations, label,
                             {date(2016, 7, 1): 67.24, date(2026, 6, 30): 94.66},
                             date(2000, 1, 1), END, 6200)
                raw[label], parsed[label] = body, observations
            except (OSError, UnicodeError, ValueError, RuntimeError) as exc:
                failures[label] = str(exc)
        if failures and not args.allow_single_source:
            raise SystemExit("All three official source files are required for full 1990–2026 cross-validation. "
                             + json.dumps(failures, indent=2) + "\nUse --fred-input, --fed-1990s-input, and --fed-input with browser-downloaded files, "
                             "or explicitly choose --allow-single-source.")
        fed_parts = [parsed[label] for label in ("fed_1990s", "fed") if label in parsed]
        fed_combined = {when: rate for part in fed_parts for when, rate in part.items()}
        if "fred" not in parsed and len(fed_parts) != 2:
            raise SystemExit("Complete 1990–2026 coverage needs FRED or both Federal Reserve archive pages.")
        overlap = compare(parsed["fred"], fed_combined) if "fred" in parsed and len(fed_parts) == 2 else 0
        partial_overlap = (len(set(parsed["fred"]) & set(fed_combined) & {d for d in parsed["fred"] if START <= d <= END})
                           if "fred" in parsed and fed_combined and not overlap else 0)
        if partial_overlap:
            mismatches = [d for d in set(parsed["fred"]) & set(fed_combined)
                          if START <= d <= END and abs(parsed["fred"][d] - fed_combined[d]) > 0.00005]
            if mismatches:
                raise SystemExit(f"Official sources disagree on {len(mismatches)} overlapping days")
        # Shared dates have already been checked. Keep recent Fed observations if
        # FRED's weekly mirror has not yet caught up with the latest Fed release.
        source = {**parsed.get("fred", {}), **fed_combined}
        rows = build_rows(source)
        fbil_status, msei_body = add_fbil_nov30(rows, args.msei_input)
        if rows[-1][0] != END.isoformat():
            raise SystemExit(f"No genuine rate found for requested final date {END}")
        out = args.output_dir
        out.mkdir(parents=True, exist_ok=True)
        target = out / "usd_inr_daily_1990_01_to_2026_11.csv"
        temp = target.with_suffix(".tmp")
        with temp.open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(("date", "usd_inr_inr_per_usd", "usd_inr_daily_change_pct",
                             "usd_inr_yoy_change_pct", "previous_observed_date", "yoy_reference_date",
                             "assumed_available_date", "source_series"))
            writer.writerows(rows)
        temp.replace(target)
        for label, filename in (("fred", "FRED_DEXINUS_original.csv"),
                                ("fed_1990s", "FED_H10_India_1990s_original.txt"),
                                ("fed", "FED_H10_India_2000s_original.htm")):
            if label in raw:
                (out / filename).write_bytes(raw[label])
        if msei_body:
            (out / "MSEI_FBIL_Nov2026_archive_original.htm").write_bytes(msei_body)
        metadata = {
            "result": ("CROSS_VERIFIED_FRED_AND_FED_1990_TO_2026" if overlap else
                       "PARTIALLY_CROSS_VERIFIED" if partial_overlap else "SINGLE_SOURCE_NO_CROSS_VERIFICATION"),
            "period": [START.isoformat(), END.isoformat()],
            "actual_daily_observations": len(rows),
            "source_series": [SERIES, "FBIL_RBI_REF_USDINR"] if rows[-1][-1] != SERIES else [SERIES],
            "latest_observed_date": rows[-1][0],
            "source_last_observed_dates": {label: max(values).isoformat() for label, values in parsed.items()},
            "official_source_urls": {"fred": FRED_URL, "fed_1990s": FED_1990S_URL, "fed": FED_URL},
            "source_sha256": {label: hashlib.sha256(body).hexdigest() for label, body in raw.items()},
            "source_acquisition": {label: ("local_input" if ({"fred": args.fred_input,
                                                             "fed_1990s": args.fed_1990s_input,
                                                             "fed": args.fed_input}[label])
                                           else "direct_https") for label in raw},
            "overlapping_rates_compared": overlap or partial_overlap,
            "unavailable_or_rejected_sources": failures,
            "november_30_supplement": {
                "status": fbil_status, "rate": FBIL_NOV30_RATE if rows[-1][-1] != SERIES else None,
                "published_by": "RBI, based on FBIL 1:00 p.m. India reference rate",
                "primary_archive": RBI_SOURCE_URL, "crosscheck_archive": MSEI_URL,
                "msei_page_sha256": hashlib.sha256(msei_body).hexdigest() if msei_body else None,
                "comparability_note": "FBIL India reference rate differs from H.10 New York noon buying rate. Daily/YoY change is blank at the one-date source transition.",
            },
            "availability_model": "Observation date plus 10 calendar days; conservative proxy for weekly H.10 release, not exact timestamps",
            "yoy_method": "Rate versus most recent date on/before prior-year calendar date (maximum 7-day gap)",
            "point_in_time_vintages_verified": False,
            "local_file_provenance_certified": not bool(args.fred_input or args.fed_input or args.fed_1990s_input),
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        (out / "verification_daily.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        print(f"Created: {target} ({len(rows):,} observed days)")
        print(f"Latest actually observed date in requested range: {rows[-1][0]} ({rows[-1][-1]})")
        if rows[-1][-1] != SERIES:
            print("Nov 30 is FBIL/RBI (92.5699), a distinct rate definition. Its daily and YoY changes are blank.")
        print(f"Verification: {metadata['result']}; compared {overlap or partial_overlap:,} matching daily values.")
        print("YoY and daily changes are derived; missing rate dates were never filled.")


    def _entry():
        main()

    return _entry


# ================================================================================================
# 02  Brent crude oil price
#     original script: dataset_02_brent_crude/02_download_brent_crude_daily.py
# ================================================================================================
@indicator('02', 'Brent crude oil price', 'dataset_02_brent_crude', 'dataset_02_brent_crude/brent_crude_daily_1990_01_to_2026_11.csv')
def dataset_02_brent_crude(here):
    """Dataset 02: daily EIA Europe Brent spot observations, 1990-01-01..2026-11-30.

    The raw FRED/EIA series DCOILBRENTEU is USD/barrel and exists since 1987.
    There are no genuine observations on many weekends/holidays, or for dates that
    the EIA has not yet published. The output has EVERY calendar date; on those
    dates only last_known_brent_spot_usd_per_barrel is carried forward. Its actual
    observation date, age, and observed/carry-forward flag are retained. Never
    describe a carried figure as that date's observed price.

    Python 3.9+, standard library only. Run:
        py 02_download_brent_crude_daily.py
        py 02_download_brent_crude_daily.py --input D:\\Downloads\\fredgraph.csv
        py 02_download_brent_crude_daily.py --self-test

    If FRED is inaccessible, download https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU
    in a browser, then use --input. Rerun after EIA publishes more dates.
    """


    import argparse
    import csv
    import hashlib
    import io
    import json
    import math
    import sys
    import time
    from datetime import date, datetime, timedelta, timezone
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    SERIES = "DCOILBRENTEU"
    URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU"
    START, END = date(1990, 1, 1), date(2026, 11, 30)
    # Detect a truncated/old input. This is a minimum, not an invented Nov 30 quote.
    MIN_LATEST_OBSERVATION = date(2026, 11, 20)
    OUT_DIR = here / "dataset_02_brent_crude"
    NAME = "brent_crude_daily_1990_01_to_2026_11.csv"
    FIELDS = [
        "date", "brent_spot_usd_per_barrel", "last_known_brent_spot_usd_per_barrel",
        "brent_spot_daily_change_pct", "brent_spot_yoy_change_pct",
        "previous_observation_date", "yoy_reference_date", "price_observation_date",
        "observation_age_days", "price_status", "source_series",
        "assumed_available_date",
    ]


    def fetch_source() -> bytes:
        errors = []
        for attempt in range(3):
            try:
                request = Request(URL, headers={"User-Agent": "AcademicResearchCollector/1.0", "Accept": "text/csv"})
                with urlopen(request, timeout=45) as response:
                    content = response.read(3_000_001)
                if not 50 < len(content) <= 3_000_000:
                    raise ValueError("Empty or oversized FRED response")
                return content
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as error:
                errors.append(f"{type(error).__name__}: {error}")
                if attempt < 2:
                    time.sleep(2 * (attempt + 1))
        raise RuntimeError("Cannot download FRED CSV. Download it in your browser and use --input. "
                           + " | ".join(errors))


    def parse_source(content: bytes) -> dict[date, float]:
        decoded = content.decode("utf-8-sig")
        if "<html" in decoded[:1000].lower() or "<!doctype" in decoded[:1000].lower():
            raise ValueError("Received HTML rather than the original FRED CSV")
        reader = csv.DictReader(io.StringIO(decoded))
        fields = {field.strip().upper(): field for field in (reader.fieldnames or []) if field}
        date_field = fields.get("OBSERVATION_DATE") or fields.get("DATE")
        value_field = fields.get(SERIES)
        if not date_field or not value_field:
            raise ValueError("Wrong source CSV; expected DATE/observation_date,DCOILBRENTEU")
        values: dict[date, float] = {}
        seen = set()
        for line_number, row in enumerate(reader, 2):
            day = date.fromisoformat((row.get(date_field) or "").strip())
            if day in seen:
                raise ValueError(f"Duplicate source date at line {line_number}: {day}")
            seen.add(day)
            raw = (row.get(value_field) or "").strip()
            if raw in ("", "."):
                continue
            price = float(raw)
            if not math.isfinite(price) or not 0 < price < 1000:
                raise ValueError(f"Invalid USD/barrel spot price on {day}: {price}")
            values[day] = price
        if not values or min(values) > START or max(values) < MIN_LATEST_OBSERVATION:
            raise ValueError("Historical source is incomplete: need a pre-1990 observation "
                             "and observations through at least 2026-11-20. Obtain the full daily series.")
        return values


    def calendar_rows(values: dict[date, float]):
        observations = sorted(d for d in values if d <= END)
        index, last_date, previous = 0, None, None
        day = START
        while day <= END:
            while index < len(observations) and observations[index] <= day:
                previous, last_date = last_date, observations[index]
                index += 1
            if last_date is None:
                raise ValueError(f"No historical price to carry into {day}")
            observed = day == last_date
            price = values[last_date]
            # YoY is calculated only on actual observation dates. Use the most
            # recent reported quote at or before the corresponding day last year.
            previous_year = day.replace(year=day.year - 1) if day.month != 2 or day.day != 29 else date(day.year - 1, 2, 28)
            yoy_date = previous_year
            while yoy_date not in values and (previous_year - yoy_date).days <= 7:
                yoy_date -= timedelta(days=1)
            yoy_valid = yoy_date in values and (previous_year - yoy_date).days <= 7
            daily_change = 100 * (price / values[previous] - 1) if observed and previous else None
            yoy_change = 100 * (price / values[yoy_date] - 1) if observed and yoy_valid else None
            yield {
                "date": day.isoformat(),
                "brent_spot_usd_per_barrel": f"{price:.2f}" if observed else "",
                "last_known_brent_spot_usd_per_barrel": f"{price:.2f}",
                "brent_spot_daily_change_pct": f"{daily_change:.8f}" if daily_change is not None else "",
                "brent_spot_yoy_change_pct": f"{yoy_change:.8f}" if yoy_change is not None else "",
                "previous_observation_date": previous.isoformat() if observed and previous else "",
                "yoy_reference_date": yoy_date.isoformat() if observed and yoy_valid else "",
                "price_observation_date": last_date.isoformat(),
                "observation_age_days": (day - last_date).days,
                "price_status": "observed" if observed else "carried_forward",
                "source_series": SERIES,
                # Conservative proxy for downstream research, not a verified
                # historical publication timestamp. Join only on available_date.
                "assumed_available_date": (last_date + timedelta(days=10)).isoformat(),
            }
            day += timedelta(days=1)


    def self_test():
        synthetic = {date(1989, 12, 29): 20., date(1990, 1, 2): 21.,
                     date(1991, 1, 2): 22., date(2026, 11, 24): 91.8}
        rows = list(calendar_rows(synthetic))
        assert len(rows) == (END - START).days + 1
        assert rows[0]["date"] == "1990-01-01" and rows[-1]["date"] == "2026-11-30"
        assert rows[0]["brent_spot_usd_per_barrel"] == ""
        assert rows[0]["last_known_brent_spot_usd_per_barrel"] == "20.00"
        assert rows[1]["brent_spot_daily_change_pct"] == "5.00000000"
        assert rows[-1]["brent_spot_usd_per_barrel"] == ""
        assert rows[-1]["price_observation_date"] == "2026-11-24"
        assert rows[-1]["observation_age_days"] == 6
        test_bytes = b"observation_date,DCOILBRENTEU\n1989-12-29,20\n2026-11-24,91.8\n"
        assert parse_source(test_bytes)[date(2026, 11, 24)] == 91.8
        for bad in (b"DATE,MCOILBRENTEU\n1990-01-01,21\n",
                    b"<html>Not a CSV</html>",
                    test_bytes + b"2026-11-24,92\n"):
            try:
                parse_source(bad)
            except ValueError:
                pass
            else:
                raise AssertionError("Bad source was accepted")
        print("SELF-TEST PASS: full calendar, carry flags, returns, source guards, no fabricated 30 Nov quote.")


    def main():
        parser = argparse.ArgumentParser(description=dataset_02_brent_crude.__doc__)
        parser.add_argument("--input", type=Path, help="Locally downloaded FRED DCOILBRENTEU CSV")
        parser.add_argument("--output-dir", type=Path, default=OUT_DIR)
        parser.add_argument("--self-test", action="store_true")
        args = parser.parse_args()
        if args.self_test:
            self_test()
            return
        content = args.input.expanduser().read_bytes() if args.input else fetch_source()
        values = parse_source(content)
        rows = list(calendar_rows(values))
        assert len(rows) == (END - START).days + 1
        assert rows[0]["date"] == START.isoformat() and rows[-1]["date"] == END.isoformat()
        args.output_dir.mkdir(parents=True, exist_ok=True)
        path = args.output_dir / NAME
        raw_path = args.output_dir / "FRED_DCOILBRENTEU_original.csv"
        report_path = args.output_dir / "brent_daily_verification.json"
        temp = path.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        raw_path.write_bytes(content)
        temp.replace(path)
        latest = max(d for d in values if d <= END)
        report = {
            "series": SERIES, "originating_agency": "U.S. Energy Information Administration",
            "publisher": "Federal Reserve Bank of St. Louis (FRED)",
            "source_url": URL, "source_sha256": hashlib.sha256(content).hexdigest(),
            "download_method": "local_csv_import" if args.input else "direct_fred_https",
            "historical_release_vintage_verified": False,
            "calendar_start": START.isoformat(), "calendar_end": END.isoformat(),
            "calendar_rows": len(rows),
            "actual_observation_rows": sum(row["price_status"] == "observed" for row in rows),
            "carried_forward_rows": sum(row["price_status"] == "carried_forward" for row in rows),
            "latest_actual_observation_date": latest.isoformat(),
            "has_actual_spot_observation_on_end_date": rows[-1]["price_status"] == "observed",
            "end_date_last_known_price": rows[-1]["last_known_brent_spot_usd_per_barrel"],
            "end_date_price_observation_date": rows[-1]["price_observation_date"],
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "note": "Missing daily spot observations are never invented. The last-known price "
                    "is a historical observation carried to calendar date; the ten-day availability "
                    "lag is a research proxy and not a verified release calendar. Local input origin "
                    "cannot be independently authenticated by this script.",
        }
        report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Wrote {len(rows):,} consecutive calendar dates: {path}")
        print(f"Latest genuine EIA spot observation: {latest}; ${values[latest]:.2f}/barrel")
        print(f"30 Nov actual spot: {rows[-1]['brent_spot_usd_per_barrel'] or 'NOT YET PUBLISHED'}")
        print(f"30 Nov last known spot: ${rows[-1]['last_known_brent_spot_usd_per_barrel']} "
              f"(observed {rows[-1]['price_observation_date']}, carried {rows[-1]['observation_age_days']} days)")
        print(f"Raw source: {raw_path}\nVerification: {report_path}")


    def _entry():
        try:
            main()
        except (ValueError, RuntimeError, OSError, UnicodeError, csv.Error) as error:
            print("FAILED:", error, file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 03  Gold price, USD per troy ounce
#     original script: dataset_03_worldbank_gold/03_download_daily_gold.py
# ================================================================================================
@indicator('03', 'Gold price, USD per troy ounce', 'dataset_03_worldbank_gold', 'dataset_03_worldbank_gold/daily/gold_daily_1990-01-01_to_2026-11-30.csv', self_test=False)
def dataset_03_worldbank_gold(here):
    """Dataset 03 | Daily international gold reference, US dollars per fine troy ounce.

    Run with Python 3.9+ (standard library only):
        python 03_download_daily_gold.py
        python 03_download_daily_gold.py --offline
        python 03_download_daily_gold.py --out-dir "D:/MutualFundData/dataset_03_worldbank_gold/daily"

    Default output is dataset_03_worldbank_gold/daily/ alongside this script. The CSV
    covers every calendar day from 1990-01-01 through 2026-11-30. From 1997-01-02
    the first-choice series is BCRP PD04704XD (daily London gold quotation). Before
    then it is Bank of England XUDLGPD (London gold reference). The two series use
    different price conventions. Each row names the actual provider and convention.

    On London working days a value must come from a same-date publication. A small
    number of missing quotes may use a named same-day alternative. Only weekends and
    England/Wales bank holidays use the last observed London working-day value.
    The date of that observation is retained. The daily convention treats Christmas
    Eve and New Year's Eve as working days unless a bank holiday/weekend applies.
    An observed row means a publisher assigned a value to that date. Its comparison
    status shows whether another same-date publication was available and how close
    it was. On a carried row, the comparison describes the original observation.
    If an unchanged primary quote spans at least three London working days and
    disagrees by over 3% with two other quotes agreeing within 1% of one another,
    use a corroborated same-date alternative and record all the values in the audit.
    The estimator is for date-level analysis. Historical intraday availability and
    publication vintages cannot be inferred from the date printed by a provider.

    The program keeps the original responses in raw/, including source URLs and
    SHA-256 hashes in the verification report. An offline rerun uses the same raw
    files. No API key, installed packages or monthly input are needed.
    """
    import argparse
    import calendar
    import csv
    import hashlib
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from collections import Counter
    from datetime import date, datetime, timedelta, timezone
    from decimal import Decimal, InvalidOperation
    from functools import lru_cache
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    START = date(1990, 1, 1)
    END = date(2026, 11, 30)
    SEED_START = date(1989, 12, 15)
    BCRP_START = date(1997, 1, 2)
    ONE_DAY = timedelta(days=1)
    OUT = here / 'dataset_03_worldbank_gold' / 'daily'
    CSV_NAME = 'gold_daily_1990-01-01_to_2026-11-30.csv'
    BOE, BCRP, SARB, GP = 'BoE_XUDLGPD', 'BCRP_PD04704XD', 'SARB_GDPL201D', 'GoldPrice.com'
    BOE_URL = ('https://www.bankofengland.co.uk/boeapps/database/_iadb-fromshowcolumns.asp'
               '?csv.x=yes&Datefrom=01/Dec/1989&Dateto=31/May/2017'
               '&SeriesCodes=XUDLGPD&CSVF=TN&UsingCodes=Y')
    BCRP_BASE = 'https://estadisticas.bcrp.gob.pe/estadisticas/series/api/PD04704XD/json'
    SARB_URL = ('https://custom.resbank.co.za/SarbWebApi/WebIndicators/Shared/'
                'GetTimeseriesObservations/GDPL201D/1989-12-01/2026-11-30')
    GP_URL = 'https://goldprice.com/gold-price-history.csv'
    DEFINITIONS = {
        BOE: 'Bank of England London gold reference',
        BCRP: 'BCRP daily London gold quotation',
        SARB: 'SARB London AM/PM fixing average',
    }
    FIELDS = ('date', 'gold_usd_per_troy_ounce_daily', 'price_status', 'observation_date',
              'days_since_observation', 'source', 'price_definition', 'source_role',
              'observation_check', 'other_publications_checked')
    MONTHS = {m: i for i, m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.lower().split(), 1)}
    MONTHS.update(ene=1, abr=4, ago=8, set=9, dic=12)
    PUBLICATION_PAGES = {
        BOE: 'https://www.bankofengland.co.uk/statistics/details/further-details-about-gold-prices-against-us%24-data',
        BCRP: 'https://estadisticas.bcrp.gob.pe/estadisticas/series/diarias/cotizaciones-internacionales',
        SARB: 'https://www.resbank.co.za/en/home/what-we-do/statistics/key-statistics/current-market-rates',
        GP: 'https://goldprice.com/gold-price-history',
    }


    def numeric(value):
        """Known missing markers return None. Malformed prices raise an error."""
        s = str(value).strip()
        if s.lower() in {'', 'none', 'n.d.', 'n.d', 'n/a', 'na', '..', '.', '-'}:
            return None
        try:
            number = Decimal(s)
        except InvalidOperation as exc:
            raise ValueError(f'Invalid numerical price {s!r}') from exc
        if not number.is_finite():
            raise ValueError(f'Non-finite price {s!r}')
        return number if number > 0 else None


    def provider_date(text):
        d, m, y = re.split(r'[.\s-]+', text.strip())
        if len(y) == 2:
            y = ('19' if int(y) >= 80 else '20') + y
        return date(int(y), MONTHS[m.lower()], int(d))


    def insert(series, day, value):
        if value is None:
            return
        if day in series and series[day] != value:
            raise ValueError(f'Conflicting duplicate prices on {day}')
        series[day] = value


    def csv_rows(data, fields):
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')))
        if reader.fieldnames is None or not set(fields).issubset(reader.fieldnames):
            raise ValueError(f'Expected CSV columns {fields}')
        return reader


    def parse_boe(data):
        prices = {}
        for row in csv_rows(data, ('DATE', 'XUDLGPD')):
            insert(prices, provider_date(row['DATE']), numeric(row['XUDLGPD']))
        return prices


    def parse_bcrp(data):
        obj = json.loads(data)
        meta = obj['config']['series']
        if len(meta) != 1:
            raise ValueError('Expected one BCRP series')
        name = meta[0]['name'].lower()
        if not (('oro' in name or 'gold' in name) and ('londres' in name or 'london' in name)
                and ('us$' in name or 'usd' in name) and 'troy' in name):
            raise ValueError(f'Unexpected BCRP series or units: {name!r}')
        prices = {}
        for entry in obj['periods']:
            if len(entry['values']) != 1:
                raise ValueError('Unexpected BCRP observation width')
            insert(prices, provider_date(entry['name']), numeric(entry['values'][0]))
        return prices


    def parse_sarb(data):
        prices = {}
        for row in json.loads(data, parse_float=Decimal):
            desc = row['Description'].lower()
            if row['Timeseries'].lower() != 'us dollar' or not all(
                    token in desc for token in ('london gold', 'fine ounce', 'average')):
                raise ValueError('Unexpected SARB series or units')
            insert(prices, date.fromisoformat(row['Period'][:10]), numeric(row['Value']))
        return prices


    def parse_goldprice(data):
        prices = {}
        for row in csv_rows(data, ('date', 'close_usd_per_troy_oz')):
            if row['date'].lstrip().startswith('#'):  # Published attribution footer.
                continue
            insert(prices, date.fromisoformat(row['date']), numeric(row['close_usd_per_troy_oz']))
        return prices


    def atomic_write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.'+path.name+'.', delete=False) as handle:
            temp = Path(handle.name)
            try:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            except BaseException:
                handle.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)


    def sha(data):
        return hashlib.sha256(data).hexdigest()


    def retrieve(url):
        for attempt in range(3):
            try:
                req = Request(url, headers={'User-Agent': 'AcademicDailyGold/1.0', 'Accept': '*/*'})
                with urlopen(req, timeout=30) as response:
                    data = response.read(10_000_001)
                if not 0 < len(data) <= 10_000_000:
                    raise ValueError('Empty or oversized response')
                return data
            except (HTTPError, URLError, TimeoutError, OSError) as exc:
                if isinstance(exc, HTTPError) and exc.code not in {408, 429, 500, 502, 503, 504}:
                    raise
                if attempt == 2:
                    raise
                time.sleep(1 + 2 * attempt)


    def load_sources(out):
        raw_dir = out / 'raw'
        series = {key: {} for key in PUBLICATION_PAGES}
        receipts = []

        def read_piece(key, filename, url, parser, first, last):
            path = raw_dir / filename
            errors = []
            for mode in ('download', 'cache'):
                try:
                    raw = path.read_bytes() if mode == 'cache' else retrieve(url)
                    parsed = parser(raw)
                    subset = {day: v for day, v in parsed.items() if first <= day <= last}
                    # A partial API response must never masquerade as the whole request.
                    if not subset or (min(subset)-first).days > 8 or (last-max(subset)).days > 8:
                        raise ValueError('Coverage stops short of the requested source interval')
                    if mode == 'download':
                        atomic_write(path, raw)
                    for day, val in subset.items():
                        insert(series[key], day, val)
                    receipts.append({'provider': key, 'file': filename, 'url': url, 'via': mode,
                                     'sha256': sha(raw), 'positive_quotes_in_range': len(subset),
                                     'requested_from': str(first), 'requested_to': str(last),
                                     'first_observation': str(min(subset)), 'last_observation': str(max(subset)),
                                     'prior_attempts': errors})
                    return True
                except (ValueError, TypeError, KeyError, IndexError, OSError, csv.Error) as exc:
                    errors.append(f'{mode}: {type(exc).__name__}: {exc}')
            receipts.append({'provider': key, 'file': filename, 'url': url,
                             'via': 'unavailable', 'errors': errors})
            return False

        print('Reading the Bank of England archive, SARB series and GoldPrice.com comparison file...', flush=True)
        read_piece(BOE, 'bank_of_england_XUDLGPD.csv', BOE_URL, parse_boe,
                   SEED_START, date(2017, 5, 26))
        read_piece(SARB, 'sarb_GDPL201D.json', SARB_URL, parse_sarb, date(2000, 1, 4), END)
        read_piece(GP, 'goldprice_com_history.csv', GP_URL, parse_goldprice, SEED_START, END)

        # Finite, small requests to BCRP's documented API. The alternate spans use the
        # same published series.
        def bcrp_piece(first, last):
            url = f'{BCRP_BASE}/{first}/{last}/ing'
            return read_piece(BCRP, f'bcrp_{first}_{last}.json', url, parse_bcrp, first, last)

        for year in range(1997, 2027, 4):
            first, last = date(year, 1, 1), min(date(year+3, 12, 31), END)
            print(f'Reading BCRP {first} to {last}...', flush=True)
            if bcrp_piece(first, last):
                continue
            # An incomplete bulk response can be served as shorter official queries.
            for begin in range(year, last.year+1, 2):
                until = min(date(begin+1, 12, 31), last)
                if not bcrp_piece(date(begin, 1, 1), until):
                    for single in range(begin, until.year+1):
                        bcrp_piece(date(single, 1, 1), min(date(single, 12, 31), until))
        return series, receipts


    def load_offline(out):
        """Replay only the specific, checksum-verified inputs of the last completed run."""
        audit = json.loads((out / 'gold_daily_verification.json').read_text(encoding='utf-8'))
        parsers = {BOE: parse_boe, BCRP: parse_bcrp, SARB: parse_sarb, GP: parse_goldprice}
        series = {k: {} for k in parsers}
        for item in audit['raw_responses']:
            if item['via'] == 'unavailable':
                continue
            name = Path(item['file'])
            if name.name != item['file']:
                raise ValueError('Invalid raw filename in verification file')
            raw = (out / 'raw' / name).read_bytes()
            if sha(raw) != item['sha256']:
                raise ValueError(f'Raw file differs from the verified download: {name}')
            key = item['provider']
            first, last = date.fromisoformat(item['requested_from']), date.fromisoformat(item['requested_to'])
            for day, value in parsers[key](raw).items():
                if first <= day <= last:
                    insert(series[key], day, value)
        return series, audit['raw_responses'], audit['csv_sha256']


    @lru_cache(maxsize=None)
    def london_holidays(year):
        """England and Wales bank holidays, for the supported years 1989 to 2026."""
        # Gregorian Easter (Meeus/Jones/Butcher).
        a = year % 19
        b, c = divmod(year, 100)
        d, e = divmod(b, 4)
        f = (b+8)//25
        g = (b-f+1)//3
        h = (19*a+b-d-g+15) % 30
        i, k = divmod(c, 4)
        l = (32+2*e+2*i-h-k) % 7
        m = (a+11*h+22*l)//451
        month, offset = divmod(h+l-7*m+114, 31)
        easter = date(year, month, offset+1)

        def last_monday(month):
            last = date(year, month, calendar.monthrange(year, month)[1])
            return last - timedelta(days=last.weekday())

        may1 = date(year, 5, 1)
        early_may = date(year, 5, 8) if year in {1995, 2020} else may1 + timedelta(days=(-may1.weekday()) % 7)
        special_spring = {2002: [(6, 3), (6, 4)], 2012: [(6, 4), (6, 5)], 2022: [(6, 2), (6, 3)]}
        days = {easter-timedelta(days=2), easter+ONE_DAY, early_may, last_monday(8)}
        if year in special_spring:
            days.update(date(year, m, d) for m, d in special_spring[year])
        else:
            days.add(last_monday(5))
        fixed = [date(year, 1, 1), date(year, 12, 25), date(year, 12, 26)]
        days.update(fixed)
        for holiday in fixed:
            if holiday.weekday() >= 5:
                sub = holiday + ONE_DAY
                while sub.weekday() >= 5 or sub in days:
                    sub += ONE_DAY
                days.add(sub)
        extras = {1999: (12, 31), 2011: (4, 29), 2022: (9, 19), 2023: (5, 8)}
        if year in extras:
            days.add(date(year, *extras[year]))
        return days


    def closed_reason(day):
        if day.weekday() >= 5:
            return 'weekend'
        if day in london_holidays(day.year):
            return 'london_bank_holiday'
        return ''


    def date_span(first, last):
        while first <= last:
            yield first
            first += ONE_DAY


    def provider_description(provider, day):
        if provider == GP:
            return 'GoldPrice.com historical London fixing' if day.year < 2015 else 'GoldPrice.com published USD daily close'
        return DEFINITIONS[provider]


    def relative_gap(value, reference):
        return abs(value/reference - 1)


    def comparison_grade(chosen, peers):
        if not peers:
            return 'publisher_only'
        gap = min(relative_gap(value, chosen) for value in peers.values())
        if gap == 0:
            return 'exact_match'
        if gap <= Decimal('0.01'):
            return 'within_1pct'
        if gap <= Decimal('0.03'):
            return 'within_3pct'
        return 'review_over_3pct'


    def validate_and_build(series):
        """Session-only selection followed by strictly backward-looking calendar fill."""
        fallback_dates, review, rows, single_publication = [], [], [], []
        observations, comparisons, status_counts = Counter(), Counter(), Counter()
        first_choice = Counter()
        previous = None
        last_primary = None
        primary_run = 0
        max_distance = Decimal('0.10')  # Quality screen for differently timed quotations; never a price calculation.
        for day in date_span(SEED_START, END):
            reason = closed_reason(day)
            if not reason:
                primary = BOE if day < BCRP_START else BCRP
                priority = (BOE, GP) if primary == BOE else (BCRP, BOE, SARB, GP)
                prices = {k: s[day] for k, s in series.items() if day in s}
                source = next((k for k in priority if k in prices), None)
                if source is None:
                    raise ValueError(f'No same-day quote on London working day {day}; inspect raw/ and retry.')
                reason_for_alternative = 'primary_quote_unavailable' if source != primary else ''
                primary_key = (primary, prices.get(primary))
                primary_run = primary_run+1 if primary_key == last_primary else 1
                last_primary = primary_key
                if source == primary and primary_run >= 3:
                    # A flat quote alone is legitimate. Two other publishers must also
                    # show a materially different level and broadly agree with each other.
                    others = [k for k in priority if k in prices and k != primary
                              and relative_gap(prices[k], prices[primary]) > Decimal('0.03')]
                    for candidate in others:
                        if any(k != candidate and relative_gap(prices[k], prices[candidate]) <= Decimal('0.01')
                               for k in others):
                            source = candidate
                            reason_for_alternative = 'repeated_primary_quote_diverged'
                            break
                chosen = prices[source]
                peers = {k: v for k, v in prices.items() if k != source}
                agreeing = [k for k, v in peers.items() if abs(v/chosen-1) <= max_distance]
                if peers and not agreeing:
                    raise ValueError(f'All same-date comparisons differ by over 10% on {day}: {prices}. Review source data.')
                role = 'primary' if source == primary else 'same_day_alternative'
                grade = comparison_grade(chosen, peers)
                previous = (day, chosen, source, provider_description(source, day), role, grade, len(peers))
                if day >= START:
                    observations[source] += 1
                    first_choice[primary] += int(role == 'primary')
                    comparisons[grade] += 1
                    if not peers:
                        single_publication.append(str(day))
                    if grade == 'review_over_3pct' or any(relative_gap(v, chosen) > max_distance for v in peers.values()):
                        review.append({'date': str(day), 'chosen_source': source,
                                       'prices_usd': {k: str(v) for k, v in prices.items()}})
                    if role != 'primary':
                        fallback_dates.append({'date': str(day), 'source': source, 'expected_source': primary,
                                               'reason': reason_for_alternative,
                                               'prices_usd': {k: str(v) for k, v in prices.items()}})
            if day < START:
                continue
            if previous is None:
                raise ValueError(f'No pre-start observation available for {day}')
            observed, value, source, definition, role, grade, peer_count = previous
            age = (day-observed).days
            if age > 7:
                raise ValueError(f'Stale observation on {day}: last dated {observed}')
            status = 'carried_' + reason if reason else 'observed'
            rows.append((day.isoformat(), format(value, 'f'), status, observed.isoformat(), age,
                         source, definition, role, grade, peer_count))
            status_counts[status] += 1

        if len(rows) != (END-START).days+1 or rows[-1][2:4] != ('observed', END.isoformat()):
            raise ValueError('Incomplete calendar or no actual quote on the requested final date')
        return rows, {
            'calendar_days': len(rows), 'blank_gold_values': 0,
            'row_status_counts': dict(status_counts), 'observations_by_source': dict(observations),
            'first_choice_observations': dict(first_choice), 'cross_source_checks': dict(comparisons),
            'comparison_method': 'Closest other same-date price. Exact, 1%, and 3% bands compare published levels, which can use different times or share upstream data. All comparisons beyond 10% stop a run.',
            'publisher_only_dates': single_publication,
            'large_comparator_differences': review, 'same_day_alternatives': fallback_dates,
            'largest_calendar_carry_days': max(r[4] for r in rows),
            'last_observation': dict(zip(FIELDS, rows[-1])),
        }


    def main():
        cli = argparse.ArgumentParser(description='Download and verify international daily gold prices, 1990-01-01 to 2026-11-30.')
        cli.add_argument('--out-dir', type=Path, default=OUT, help='Directory for daily CSV, verification JSON and raw downloads')
        cli.add_argument('--offline', action='store_true', help='Reuse a previous run\'s raw/ files, without contacting providers')
        args = cli.parse_args()
        out = args.out_dir.expanduser().resolve()
        if args.offline:
            series, receipts, expected_hash = load_offline(out)
        else:
            series, receipts = load_sources(out)
            expected_hash = None
        rows, audit = validate_and_build(series)
        buffer = io.StringIO(newline='')
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerow(FIELDS)
        writer.writerows(rows)
        payload = buffer.getvalue().encode('utf-8')
        if expected_hash is not None and sha(payload) != expected_hash:
            raise ValueError('Offline replay differs from the previously verified CSV')
        audit.update({
            'dataset': 'Dataset 03: daily international gold reference', 'units': 'nominal USD per fine troy ounce',
            'start': str(START), 'end': str(END), 'calendar': 'England and Wales working days with weekend and holiday carries',
            'primary_series_change': 'Bank of England XUDLGPD before 1997-01-02; BCRP PD04704XD thereafter. A change in quotation convention is possible at this boundary and on alternate-source days.',
            'calendar_reference': 'https://www.gov.uk/bank-holidays', 'source_pages': PUBLICATION_PAGES,
            'attribution': 'GoldPrice.com, https://goldprice.com/gold-price-history (CC BY 4.0). Its published methodology distinguishes historical London fixes and subsequent Metals.dev daily closes.',
            'checked_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'raw_responses': receipts,
            'csv_file': CSV_NAME, 'csv_sha256': sha(payload),
        })
        audit_file = out / 'gold_daily_verification.json'
        if not args.offline:
            atomic_write(audit_file, (json.dumps(audit, indent=2, ensure_ascii=False)+'\n').encode('utf-8'))
        atomic_write(out / CSV_NAME, payload)
        print(f"Verified {len(rows):,} calendar rows. {audit['row_status_counts']}.")
        print('Observed quotes by provider:', audit['observations_by_source'])
        print('Same-date alternative quotes:', len(audit['same_day_alternatives']))
        print('Comparison results:', audit['cross_source_checks'])
        print(f"{END}: USD {rows[-1][1]} per troy ounce ({rows[-1][5]}).")
        print('CSV:', out / CSV_NAME)
        print('Verification:', audit_file)


    def _entry():
        try:
            main()
        except (ValueError, RuntimeError, OSError, csv.Error) as exc:
            sys.exit(f'Gold download failed: {exc}')

    return _entry


# ================================================================================================
# 04  Silver price, USD per troy ounce
#     original script: dataset_04_worldbank_silver/04_download_daily_silver.py
# ================================================================================================
@indicator('04', 'Silver price, USD per troy ounce', 'dataset_04_worldbank_silver', 'dataset_04_worldbank_silver/daily/silver_daily_1990-01-01_to_2026-11-30.csv')
def dataset_04_worldbank_silver(here):
    """Dataset 04. Daily international silver, nominal USD per troy ounce, 1990-01-01 to 2026-11-30.

    Python 3.9+; standard library only. Examples (PowerShell, macOS or Linux):
        python 04_download_daily_silver.py
        python 04_download_daily_silver.py --input silver_monthly_1960_to_2026_09.csv
        python 04_download_daily_silver.py --offline
        python 04_download_daily_silver.py --self-test

    Output goes under dataset_04_worldbank_silver/daily beside this file, or use --out-dir.
    GoldPrice.com's downloadable silver history supplies the calendar series. The publisher
    identifies observations before 2015 as London silver fixes and later observations as
    Metals.dev daily closes. Each row records its price convention. If a working-day quote
    is missing, use the BCRP Handy & Harman quote or the Perth Mint's published average USD bid
    on that date, in that order. Weekends and England/Wales bank holidays carry the previous
    London-working-day observation, including its date and source. An unfilled open day is fatal.

    Comparisons use other same-date market publications, which can use different local times.
    The Perth Mint comparison is the midpoint of its daily average USD bid and ask. When USD
    quotes are unavailable in the early history, its AUD midpoint multiplied by that day's
    Federal Reserve USD per AUD is an approximate cross-check only. Selected historical fixes
    printed by SD Bullion to the nearest cent check the remaining early dates. Monthly checks compare
    averages of observed working-day prices with the World Bank Pink Sheet. A date is a
    publisher's observation date; it does not specify the time it became available in India.

    The verification JSON records source URLs, hashes, price discrepancies, monthly checks and
    the output CSV hash. The raw/ folder and JSON allow an exact --offline replay. A monthly
    CSV from the original collector or a World Bank monthly XLSX can be supplied with --input
    for an additional check. Neither monthly series enters the daily price column.

    Silver history attribution: GoldPrice.com, https://goldprice.com/silver-price-history
    (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). Calendar, labels, comparisons
    and any explicitly marked substitutes are additions to the publisher's observations.
    """
    import argparse
    import calendar
    import csv
    import hashlib
    import io
    import json
    import os
    import posixpath
    import re
    import statistics
    import sys
    import tempfile
    import time
    import xml.etree.ElementTree as ET
    import zipfile
    from collections import Counter, defaultdict
    from datetime import date, datetime, timedelta, timezone
    from decimal import Decimal, InvalidOperation
    from functools import lru_cache
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    START = date(1990, 1, 1)
    END = date(2026, 11, 30)
    SEED_START = date(1989, 12, 15)
    ONE_DAY = timedelta(days=1)
    OUT = here / 'dataset_04_worldbank_silver' / 'daily'
    CSV_NAME = 'silver_daily_1990-01-01_to_2026-11-30.csv'
    AUDIT_NAME = 'silver_daily_verification.json'
    PRICE = 'silver_usd_per_troy_ounce_daily'
    FIELDS = ('date', PRICE, 'price_status', 'observation_date', 'days_since_observation',
              'source', 'price_definition', 'observation_check', 'comparison_sources')
    ARCHIVE = 'GoldPrice.com'
    BCRP = 'BCRP_PD04702XD'
    PERTH = 'Perth_Mint'
    PERTH_FX = 'Perth_Mint_AUD_with_Fed_H10'
    SD = 'SD_Bullion_published_fix'
    GP_URL = 'https://goldprice.com/silver-price-history.csv'
    BCRP_URL = 'https://estadisticas.bcrp.gob.pe/estadisticas/series/api/PD04702XD/json'
    PERTH_BASE = 'https://www.perthmint.com/globalassets/assets/metal-prices---csvs/historical-metals-page/'
    FED_URL = 'https://www.federalreserve.gov/releases/h10/hist/dat96_al.txt'
    WB_URL = ('https://thedocs.worldbank.org/en/doc/74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/'
              'related/CMO-Historical-Data-Monthly.xlsx')
    SOURCE_PAGES = {
        ARCHIVE: 'https://goldprice.com/silver-price-history',
        BCRP: 'https://estadisticas.bcrp.gob.pe/estadisticas/series/diarias/resultados/PD04702XD/html',
        PERTH: 'https://www.perthmint.com/invest/information-for-investors/metal-prices/historical-metal-prices/',
        SD: 'https://sdbullion.com/silver-prices-1990',
        'Federal Reserve H.10': FED_URL, 'World Bank': 'https://www.worldbank.org/en/research/commodity-markets',
        'London calendar': 'https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices',
    }
    MONTHS = {s: i for i, s in enumerate('jan feb mar apr may jun jul aug sep oct nov dec'.split(), 1)}
    MONTHS.update(ene=1, abr=4, ago=8, set=9, dic=12)
    D = Decimal

    # Selected printed facts from SD Bullion's annual London fixing tables. Each URL is
    # https://sdbullion.com/silver-prices-YYYY. Transcribed to the displayed cent for
    # reproducible checks on early dates that lack a second market quote. The collector
    # downloads the actual, higher-precision observations independently from the archive.
    PUBLISHED_FIX_CHECKS = {
        '1989-12-29': '5.22',
        '1990-01-15': '5.33', '1990-01-29': '5.26', '1990-02-19': '5.33',
        '1990-04-25': '5.02', '1990-06-04': '5.05', '1990-07-04': '4.94',
        '1990-09-03': '4.85', '1990-10-01': '4.79', '1990-10-08': '4.67',
        '1990-11-12': '4.21', '1990-11-22': '4.15',
        '1991-01-21': '4.04', '1991-01-25': '3.84', '1991-02-18': '3.78',
        '1991-03-04': '3.76', '1991-04-25': '3.87', '1991-06-03': '4.16',
        '1992-01-27': '4.17', '1992-03-02': '4.10', '1992-04-27': '3.99',
        '1992-06-01': '4.03', '1993-10-04': '4.09',
        '1994-01-26': '5.08', '1994-03-07': '5.23', '1994-04-25': '5.09',
        '1994-06-06': '5.27', '1994-10-03': '5.53',
        '1995-01-26': '4.78', '1995-04-25': '5.63', '1995-10-02': '5.43',
        '1996-04-25': '5.32', '1996-06-03': '5.38',
    }



    def number(raw):
        value = str(raw).strip()
        if value.lower() in {'', '.', '..', '...', '…', '-', 'na', 'n/a', 'nd', 'n.d.', 'n.d'}:
            return None
        try:
            price = D(value)
        except InvalidOperation as exc:
            raise ValueError(f'Unrecognized numeric value {raw!r}') from exc
        if not price.is_finite() or price <= 0:
            raise ValueError(f'Invalid nonpositive or nonfinite value {raw!r}')
        return price


    def add(mapping, key, value):
        if value is None:
            return
        if key in mapping and mapping[key] != value:
            raise ValueError(f'Conflicting duplicate for {key}')
        mapping[key] = value


    def named_date(value):
        d, m, y = re.split(r'[.\s-]+', value.strip())
        if len(y) == 2:
            y = ('19' if int(y) >= 68 else '20') + y
        return date(int(y), MONTHS[m.lower()], int(d))


    def as_csv(raw):
        return io.StringIO(raw.decode('utf-8-sig'), newline='')


    def archive_prices(raw):
        rows = csv.DictReader(as_csv(raw))
        if rows.fieldnames != ['date', 'close_usd_per_troy_oz']:
            raise ValueError('Unexpected silver archive date/price headers')
        data = {}
        for row in rows:
            key = row['date'].strip()
            if key.startswith('#'):
                if 'source' in key.lower() and 'silver-price-history' not in ','.join(
                        str(cell) for cell in row.values()):
                    raise ValueError('Attribution identifies a different price archive')
                continue
            add(data, date.fromisoformat(key), number(row['close_usd_per_troy_oz']))
        return data


    def bcrp_prices(raw):
        obj = json.loads(raw, parse_float=D)
        meta = obj['config']['series']
        label = meta[0]['name'].lower() if len(meta) == 1 else ''
        if not (('plata' in label or 'silver' in label) and 'harman' in label
                and ('us$' in label or 'usd' in label) and 'troy' in label):
            raise ValueError(f'BCRP series or units changed: {label!r}')
        data = {}
        for row in obj['periods']:
            if len(row['values']) != 1:
                raise ValueError('Unexpected BCRP record width')
            add(data, named_date(row['name']), number(row['values'][0]))
        return data


    def perth_quotes(raw):
        reader = csv.reader(as_csv(raw))
        headers = [next(reader) for _ in range(5)]
        if [row[0].strip().lower() for row in headers] != [
                'market', 'metal/currency', 'priced in', 'price type', 'summary']:
            raise ValueError('Unrecognized Perth Mint five-row header')
        cols = {}
        for i, fields in enumerate(zip(*headers)):
            market, metal, currency, side, summary = (s.strip().lower() for s in fields)
            if (market == 'perth mint spot' and metal in {'silver', 'silv'} and summary == 'average'
                    and currency in {'usd', 'aud'} and side in {'bid', 'ask'}):
                cols[currency, side] = i
        if len(cols) != 4:
            raise ValueError('Missing Perth Mint average silver bid/ask columns')
        data = {}
        for row in reader:
            if not row or not re.fullmatch(r'\d{1,2}/\d{1,2}/(?:\d{2}|\d{4})', row[0].strip()):
                continue
            d, m, y = map(int, row[0].split('/'))
            if y < 100:
                y += 1900 if y >= 68 else 2000
            day = date(y, m, d)
            if not SEED_START <= day <= END:
                continue
            quotes = {}
            for currency in ('usd', 'aud'):
                bid = number(row[cols[currency, 'bid']])
                ask = number(row[cols[currency, 'ask']])
                if bid is not None and ask is not None:
                    if ask < bid:
                        raise ValueError(f'Inverted Perth Mint {currency} spread on {day}')
                    quotes[currency] = (bid, (bid + ask) / 2)
            if quotes:
                add(data, day, quotes)
        return data


    def fed_exchange_rates(raw):
        text = raw.decode('ascii').lower()
        if 'australia -- spot exchange rate, $/australian $' not in text:
            raise ValueError('Unexpected Federal Reserve currency or quotation direction')
        data = {}
        for day, rate in re.findall(r'^\s*(\d{1,2}-[a-z]{3}-\d{2})[ \t]+(\S+)[ \t\r]*$', text, re.M):
            add(data, named_date(day), number(rate))
        return data


    def monthly_csv(raw):
        rows = csv.DictReader(as_csv(raw))
        field = 'silver_usd_per_troy_ounce_monthly_average'
        if rows.fieldnames is None or not {'month', field}.issubset(rows.fieldnames):
            raise ValueError('Expected the monthly silver CSV from the original collector')
        result = {}
        for row in rows:
            m = row['month'].strip()
            if not re.fullmatch(r'\d{4}-(?:0[1-9]|1[0-2])', m):
                raise ValueError(f'Invalid monthly date {m!r}')
            add(result, m, number(row[field]))
        return result


    def monthly_workbook(raw):
        """Read just silver on the World Bank Monthly Prices sheet, without Excel packages."""
        n = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
        rel = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
        with zipfile.ZipFile(io.BytesIO(raw)) as book:
            if any(item.file_size > 40_000_000 for item in book.infolist()):
                raise ValueError('Unexpectedly large XLSX member')
            wb = ET.fromstring(book.read('xl/workbook.xml'))
            sheet = next(s for s in wb.iter(n+'sheet') if s.get('name') == 'Monthly Prices')
            links = ET.fromstring(book.read('xl/_rels/workbook.xml.rels'))
            target = next(link.attrib['Target'] for link in links
                          if link.get('Id') == sheet.attrib[rel] and link.get('TargetMode') != 'External')
            path = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/'+target)
            if not path.startswith('xl/worksheets/'):
                raise ValueError('Invalid worksheet relationship')
            strings = []
            if 'xl/sharedStrings.xml' in book.namelist():
                shared = ET.fromstring(book.read('xl/sharedStrings.xml'))
                strings = [''.join(t.text or '' for t in si.iter(n+'t')) for si in shared.iter(n+'si')]

            def read_cell(cell):
                if cell.get('t') == 'inlineStr':
                    return ''.join(t.text or '' for t in cell.iter(n+'t'))
                v = cell.findtext(n+'v', '')
                return strings[int(v)] if v and cell.get('t') == 's' else v

            result, column, units_ok = {}, None, False
            for row in ET.fromstring(book.read(path)).iter(n+'row'):
                cells = {c.attrib['r'].rstrip('0123456789'): read_cell(c) for c in row.iter(n+'c')}
                if column is None:
                    matches = [k for k, v in cells.items() if v.strip().lower() == 'silver']
                    if len(matches) > 1:
                        raise ValueError('Ambiguous silver column')
                    if matches:
                        column = matches[0]
                    continue
                value = cells.get(column, '').strip()
                if not units_ok:
                    if not ('$' in value and re.search(r'troy\s*(?:oz|ounce)|toz', value, re.I)):
                        raise ValueError(f'Unexpected World Bank silver units {value!r}')
                    units_ok = True
                    continue
                month = re.fullmatch(r'(\d{4})[Mm/-](0[1-9]|1[0-2])', cells.get('A', '').strip())
                if month:
                    add(result, '-'.join(month.groups()), number(value))
        if not units_ok or not result:
            raise ValueError('Could not extract the World Bank silver series')
        return result


    @lru_cache(maxsize=None)
    def london_holidays(year):
        """England and Wales bank holidays, for the supported years 1989 to 2026."""
        # Gregorian Easter (Meeus/Jones/Butcher).
        a = year % 19
        b, c = divmod(year, 100)
        d, e = divmod(b, 4)
        f = (b+8)//25
        g = (b-f+1)//3
        h = (19*a+b-d-g+15) % 30
        i, k = divmod(c, 4)
        l = (32+2*e+2*i-h-k) % 7
        m = (a+11*h+22*l)//451
        month, offset = divmod(h+l-7*m+114, 31)
        easter = date(year, month, offset+1)

        def last_monday(month):
            last = date(year, month, calendar.monthrange(year, month)[1])
            return last - timedelta(days=last.weekday())

        may1 = date(year, 5, 1)
        early_may = date(year, 5, 8) if year in {1995, 2020} else may1 + timedelta(days=(-may1.weekday()) % 7)
        special_spring = {2002: [(6, 3), (6, 4)], 2012: [(6, 4), (6, 5)], 2022: [(6, 2), (6, 3)]}
        days = {easter-timedelta(days=2), easter+ONE_DAY, early_may, last_monday(8)}
        if year in special_spring:
            days.update(date(year, m, d) for m, d in special_spring[year])
        else:
            days.add(last_monday(5))
        fixed = [date(year, 1, 1), date(year, 12, 25), date(year, 12, 26)]
        days.update(fixed)
        for holiday in fixed:
            if holiday.weekday() >= 5:
                sub = holiday + ONE_DAY
                while sub.weekday() >= 5 or sub in days:
                    sub += ONE_DAY
                days.add(sub)
        extras = {1999: (12, 31), 2011: (4, 29), 2022: (9, 19), 2023: (5, 8)}
        if year in extras:
            days.add(date(year, *extras[year]))
        return days


    def closed_reason(day):
        if day.weekday() >= 5:
            return 'weekend'
        if day in london_holidays(day.year):
            return 'london_bank_holiday'
        return ''


    def date_span(first, last):
        while first <= last:
            yield first
            first += ONE_DAY


    SOURCES = (
        ('archive', GP_URL, '.csv', archive_prices),
        ('bcrp_1997_2014', BCRP_URL+'/1997-01-01/2014-12-31', '.json', bcrp_prices),
        ('bcrp_2015_2026', BCRP_URL+'/2015-01-01/2026-11-30', '.json', bcrp_prices),
        ('perth_1968_2015', PERTH_BASE+'csvs-archived-data-1968-2015/historic-silver-prices.csv', '.csv', perth_quotes),
        ('perth_2016_2021', PERTH_BASE+'csvs-archived-data-2016-2021/daily-silver-prices-01-01-2016-to-31-12-2021.csv',
         '.csv', perth_quotes),
        ('fed_usd_per_aud', FED_URL, '.txt', fed_exchange_rates),
        ('world_bank', WB_URL, '.xlsx', monthly_workbook),
    )
    READ_ERRORS = (OSError, ValueError, IndexError, KeyError, TypeError, csv.Error,
                   zipfile.BadZipFile, ET.ParseError, StopIteration)
    PARSERS = {key: parser for key, _, _, parser in SOURCES}
    PARSERS.update(input_csv=monthly_csv, input_xlsx=monthly_workbook)


    def digest(raw):
        return hashlib.sha256(raw).hexdigest()


    def atomic_write(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
                temp = Path(f.name)
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)


    def download(url):
        for attempt in range(3):
            try:
                req = Request(url, headers={'User-Agent': 'AcademicDailySilver/1.0', 'Accept': '*/*'})
                with urlopen(req, timeout=25) as response:
                    raw = response.read(12_000_001)
                if not 0 < len(raw) <= 12_000_000:
                    raise ValueError('Empty or oversized source')
                return raw
            except (URLError, TimeoutError, OSError) as exc:
                if isinstance(exc, HTTPError) and exc.code not in {408, 429, 500, 502, 503, 504}:
                    raise
                if attempt == 2:
                    raise
                time.sleep(1 + 2 * attempt)


    def cached(raw_dir, item):
        filename = item['file']
        if Path(filename).name != filename:
            raise ValueError('Invalid raw filename in verification report')
        raw = (raw_dir / filename).read_bytes()
        if digest(raw) != item['sha256']:
            raise ValueError(f'Checksum mismatch for {filename}')
        return raw


    def sources(out, monthly_input, offline):
        audit_file, raw_dir = out / AUDIT_NAME, out / 'raw'
        prior = json.loads(audit_file.read_text(encoding='utf-8')) if audit_file.is_file() else {}
        if offline:
            if not prior:
                raise ValueError(f'Offline replay requires a completed run with {AUDIT_NAME} and raw/ in {out}')
            data = {r['source_id']: PARSERS[r['source_id']](cached(raw_dir, r))
                    for r in prior['inputs'] if 'file' in r}
            return data, prior['inputs'], prior['csv_sha256']
        previous = {r['source_id']: r for r in prior.get('inputs', []) if 'file' in r}
        data, receipts = {}, []
        specs = list(SOURCES)
        if monthly_input is not None:
            monthly_input = monthly_input.expanduser().resolve()
            ext = monthly_input.suffix.lower()
            if ext not in {'.csv', '.xlsx'}:
                raise ValueError('--input accepts a monthly silver CSV or World Bank XLSX')
            key = 'input_' + ext[1:]
            specs.append((key, monthly_input.name, ext, PARSERS[key]))
        for key, locator, ext, parse in specs:
            local = key.startswith('input_')
            print(f'Reading {key}...', flush=True)
            note = {'source_id': key, 'location': locator}
            try:
                raw = monthly_input.read_bytes() if local else download(locator)
                parsed = parse(raw)
                if not parsed:
                    raise ValueError('No usable dated observations')
                checksum = digest(raw)
                filename = f'{key}_{checksum[:20]}{ext}'
                atomic_write(raw_dir / filename, raw)
                note.update(file=filename, sha256=checksum, origin='supplied' if local else 'download')
            except READ_ERRORS as exc:
                if local:
                    raise ValueError(f'Could not read supplied file {monthly_input}: {exc}') from exc
                note['download_error'] = f'{type(exc).__name__}: {exc}'
                old = previous.get(key)
                if not old or old.get('location') != locator:
                    note['origin'] = 'unavailable'
                    receipts.append(note)
                    print(f'  Unavailable: {key} ({exc})', file=sys.stderr)
                    continue
                parsed = parse(cached(raw_dir, old))
                note.update(file=old['file'], sha256=old['sha256'], origin='verified_cache')
            note.update(parsed_records=len(parsed), first_record=str(min(parsed)), last_record=str(max(parsed)))
            receipts.append(note)
            data[key] = parsed
        return data, receipts, None


    def combine(data, prefix):
        merged = {}
        for name, records in data.items():
            if name.startswith(prefix):
                for key, value in records.items():
                    add(merged, key, value)
        return merged


    def published_quote(day, archive, bank, mint):
        quotes = mint.get(day, {})
        if day in archive:
            definition = 'London silver fixing' if day.year < 2015 else 'Metals.dev daily close (publisher label)'
            return archive[day], ARCHIVE, definition
        if day in bank:
            return bank[day], BCRP, 'Handy & Harman silver quotation'
        if 'usd' in quotes:
            return quotes['usd'][0], PERTH, 'Perth Mint published average USD bid'
        return None


    def comparison(day, source, value, bank, mint, fx):
        peers = {}
        if source != BCRP and day in bank:
            peers[BCRP] = bank[day]
        quotes = mint.get(day, {})
        if source != PERTH:
            if 'usd' in quotes:
                peers[PERTH] = quotes['usd'][1]
            elif 'aud' in quotes and day in fx:
                peers[PERTH_FX] = quotes['aud'][1] * fx[day]
        if str(day) in PUBLISHED_FIX_CHECKS:
            peers[SD] = D(PUBLISHED_FIX_CHECKS[str(day)])
        gaps = {k: 100 * abs(p/value-1) for k, p in peers.items()}
        best = min(gaps.values()) if gaps else None
        if best is None:
            status = 'publisher_only'
        elif SD in peers and abs(peers[SD] - value) <= D('0.005'):
            status = 'matches_fix_to_published_cent'
        elif best == 0:
            status = 'exact_match'
        elif best <= 1:
            status = 'within_1pct'
        elif best <= 3:
            status = 'within_3pct'
        else:
            status = 'review_over_3pct'
        return peers, gaps, status


    def build_calendar(data, start=START, end=END):
        archive = data.get('archive', {})
        bank, mint = combine(data, 'bcrp_'), combine(data, 'perth_')
        fx = data.get('fed_usd_per_aud', {})
        statuses, providers, grades, peer_counts = Counter(), Counter(), Counter(), Counter()
        rows, alternatives, single, reviews = [], [], [], []
        seed = None
        for day in date_span(start-timedelta(days=14), start-ONE_DAY):
            if not closed_reason(day):
                quote = published_quote(day, archive, bank, mint)
                if quote is not None:
                    seed = day, quote
        previous = None
        if seed is not None:
            day, (price, source, definition) = seed
            peers, _, grade = comparison(day, source, price, bank, mint, fx)
            previous = day, price, source, definition, grade, '|'.join(peers) or 'none'
        for day in date_span(start, end):
            closed = closed_reason(day)
            if not closed:
                quote = published_quote(day, archive, bank, mint)
                if quote is None:
                    raise ValueError(f'No published same-date silver quote on open day {day}. Check source access and rerun.')
                price, source, definition = quote
                peers, gaps, grade = comparison(day, source, price, bank, mint, fx)
                previous = day, price, source, definition, grade, '|'.join(peers) or 'none'
                providers[source] += 1
                grades[grade] += 1
                peer_counts.update(peers.keys())
                if source != ARCHIVE:
                    alternatives.append({'date': str(day), 'source': source, 'value': str(price)})
                if not peers:
                    single.append(str(day))
                if grade == 'review_over_3pct' or any(pct > 10 for pct in gaps.values()):
                    reviews.append({'date': str(day), 'source': source, 'price': str(price),
                                    'comparison_prices': {k: str(v) for k, v in peers.items()},
                                    'absolute_difference_pct': {k: round(float(v), 4) for k, v in gaps.items()}})
            if previous is None:
                raise ValueError(f'No earlier published working-day quote to seed the calendar on {day}')
            observed, price, source, definition, grade, comparisons = previous
            age = (day-observed).days
            if closed and any(not closed_reason(d) for d in date_span(observed+ONE_DAY, day)):
                raise ValueError(f'Cannot carry across an unpriced working day before {day}')
            status = f'carried_{closed}' if closed else 'observed'
            rows.append((str(day), format(price, 'f'), status, str(observed), age, source, definition,
                         grade, comparisons))
            statuses[status] += 1
        if len(rows) != (end-start).days+1 or (not closed_reason(end) and rows[-1][3] != str(end)):
            raise ValueError('Incomplete calendar or missing last working-day observation')
        summary = {
            'calendar_days': len(rows), 'blank_silver_values': sum(not r[1] for r in rows),
            'row_status_counts': dict(statuses), 'observations_by_source': dict(providers),
            'cross_check_on_observed_days': dict(grades), 'other_source_coverage_on_observed_days': dict(peer_counts),
            'observations_with_other_quotes': sum(providers.values()) - len(single),
            'publisher_only_dates': single, 'same_day_substitutes': alternatives,
            'comparison_review': reviews, 'largest_carry_in_days': max(r[4] for r in rows),
            'first_row': dict(zip(FIELDS, rows[0])), 'last_row': dict(zip(FIELDS, rows[-1])),
        }
        final_day, final_price, final_source = previous[:3]
        final_peers, final_gaps, _ = comparison(final_day, final_source, final_price, bank, mint, fx)
        summary['last_observation_comparison'] = {
            'date': str(final_day), 'source': final_source, 'usd_per_troy_ounce': str(final_price),
            'other_prices_usd_per_troy_ounce': {k: str(v) for k, v in final_peers.items()},
            'absolute_difference_pct': {k: round(float(v), 4) for k, v in final_gaps.items()},
        }
        return rows, summary


    def check_months(rows, data):
        groups = defaultdict(list)
        for row in rows:
            if row[2] == 'observed':
                groups[row[0][:7]].append(D(row[1]))
        checks = {}
        for key in ('world_bank', 'input_csv', 'input_xlsx'):
            if key not in data:
                continue
            amounts, missing, details = [], [], []
            for month, prices in groups.items():
                reference = data[key].get(month)
                if reference is None:
                    missing.append(month)
                    continue
                average = sum(prices) / len(prices)
                deviation = 100*(average/reference-1)
                amounts.append(abs(deviation))
                details.append({'month': month, 'observations': len(prices), 'mean_daily_usd': round(float(average), 5),
                                'world_bank_usd': float(reference), 'difference_pct': round(float(deviation), 4)})
            if not details:
                raise ValueError(f'No overlapping monthly observations for {key}')
            checks[key] = {
                'months_compared': len(details), 'first_month': details[0]['month'], 'last_month': details[-1]['month'],
                'months_without_reference': missing, 'within_1pct': sum(v <= 1 for v in amounts),
                'median_absolute_difference_pct': round(float(statistics.median(amounts)), 4),
                'largest_absolute_difference': details[max(range(len(amounts)), key=amounts.__getitem__)],
                'monthly_results': details,
            }
        return checks


    def self_test():
        assert closed_reason(date(1990, 1, 1)) == 'london_bank_holiday'
        assert not closed_reason(date(1995, 5, 1)) and closed_reason(date(1995, 5, 8))
        assert closed_reason(date(2022, 9, 19)) and not closed_reason(END)
        dec29, jan2, jan3 = date(1989, 12, 29), date(1990, 1, 2), date(1990, 1, 3)
        sample = {'archive': {dec29: D('5'), jan2: D('5.21')}, 'bcrp_test': {jan3: D('5.16')}}
        rows, audit = build_calendar(sample, START, jan3)
        assert [r[1] for r in rows] == ['5', '5.21', '5.16']
        assert rows[0][3:5] == ('1989-12-29', 3) and len(audit['same_day_substitutes']) == 1
        monthly = check_months(rows, {'input_csv': {'1990-01': D('5.18')}})['input_csv']['monthly_results'][0]
        assert monthly['observations'] == 2 and monthly['mean_daily_usd'] == 5.185
        try:
            build_calendar(sample, START, date(1990, 1, 4))
        except ValueError as exc:
            assert 'open day' in str(exc)
        else:
            raise AssertionError('Missing working-day observation was silently filled')
        print('Self-test passed.')


    def main():
        parser = argparse.ArgumentParser(description='Build daily international silver prices, 1990-01-01 to 2026-11-30.')
        parser.add_argument('--out-dir', type=Path, default=OUT, help='Output directory for daily CSV, report and raw sources')
        parser.add_argument('--input', type=Path, help='Additional monthly World Bank silver CSV or XLSX for comparison')
        parser.add_argument('--offline', action='store_true', help='Replay the previous verified snapshot from this output directory')
        parser.add_argument('--self-test', action='store_true', help='Test calendar, date selection and missing-data handling locally')
        args = parser.parse_args()
        if args.self_test:
            self_test()
            return
        if args.offline and args.input:
            parser.error('--offline replays the exact inputs of the last run. Use --input on an online run.')
        out = args.out_dir.expanduser().resolve()
        data, receipts, expected = sources(out, args.input, args.offline)
        rows, report = build_calendar(data)
        buf = io.StringIO(newline='')
        writer = csv.writer(buf, lineterminator='\n')
        writer.writerow(FIELDS)
        writer.writerows(rows)
        payload = buf.getvalue().encode('utf-8')
        checksum = digest(payload)
        if args.offline and checksum != expected:
            raise ValueError('Offline CSV differs from the recorded checksum')
        report.update({
            'dataset_number': 4, 'dataset': 'dataset_04_worldbank_silver', 'indicator': PRICE,
            'from': str(START), 'through': str(END), 'unit': 'nominal US dollars per troy ounce',
            'calendar': 'England/Wales working dates; carry last observed quote on weekends and bank holidays.',
            'selection': 'GoldPrice.com London silver fixing before 2015 and publisher-labelled Metals.dev close thereafter. Same-day published substitutes in order: BCRP Handy & Harman, Perth Mint average USD bid.',
            'daily_check_method': 'Closest available relative difference to the selected quote on the observation date. Perth uses the midpoint of its published average USD bid and ask. Where unavailable, Perth AUD midpoint times same-date Fed USD/AUD is an approximate comparator only. Early SD Bullion references compare the London fix at the cent precision of its printed table. Different times and market conventions can produce genuine differences. A match compares data publications, not necessarily independent upstream markets.',
            'review_rule': 'List dates when the nearest comparator differs by more than 3% or any comparator by more than 10%. These flags retain the published primary price.',
            'monthly_check_method': 'Unweighted mean of observed London working-day quotes only, compared with the World Bank monthly average; signed % uses World Bank as denominator.',
            'world_bank_monthly_checks': check_months(rows, data),
            'historical_fix_checkpoints': {
                'method': 'Selected dated London fixings transcribed from SD Bullion annual tables. Prices are printed to the cent. These compare the same historical benchmark as the primary archive. Used exclusively for verification. The 1989 reference checks the first holiday carry.',
                'publications': ['https://sdbullion.com/silver-prices-'+y for y in sorted({day[:4] for day in PUBLISHED_FIX_CHECKS})],
                'printed_usd_per_troy_ounce': PUBLISHED_FIX_CHECKS,
            },
            'publication_pages': SOURCE_PAGES, 'inputs': receipts, 'csv_file': CSV_NAME, 'csv_sha256': checksum,
            'attribution': 'Silver history: GoldPrice.com (https://goldprice.com/silver-price-history), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Calendar rows, provenance, checks and any substitutes added.',
            'checked_utc': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        })
        atomic_write(out / CSV_NAME, payload)
        if not args.offline:
            atomic_write(out / AUDIT_NAME, (json.dumps(report, indent=2, ensure_ascii=False)+'\n').encode('utf-8'))
        print(f"{len(rows):,} calendar rows. {report['row_status_counts']}.")
        print(f"{END}: USD {rows[-1][1]} per troy ounce, {rows[-1][2]}, {rows[-1][5]}.")
        print('Same-date cross-checks on observed rows:', report['cross_check_on_observed_days'])
        print('CSV:', out / CSV_NAME)
        print('Verification:', out / AUDIT_NAME)


    def _entry():
        try:
            main()
        except READ_ERRORS + (RuntimeError,) as error:
            sys.exit(f'Silver download failed: {error}')

    return _entry


# ================================================================================================
# 05  India call money rate
#     original script: dataset_05_india_call_money_rate/05_download_india_call_money_rate_daily.py
# ================================================================================================
@indicator('05', 'India call money rate', 'dataset_05_india_call_money_rate', 'dataset_05_india_call_money_rate_daily/india_call_money_rate_daily.csv')
def dataset_05_india_call_money_rate(here):
    """DATASET 05 (v2) - India DAILY call money rate, 1990-04-01 to 2026-11-30, no gaps.

    WHY THIS REPLACES v1
        v1 used FRED IRSTCI01INM156N. Its values match RBI's *Bank Rate* (e.g. 12.00
        in Oct 1991 when the market call rate averaged 21.82), it is monthly only, and
        it stops in July 2026. v2 uses RBI's own market data instead.

    SOURCES (all official Reserve Bank of India, scraped from www.rbi.org.in)
        1. RBI daily press release "Money Market Operations as on <date>"
           (BS_ViewMMO.aspx). Overnight call money weighted average rate (WACR).
           RBI's archive of these releases starts in 2000.  -> source RBI_MMO_CALL
           Early releases (e.g. 2001) report call and notice money together.
                                                            -> source RBI_MMO_CALL_NOTICE
        2. RBI Handbook of Statistics on the Indian Economy (HSIE), table
           "Daily Weighted Average Call/Notice Money Rates" (HTML tables). Used to
           cross-check RBI_MMO and to fill any trading day that has no release.
                                                            -> source RBI_HSIE_DAILY_CALL_NOTICE
        3. HSIE Table 175 "Weighted Average Call Money Rates" (monthly, from April
           1990, PDF https://rbidocs.rbi.org.in/rdocs/Publications/PDFs/56495.pdf).
           Used only for days before the first daily release.
                                                            -> source RBI_HSIE_MONTHLY_CALL_NOTICE
        HSIE monthly HTML table (id=23999) is used to cross-check recent months.

    HOW EVERY DAY GETS A VALUE (no blanks, nothing invented)
        DAILY_OBSERVED   the rate RBI published for that day
        CARRIED_FORWARD  weekend / holiday / no-trade day: last published rate before
                         that day (never a later one, so no look-ahead)
        MONTHLY_AVERAGE  before daily data exists: RBI's official monthly average
        The column observed_on tells you which day (or month) the value comes from.
        RBI's WACR series starts in April 1990, so the file starts on 1990-04-01.

    OUTPUT (one folder, one file)
        dataset_05_india_call_money_rate_daily/india_call_money_rate_daily.csv
        columns: date, call_money_rate_pct, value_type, source, observed_on, source_ref
        Downloaded pages are cached in .rbi_cache/ beside this script, so a second
        run is fast and a stopped run resumes. Delete that folder to start fresh.

    RUN (Python 3.9+, standard library only)
        python 05_download_india_call_money_rate_daily.py --self-test
        python 05_download_india_call_money_rate_daily.py
        The first full run reads about 9,500 RBI pages (allow about an hour).
        For back-tests: RBI publishes day T's rate on the morning of T+1.
    """

    import argparse
    import csv
    import gzip
    import math
    import re
    import statistics
    import sys
    import threading
    import time
    from collections import Counter
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from datetime import date, datetime, timedelta
    from html.parser import HTMLParser
    from http.cookiejar import CookieJar
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlencode, urljoin
    from urllib.request import HTTPCookieProcessor, Request, build_opener

    BASE = "https://www.rbi.org.in/Scripts/"
    MMO_INDEX = BASE + "BS_ViewMMO.aspx"
    HSIE_VIEW = BASE + "PublicationsView.aspx?id={}"
    HSIE_DAILY_IDS = (17361, 19211, 20622, 22694, 23398, 24050)  # HSIE editions 2016-2026
    HSIE_MONTHLY_IDS = (23999,)                                   # monthly WACR 2020-21 onward
    FIRST_MMO_YEAR = 2000
    DEFAULT_START, DEFAULT_END = date(1990, 4, 1), date(2026, 11, 30)
    HERE = here
    OUT_DIR = HERE / "dataset_05_india_call_money_rate_daily"
    OUT_CSV = OUT_DIR / "india_call_money_rate_daily.csv"
    CACHE = HERE / ".rbi_cache"
    UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
          "Chrome/124.0 Safari/537.36 india-call-money-research/2.0")
    MONTHS = {m: i for i, m in enumerate(
        "january february march april may june july august september october november december".split(), 1)}

    # HSIE Table 175, "Weighted Average Call Money Rates", row "Average", Apr..Mar.
    # Typed from the RBI PDF above and checked against it twice (includes notice money).
    HSIE_MONTHLY_1990_2003 = {
        "1990-91": (15.95, 19.40, 13.53, 10.80, 12.46, 15.15, 25.16, 17.97, 13.64, 14.02, 13.78, 18.50),
        "1991-92": (21.18, 34.92, 24.77, 21.63, 13.70, 12.87, 21.82, 22.31, 12.66, 11.75, 9.41, 14.25),
        "1992-93": (26.57, 35.29, 15.82, 12.98, 10.76, 11.42, 11.79, 11.51, 11.23, 12.22, 12.39, 13.90),
        "1993-94": (13.43, 9.13, 8.01, 6.47, 5.71, 5.00, 5.66, 6.35, 5.36, 5.71, 5.20, 4.30),
        "1994-95": (4.90, 5.84, 6.70, 5.98, 5.75, 15.27, 7.89, 8.37, 9.71, 15.32, 13.27, 13.74),
        "1995-96": (10.91, 13.39, 14.43, 11.28, 10.11, 12.09, 20.70, 34.83, 16.77, 14.53, 17.05, 28.75),
        "1996-97": (11.38, 10.88, 10.87, 3.59, 6.07, 8.36, 9.58, 6.26, 8.07, 4.84, 5.08, 4.35),
        "1997-98": (1.22, 5.90, 5.16, 3.77, 5.86, 6.71, 6.25, 6.13, 8.21, 28.70, 9.70, 8.75),
        "1998-99": (6.73, 6.75, 6.42, 6.02, 7.59, 8.41, 8.42, 8.00, 8.33, 10.04, 8.86, 8.49),
        "1999-00": (8.02, 8.76, 8.10, 8.21, 9.38, 9.67, 10.95, 8.07, 7.74, 7.87, 10.31, 9.39),
        "2000-01": (6.79, 7.48, 11.08, 7.77, 13.06, 10.32, 9.07, 9.28, 8.76, 9.89, 8.51, 7.78),
        "2001-02": (7.49, 8.03, 7.24, 7.19, 6.94, 7.30, 7.40, 6.97, 7.08, 6.63, 6.73, 6.97),
        "2002-03": (6.58, 6.90, 6.04, 5.75, 5.72, 5.75, 5.73, 5.45, 5.58, 5.66, 5.71, 5.86),
    }
    HSIE_MONTHLY_SUM = 1648.13  # guards against accidental edits of the table above

    # Values read by hand on rbi.org.in. A parsed value that disagrees stops the run.
    MMO_ANCHORS = {date(2024, 12, 24): 6.71, date(2012, 11, 3): 7.78, date(2025, 3, 1): 5.91}
    HSIE_DAILY_ANCHORS = {date(2026, 2, 2): 5.20, date(2026, 2, 7): 4.55, date(2026, 6, 30): 5.43}
    HSIE_MONTHLY_ANCHORS = {(2020, 4): 4.16, (2025, 7): 5.38, (2025, 11): 5.41}


    class SourceBlocked(RuntimeError):
        pass


    # ----------------------------------------------------------------------------- HTML
    class Page(HTMLParser):
        """Plain text, links, form inputs and inline scripts of one HTML page."""
        BREAK = {"td", "th", "tr", "p", "div", "br", "li", "table", "h1", "h2", "h3", "span"}

        def __init__(self, html_text):
            super().__init__(convert_charrefs=True)
            self.parts, self.links, self.inputs, self.scripts = [], [], [], []
            self._skip, self._script, self._a = 0, None, None
            self.feed(html_text)
            text = " ".join(self.parts).replace("\xa0", " ").replace("|", " ")
            text = re.sub(r"[‒-―−]", "-", text)
            self.text = re.sub(r"\s+", " ", text)

        def handle_starttag(self, tag, attrs):
            a = {k: (v or "") for k, v in attrs}
            if tag in ("script", "style"):
                self._skip += 1
                self._script = [] if tag == "script" else None
            elif tag == "input":
                self.inputs.append(a)
            elif tag == "a":
                self._a = (a.get("href", ""), a.get("onclick", ""), [])
            if tag in self.BREAK:
                self.parts.append(" ")

        def handle_endtag(self, tag):
            if tag in ("script", "style"):
                self._skip = max(0, self._skip - 1)
                if self._script is not None:
                    self.scripts.append("".join(self._script))
                self._script = None
            elif tag == "a" and self._a:
                href, onclick, words = self._a
                self.links.append((href, onclick, re.sub(r"\s+", " ", " ".join(words)).strip()))
                self._a = None
            if tag in self.BREAK:
                self.parts.append(" ")

        def handle_data(self, data):
            if self._skip:
                if self._script is not None:
                    self._script.append(data)
                return
            self.parts.append(data)
            if self._a:
                self._a[2].append(data)


    def to_float(token):
        token = (token or "").replace(",", "").strip()
        if token in ("", "-", ".", "..", "NA"):
            return None
        value = float(token)
        return value if math.isfinite(value) else None


    def plausible(rate):
        return rate is not None and 0.0 < rate < 150.0


    def weighted(pairs):
        """Volume-weighted mean of (rate, volume); plain mean when volumes are unknown."""
        pairs = [(r, v) for r, v in pairs if plausible(r)]
        if not pairs:
            return None
        if all(v and v > 0 for _, v in pairs):
            return round(sum(r * v for r, v in pairs) / sum(v for _, v in pairs), 6)
        return round(sum(r for r, _ in pairs) / len(pairs), 6)


    # ------------------------------------------------------------------ parsers (pure)
    AS_ON = re.compile(r"Money Market Operations\s+as on\s+([A-Za-z]{3,9})\.?\s+(\d{1,2})\s*,?\s*(\d{4})", re.I)
    VOL = r"(\d[\d,]*(?:\.\d+)?|-)"
    RATE = r"(\d+(?:\.\d+)?|-)"
    MODERN_CALL = re.compile(r"\bCall Money[\s*@#^$]+" + VOL + r"\s+" + RATE + r"(?=\s)", re.I)
    MODERN_NOTICE = re.compile(r"\bNotice Money[\s*@#^$]+" + VOL + r"\s+" + RATE + r"(?=\s)", re.I)
    OLD_HEAD = re.compile(r"\b1\.?\s*(Call\s*(/\s*Notice)?\s*Money\s+Market)", re.I)
    OLD_END = re.compile(r"\b2\.?\s+(?:Notice|Term)\b", re.I)
    OLD_RATE = re.compile(r"Weighted\s+average\s+rates?\s+" + RATE + r"(?:\s+" + RATE + r")?", re.I)
    OLD_VOLS = re.compile(r"Borrowings\s+((?:\d[\d,]*(?:\.\d+)?\s+)+)Lendings\s+((?:\d[\d,]*(?:\.\d+)?\s+)+)", re.I)


    def parse_as_on(text):
        m = AS_ON.search(text)
        if not m:
            return None
        month = MONTHS.get(m.group(1).lower()) or next(
            (v for k, v in MONTHS.items() if k.startswith(m.group(1).lower()[:3])), None)
        try:
            return date(int(m.group(3)), month, int(m.group(2))) if month else None
        except ValueError:
            return None


    def parse_mmo(text):
        """Return {'date','rate','kind','call_notice'} from one MMO release text, or None."""
        as_on = parse_as_on(text)
        if as_on is None:
            return None
        call = MODERN_CALL.search(text)
        if call:
            c_vol, c_rate = to_float(call.group(1)), to_float(call.group(2))
            notice = MODERN_NOTICE.search(text)
            n_vol, n_rate = (to_float(notice.group(1)), to_float(notice.group(2))) if notice else (None, None)
            rate = c_rate if plausible(c_rate) and (c_vol is None or c_vol > 0) else None
            both = weighted([(c_rate, c_vol), (n_rate, n_vol)]) if (c_vol or n_vol) else None
            return {"date": as_on, "rate": rate, "kind": "RBI_MMO_CALL", "call_notice": both}
        head = OLD_HEAD.search(text)
        if head:
            end = OLD_END.search(text, head.end())
            window = text[head.end(): end.start() if end else head.end() + 3000]
            rates = OLD_RATE.search(window)
            if not rates:
                return {"date": as_on, "rate": None, "kind": "", "call_notice": None}
            r_borrow, r_lend = to_float(rates.group(1)), to_float(rates.group(2))
            vols = OLD_VOLS.search(window)
            v_borrow = to_float(vols.group(1).split()[-1]) if vols else None
            v_lend = to_float(vols.group(2).split()[-1]) if vols else None
            rate = weighted([(r_borrow, v_borrow), (r_lend, v_lend)])
            kind = "RBI_MMO_CALL_NOTICE" if head.group(2) else "RBI_MMO_CALL"
            return {"date": as_on, "rate": rate, "kind": kind, "call_notice": rate if head.group(2) else None}
        return {"date": as_on, "rate": None, "kind": "", "call_notice": None}


    HSIE_ROW = re.compile(
        r"(\d{2}-[A-Za-z]{3}-\d{2})\s+([\d,.]+)\s+([\d.]+\s*-\s*[\d.]+|-)\s+([\d.]+|-)\s+"
        r"([\d,.]+)\s+([\d.]+\s*-\s*[\d.]+|-)\s+([\d.]+|-)\s+([\d,.]+)")


    def parse_hsie_daily(text):
        """{date: call/notice weighted rate} from an HSIE daily call/notice table."""
        out = {}
        for m in HSIE_ROW.finditer(text):
            try:
                day = datetime.strptime(m.group(1).title(), "%d-%b-%y").date()
            except ValueError:
                continue
            rate = weighted([(to_float(m.group(4)), to_float(m.group(2))),
                             (to_float(m.group(7)), to_float(m.group(5)))])
            if plausible(rate):
                out[day] = rate
        return out


    def parse_hsie_monthly(text):
        """{(year, month): average} from an HSIE monthly WACR table (Apr..Mar rows)."""
        out = {}
        for m in re.finditer(r"\b(\d{4})-(\d{2})\s+High\b(.*?)\bAverage\s+((?:(?:[\d.]+|-)\s+){12})", text):
            fy = int(m.group(1))
            for i, token in enumerate(m.group(4).split()):
                value = to_float(token)
                if plausible(value):
                    out[(fy + (i >= 9), (i + 3) % 12 + 1)] = value
        return out


    def monthly_1990_2003():
        if abs(sum(sum(v) for v in HSIE_MONTHLY_1990_2003.values()) - HSIE_MONTHLY_SUM) > 1e-6:
            raise AssertionError("Embedded RBI monthly table was edited; checksum mismatch")
        out = {}
        for fy, values in HSIE_MONTHLY_1990_2003.items():
            start = int(fy[:4])
            for i, value in enumerate(values):
                out[(start + (i >= 9), (i + 3) % 12 + 1)] = value
        return out


    def discover_postback(html_text):
        """Learn how the RBI month links post back: field names, month values, submit button."""
        page = Page(html_text)
        calls = []
        for href, onclick, label in page.links:
            for js in (onclick, href):
                m = re.search(r"([A-Za-z_]\w*)\(\s*['\"]?(\d{4})['\"]?\s*,\s*['\"]?([^'\",)\s]+)['\"]?\s*\)", js)
                if m:
                    calls.append((m.group(1), m.group(3), label.lower()))
        func = Counter(c[0] for c in calls).most_common(1)[0][0] if calls else None
        month_value = {MONTHS[label]: arg for f, arg, label in calls if f == func and label in MONTHS}
        script = "\n".join(page.scripts)
        year_id, month_id, submit_id, event = "hdnYear", "hdnMonth", None, None
        body = re.search(r"function\s+%s\s*\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*\{(.*?)\}" % re.escape(func or "#"),
                         script, re.S)
        if body:
            p_year, p_month, code = body.groups()
            assign = re.findall(r"getElementById\(\s*['\"]([^'\"]+)['\"]\s*\)\.value\s*=\s*(\w+)", code)
            assign += re.findall(r"\$\(\s*['\"]#([^'\"]+)['\"]\s*\)\.val\(\s*(\w+)\s*\)", code)
            for element_id, param in assign:
                if param == p_year:
                    year_id = element_id
                elif param == p_month:
                    month_id = element_id
            click = re.search(r"(?:getElementById\(\s*['\"]|\$\(\s*['\"]#)([^'\"]+)['\"]\s*\)\.click\(", code)
            submit_id = click.group(1) if click else None
            post = re.search(r"__doPostBack\(\s*['\"]([^'\"]*)['\"]\s*,\s*['\"]([^'\"]*)['\"]", code)
            event = post.groups() if post else None
        by_id = {i.get("id") or i.get("name"): i for i in page.inputs}
        if not body:  # no JS found: fall back to hidden inputs whose names mention year / month
            hidden = [i.get("id") or i.get("name") for i in page.inputs if i.get("type", "").lower() == "hidden"]
            year_id = next((h for h in hidden if h and "year" in h.lower()), year_id)
            month_id = next((h for h in hidden if h and "month" in h.lower()), month_id)
        name = lambda element_id: (by_id.get(element_id) or {}).get("name") or element_id
        fields = {}
        for i in page.inputs:
            kind = i.get("type", "text").lower()
            if i.get("name") and kind in ("hidden", "text", ""):
                fields[i["name"]] = i.get("value", "")
        if submit_id and submit_id in by_id:
            fields[name(submit_id)] = by_id[submit_id].get("value", "")
        elif "btnSubmit" in by_id:
            fields[name("btnSubmit")] = by_id["btnSubmit"].get("value", "")
        if event:
            fields["__EVENTTARGET"], fields["__EVENTARGUMENT"] = event
        return {"fields": fields, "year": name(year_id), "month": name(month_id),
                "month_value": {m: month_value.get(m, str(m)) for m in range(1, 13)}}


    def parse_listing(html_text):
        """{as_on_date: url} for every MMO release linked on a listing page."""
        out = {}
        for href, _, label in Page(html_text).links:
            if "prid=" not in href.lower() or href.lower().endswith(".pdf"):
                continue
            day = parse_as_on(label)
            prid = int(re.search(r"prid=(\d+)", href, re.I).group(1))
            if day and (day not in out or prid > out[day][0]):
                out[day] = (prid, urljoin(MMO_INDEX, href))
        return {d: url for d, (_, url) in out.items()}


    # ---------------------------------------------------------------------- daily build
    def build_daily(start, end, observed, monthly):
        """observed: {date: (rate, source, ref)}. Returns rows with no gaps."""
        first_daily = min(observed) if observed else end + timedelta(days=1)
        before = [d for d in observed if d < start]
        last = (max(before),) + observed[max(before)] if before else None
        rows, day = [], start
        while day <= end:
            if day in observed:
                rate, source, ref = observed[day]
                last = (day, rate, source, ref)
                rows.append((day, rate, "DAILY_OBSERVED", source, day.isoformat(), ref))
            elif day < first_daily:
                if (day.year, day.month) not in monthly:
                    raise ValueError(f"No RBI monthly average for {day:%Y-%m}; cannot fill {day}")
                rows.append((day, monthly[(day.year, day.month)], "MONTHLY_AVERAGE",
                             "RBI_HSIE_MONTHLY_CALL_NOTICE", f"{day:%Y-%m}", "HSIE Table 175 / monthly WACR"))
            else:
                seen, rate, source, ref = last
                rows.append((day, rate, "CARRIED_FORWARD", source, seen.isoformat(), ref))
            day += timedelta(days=1)
        return rows


    def check_rows(rows, start, end):
        expected = (end - start).days + 1
        if len(rows) != expected:
            raise AssertionError(f"{len(rows)} rows, expected {expected}")
        for i, (day, rate, kind, source, seen, ref) in enumerate(rows):
            if day != start + timedelta(days=i):
                raise AssertionError(f"Calendar break at {day}")
            if not plausible(rate) or not (kind and source and seen and ref):
                raise AssertionError(f"Missing or implausible value on {day}: {rate!r}")


    # ------------------------------------------------------------------------- network
    class Fetcher:
        def __init__(self, refresh=False):
            self.refresh = refresh
            self.local = threading.local()
            CACHE.mkdir(exist_ok=True)

        def _opener(self):
            if not hasattr(self.local, "opener"):
                self.local.opener = build_opener(HTTPCookieProcessor(CookieJar()))
            return self.local.opener

        def get(self, url, data=None, cache_name=None):
            path = CACHE / cache_name if cache_name else None
            if path and path.exists() and not self.refresh:
                return gzip.decompress(path.read_bytes()).decode("utf-8")
            body = urlencode(data).encode() if data is not None else None
            headers = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                       "Accept-Language": "en-IN,en;q=0.9", "Referer": MMO_INDEX}
            if body:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            error = None
            for attempt in range(5):
                try:
                    with self._opener().open(Request(url, data=body, headers=headers), timeout=60) as r:
                        text = r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
                    if re.search(r"captcha|what code is in the image|access denied", text[:20000], re.I) \
                            and "Reserve Bank" not in text[:20000]:
                        raise SourceBlocked(f"RBI returned a bot-check page for {url}")
                    if path:
                        path.write_bytes(gzip.compress(text.encode("utf-8")))
                    return text
                except SourceBlocked:
                    raise
                except (HTTPError, URLError, OSError, TimeoutError) as exc:
                    error = exc
                    time.sleep(2 * (attempt + 1))
            raise RuntimeError(f"Could not read {url}: {error}")


    def list_mmo_releases(fetcher, start, end):
        first = max(start.year, FIRST_MMO_YEAR)
        last_month = date(end.year + (end.month == 12), end.month % 12 + 1, 1)  # catches the release for `end`
        today = date.today()
        index_html = fetcher.get(MMO_INDEX)
        form = discover_postback(index_html)
        print(f"  listing form: year field '{form['year']}', month field '{form['month']}'")
        probe = date(today.year, today.month, 1) - timedelta(days=1)
        names = list(MONTHS)
        for encoding in (form["month_value"], {k: f"{k:02d}" for k in range(1, 13)},
                         {k: names[k - 1].title() for k in range(1, 13)}):
            data = dict(form["fields"], **{form["year"]: str(probe.year), form["month"]: encoding[probe.month]})
            hits = [d for d in parse_listing(fetcher.get(MMO_INDEX, data=data)) if (d.year, d.month) == (probe.year, probe.month)
                    or d == date(probe.year, probe.month, 1) - timedelta(days=1)]
            if len(hits) >= 15:
                form["month_value"] = encoding
                break
        else:
            raise RuntimeError("Could not open RBI's month-wise release list (BS_ViewMMO.aspx). "
                               "The page layout may have changed; nothing was written.")
        releases, empty_months, y, m = {}, [], first, 1
        while date(y, m, 1) <= min(last_month, today):
            data = dict(form["fields"], **{form["year"]: str(y), form["month"]: form["month_value"][m]})
            cache = f"list_{y}_{m:02d}.html.gz" if date(y, m, 1) < date(today.year, today.month, 1) else None
            page_html = fetcher.get(MMO_INDEX, data=data, cache_name=cache)
            found = parse_listing(page_html)
            if cache is None and "__VIEWSTATE" in page_html:  # keep ASP.NET state fresh between posts
                form["fields"].update(discover_postback(page_html)["fields"])
            found = {d: u for d, u in found.items() if (d.year, d.month) in ((y, m), (y - (m == 1), (m - 2) % 12 + 1))}
            if not found:
                empty_months.append(f"{y}-{m:02d}")
            releases.update(found)
            if len(empty_months) >= 6 and not releases:
                raise RuntimeError("RBI listing returned no releases for 6 months: the page layout changed")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        return {d: u for d, u in releases.items() if start <= d <= end}, empty_months


    def fetch_mmo(fetcher, releases, workers):
        observed, failed, call_notice = {}, [], {}

        def one(item):
            day, url = item
            prid = re.search(r"prid=(\d+)", url, re.I).group(1)
            return day, prid, parse_mmo(Page(fetcher.get(url, cache_name=f"mmo_{prid}.html.gz")).text)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(one, item) for item in sorted(releases.items())]
            for n, future in enumerate(as_completed(futures), 1):
                try:
                    day, prid, parsed = future.result()
                except SourceBlocked:
                    pool.shutdown(cancel_futures=True)
                    raise
                except Exception as exc:  # one bad page must not stop the run
                    failed.append(str(exc)[:120])
                    continue
                if parsed is None or parsed["date"] != day:
                    failed.append(f"prid={prid}: date not readable")
                elif parsed["rate"] is not None:
                    observed[day] = (parsed["rate"], parsed["kind"], f"MMO prid={prid}")
                if parsed and parsed.get("call_notice"):
                    call_notice[day] = parsed["call_notice"]
                if n % 500 == 0 or n == len(futures):
                    print(f"  releases read: {n}/{len(futures)}", flush=True)
        if len(failed) > 0.2 * max(1, len(releases)):
            raise RuntimeError(f"{len(failed)} of {len(releases)} RBI releases failed; stopping. e.g. {failed[:3]}")
        return observed, call_notice, failed


    def fetch_hsie(fetcher):
        daily, monthly = {}, {}
        for table_id in HSIE_DAILY_IDS:
            try:
                daily.update(parse_hsie_daily(Page(fetcher.get(HSIE_VIEW.format(table_id),
                                                               cache_name=f"hsie_{table_id}.html.gz")).text))
            except SourceBlocked:
                raise
            except Exception as exc:
                print(f"  note: HSIE table id={table_id} not read ({exc})")
        for table_id in HSIE_MONTHLY_IDS:
            try:
                monthly.update(parse_hsie_monthly(Page(fetcher.get(HSIE_VIEW.format(table_id),
                                                                   cache_name=f"hsie_{table_id}.html.gz")).text))
            except SourceBlocked:
                raise
            except Exception as exc:
                print(f"  note: HSIE monthly table id={table_id} not read ({exc})")
        return daily, monthly


    # ---------------------------------------------------------------------------- main
    def run(start, end, workers, refresh):
        fetcher = Fetcher(refresh)
        monthly = monthly_1990_2003()
        print("1/4 Listing RBI 'Money Market Operations' releases ...")
        releases, empty = list_mmo_releases(fetcher, start, end)
        print(f"  {len(releases)} daily releases found ({releases and min(releases)} to {releases and max(releases)})")
        print("2/4 Reading releases ...")
        mmo, call_notice, failed = fetch_mmo(fetcher, releases, workers)
        print("3/4 Reading RBI Handbook tables (cross-check and gap fill) ...")
        hsie_daily, hsie_monthly = fetch_hsie(fetcher)

        for day, value in MMO_ANCHORS.items():
            if start <= day <= end and day in mmo and abs(mmo[day][0] - value) > 0.005:
                raise AssertionError(f"Parser check failed: {day} read {mmo[day][0]}, RBI shows {value}")
        for day, value in HSIE_DAILY_ANCHORS.items():
            if day in hsie_daily and abs(hsie_daily[day] - value) > 0.005:
                raise AssertionError(f"HSIE check failed: {day} read {hsie_daily[day]}, RBI shows {value}")
        for key, value in HSIE_MONTHLY_ANCHORS.items():
            if key in hsie_monthly and abs(hsie_monthly[key] - value) > 0.005:
                raise AssertionError(f"HSIE monthly check failed: {key} read {hsie_monthly[key]}, RBI shows {value}")

        observed = dict(mmo)
        gap_fill = 0
        first_mmo = min(mmo) if mmo else end
        for day, rate in hsie_daily.items():
            if start <= day <= end and day not in observed and day >= first_mmo:
                observed[day] = (rate, "RBI_HSIE_DAILY_CALL_NOTICE", "HSIE daily call/notice table")
                gap_fill += 1

        print("4/4 Building the gap-free daily file ...")
        rows = build_daily(start, end, observed, monthly)
        check_rows(rows, start, end)

        # cross-checks (reported, not used to change data)
        pairs = [(call_notice[d], r) for d, r in hsie_daily.items() if d in call_notice]
        obs_by_month = {}
        for day, rate, kind, *_ in rows:
            if kind == "DAILY_OBSERVED":
                obs_by_month.setdefault((day.year, day.month), []).append(rate)
        reference = {**monthly, **hsie_monthly}
        month_diffs = [abs(statistics.mean(v) - reference[k]) for k, v in obs_by_month.items()
                       if k in reference and len(v) >= 10]
        streak, longest, longest_end = 0, 0, None
        for day, _, kind, *_ in rows:
            streak = streak + 1 if kind == "CARRIED_FORWARD" else 0
            if streak > longest:
                longest, longest_end = streak, day

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        temp = CACHE / "output.tmp"
        with temp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["date", "call_money_rate_pct", "value_type", "source", "observed_on", "source_ref"])
            for day, rate, kind, source, seen, ref in rows:
                writer.writerow([day.isoformat(), f"{rate:.4f}".rstrip("0").rstrip("."), kind, source, seen, ref])
        temp.replace(OUT_CSV)

        counts = Counter(r[2] for r in rows)
        print("\nDONE - every day from", start, "to", end, "has a value (", len(rows), "rows )")
        for kind in ("DAILY_OBSERVED", "CARRIED_FORWARD", "MONTHLY_AVERAGE"):
            print(f"  {kind:<16} {counts.get(kind, 0):>6}")
        print(f"  RBI releases parsed: {len(mmo)} with a call rate; unreadable: {len(failed)}; "
              f"HSIE gap-fills: {gap_fill}; listing months with no release: {len(empty)}")
        print(f"  Longest carried-forward run: {longest} days (ending {longest_end})")
        if pairs:
            close = sum(abs(a - b) <= 0.05 for a, b in pairs) / len(pairs)
            print(f"  Cross-check vs RBI Handbook daily table: {len(pairs)} days, {close:.0%} within 0.05 pp")
        if month_diffs:
            print(f"  Cross-check vs RBI monthly averages: {len(month_diffs)} months, "
                  f"median gap {statistics.median(month_diffs):.2f} pp, largest {max(month_diffs):.2f} pp")
        print("  Saved:", OUT_CSV)


    def self_test():
        modern = ("<h2>Money Market Operations as on December 07, 2026</h2><table>"
                  "<tr><td>A. Overnight Segment (I+II+III+IV)</td><td>8,04,312.44</td><td>5.99</td><td>1.00-6.50</td></tr>"
                  "<tr><td>I. Call Money</td><td>17,113.25</td><td>6.06</td><td>4.30-6.20</td></tr>"
                  "<tr><td>II. Triparty Repo</td><td>5,83,471.90</td><td>5.97</td><td>5.00-6.25</td></tr>"
                  "<tr><td>I. Notice Money<b>**</b></td><td>543.30</td><td>5.83</td><td>5.60-6.13</td></tr></table>")
        got = parse_mmo(Page(modern).text)
        assert got["date"] == date(2026, 12, 7) and got["rate"] == 6.06 and got["kind"] == "RBI_MMO_CALL"
        assert abs(got["call_notice"] - (17113.25 * 6.06 + 543.30 * 5.83) / 17656.55) < 1e-6
        y2012 = ("Money Market Operations as on November 3, 2012 <table><tr><td>I.<br>Call Money</td><td></td>"
                 "<td>813.78</td><td>7.78</td><td>7.00 - 8.00</td></tr><tr><td>II.<br>CBLO</td><td>2,620.80</td>"
                 "<td>7.93</td></tr></table>")
        assert parse_mmo(Page(y2012).text)["rate"] == 7.78
        sunday = "Money Market Operations as on November 29, 2026 <td>I. Call Money</td><td>0.00</td><td>-</td><td>-</td>"
        assert parse_mmo(Page(sunday).text)["rate"] is None
        y2005 = ("Money Market Operations as on December 9, 2005 1. Call Money Market (i) Volumes Banks Primary "
                 "Dealers Total Borrowings 495.62 0.00 495.62 Lendings 495.62 0.00 495.62 (ii) Rates "
                 "(a) Weighted average rate 5.33 5.33 (b) Range of rates 5.09 &ndash; 5.40 5.09 &ndash; 5.40 "
                 "2. Notice Money Market (a) Weighted average rate 5.36 5.36")
        got = parse_mmo(Page(y2005).text)
        assert got["rate"] == 5.33 and got["kind"] == "RBI_MMO_CALL"
        y2001 = ("Money Market Operations as on February 22, 2001 1. Call/Notice Money Market* (i) Volumes Banks "
                 "Primary Dealers Non-Bank Institutions Total Borrowings 13628 8764 0 22392 Lendings 9476 1978 "
                 "3896 15350 (ii) Interest Rates Borrowings Lendings (a) Weighted average rate 8.07 8.13 "
                 "(b) Range of rates 7.40-8.60 7.50-8.60 2 Term Money Market* 1893")
        got = parse_mmo(Page(y2001).text)
        assert got["kind"] == "RBI_MMO_CALL_NOTICE" and abs(got["rate"] - (22392 * 8.07 + 15350 * 8.13) / 37742) < 1e-6
        hsie = ("2025-26 2026-27 02-Feb-26 14388 4.25-5.30 5.20 14388 4.25-5.30 5.20 28776 04-May-26 15094 "
                "4.50-5.25 5.17 15094 4.50-5.25 5.17 30189 26-Feb-16 179.40 5.60-7.00 6.62 179.40 5.60-7.00 6.62 358.80")
        assert parse_hsie_daily(hsie) == {date(2026, 2, 2): 5.20, date(2026, 5, 4): 5.17, date(2016, 2, 26): 6.62}
        month_text = ("2025-26 High 6.40 6.16 6.65 5.85 6.00 5.95 6.10 5.75 6.00 5.80 5.78 7.50 7.50 Low 4.95 4.85 "
                      "4.35 4.50 4.00 4.75 4.40 4.50 4.50 4.30 4.10 4.00 4.00 Average 5.94 5.82 5.38 5.38 5.44 5.46 "
                      "5.48 5.41 5.35 5.37 5.07 5.25 5.45 2026-27 High 5.50 5.95 5.94 - - - - - - - - - - Low 3.00 "
                      "4.20 4.00 - - - - - - - - - - Average 5.13 5.25 5.32 - - - - - - - - - - Note")
        parsed = parse_hsie_monthly(month_text)
        assert parsed[(2025, 7)] == 5.38 and parsed[(2026, 3)] == 5.25 and parsed[(2026, 6)] == 5.32
        assert (2026, 7) not in parsed and len(parsed) == 15
        listing = ("<input type='hidden' name='__VIEWSTATE' id='__VIEWSTATE' value='abc'>"
                   "<input type='hidden' name='hdnYear' id='hdnYear'><input type='hidden' name='hdnMonth' id='hdnMonth'>"
                   "<input type='submit' name='btnSubmit' id='btnSubmit' value=''>"
                   "<input type='submit' name='UsrFontCntr$btn' value='Search'>"
                   "<script>function GetYearMonth(yr, mn) { document.getElementById('hdnYear').value = yr;"
                   " document.getElementById('hdnMonth').value = mn; document.getElementById('btnSubmit').click(); }</script>"
                   "<a href='#' onclick=\"GetYearMonth('2026','0')\">All Months</a>"
                   "<a href='#' onclick=\"GetYearMonth('2026','11')\">November</a>"
                   "<a href='BS_ViewMMO.aspx?prid=64067'>Money Market Operations as on November 29, 2026</a>"
                   "<a href='https://rbidocs.rbi.org.in/x.PDF'>Money Market Operations as on November 29, 2026</a>"
                   "<a href='BS_ViewMMO.aspx?prid=64060'>Money Market Operations as on November 29, 2026</a>")
        form = discover_postback(listing)
        assert form["year"] == "hdnYear" and form["month"] == "hdnMonth" and form["month_value"][11] == "11"
        assert "btnSubmit" in form["fields"] and "UsrFontCntr$btn" not in form["fields"]
        assert parse_listing(listing) == {date(2026, 11, 29): MMO_INDEX.replace("BS_ViewMMO.aspx", "BS_ViewMMO.aspx?prid=64067")}
        monthly = monthly_1990_2003()
        assert len(monthly) == 156 and monthly[(1990, 4)] == 15.95 and monthly[(2003, 3)] == 5.86
        observed = {date(2000, 6, 5): (8.0, "RBI_MMO_CALL", "t1"), date(2000, 6, 7): (9.0, "RBI_MMO_CALL", "t2")}
        rows = build_daily(date(2000, 5, 30), date(2000, 6, 9), observed, monthly)
        check_rows(rows, date(2000, 5, 30), date(2000, 6, 9))
        kinds = [r[2][0] for r in rows]
        assert "".join(kinds) == "MMMMMMDCDCC", kinds
        assert rows[0][1] == 7.48 and rows[3][1] == 11.08 and rows[-1][1] == 9.0 and rows[-1][4] == "2000-06-07"
        print("SELF-TEST PASS: 4 RBI release formats (2001, 2005, 2012, 2026), Handbook daily and monthly tables,")
        print("listing form discovery, embedded 1990-2003 monthly table, gap-free calendar logic.")
        print("No network used; nothing written to the output folder.")


    def main():
        cli = argparse.ArgumentParser(description="India DAILY call money rate from RBI sources")
        cli.add_argument("--self-test", action="store_true", help="offline tests only")
        cli.add_argument("--start", default=DEFAULT_START.isoformat())
        cli.add_argument("--end", default=DEFAULT_END.isoformat())
        cli.add_argument("--workers", type=int, default=4, help="parallel downloads (be polite: 2-6)")
        cli.add_argument("--refresh", action="store_true", help="ignore the .rbi_cache folder")
        args = cli.parse_args()
        if args.self_test:
            self_test()
            return
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        if start < DEFAULT_START:
            raise ValueError("RBI's weighted average call rate series starts in April 1990; use --start 1990-04-01 or later")
        if end < start:
            raise ValueError("--end is before --start")
        run(start, end, max(1, min(args.workers, 8)), args.refresh)


    def _entry():
        try:
            main()
        except SourceBlocked as exc:
            print(f"STOPPED: {exc}. Open www.rbi.org.in in a browser once, wait a few minutes, "
                  "then rerun with --workers 2 (cached pages are kept).", file=sys.stderr)
            sys.exit(2)
        except (ValueError, RuntimeError, AssertionError, OSError) as exc:
            print("FAILED:", exc, file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 06  US effective fed funds rate
#     original script: dataset_06_us_fed_funds/06_download_us_fed_funds_daily.py
# ================================================================================================
@indicator('06', 'US effective fed funds rate', 'dataset_06_us_fed_funds', 'dataset_06_us_fed_funds_daily/us_fed_funds_effective_rate_daily.csv')
def dataset_06_us_fed_funds(here):
    """DATASET 06 (v2.1) - US Effective Federal Funds Rate (EFFR), DAILY, 1990-01-01 to 2026-11-30.

    WHAT CHANGED FROM v1
        v1 used FRED FEDFUNDS, a correct but MONTHLY average. v2 builds the DAILY series
        from the official publishers and checks every day against the others.

    SOURCES (all official, all the same H.15 / NY Fed rate)
        NYFED_EFFR      New York Fed (administrator and publisher of the EFFR), Markets
                        Data API, business days from 2000-07-03. Reference for checks.
        FRED_RIFSPFFNB  FRED copy of Board H.15 series RIFSPFF_N.B, business days, 1954+.
        FRB_H15         Federal Reserve Board Data Download Program, the same series
                        (csv, or the full H.15 xml package if the csv fails).
        FRED_DFF        FRED seven-day H.15 series: checks every calendar day.
        FRED_FEDFUNDS   FRED monthly average: checks every month of the result.
        Optional: FRED API (set FRED_API_KEY) and files saved by hand (--input-dir).
        Every source is accepted only if it matches the NY Fed on 95%+ of shared days.

    HOW EVERY DAY GETS A VALUE (no blanks, nothing invented)
        DAILY_OBSERVED   rate published for that business day
        CARRIED_FORWARD  weekend or US holiday: rate of the last business day before it.
                         This is the Fed's own rule (H.15 monthly averages "include each
                         calendar day"); it never uses a later value (no look-ahead).
        observed_on      the business day the value comes from
        confirmed_by     every source showing the same value for that calendar day

    OUTPUT (one folder, one file)
        dataset_06_us_fed_funds_daily/us_fed_funds_effective_rate_daily.csv

    RUN (Python 3.9+, standard library only)
        python 06_download_us_fed_funds_daily.py --self-test
        python 06_download_us_fed_funds_daily.py
        Backup if a site blocks scripts: open https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFF
        in a browser (it saves DFF.csv), put it in a folder, then run
            python 06_download_us_fed_funds_daily.py --input-dir <that folder>
        Downloads still run; the saved files are added to them.

    BACKTESTS
        The NY Fed publishes day T's EFFR at about 9:00 ET on T+1: lag one day.
        From 1 March 2016 the EFFR is a volume-weighted median of FR 2420 trades;
        before that it was a volume-weighted mean of brokered trades.
    """

    import argparse
    import csv
    import gzip
    import io
    import json
    import math
    import os
    import re
    import statistics
    import sys
    import time
    import zipfile
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    NYFED_FIRST = date(2000, 7, 3)
    NYFED_URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate={}&endDate={}"
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"        # same request as v1 (worked)
    FRED_API = ("https://api.stlouisfed.org/fred/series/observations?series_id={}&api_key={}"
                "&file_type=json&observation_start=1954-07-01")
    DDP_CSV = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=646250c87b1afd04cc6774796fc0cec8"
               "&lastobs=&from=&to=&filetype=csv&label=include&layout=seriescolumn")   # checked: H15/H15/RIFSPFF_N.B
    DDP_XML = "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&filetype=zip"
    BUSINESS = ("NYFED_EFFR", "FRED_RIFSPFFNB", "FRB_H15")   # priority for a business day
    AGENTS = ("AcademicResearchCollector/1.0 (FRED historical CSV)",                 # what v1 used
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
              None)                                                                  # Python default
    HERE = here
    OUT_DIR = HERE / "dataset_06_us_fed_funds_daily"
    OUT_CSV = OUT_DIR / "us_fed_funds_effective_rate_daily.csv"
    TOL = 0.005

    # Read by hand from the NY Fed API (Dec 2026). A parsed value that disagrees stops the run.
    ANCHORS = {date(2026, 11, 30): 3.89, date(2026, 11, 27): 3.88, date(2026, 11, 25): 3.88}
    # FRED FEDFUNDS monthly values from the v1 download; the daily file must average to them.
    MONTHLY_ANCHORS = {(1990, 1): 8.23, (2008, 12): 0.16, (2020, 4): 0.05, (2026, 8): 3.63, (2026, 9): 3.75}


    # ------------------------------------------------------------------ decoding/parsing
    def to_text(raw):
        """bytes -> text for csv/json/xml, whatever wrapping the server used."""
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        if raw[:4] == b"PK\x03\x04":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                names = sorted(archive.namelist(), key=lambda n: (not n.lower().endswith(".xml"), n))
                raw = archive.read(next(n for n in names if "h15" in n.lower() or n.lower().endswith(".xml")))
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or raw[1:2] == b"\x00":
            return raw.decode("utf-16")
        return raw.decode("utf-8-sig", "replace")


    def _rate(token):
        token = (token or "").strip().strip('"')
        if token.upper() in ("", ".", "ND", "NA", "N.A.", "NAN", "-9999", "-9999.0"):
            return None
        value = float(token)
        if not math.isfinite(value) or not (-1.0 < value < 30.0):
            raise ValueError(f"implausible federal funds rate {value}")
        return value


    def _check_not_page(text, name):
        if re.search(r"<\s*(html|!doctype)|access denied|captcha", text[:3000], re.I):
            raise ValueError(f"{name} sent a web page, not data: {text[:120]!r}")


    def parse_nyfed(text):
        _check_not_page(text, "NY Fed")
        out = {}
        for item in json.loads(text).get("refRates", []):
            if str(item.get("type", "EFFR")).upper() == "EFFR":
                value = _rate(str(item.get("percentRate", "")))
                if value is not None:
                    out[date.fromisoformat(item["effectiveDate"][:10])] = value
        return out


    def parse_dated_rows(text, name):
        """Any csv with YYYY-MM-DD in column 1 and the rate in column 2 (FRED, Board DDP)."""
        _check_not_page(text, name)
        out = {}
        for row in csv.reader(io.StringIO(text)):
            if len(row) >= 2 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", row[0].strip()):
                value = _rate(row[1])
                if value is not None:
                    out[date.fromisoformat(row[0].strip())] = value
        if not out:
            raise ValueError(f"{name}: no dated values found; file starts {text[:120]!r}")
        return out


    def fred_series_id(text):
        first = text.lstrip().splitlines()[0] if text.strip() else ""
        parts = [p.strip().strip('"').upper() for p in first.split(",")]
        return parts[1] if len(parts) >= 2 and parts[0] in ("DATE", "OBSERVATION_DATE") else None


    def parse_fred(text, series):
        sid = fred_series_id(text)
        if sid != series:
            _check_not_page(text, "FRED")
            raise ValueError(f"FRED sent {sid or 'an unknown file'}, expected {series}: {text[:120]!r}")
        return parse_dated_rows(text, "FRED " + series)


    def parse_fred_api(text):
        _check_not_page(text, "FRED API")
        return {date.fromisoformat(o["date"]): v for o in json.loads(text).get("observations", [])
                if (v := _rate(o.get("value"))) is not None}


    def parse_frb_xml(text, series="RIFSPFF_N.B"):
        block = re.search(r"<[\w:]*Series\b[^>]*SERIES_NAME=\"%s\"[^>]*>(.*?)</[\w:]*Series>" % re.escape(series),
                          text, re.S)
        if not block:
            raise ValueError(f"H.15 xml has no series {series}")
        out = {}
        for attrs in re.findall(r"<[\w:]*Obs\b([^>]*)>", block.group(1)):
            a = dict(re.findall(r"(\w+)=\"([^\"]*)\"", attrs))
            if a.get("OBS_STATUS", "A") in ("ND", "NA") or "TIME_PERIOD" not in a:
                continue
            value = _rate(a.get("OBS_VALUE"))
            if value is not None:
                out[date.fromisoformat(a["TIME_PERIOD"][:10])] = value
        return out


    def recognise(path):
        """A file saved by hand: return (source_name, data)."""
        text = to_text(path.read_bytes())
        if text.lstrip().startswith("{"):
            return "NYFED_EFFR", parse_nyfed(text)
        if "SERIES_NAME=" in text[:200000]:
            return "FRB_H15", parse_frb_xml(text)
        sid = fred_series_id(text)
        names = {"DFF": "FRED_DFF", "RIFSPFFNB": "FRED_RIFSPFFNB", "EFFR": "NYFED_EFFR", "FEDFUNDS": "FRED_FEDFUNDS"}
        if sid in names:
            data = parse_dated_rows(text, path.name)
            return names[sid], ({(d.year, d.month): v for d, v in data.items()} if sid == "FEDFUNDS" else data)
        if "RIFSPFF_N.B" in text[:3000]:
            return "FRB_H15", parse_dated_rows(text, path.name)
        raise ValueError(f"{path.name}: not a file this script knows")


    # ---------------------------------------------------------------------- checks/build
    def agreement(a, b):
        common = [d for d in a if d in b]
        return len(common), [d for d in common if abs(a[d] - b[d]) > TOL]


    def authenticate(sources, notes):
        """Keep a source only if it matches the NY Fed on shared days."""
        ref = sources.get("NYFED_EFFR")
        for name in [n for n in sources if n not in ("NYFED_EFFR", "FRED_FEDFUNDS")]:
            if not ref:
                break
            n, bad = agreement(ref, sources[name])
            if n < 200 or len(bad) > 0.05 * n:
                notes.append(f"{name} set aside: matches NY Fed on {n - len(bad)} of {n} shared days")
                del sources[name]
            else:
                notes.append(f"{name} vs NY Fed: {n - len(bad)} of {n} shared days identical")
        for day, value in ANCHORS.items():
            for name in ("NYFED_EFFR",) + BUSINESS[1:] + ("FRED_DFF",):
                got = sources.get(name, {}).get(day)
                if got is not None and abs(got - value) > TOL:
                    raise AssertionError(f"{name} shows {got} on {day}; NY Fed published {value}")


    def build_daily(start, end, sources):
        business = {}
        for name in reversed(BUSINESS):                       # later = higher priority
            for day, value in sources.get(name, {}).items():
                business[day] = (value, name)
        before = [d for d in business if d < start]
        if not before:
            raise ValueError(f"No business-day rate before {start}; cannot fill the first days")
        last, rows, day = max(before), [], start
        while day <= end:
            observed = day in business
            if observed:
                last = day
            value, source = business[last]
            confirmed = [n for n in BUSINESS + ("FRED_DFF",)
                         if day in sources.get(n, {}) and abs(sources[n][day] - value) <= TOL]
            rows.append((day, value, "DAILY_OBSERVED" if observed else "CARRIED_FORWARD", source,
                         last.isoformat(), "|".join(confirmed) or "carried_from_" + source))
            day += timedelta(days=1)
        return rows


    def coverage_problem(sources, start, end):
        days = sorted({d for n in BUSINESS for d in sources.get(n, {}) if start - timedelta(days=7) <= d <= end})
        if not days or days[0] > start + timedelta(days=7) or days[-1] < end - timedelta(days=7):
            return f"business-day data cover only {days[0] if days else '-'} to {days[-1] if days else '-'}"
        holes = [(a, b) for a, b in zip(days, days[1:]) if (b - a).days > 5]
        return f"business-day data have holes, e.g. {holes[:2]}" if holes else None


    def check_rows(rows, start, end):
        if len(rows) != (end - start).days + 1:
            raise AssertionError("Row count does not match the calendar")
        for i, row in enumerate(rows):
            if row[0] != start + timedelta(days=i) or row[1] is None or not all(row[2:]):
                raise AssertionError(f"Missing value on {row[0]}")


    def monthly_gaps(rows, monthly):
        by_month = {}
        for day, value, *_ in rows:
            by_month.setdefault((day.year, day.month), []).append(value)
        full = lambda y, m: (date(y + (m == 12), m % 12 + 1, 1) - date(y, m, 1)).days
        return {k: abs(statistics.mean(v) - monthly[k]) for k, v in by_month.items()
                if k in monthly and len(v) == full(*k)}


    # ------------------------------------------------------------------------- network
    def fetch(url, tries=3):
        """Try each user-agent; return text. Errors say exactly what the server did."""
        problems = []
        for agent in AGENTS:
            for attempt in range(tries):
                headers = {"Accept": "text/csv,application/json,application/xml,text/plain;q=0.9,*/*;q=0.1"}
                if agent:
                    headers["User-Agent"] = agent
                try:
                    with urlopen(Request(url, headers=headers), timeout=120) as response:
                        text = to_text(response.read())
                    _check_not_page(text, url.split("/")[2])
                    return text
                except HTTPError as exc:
                    problems.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 429):
                        time.sleep(3)
                        break                                   # next user-agent
                except ValueError as exc:                       # a block page
                    problems.append(str(exc)[:160])
                    break
                except (URLError, OSError, TimeoutError) as exc:
                    problems.append(type(exc).__name__ + ": " + str(exc)[:100])
                time.sleep(3 * (attempt + 1))
        raise RuntimeError(f"{url.split('?')[0]} -> " + "; ".join(dict.fromkeys(problems)))


    def download_all(first, end):
        sources, failed = {}, []

        def attempt(name, job):
            try:
                data = job()
                if not data:
                    raise ValueError("no values")
                sources[name] = data
                print(f"  {name:<15} {len(data):>6} values  OK")
            except Exception as exc:  # each source is optional; coverage is checked afterwards
                failed.append(name)
                print(f"  {name:<15} failed: {exc}")

        def nyfed():
            out = {}
            for year in range(max(first.year, NYFED_FIRST.year), end.year + 1):
                lo, hi = max(date(year, 1, 1), first), min(date(year, 12, 31), end)
                out.update(parse_nyfed(fetch(NYFED_URL.format(lo, hi))))
            return out

        attempt("NYFED_EFFR", nyfed)
        attempt("FRED_RIFSPFFNB", lambda: parse_fred(fetch(FRED_URL.format("RIFSPFFNB")), "RIFSPFFNB"))
        attempt("FRED_DFF", lambda: parse_fred(fetch(FRED_URL.format("DFF")), "DFF"))
        attempt("FRED_FEDFUNDS", lambda: {(d.year, d.month): v for d, v in
                                          parse_fred(fetch(FRED_URL.format("FEDFUNDS")), "FEDFUNDS").items()})
        attempt("FRB_H15", lambda: parse_dated_rows(fetch(DDP_CSV), "Board DDP csv"))
        if "FRB_H15" not in sources and "FRED_RIFSPFFNB" not in sources:
            print("  trying the full H.15 xml package from the Board ...")
            attempt("FRB_H15", lambda: parse_frb_xml(fetch(DDP_XML)))
        key = os.environ.get("FRED_API_KEY", "").strip()
        if key and "FRED_RIFSPFFNB" not in sources:
            attempt("FRED_RIFSPFFNB", lambda: parse_fred_api(fetch(FRED_API.format("RIFSPFFNB", key))))
        return sources, [n for n in dict.fromkeys(failed) if n not in sources]


    # ---------------------------------------------------------------------------- main
    MANUAL_HELP = """
How to finish in 2 minutes:
  1. In your web browser open  https://fred.stlouisfed.org/graph/fredgraph.csv?id=DFF
     and  https://fred.stlouisfed.org/graph/fredgraph.csv?id=RIFSPFFNB  (each saves a .csv)
  2. Put both files in one folder, e.g. D:\\fed_files
  3. Run:  python 06_download_us_fed_funds_daily.py --input-dir D:\\fed_files
Nothing was written, so no partial file can be used by mistake."""


    def run(start, end, input_dir=None):
        first = start - timedelta(days=40)
        print("1/3 Downloading official daily sources ...")
        sources, failed = download_all(first, end)
        notes = []
        if input_dir:
            for path in sorted(Path(input_dir).expanduser().iterdir()):
                if path.is_file() and path.suffix.lower() in (".csv", ".json", ".xml", ".txt", ".zip"):
                    try:
                        name, data = recognise(path)
                        sources.setdefault(name, {}).update(data)
                        print(f"  file {path.name}: {name}, {len(data)} values  OK")
                    except Exception as exc:
                        print(f"  file {path.name}: skipped ({exc})")

        print("2/3 Checking every source against the NY Fed ...")
        authenticate(sources, notes)
        for note in notes:
            print("  " + note)
        problem = coverage_problem(sources, start, end)
        if problem:
            raise RuntimeError(f"Cannot build a complete file: {problem} (unavailable: {', '.join(failed)})."
                               f"{MANUAL_HELP}")

        print("3/3 Building the gap-free daily file ...")
        rows = build_daily(start, end, sources)
        check_rows(rows, start, end)
        month_diff = monthly_gaps(rows, {**MONTHLY_ANCHORS, **sources.get("FRED_FEDFUNDS", {})})
        for key in MONTHLY_ANCHORS:
            if month_diff.get(key, 0) > 0.02:
                raise AssertionError(f"Daily values for {key} do not average to the published monthly rate")
        dff = sources.get("FRED_DFF", {})
        dff_same = sum(1 for r in rows if r[0] in dff and abs(dff[r[0]] - r[1]) <= TOL)
        dff_n = sum(1 for r in rows if r[0] in dff)

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        temp = OUT_CSV.with_name(OUT_CSV.name + ".tmp")
        with temp.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["date", "us_fed_funds_effective_rate_pct", "value_type", "source",
                             "observed_on", "confirmed_by"])
            for day, value, kind, source, seen, confirmed in rows:
                writer.writerow([day.isoformat(), f"{value:.2f}", kind, source, seen, confirmed])
        temp.replace(OUT_CSV)

        observed = sum(r[2] == "DAILY_OBSERVED" for r in rows)
        two = sum("|" in r[5] for r in rows)
        print(f"\nDONE - {len(rows)} days from {start} to {end}, no blanks")
        print(f"  DAILY_OBSERVED {observed}, CARRIED_FORWARD {len(rows) - observed} (weekends and US holidays)")
        print(f"  Days confirmed by 2+ official sources: {two} of {len(rows)}")
        if dff_n:
            print(f"  Every calendar day vs the Fed's own 7-day series (DFF): {dff_same} of {dff_n} identical")
        if month_diff:
            print(f"  Monthly averages vs published monthly rate: {len(month_diff)} months, "
                  f"largest gap {max(month_diff.values()):.3f} pp")
        print("  Saved:", OUT_CSV)


    def self_test():
        d = date
        nyfed = ('{ "refRates": [ { "effectiveDate": "2026-11-30", "type": "EFFR" ,"percentRate": 3.89 ,'
                 '"targetRateFrom": 3.75 ,"revisionIndicator": "" }, { "effectiveDate": "2026-11-27", '
                 '"type": "EFFR" ,"percentRate": 3.88 } ] }')
        assert parse_nyfed(nyfed) == {d(2026, 11, 30): 3.89, d(2026, 11, 27): 3.88}
        fred = "observation_date,DFF\n2026-11-25,3.88\n2026-11-26,3.88\n2026-11-27,3.88\n2026-11-28,3.88\n" \
               "2026-11-29,3.88\n2026-11-30,3.89\n"
        dff = parse_fred(fred, "DFF")
        assert len(dff) == 6 and dff[d(2026, 11, 30)] == 3.89
        ddp = ('"Series Description","Federal funds effective rate"\n"Unique Identifier: ","H15/H15/RIFSPFF_N.B"\n'
               '"Time Period","RIFSPFF_N.B"\n2026-11-25,3.88\n2026-11-26,ND\n2026-11-27,3.88\n2026-11-30,3.89\n')
        want = {d(2026, 11, 25): 3.88, d(2026, 11, 27): 3.88, d(2026, 11, 30): 3.89}
        for raw in (ddp.encode(), ddp.encode("utf-16"), gzip.compress(ddp.encode("utf-8-sig"))):
            assert parse_dated_rows(to_text(raw), "t") == want      # plain, UTF-16, gzip
        xml = ('<message><kf:Series FREQ="9" SERIES_NAME="RIFSPFF_N.B" UNIT="Percent"><frb:Annotations/>'
               '<frb:Obs OBS_STATUS="A" OBS_VALUE="3.88" TIME_PERIOD="2026-11-25" />'
               '<frb:Obs OBS_STATUS="ND" OBS_VALUE="-9999" TIME_PERIOD="2026-11-26" />'
               '<frb:Obs OBS_STATUS="A" OBS_VALUE="3.88" TIME_PERIOD="2026-11-27" />'
               '<frb:Obs OBS_STATUS="A" OBS_VALUE="3.89" TIME_PERIOD="2026-11-30" /></kf:Series>'
               '<kf:Series SERIES_NAME="RIFSPPFAAD30_N.B"><frb:Obs OBS_VALUE="9" TIME_PERIOD="2026-11-25"/></kf:Series></message>')
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as archive:
            archive.writestr("H15_data.xml", xml)
        assert parse_frb_xml(to_text(packed.getvalue())) == want
        api = '{"observations":[{"date":"2026-11-25","value":"3.88"},{"date":"2026-11-26","value":"."}]}'
        assert parse_fred_api(api) == {d(2026, 11, 25): 3.88}
        for bad in ("<!DOCTYPE html><title>Access Denied</title>", "observation_date,FEDFUNDS\n2026-11-01,3.88\n"):
            try:
                parse_fred(bad, "DFF")
            except ValueError:
                pass
            else:
                raise AssertionError("wrong or blocked FRED file accepted")
        # authentication: a source that disagrees with the NY Fed is set aside
        days = [d(2025, 1, 1) + timedelta(days=i) for i in range(300)]
        ref = {x: 4.33 for x in days}
        good, wrong = dict(ref), {x: 5.50 for x in days}
        sources, notes = {"NYFED_EFFR": ref, "FRED_RIFSPFFNB": good, "FRB_H15": wrong}, []
        authenticate(sources, notes)
        assert "FRED_RIFSPFFNB" in sources and "FRB_H15" not in sources
        # calendar: Thanksgiving, Friday, weekend, Monday
        sources = {"NYFED_EFFR": parse_nyfed(nyfed) | {d(2026, 11, 25): 3.88}, "FRB_H15": want, "FRED_DFF": dff}
        rows = build_daily(d(2026, 11, 26), d(2026, 11, 30), sources)
        check_rows(rows, d(2026, 11, 26), d(2026, 11, 30))
        assert [r[2][0] for r in rows] == list("CDCCD")
        assert rows[0][4] == "2026-11-25" and rows[0][5] == "FRED_DFF"
        assert rows[1][5] == "NYFED_EFFR|FRB_H15|FRED_DFF" and rows[-1][1] == 3.89
        assert coverage_problem(sources, d(2026, 11, 26), d(2026, 11, 30)) is None
        assert "cover only" in coverage_problem({"NYFED_EFFR": ref}, d(1990, 1, 1), d(2025, 10, 27))
        flat = [(d(2026, 2, k), 3.64, "", "", "", "") for k in range(1, 29)]
        assert monthly_gaps(flat, {(2026, 2): 3.64}) == {(2026, 2): 0.0}
        print("SELF-TEST PASS: NY Fed json, FRED csv/api, Board csv (plain, UTF-16, gzip) and xml zip,")
        print("blocked/wrong files rejected, NY Fed cross-check, holiday/weekend fill. No network used.")


    def main():
        cli = argparse.ArgumentParser(description="Daily US effective federal funds rate from official sources")
        cli.add_argument("--self-test", action="store_true")
        cli.add_argument("--start", default=DEFAULT_START.isoformat())
        cli.add_argument("--end", default=DEFAULT_END.isoformat())
        cli.add_argument("--input-dir", help="folder with files saved by hand (FRED csv, Board csv/xml, NY Fed json)")
        args = cli.parse_args()
        if args.self_test:
            self_test()
            return
        start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
        if end < start or start < date(1954, 8, 15):
            raise ValueError("Use --start from 1954-08-15 onward, before --end")
        run(start, end, args.input_dir)


    def _entry():
        try:
            main()
        except (ValueError, RuntimeError, AssertionError, OSError, json.JSONDecodeError) as exc:
            print("\nFAILED:", exc, file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 07  India 10-year G-Sec yield
#     original script: dataset_07_india_10y_gsec_yield/07_download_india_10y_gsec_yield_daily.py
# ================================================================================================
@indicator('07', 'India 10-year G-Sec yield', 'dataset_07_india_10y_gsec_yield', 'dataset_07_india_10y_gsec_yield_daily/india_10y_gsec_yield_daily.csv')
def dataset_07_india_10y_gsec_yield(here):
    r"""Dataset 07, India 10-year G-Sec yield | cache repair edition, Python 3.9+.

    Save alongside the ORIGINAL .fbil_cache directory. Do not delete it.
        python 07_download_india_10y_gsec_yield_daily_fixed.py
        python 07_download_india_10y_gsec_yield_daily_fixed.py --offline
        python 07_download_india_10y_gsec_yield_daily_fixed.py --self-test
        python 07_download_india_10y_gsec_yield_daily_fixed.py --input-dir "D:\data\curves"

    Use FBIL workbooks and requests only as permitted by your licence. By default
    the script repairs data from local files and checks RBI and OECD/FRED online.
    If your agreement allows automated historical retrieval, --fetch-missing
    retries missing, invalid and NO_FILE dates. --fbil-url can select an authorised
    HTTPS endpoint template containing {date} for an ISO date. Ordinary repair leaves the
    original workbooks in place. Successful repairs go to the workbook cache. There is no
    permanent negative cache. FBIL terms, including section 9:
    https://www.fbil.org.in/uploads/FBIL_Terms_of_Use_and_Subscription_Disclaimer_for_FBIL_Benchmarks_97d336023d.pdf

    Output beside this script (one CSV, written atomically)
        dataset_07_india_10y_gsec_yield_daily/india_10y_gsec_yield_daily.csv
    The original six columns are kept. Three audit columns make gaps visible.
    The supplied monthly reference edition covers 2012-01-01 to 2026-11-30.
    --start and --end select an inclusive subperiod. For a shorter run use
    --output-dir if you want to keep a separate copy of the full period.

    How to use the CSV
      DAILY_OBSERVED = dated FBIL central government par curve at exactly 10Y,
        semi-annual yield quoted in percent. The observation is end-of-day.
        For forecasting with morning information lag a daily close by one day.
      CARRIED_FORWARD = preceding valid FBIL observation, up to seven calendar
        days old. No assumption that a missing weekday was a holiday.
      MONTHLY_CARRIED_FORWARD = completed month proxy from RBI 10Y month-end
        SGL or OECD/FRED monthly benchmark. These are different measures from
        a daily par yield. Publication vintages are not certified. Avoid using
        monthly proxies for point-in-time tests. There is no interpolation.
      observed_on is the source date or month. age_days counts from a daily
        observation date or a monthly period end. fbil_status tells why a date
        had no accepted same-day file. is_daily_observation is 1 for actual
        daily points only. Count these before using the file for modelling.
      --require-daily refuses monthly fallback after the FBIL start plus one week.
      A run finding no usable FBIL never silently replaces a daily data set with
        monthly rows. Existing daily observations are reused when verifiable
        against the six-column schema, unless --ignore-previous is selected.

    No install is needed for the tested workbooks. The script contains readers for
    Excel XML and the binary BIFF8 layout used by FBIL. Optional xlrd can handle
    additional legacy layouts. Only cached values are read. Macros never run.
    """

    import argparse
    import csv
    import contextlib
    import hashlib
    import io
    import math
    import os
    import re
    import struct
    import sys
    import tempfile
    import threading
    import time
    import zipfile
    import xml.etree.ElementTree as ET
    from collections import Counter, defaultdict
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from datetime import date, datetime, timedelta
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    DEFAULT_START, DEFAULT_END = date(2012, 1, 1), date(2026, 11, 30)
    FBIL_FIRST = date(2018, 3, 31)
    DAY = timedelta(days=1)
    HERE = here
    OUT_DIR = HERE / "dataset_07_india_10y_gsec_yield_daily"
    OUT_CSV = OUT_DIR / "india_10y_gsec_yield_daily.csv"
    CACHE = HERE / ".fbil_cache"
    FBIL_URLS = (
        "https://www.fbil.org.in/wasdm/gsec/downloadPublished?date={date}",
        "https://www.fbil.org.in/wasdm/gsec/download?date={date}",
    )
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDIRLTLT01STM"
    RBI_VIEW = "https://www.rbi.org.in/Scripts/PublicationsView.aspx?id={}"
    RBI_TABLE_IDS = (15977, 17962, 18646, 20581, 21273, 22654, 23351, 24003)
    HEADER = (
        "date",
        "india_10y_gsec_yield_pct",
        "value_type",
        "source",
        "observed_on",
        "source_detail",
        "age_days",
        "fbil_status",
        "is_daily_observation",
    )
    XLS_SIG = bytes.fromhex("d0cf11e0a1b11ae1")
    LIMIT = 16 * 1024 * 1024
    MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
    MAX_HOLD = 7


    def check(test, message):
        if not test:
            raise ValueError(message)


    def num(value):
        if isinstance(value, bool) or value is None:
            return None
        try:
            v = float(str(value).strip().replace(",", "").rstrip("%").strip())
            return v if math.isfinite(v) else None
        except (TypeError, ValueError):
            return None


    def plausible(v):
        return v is not None and math.isfinite(v) and 0.5 < v < 20


    def text_date(value):
        """Date serials, Indian/ISO dates and English report headings, independent of locale."""
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (float, int)) and 30000 < value < 60000:
            return date(1899, 12, 30) + timedelta(days=int(value))
        s = str(value or "").strip().lower()
        s = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", s)
        s = re.sub(r"[\s/.,_\-]+", " ", s)
        for expr, order in (
            (r"\b((?:19|20)\d{2}) (\d{1,2}) (\d{1,2})\b", (1, 2, 3)),
            (r"\b(\d{1,2}) ([a-z]{3,9}|\d{1,2}) (\d{4}|\d{2})\b", (3, 2, 1)),
            (r"\b([a-z]{3,9}) (\d{1,2}) (\d{4})\b", (3, 1, 2)),
        ):
            for m in re.finditer(expr, s):
                try:
                    y, mon, d = (m[j] for j in order)
                    yy = int(y) + (2000 if len(y) == 2 else 0)
                    month = int(mon) if mon.isdigit() else MONTHS[mon[:3]]
                    return date(yy, month, int(d))
                except (KeyError, ValueError):
                    continue
        m = re.search(r"(?<!\d)(\d{8})(?!\d)", s)
        if m:
            for fmt in ("%d%m%Y", "%Y%m%d"):
                try:
                    return datetime.strptime(m[1], fmt).date()
                except ValueError:
                    pass
        return None


    def days(a, b):
        for i in range((b - a).days + 1):
            yield a + i * DAY


    def normalized(s):
        return " ".join(re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).split())


    def curve_name(name):
        n = normalized(name).replace(" ", "")
        return "paryield" in n or "parcurve" in n or n in ("par", "baseyield", "parytm")


    def workbook_kind(raw):
        if raw.startswith(XLS_SIG):
            return "xls"
        if raw.startswith(b"PK\x03\x04"):
            return "xlsx"
        if raw.strip() in (b"", b"NO_FILE"):
            return "negative"
        return "other"


    def month_end(key):
        y, m = key
        return date(y + (m == 12), m % 12 + 1, 1) - DAY


    # Read-only BIFF8 support for the older G-Sec workbooks. Extraction stays
    # inside the Excel Workbook stream. Macros and external links are ignored.
    def _u16(x, pos=0):
        return struct.unpack_from("<H", x, pos)[0]


    def _u32(x, pos=0):
        return struct.unpack_from("<I", x, pos)[0]


    def _ole_workbook(raw):
        check(raw.startswith(XLS_SIG) and len(raw) >= 512, "Missing binary Excel header")
        shift = _u16(raw, 30)
        check(shift in (9, 12), "Unsupported OLE sector size")
        size = 1 << shift
        sector_count = len(raw) // size - 1

        def sector(n):
            check(0 <= n < sector_count, "Damaged OLE sector reference")
            return raw[(n + 1) * size : (n + 2) * size]

        count = _u32(raw, 44)
        check(0 < count <= sector_count, "Invalid Excel allocation table")
        ids = list(struct.unpack_from("<109I", raw, 76))
        more = _u32(raw, 68)
        visited = set()
        while len(ids) < count:
            check(more not in visited, "Cyclic OLE allocation table")
            visited.add(more)
            values = struct.unpack("<%dI" % (size // 4), sector(more))
            ids.extend(values[:-1])
            more = values[-1]
        check(len(set(ids[:count])) == count, "Repeated OLE allocation sector")
        fat = []
        for n in ids[:count]:
            fat.extend(struct.unpack("<%dI" % (size // 4), sector(n)))

        def chain(n):
            chunks, seen = [], set()
            while n != 0xFFFFFFFE:
                check(n not in seen and n < len(fat), "Broken OLE stream chain")
                seen.add(n)
                chunks.append(sector(n))
                n = fat[n]
            return b"".join(chunks)

        directory = chain(_u32(raw, 48))
        for offset in range(0, len(directory) - 127, 128):
            entry = directory[offset : offset + 128]
            if entry[66] != 2:
                continue
            name = entry[: max(0, _u16(entry, 64) - 2)].decode("utf-16le", "replace").lower()
            if name in ("workbook", "book"):
                length = _u32(entry, 120)
                check(4096 <= length <= LIMIT, "Unusual workbook stream size")
                data = chain(_u32(entry, 116))
                check(len(data) >= length, "Truncated BIFF stream")
                return data[:length]
        raise ValueError("No Excel workbook stream")


    def _biff_records(data, pos=0):
        while pos + 4 <= len(data):
            kind, n = struct.unpack_from("<HH", data, pos)
            pos += 4
            check(pos + n <= len(data), "Truncated Excel record")
            yield kind, data[pos : pos + n]
            pos += n
            if kind == 10:
                return


    def _shared_strings(parts, wanted):
        """Read strings across BIFF CONTINUE blocks, including mixed widths."""
        if not wanted:
            return {}
        check(parts and len(parts[0]) >= 8, "Missing Excel string table")
        total = _u32(parts[0], 4)
        check(max(wanted) < total <= 250000, "Bad string table index")
        block, cursor, out = 0, 8, {}

        def advance():
            nonlocal block, cursor
            block += 1
            cursor = 0
            check(block < len(parts), "Broken continued string")

        def take(n):
            nonlocal cursor
            acc = bytearray()
            while n:
                if cursor == len(parts[block]):
                    advance()
                r = min(n, len(parts[block]) - cursor)
                acc += parts[block][cursor : cursor + r]
                cursor += r
                n -= r
            return bytes(acc)

        for idx in range(max(wanted) + 1):
            n, flags = struct.unpack("<HB", take(3))
            runs = _u16(take(2)) if flags & 8 else 0
            ext = _u32(take(4)) if flags & 4 else 0
            check(ext <= LIMIT, "Invalid string extension")
            wide = flags & 1
            text = []
            while n:
                if cursor == len(parts[block]):
                    advance()
                    wide = take(1)[0] & 1
                width = 1 + wide
                amount = min(n, (len(parts[block]) - cursor) // width)
                check(amount > 0, "Truncated Excel text")
                data = take(amount * width)
                if idx in wanted:
                    text.append(data.decode("utf-16le" if wide else "latin1", "replace"))
                n -= amount
            if idx in wanted:
                out[idx] = "".join(text)
            take(4 * runs + ext)
        return out


    def _rk(raw):
        n = _u32(raw)
        if n & 2:
            v = struct.unpack_from("<i", raw)[0] >> 2
        else:
            v = struct.unpack("<d", struct.pack("<II", 0, n & 0xFFFFFFFC))[0]
        return v / 100 if n & 1 else v


    def _binary_sheets(raw):
        data = _ole_workbook(raw)
        sheets, sst = [], []
        continuing = False
        for kind, p in _biff_records(data):
            if kind == 0x2F:
                raise ValueError("Encrypted workbook")
            if kind == 0x85 and p[5] == 0:
                count, wide = p[6], p[7] & 1
                name = p[8 : 8 + count * (1 + wide)].decode("utf-16le" if wide else "latin1", "replace")
                sheets.append((name, _u32(p)))
            if kind == 0xFC:
                sst = [p]
                continuing = True
            elif kind == 0x3C and continuing:
                sst.append(p)
            else:
                continuing = False
        selected = [z for z in sheets if curve_name(z[0])] or sheets
        wanted, output = set(), {}
        for name, offset in selected:
            cells = {}
            for kind, p in _biff_records(data, offset):
                if kind not in (0xFD, 0x203, 0x27E, 0xBD, 0x06, 0x204) or len(p) < 6:
                    continue
                row, col = struct.unpack_from("<HH", p)
                if row > 750 or col > 35:
                    continue
                if kind == 0xFD:
                    idx = _u32(p, 6)
                    wanted.add(idx)
                    cells[row, col] = (idx,)
                elif kind == 0x203 or (kind == 6 and p[12:14] != b"\xff\xff"):
                    cells[row, col] = struct.unpack_from("<d", p, 6)[0]
                elif kind == 0x27E:
                    cells[row, col] = _rk(p[6:10])
                elif kind == 0xBD:
                    for j in range((len(p) - 6) // 6):
                        if col + j <= 35:
                            cells[row, col + j] = _rk(p[6 + j * 6 : 10 + j * 6])
                elif kind == 0x204:
                    w = p[8] & 1
                    cells[row, col] = p[9 : 9 + (1 + w) * _u16(p, 6)].decode(
                        "utf-16le" if w else "latin1", "replace"
                    )
            output[name] = cells
        shared = _shared_strings(sst, wanted)
        result = {}
        for name, cells in output.items():
            rows = [[] for _ in range(max((r for r, c in cells), default=-1) + 1)]
            for (r, c), v in cells.items():
                rows[r].extend([None] * (c + 1 - len(rows[r])))
                rows[r][c] = shared[v[0]] if isinstance(v, tuple) else v
            result[name] = rows
        return result


    def _xlrd_sheets(raw):
        import xlrd

        book = xlrd.open_workbook(file_contents=raw, on_demand=True)
        try:
            names = book.sheet_names()
            result = {}
            for name in [n for n in names if curve_name(n)] or names:
                s = book.sheet_by_name(name)
                result[name] = [s.row_values(i, 0, min(s.ncols, 36)) for i in range(min(s.nrows, 751))]
            return result
        finally:
            book.release_resources()


    # The same .xls download name has been used for BIFF and for XML archives.
    # Byte signatures, workbook relationships and column labels determine the reader.
    M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


    def read_xlsx(raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as book:
            check(sum(x.file_size for x in book.infolist()) <= 100 * 1024 * 1024, "Unusually large XML workbook")
            names = set(book.namelist())
            check("xl/workbook.xml" in names, "ZIP without an Excel workbook")
            shared = []
            if "xl/sharedStrings.xml" in names:
                for item in ET.fromstring(book.read("xl/sharedStrings.xml")).iter(M + "si"):
                    shared.append("".join(t.text or "" for t in item.iter(M + "t")))
            rels = {
                e.get("Id"): e.get("Target", "") for e in ET.fromstring(book.read("xl/_rels/workbook.xml.rels"))
            }
            files = {}
            workbook = ET.fromstring(book.read("xl/workbook.xml"))
            for sh in workbook.iter(M + "sheet"):
                target = rels.get(sh.get(R + "id"), "").lstrip("/").removeprefix("./")
                target = target if target.startswith("xl/") else "xl/" + target
                if target in names:
                    files[sh.get("name", "")] = target
            chosen = [n for n in files if curve_name(n)] or list(files)
            out = {}
            for name in chosen:
                rows = []
                for row in ET.fromstring(book.read(files[name])).iter(M + "row"):
                    cells = {}
                    for cell in row.findall(M + "c"):
                        ref = re.match("[A-Za-z]+", cell.get("r", ""))
                        if ref:
                            col = 0
                            for ch in ref[0].upper():
                                col = 26 * col + ord(ch) - 64
                            col -= 1
                        else:
                            col = max(cells, default=-1) + 1
                        if col > 35:
                            continue
                        typ = cell.get("t")
                        v = cell.findtext(M + "v")
                        if typ == "s" and v:
                            value = shared[int(v)]
                        elif typ == "inlineStr":
                            value = "".join(t.text or "" for t in cell.iter(M + "t"))
                        elif typ in ("str", "d"):
                            value = v
                        elif typ in ("b", "e"):
                            value = None
                        else:
                            value = num(v)
                        cells[col] = value
                    rows.append([cells.get(j) for j in range(max(cells, default=-1) + 1)])
                    if len(rows) >= 751:
                        break
                out[name] = rows
            return out


    def _ten_years(x):
        if isinstance(x, (float, int)):
            return abs(x - 10) < 1e-7
        return (
            re.fullmatch(r"\s*(?:10(?:\.0+)?\s*(?:years?|yrs?|y)?|120\s*(?:months?|mo|m))\s*", str(x or ""), re.I)
            is not None
        )


    def _pct(cell):
        x = num(cell)
        if x is None:
            return None
        if 0 < x < 0.5 and "%" not in str(cell):
            x *= 100
        return x


    def _header(labels):
        for col, v in enumerate(labels):
            n = normalized(v)
            if re.match(r"^(?:tenor|tenure|maturity|term to maturity|residual maturity|term in years)\b", n):
                return col
        return None


    def _curve(sheets):
        """Require a central-government par table. Stop at a second curve heading."""
        outputs = set()
        bad = []
        banned = r"\b(?:sdl|sgs|state|strips?|zcyc|zero coupon|treasury bill|spread|special security)\b"
        for name, rows in sheets.items():
            if re.search(banned, normalized(name)):
                continue
            for h, row in enumerate(rows[:60]):
                tc = _header(row)
                if tc is None:
                    continue
                title = rows[max(0, h - 7) : h]
                context = normalized(" ".join(str(c) for line in title for c in line if c))
                if re.search(banned, context) or not (curve_name(name) or curve_name(context)):
                    continue
                if any("isin" in normalized(c) or "coupon" in normalized(c) for c in row):
                    continue
                # A second row may spell out the compounding convention.
                lab = [normalized(c) for c in row]
                if not any("semi" in s for s in lab) and h + 1 < len(rows):
                    other = rows[h + 1]
                    if any("semi" in normalized(c) for c in other):
                        lab = [
                            normalized(
                                (lab[j] if j < len(lab) else "") + " " + (str(other[j]) if j < len(other) else "")
                            )
                            for j in range(max(len(lab), len(other)))
                        ]
                semi = [j for j, s in enumerate(lab) if "semi" in s or "half year" in s]
                annual = [j for j, s in enumerate(lab) if "annual" in s and j not in semi]
                if len(semi) != 1 or len(annual) > 1:
                    continue
                sc = semi[0]
                ac = annual[0] if annual else None
                stamps = {d for line in title for c in line if (d := text_date(c)) and 2017 <= d.year <= 2050}
                if len(stamps) > 1:
                    bad.append("Multiple as-of dates")
                    continue
                stamp = next(iter(stamps), None)
                for line in rows[h + 1 :]:
                    if _header(line) is not None:
                        break
                    if any(isinstance(c, str) and re.search(banned, normalized(c)) for c in line[:3]):
                        break
                    if len(line) <= max(tc, sc) or not _ten_years(line[tc]):
                        continue
                    value = _pct(line[sc])
                    ann = _pct(line[ac]) if ac is not None and ac < len(line) else None
                    if not plausible(value):
                        bad.append("Bad semi-annual yield")
                        continue
                    if ann is not None:
                        # A rounded semi-annual percentage and its annual equivalent
                        # may differ by about one basis point after conversion.
                        if not plausible(ann) or abs(value + value * value / 400 - ann) > 0.025:
                            bad.append("Annual and semi-annual yields disagree")
                            continue
                    outputs.add((stamp, round(value, 4)))
        if len(outputs) != 1:
            raise ValueError(
                "Conflicting curves"
                if outputs
                else (bad[0] if bad else "No supported 10Y central-government par table")
            )
        return outputs.pop()


    def parse_fbil(raw):
        """Return workbook date and 10-year semi-annual yield in percent."""
        check(0 < len(raw) <= LIMIT, "Invalid workbook size")
        fmt = workbook_kind(raw)
        if fmt == "xlsx":
            return _curve(read_xlsx(raw))
        if fmt == "xls":
            try:
                return _curve(_binary_sheets(raw))
            except Exception as failure:
                try:
                    return _curve(_xlrd_sheets(raw))
                except ImportError:
                    raise ValueError(
                        "Legacy .xls unreadable. Try python -m pip install xlrd. " + str(failure)
                    ) from failure
                except Exception:
                    raise ValueError("Unreadable .xls. " + str(failure)) from failure
        raise ValueError("Expected a .xls or .xlsx workbook")


    class _Text(HTMLParser):
        def __init__(self, html):
            super().__init__(convert_charrefs=True)
            self.parts, self.skip = [], 0
            self.feed(html)

        def handle_starttag(self, tag, attrs):
            self.skip += tag in ("script", "style")
            self.parts.append(" ")

        def handle_endtag(self, tag):
            self.skip -= tag in ("script", "style")
            self.parts.append(" ")

        def handle_data(self, data):
            if not self.skip:
                self.parts.append(data)


    def parse_rbi_sgl(html):
        """{(year, month): 10-year month-end yield} from an HSIE SGL month-end table."""
        text = re.sub(r"\s+", " ", " ".join(_Text(html).parts).replace("\xa0", " "))
        if "SGL" not in text.upper():
            raise ValueError("page is not the RBI SGL yield table")
        out = {}
        pieces = re.split(r"\b((?:19|20)\d{2})-(\d{2})\b", text)
        for k in range(1, len(pieces) - 2, 3):
            fy = int(pieces[k])
            m = re.search(r"(?<![\d.])10\s+((?:\d+\.\d+|-)(?:\s+(?:\d+\.\d+|-)){11})", pieces[k + 2])
            if not m:
                continue
            for i, token in enumerate(m.group(1).split()):
                value = num(token) if token != "-" else None
                if plausible(value):
                    out[(fy + (i >= 9), (i + 3) % 12 + 1)] = value
        if not out:
            raise ValueError("no 10-year row found in the RBI table")
        return out


    def parse_fred_monthly(text):
        if re.search(r"<\s*(html|!doctype)", text[:2000], re.I):
            raise ValueError(f"FRED sent a web page, not data: {text[:100]!r}")
        lines = text.lstrip("﻿").strip().splitlines()
        if not lines or "INDIRLTLT01STM" not in lines[0].upper():
            raise ValueError(f"not the FRED INDIRLTLT01STM file: {text[:100]!r}")
        out = {}
        for row in csv.reader(lines[1:]):
            if len(row) >= 2 and (d := text_date(row[0])) and plausible(num(row[1])):
                out[(d.year, d.month)] = num(row[1])
        return out


    # RBI and OECD/FRED cross-checks are independent of the daily workbook cache.
    # Keep the 2026-11 cutoff fixed so later revisions do not change a research run.
    def fetch(url, timeout=15):
        hdr = {
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "User-Agent": "Mozilla/5.0 (India government bond data research)",
        }
        if url.startswith("https://www.fbil.org.in/"):
            hdr["Referer"] = "https://www.fbil.org.in/"
        with urlopen(Request(url, headers=hdr), timeout=timeout) as response:
            data = response.read(LIMIT + 1)
        check(len(data) <= LIMIT, "Response too large")
        return data


    def monthly_edition():
        check(
            hashlib.sha256(MONTHLY.encode()).hexdigest() == MONTHLY_HASH,
            "Monthly reference data changed. Restore the original script.",
        )
        rbi, oecd = {}, {}
        for row in MONTHLY.splitlines():
            key, rs, os_ = row.split()
            k = tuple(map(int, key.split("-")))
            if rs != "-":
                rbi[k] = float(rs)
            oecd[k] = float(os_)
        check(
            len(rbi) == 175 and len(oecd) == 179 and all(plausible(x) for x in [*rbi.values(), *oecd.values()]),
            "Incomplete monthly references",
        )
        check(
            rbi[2014, 4] == 8.8902
            and rbi[2015, 3] == 7.7991
            and oecd[2011, 12] == 8.56
            and oecd[2026, 10] == 7.38,
            "Monthly anchors failed",
        )
        return rbi, oecd


    def get_monthly(args):
        rbi, oecd = monthly_edition()

        def compare(tag, data, ref):
            overlap = set(data).intersection(ref)
            changed = sorted(k for k in overlap if abs(data[k] - ref[k]) > 0.00015)
            if changed:
                print(
                    f"  {tag} differs in {len(changed)} month(s). Retaining the checked edition.",
                    "Examples",
                    ", ".join(f"{y}-{m:02}" for y, m in changed[:3]),
                )
            return len(overlap) - len(changed)

        if args.input_dir:
            for path in sorted(args.input_dir.glob("*.csv")):
                try:
                    with path.open(encoding="utf-8-sig", errors="replace") as f:
                        first = f.readline(256)
                        if "INDIRLTLT01STM" not in first.upper():
                            continue
                        supplied = parse_fred_monthly(first + f.read(1_000_000))
                    compare(path.name, supplied, oecd)
                except (ValueError, csv.Error, OSError) as exc:
                    print(f"  Skipped {path.name} ({exc})")
        if args.offline:
            print("  Offline. Reading the included RBI and OECD/FRED monthly observations.")
            return rbi, oecd

        def load(k):
            try:
                if k == "FRED":
                    result = parse_fred_monthly(fetch(FRED_URL, args.timeout).decode("utf-8-sig", "replace"))
                    check(result.get((2011, 12)) == 8.56, "Unexpected series")
                else:
                    text = fetch(RBI_VIEW.format(k), args.timeout).decode("utf-8", "replace")
                    result = parse_rbi_sgl(text)
                    check(len(result) >= 30, "Incomplete handbook table")
                return result
            except Exception:
                return {}

        keys = (*RBI_TABLE_IDS, "FRED")
        with ThreadPoolExecutor(max_workers=4) as pool:
            remote = dict(zip(keys, pool.map(load, keys)))
        recent = {}
        for k in RBI_TABLE_IDS:
            recent.update(remote[k])
        n = compare("RBI", recent, rbi)
        m = compare("OECD/FRED", remote["FRED"], oecd)
        print(f"  Live matches  RBI {n}/{len(rbi)} months, OECD/FRED {m}/{len(oecd)} months.")
        if n < len(rbi) or m < len(oecd):
            print("  Using the included monthly reference for unavailable or changed values.")
        for data, ref in ((recent, rbi), (remote["FRED"], oecd)):
            for key in set(data).intersection(ref):
                if abs(data[key] - ref[key]) < 1e-8:
                    ref[key] = data[key]
        return rbi, oecd


    def monthly_timeline(rbi, oecd):
        # Month-end values are historical proxies. FRED months after the last RBI
        # observation are delayed by one complete month, except October 2026,
        # where FRED reports the actual update at 16 Nov 16:43 US Central time.
        # We apply that value no earlier than the following full Indian day.
        rows = []
        for k in sorted(set(rbi) | set(oecd)):
            end = month_end(k)
            if k in rbi:
                rows.append((end + DAY, end, rbi[k], "RBI_MONTH_END_10Y", "RBI HSIE 10Y month-end SGL proxy"))
            else:
                after = end + DAY
                usable = month_end((after.year, after.month)) + DAY
                if k == (2026, 10):
                    usable = date(2026, 11, 18)
                rows.append(
                    (usable, end, oecd[k], "OECD_MONTHLY_AVG", "OECD via FRED INDIRLTLT01STM monthly proxy")
                )
        return sorted(rows)


    def cache_paths(args):
        roots = [args.cache_dir] if args.cache_dir else [CACHE, Path.cwd() / ".fbil_cache"]
        if args.input_dir:
            roots.extend([args.input_dir, args.input_dir / ".fbil_cache"])
        return list(dict.fromkeys(p.expanduser().resolve() for p in roots))


    def read_candidate(path):
        check(path.stat().st_size <= LIMIT, "Workbook too large")
        raw = path.read_bytes()
        kind = workbook_kind(raw)
        if kind == "negative":
            return None, None, "OLD_NO_FILE"
        if kind not in ("xls", "xlsx"):
            return None, None, "NOT_EXCEL"
        stamp, value = parse_fbil(raw)
        if not stamp:
            return None, None, "NO_WORKBOOK_DATE"
        return stamp, value, kind.upper()


    def previous_daily(path, start, end):
        """Read only previous direct FBIL observations. Never promote a carried value."""
        data = {}
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            check(
                reader.fieldnames and set(HEADER[:6]).issubset(reader.fieldnames),
                f"Existing {path.name} has a different format. Choose --output-dir.",
            )
            for r in reader:
                if r["value_type"] != "DAILY_OBSERVED" or r["source"] != "FBIL_PAR_YIELD_10Y":
                    continue
                d = date.fromisoformat(r["date"])
                if not start <= d <= end:
                    continue
                y = num(r["india_10y_gsec_yield_pct"])
                if r["observed_on"] == r["date"] and plausible(y):
                    check(d not in data or data[d] == y, "Conflicting daily values in previous file")
                    data[d] = y
        return data


    def local_observations(args, first, end, previous):
        actual, reason, conflicts = {}, {}, set()
        stats = Counter()
        examples = []
        roots = cache_paths(args)
        files = {}
        for root in roots:
            if root.is_dir():
                print("  Scanning", root, flush=True)
                for path in root.rglob("*"):
                    if not path.is_file() or path.name.startswith("~$"):
                        continue
                    if path.suffix.lower() in (".xls", ".xlsx", ".xlsm", ".bin"):
                        files[path.resolve()] = True
        if not files:
            print("  No local FBIL workbooks found. Expected folder", roots[0])
        for n, path in enumerate(sorted(files), 1):
            expected = text_date(path.stem)
            if expected and not first <= expected <= end:
                continue
            try:
                d, y, status = read_candidate(path)
                if not d:
                    stats[status] += 1
                    if expected:
                        reason[expected] = status
                    continue
                if expected and expected != d:
                    stats["DATE_MISMATCH"] += 1
                    reason[expected] = "DATE_MISMATCH"
                    if len(examples) < 4:
                        examples.append(f"{path.name} contains a {d} curve")
                    continue
                if not first <= d <= end:
                    continue
                if d in actual and abs(y - actual[d]) > 0.00011:
                    conflicts.add(d)
                    stats["CONFLICT"] += 1
                    continue
                actual[d] = y
                reason[d] = "CACHE_" + status
                stats[status] += 1
            except Exception as exc:
                stats["UNREADABLE"] += 1
                if expected:
                    reason[expected] = "UNREADABLE"
                if len(examples) < 4:
                    examples.append(f"{path.name}  {str(exc)[:100]}")
            if n % 400 == 0:
                print(f"  Inspected {n}/{len(files)} files, {len(actual)} dated 10Y observations.", flush=True)
        for d in conflicts:
            actual.pop(d, None)
            reason[d] = "CONFLICT"
        for d in actual:
            if not reason.get(d, "").startswith("CACHE_"):
                reason[d] = "VALID_OTHER_COPY"
        if previous and previous.is_file() and not args.ignore_previous:
            for d, y in previous_daily(previous, first, end).items():
                if (
                    d not in actual
                    and d not in conflicts
                    and reason.get(d) not in ("DATE_MISMATCH", "NO_WORKBOOK_DATE")
                ):
                    actual[d] = y
                    reason[d] = "PRIOR_DIRECT_ROW"
                    stats["PRIOR_DIRECT_ROW"] += 1
        print(f"  {len(actual):,} distinct FBIL observations accepted.")
        if stats:
            print("  " + ", ".join(f"{k}={v}" for k, v in sorted(stats.items())))
        for sample in examples:
            print("  Note  " + sample)
        return actual, reason


    def save_cache(root, d, raw):
        root.mkdir(parents=True, exist_ok=True)
        ext = workbook_kind(raw)
        # Preserve the original, including old negative markers and corrupt bytes.
        # A corrected copy uses its own name. Always parse its date before reuse.
        path = root / (d.isoformat() + "." + ext)
        if path.exists():
            path = root / (d.isoformat() + ".repaired." + ext)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(dir=root, delete=False, suffix=".tmp") as f:
                tmp = Path(f.name)
                f.write(raw)
            os.replace(tmp, path)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


    def repair_missing(args, first, end, actual, reason, get=fetch):
        """Optional licensed re-fetch. Never treat a server error as a zero or holiday."""
        root = cache_paths(args)[0]
        templates = (args.fbil_url,) if args.fbil_url else FBIL_URLS
        pending = [d for d in days(first, end) if d not in actual and d.weekday() != 6]
        if not pending:
            return
        print(
            f"  Retrying {len(pending):,} missing or invalid dates. Existing valid dates are skipped.", flush=True
        )
        halt = threading.Event()

        def one(d):
            if halt.is_set():
                return d, None, "RETRY_DEFERRED"
            failure = "NO_RESPONSE"
            for fmt in templates:
                if halt.is_set():
                    break
                url = fmt.replace("{date}", d.isoformat())
                try:
                    raw = get(url, args.timeout)
                    if workbook_kind(raw) not in ("xls", "xlsx"):
                        failure = "NO_WORKBOOK"
                        if b"<html" in raw[:2048].lower() and b"login" in raw[:8000].lower():
                            halt.set()
                            return d, None, "LOGIN_REQUIRED"
                        continue
                    stamp, y = parse_fbil(raw)
                    if stamp != d:
                        failure = "DATE_MISMATCH" if stamp else "NO_WORKBOOK_DATE"
                        continue
                    try:
                        save_cache(root, d, raw)
                    except OSError:
                        return d, y, "DOWNLOADED_NO_CACHE"
                    return d, y, "DOWNLOADED_" + workbook_kind(raw).upper()
                except HTTPError as ex:
                    failure = "HTTP_" + str(ex.code)
                    if ex.code in (401, 403, 429):
                        halt.set()
                        break
                except (OSError, URLError, TimeoutError):
                    failure = "NETWORK_ERROR"
                except Exception:
                    failure = "UNREADABLE"
            return d, None, failure

        # Bounded batches keep reruns responsive after a network outage.
        n = 0
        counts = Counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for pos in range(0, len(pending), 24):
                jobs = [pool.submit(one, d) for d in pending[pos : pos + 24]]
                results = [job.result() for job in as_completed(jobs)]
                for d, v, outcome in results:
                    reason[d] = outcome
                    counts[outcome] += 1
                    if v is not None:
                        actual[d] = v
                    n += 1
                print(f"  Retried {n}/{len(pending)} dates. Valid FBIL dates now {len(actual)}.", flush=True)
                if halt.is_set() or (len(results) >= 12 and all(t[1] is None for t in results)):
                    print("  Requests paused after an access or availability problem. Valid files are retained.")
                    for d in pending[pos + 24 :]:
                        reason[d] = "RETRY_DEFERRED"
                    break
                time.sleep(0.2)
        print("  Retry outcomes", dict(counts))


    def build_daily(start, end, fbil, rbi, oecd, reason=None):
        """Calendar dates with exact quote, limited carry or labelled monthly proxy."""
        reason = reason or {}
        monthly = monthly_timeline(rbi, oecd)
        fdates = sorted(fbil)
        fi = mi = 0
        last_f = last_m = None
        for d in days(start, end):
            while mi < len(monthly) and monthly[mi][0] <= d:
                last_m = monthly[mi]
                mi += 1
            while fi < len(fdates) and fdates[fi] <= d:
                last_f = fdates[fi]
                fi += 1
            if d < FBIL_FIRST:
                status = "PRE_FBIL"
            else:
                status = reason.get(d, "NO_LOCAL_FILE" if d.weekday() < 5 else "NO_LOCAL_WEEKEND_FILE")
            if last_f and (d - last_f).days <= MAX_HOLD:
                age = (d - last_f).days
                item = fbil[last_f]
                seen = last_f.isoformat()
                source = "FBIL_PAR_YIELD_10Y"
                detail = "FBIL G-Sec par yield curve, 10Y, semi-annual"
                if not age:
                    kind = "DAILY_OBSERVED"
                    status = reason.get(d, "DIRECT")
                else:
                    kind = "CARRIED_FORWARD"
            else:
                check(last_m is not None, f"No earlier observation for {d}. No future backfill was used.")
                usable, period, item, source, detail = last_m
                age = (d - period).days
                check(0 < age <= 62 and usable <= d, f"No sufficiently recent monthly observation for {d}")
                seen = period.strftime("%Y-%m")
                kind = "MONTHLY_CARRIED_FORWARD"
            check(plausible(item), f"Invalid yield at {d}")
            yield (
                d.isoformat(),
                f"{item:.4f}",
                kind,
                source,
                seen,
                detail,
                str(age),
                status,
                "1" if kind == "DAILY_OBSERVED" else "0",
            )


    def verify(path, start, end, fbil):
        counts = Counter()
        by_source = Counter()
        post_monthly = 0
        with path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            check(tuple(next(reader, ())) == HEADER, "Unexpected CSV columns")
            for day in days(start, end):
                row = next(reader, None)
                check(row and len(row) == len(HEADER) and all(x.strip() for x in row), f"Missing field at {day}")
                stamp, value, kind, source, seen, detail, age, status, direct = row
                check(stamp == day.isoformat(), f"Missing or duplicate date at {day}")
                check(plausible(num(value)), f"Invalid saved yield at {day}")
                if kind == "MONTHLY_CARRIED_FORWARD":
                    ref = month_end(tuple(map(int, seen.split("-"))))
                    check(
                        source in ("RBI_MONTH_END_10Y", "OECD_MONTHLY_AVG") and direct == "0" and ref < day,
                        "Improperly labelled monthly observation",
                    )
                    post_monthly += int(day >= FBIL_FIRST + timedelta(days=MAX_HOLD))
                else:
                    ref = date.fromisoformat(seen)
                    check(
                        source == "FBIL_PAR_YIELD_10Y" and ref in fbil and value == f"{fbil[ref]:.4f}",
                        "A daily yield disagrees with the source date",
                    )
                    check(0 <= (day - ref).days <= MAX_HOLD, "Daily quote is stale or from the future")
                    check(
                        kind == ("DAILY_OBSERVED" if day == ref else "CARRIED_FORWARD")
                        and direct == str(int(day == ref)),
                        "Incorrect daily observation flag",
                    )
                check(int(age) == (day - ref).days, "Wrong observation age")
                check((direct == "1") == (day in fbil), "A direct daily quote was lost or invented")
                counts[kind] += 1
                by_source[source] += 1
            check(next(reader, None) is None, "Extra dates in output file")
        check(sum(counts.values()) == (end - start).days + 1, "Wrong daily row count")
        return counts, by_source, post_monthly


    def write_csv(path, args, fbil, rbi, oecd, reasons):
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                dir=path.parent,
                suffix=".tmp",
                prefix="gsec_",
                delete=False,
                encoding="utf-8",
                newline="",
            ) as f:
                tmp = Path(f.name)
                writer = csv.writer(f, lineterminator="\n")
                writer.writerow(HEADER)
                writer.writerows(build_daily(args.start, args.end, fbil, rbi, oecd, reasons))
            counts, by_source, post = verify(tmp, args.start, args.end, fbil)
            if args.require_daily:
                check(
                    not post,
                    f"{post} dates need a monthly fallback after the first FBIL week. "
                    "Supply more valid workbooks or omit --require-daily to keep flagged proxies.",
                )
            if path.is_file() and not args.ignore_previous:
                prior = previous_daily(path, args.start, args.end)
                check(
                    not set(prior).difference(fbil),
                    "The current run would lose earlier daily observations. Use --output-dir to compare runs.",
                )
            os.replace(tmp, path)
            return counts, by_source, post
        except PermissionError as e:
            raise RuntimeError(f"Close {path.name} in Excel and make sure the output folder is writable.") from e
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


    def run(args):
        check(
            DEFAULT_START <= args.start <= args.end <= DEFAULT_END,
            "Use an inclusive range within 2012-01-01 to 2026-11-30.",
        )
        check(
            1 <= args.workers <= 8 and 1 <= args.timeout <= 120,
            "Use 1 to 8 workers and a timeout of 1 to 120 seconds.",
        )
        if args.cache_dir and not args.cache_dir.is_dir() and not args.fetch_missing:
            raise ValueError("The explicitly selected --cache-dir does not exist. Point it to .fbil_cache.")
        if args.input_dir:
            check(args.input_dir.is_dir(), "Input folder does not exist. Check --input-dir.")
        if args.fbil_url:
            check(
                args.fetch_missing and args.fbil_url.startswith("https://") and "{date}" in args.fbil_url,
                "An alternate URL needs --fetch-missing, HTTPS and a {date} placeholder.",
            )
        output = args.output_dir.resolve() / OUT_CSV.name
        print("1/4  Checking monthly observations", flush=True)
        rbi, oecd = get_monthly(args)
        print("2/4  Reading existing G-Sec workbooks", flush=True)
        first = max(FBIL_FIRST, args.start - timedelta(days=MAX_HOLD))
        fbil, reasons = {}, {}
        if args.end >= first:
            fbil, reasons = local_observations(args, first, args.end, output)
            if args.fetch_missing:
                repair_missing(args, first, args.end, fbil, reasons)
            elif not fbil:
                print("  WARNING  No verified FBIL observations found. Output will contain only monthly proxies.")
                print("  Place the script next to .fbil_cache or point --input-dir to your authorised workbooks.")
        print("3/4  Building one row per calendar day", flush=True)
        print("4/4  Checking dates, source labels, observation ages and yields", flush=True)
        counts, by_source, post = write_csv(output, args, fbil, rbi, oecd, reasons)
        print(
            f"\nDONE  {sum(counts.values()):,} dates from {args.start} through {args.end}. No blanks or duplicate dates."
        )
        for kind in ("DAILY_OBSERVED", "CARRIED_FORWARD", "MONTHLY_CARRIED_FORWARD"):
            print(f"  {kind:<27} {counts[kind]:>6,}")
        print("  Sources  " + ", ".join(f"{k}={v}" for k, v in sorted(by_source.items())))
        if fbil:
            print(f"  FBIL date span  {min(fbil)} to {max(fbil)}")
        if post:
            print(f"  WARNING  {post:,} calendar dates after the first FBIL week used a monthly proxy.")
            print("  To improve coverage, supply authorised .xls/.xlsx files using --input-dir.")
        print("  For actual daily closes, select is_daily_observation = 1.")
        print("  Saved", output)


    def main():
        p = argparse.ArgumentParser(
            description="Repair the India 10Y G-Sec daily file using your workbook cache."
        )
        p.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        p.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        p.add_argument("--cache-dir", type=Path, help="path to your existing .fbil_cache")
        p.add_argument("--input-dir", type=Path, help="a folder of FBIL workbooks or a FRED CSV for checking")
        p.add_argument("--output-dir", type=Path, default=OUT_DIR, help="directory for the single CSV")
        p.add_argument("--workers", type=int, default=3, help="parallel retrievals with --fetch-missing, 1 to 8")
        p.add_argument("--timeout", type=int, default=18, help="per-request HTTP timeout in seconds")
        mode = p.add_mutually_exclusive_group()
        mode.add_argument("--offline", action="store_true", help="read only local data, with no Internet calls")
        mode.add_argument(
            "--fetch-missing",
            action="store_true",
            help="retry absent and invalid FBIL dates only if your licence allows automated historical access",
        )
        p.add_argument("--fbil-url", help="optional permitted HTTPS download URL template with {date}")
        p.add_argument(
            "--require-daily", action="store_true", help="reject monthly proxies after the first FBIL week"
        )
        p.add_argument(
            "--ignore-previous",
            action="store_true",
            help="disregard any previous CSV and replace it after validation",
        )
        p.add_argument(
            "--self-test", action="store_true", help="offline regression tests without modifying the data folder"
        )
        args = p.parse_args()
        if args.self_test:
            with contextlib.redirect_stdout(io.StringIO()):
                self_test()
            print(
                "SELF-TEST PASS | workbook parsing, source checks, cache recovery, 5,448 dates and safe CSV write"
            )
        else:
            run(args)


    def _test_xlsx(rows, sheet="Par Yield"):
        """Tiny valid workbook for the offline test."""
        strings, xml_rows = [], []
        for r_i, row in enumerate(rows, 1):
            cells = []
            for c_i, value in enumerate(row):
                ref = chr(65 + c_i) + str(r_i)
                if isinstance(value, str):
                    strings.append(value)
                    cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
                elif value is not None:
                    cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            xml_rows.append(f'<row r="{r_i}">{"".join(cells)}</row>')
        ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(
                "xl/workbook.xml",
                f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/'
                f'2006/relationships"><sheets><sheet name="Prices" sheetId="1" r:id="rId1"/>'
                f'<sheet name="{sheet}" sheetId="2" r:id="rId2"/></sheets></workbook>',
            )
            z.writestr(
                "xl/_rels/workbook.xml.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                '2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
            )
            z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData/></worksheet>")
            z.writestr(
                "xl/worksheets/sheet2.xml",
                f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>',
            )
            z.writestr(
                "xl/sharedStrings.xml",
                f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>",
            )
        return buf.getvalue()


    def self_test():
        from types import SimpleNamespace

        d = date(2018, 7, 6)
        legacy = _test_xlsx(
            [
                ["FBIL GOI Base/Par Yield as on 06 Jul, 2018"],
                ["Maturity", "YTM (Semi-Annual)", "YTM (Annualized)"],
                [10, 0.075, 0.07640625],
                ["State Government Yield Curve"],
                ["Maturity", "YTM (Semi-Annual)", "YTM (Annualized)"],
                [10, 8.0, 8.16],
            ],
            "Par-Yield",
        )
        modern = _test_xlsx(
            [
                ["Report date", "04-Sep-2026"],
                ["Tenor (Year)", "YTM Semi", "Annualised"],
                ["10 Years", 6.98, 7.10],
            ],
            "Par Yield",
        )
        check(parse_fbil(legacy) == (d, 7.5), "Maturity/percent/state-curve regression")
        check(parse_fbil(modern) == (date(2026, 9, 4), 6.98), "Tenor/date regression")
        check(
            text_date("FBIL Base/Par Yield as on March 28, 2018") == date(2018, 3, 28), "Legacy date regression"
        )
        for bad in (
            _test_xlsx([["Tenor", "Semi", "Annual"], [10, 6.9, 8.30]]),
            _test_xlsx([["Tenor", "Semi", "Annual"], [10, 7, 7.12]], "SDL"),
            _test_xlsx([["Tenor", "Semi", "Annual"], [10.25, 7, 7.12]]),
            b"NO_FILE",
            b"<html>",
        ):
            try:
                parse_fbil(bad)
            except ValueError:
                pass
            else:
                raise AssertionError("Invalid or wrong table accepted")
        rbi, oecd = monthly_edition()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = SimpleNamespace(
                cache_dir=root,
                input_dir=None,
                start=DEFAULT_START,
                end=DEFAULT_END,
                ignore_previous=False,
                fbil_url=None,
                timeout=5,
                workers=2,
                require_daily=False,
            )
            original = root / "2018-07-06.xlsx"
            original.write_bytes(b"NO_FILE")
            (root / "2018-07-05.xlsx").write_bytes(legacy)
            (root / "2018-07-04.xlsx").write_bytes(b"PK\x03\x04damaged")
            (root / "2026-09-04.xls").write_bytes(modern)
            obs, status = local_observations(args, FBIL_FIRST, DEFAULT_END, None)
            check(
                status[d] == "OLD_NO_FILE" and status[d - DAY] == "DATE_MISMATCH" and len(obs) == 1,
                "Cache invalidation or stale date test failed",
            )
            repair_missing(args, d, d, obs, status, get=lambda url, timeout: legacy)
            check(obs[d] == 7.5 and original.read_bytes() == b"NO_FILE", "Repair test failed")
            out = root / "output" / OUT_CSV.name
            counts, _, _ = write_csv(out, args, obs, rbi, oecd, status)
            check(sum(counts.values()) == 5448 and counts["DAILY_OBSERVED"] == 2, "Daily calendar test failed")
            rows = list(build_daily(d - DAY, d + 8 * DAY, obs, rbi, oecd, status))
            check(
                rows[0][2] == "MONTHLY_CARRIED_FORWARD"
                and rows[1][2] == "DAILY_OBSERVED"
                and rows[2][2] == "CARRIED_FORWARD"
                and rows[-1][2] == "MONTHLY_CARRIED_FORWARD",
                "Carry limit test failed",
            )
            check(previous_daily(out, DEFAULT_START, DEFAULT_END) == obs, "Prior observations lost")
            before = out.read_bytes()
            args.require_daily = True
            try:
                write_csv(out, args, obs, rbi, oecd, status)
            except ValueError:
                pass
            else:
                raise AssertionError("Strict coverage check failed")
            check(before == out.read_bytes(), "An unsuccessful run altered existing output")


    # Calendar month, RBI HSIE 10-year month-end SGL (%), OECD/FRED benchmark (%).
    # A dash means the given RBI edition does not cover the period.
    MONTHLY = """2011-12 8.5459 8.56
2012-01 8.2878 8.235
2012-02 8.2000 8.1925
2012-03 8.5607 8.374
2012-04 8.6523 8.5875
2012-05 8.4599 8.565
2012-06 8.2269 8.204
2012-07 8.2631 8.09667
2012-08 8.3135 8.196
2012-09 8.1388 8.175
2012-10 8.2010 8.1475
2012-11 8.1981 8.20254
2012-12 8.2003 8.1375
2013-01 7.9417 7.8725
2013-02 7.9241 7.8375
2013-03 8.0102 7.91
2013-04 7.7879 7.83
2013-05 7.4803 7.502
2013-06 7.4604 7.40215
2013-07 8.2727 7.72438
2013-08 8.7830 8.328
2013-09 8.7629 8.6025
2013-10 8.7086 8.5725
2013-11 8.7178 8.86304
2013-12 8.7689 8.87537
2014-01 8.8698 8.76454
2014-02 8.9384 8.8125
2014-03 8.8776 8.8375
2014-04 8.8902 8.9875
2014-05 8.6867 8.75292
2014-06 8.7536 8.6336
2014-07 8.4928 8.6559
2014-08 8.6252 8.56064
2014-09 8.5270 8.49115
2014-10 8.2997 8.40188
2014-11 8.1234 8.18685
2014-12 7.9171 7.95592
2015-01 7.6873 7.79366
2015-02 7.7655 7.7342
2015-03 7.7991 7.8208
2015-04 7.8904 7.83697
2015-05 7.6433 7.85218
2015-06 7.8697 7.80523
2015-07 7.8050 7.81692
2015-08 8.0541 7.78597
2015-09 7.5300 7.73205
2015-10 7.9202 7.5969
2015-11 8.0698 7.7452
2015-12 8.0940 7.79157
2016-01 7.5187 7.66876
2016-02 7.6385 7.72002
2016-03 7.4025 7.58477
2016-04 7.8721 7.43606
2016-05 7.4650 7.2793
2016-06 7.7834 7.50263
2016-07 7.4091 7.35092
2016-08 7.1140 7.14185
2016-09 6.8096 6.86438
2016-10 6.8216 6.78453
2016-11 6.3049 6.613
2016-12 7.1725 6.52812
2017-01 7.1485 6.7918
2017-02 7.0912 6.9794
2017-03 7.0563 7.11756
2017-04 7.2155 7.16485
2017-05 6.5111 7.1144
2017-06 6.5899 6.58302
2017-07 6.5521 6.54905
2017-08 6.5426 6.6025
2017-09 6.8192 6.72384
2017-10 7.0257 6.94395
2017-11 7.2457 7.16575
2017-12 7.5236 7.35076
2018-01 7.3682 7.21973
2018-02 7.7024 7.57127
2018-03 7.4205 7.60806
2018-04 7.8013 7.54788
2018-05 7.9322 7.84607
2018-06 7.9955 7.93574
2018-07 7.7412 7.80063
2018-08 8.0122 7.82458
2018-09 8.0126 8.01908
2018-10 7.8403 7.92485
2018-11 7.6881 7.78462
2018-12 7.4371 7.37335
2019-01 7.2860 7.34735
2019-02 7.4549 7.4312
2019-03 7.3701 7.41366
2019-04 7.4637 7.42108
2019-05 7.1255 7.3271
2019-06 6.9339 6.96805
2019-07 6.5758 6.59772
2019-08 6.7059 6.61912
2019-09 6.8308 6.81335
2019-10 6.8661 6.5418
2019-11 6.5906 6.63498
2019-12 6.9177 6.84858
2020-01 6.8418 6.8218
2020-02 6.6498 6.65965
2020-03 6.7345 6.70158
2020-04 6.5494 6.76515
2020-05 5.7724 5.91544
2020-06 5.9810 5.8551
2020-07 5.6933 5.81452
2020-08 6.1034 6.0105
2020-09 6.1024 6.02468
2020-10 5.8822 5.94484
2020-11 5.8348 5.8952
2020-12 5.9834 5.8929
2021-01 6.0710 5.94162
2021-02 6.3372 6.1935
2021-03 6.3841 6.35077
2021-04 6.3567 6.2801
2021-05 6.2584 6.22537
2021-06 6.3928 6.26767
2021-07 6.2295 6.20842
2021-08 6.3714 6.28033
2021-09 6.2822 6.1883
2021-10 6.4719 6.35978
2021-11 6.3824 6.35438
2021-12 6.5234 6.44032
2022-01 6.7278 6.64302
2022-02 6.8157 6.75047
2022-03 6.8363 6.81982
2022-04 7.1769 7.1058
2022-05 7.4761 7.38565
2022-06 7.3776 7.52963
2022-07 7.4239 7.40206
2022-08 7.2079 7.27475
2022-09 7.4558 7.28037
2022-10 7.4402 7.46493
2022-11 7.3104 7.35757
2022-12 7.3310 7.29416
2023-01 7.3781 7.39
2023-02 7.4412 7.33453
2023-03 7.3433 7.36
2023-04 7.1776 7.18
2023-05 7.0575 7.0125
2023-06 7.1268 7.054
2023-07 7.1984 7.1125
2023-08 7.1569 7.185
2023-09 7.2373 7.172
2023-10 7.3773 7.35
2023-11 7.3166 7.27
2023-12 7.2041 7.224
2024-01 7.1630 7.2025
2024-02 7.0824 7.09
2024-03 7.0667 7.068
2024-04 7.1753 7.15
2024-05 7.0067 7.054
2024-06 7.0480 7.0225
2024-07 6.9773 7.0075
2024-08 6.9035 6.91
2024-09 6.7723 6.8325
2024-10 6.8383 6.785
2024-11 6.7850 6.812
2024-12 6.7764 6.7775
2025-01 6.7077 6.758
2025-02 6.7443 6.7325
2025-03 6.6146 6.6825
2025-04 6.4029 6.455
2025-05 6.2201 6.272
2025-06 6.3687 6.3075
2025-07 6.4232 6.35
2025-08 6.6447 6.522
2025-09 6.6402 6.585
2025-10 6.6252 6.482
2025-11 6.6028 6.5375
2025-12 6.6590 6.6325
2026-01 6.7797 6.732
2026-02 6.7119 6.77
2026-03 7.0782 6.84
2026-04 7.0796 7.05
2026-05 7.0267 7.02
2026-06 6.7362 6.89
2026-07 - 6.78
2026-08 - 6.84
2026-09 - 7.06
2026-10 - 7.38"""
    MONTHLY_HASH = "6af5a483de06152b533833935c124912385da4e05d87c109f9663a6dea91a4b7"


    def _entry():
        try:
            main()
        except KeyboardInterrupt:
            print("Stopped. Existing output and valid cached workbooks are retained.", file=sys.stderr)
            sys.exit(130)
        except (ValueError, OSError, RuntimeError, csv.Error) as exc:
            print("\nNo output replaced. " + str(exc), file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 08  US VIX
#     original script: dataset_08_us_vix/08_download_us_vix_daily.py
# ================================================================================================
@indicator('08', 'US VIX', 'dataset_08_us_vix', 'dataset_08_us_vix_daily/us_vix_daily.csv')
def dataset_08_us_vix(here):
    """Dataset 08 - US Cboe Volatility Index (VIX), daily, no blank days.

    Output (one file in one folder, beside this script):
      dataset_08_us_vix_daily/us_vix_daily.csv
      date, us_vix_index, value_type, source, observed_on, confirmed_by

    Sources (both publish Cboe's VIX closing value; checked against each other day by day):
      CBOE_VIX_HISTORY  Cboe Global Markets, VIX_History.csv  (official file, open/high/low/close, 1990-01-02 on)
      FRED_VIXCLS       Federal Reserve Bank of St. Louis, series VIXCLS (Cboe close, 1990-01-02 on)

    How each day gets its value:
      both sources agree                 -> Cboe value, confirmed_by FRED_VIXCLS
      they differ, FRED inside the day's
        high-low range in Cboe's file    -> FRED value (it matches the close the press reported, e.g. 27 Nov,
                                            30 Nov and 1 Dec 2026), confirmed_by CBOE_DAY_RANGE
      they differ otherwise              -> Cboe value, confirmed_by FRED_DIFFERS
      only one source has the day        -> that value, confirmed_by SINGLE_SOURCE
      no close that day (weekend, US     -> last published close, value_type CARRIED_FORWARD,
        holiday, market closure)            observed_on shows its date (no future data is used)

    VIX starts on 2 January 1990, the first close Cboe ever published, so the file starts there.
    Since mid-2022 Cboe also publishes readings on most US holidays; they are kept as observed values.

    Python 3.9+, standard library only.
      python 08_download_us_vix_daily.py
      python 08_download_us_vix_daily.py --self-test
      python 08_download_us_vix_daily.py --input-dir saved_files      (if downloads are blocked)
    """

    import argparse
    import csv
    import gzip
    import io
    import os
    import re
    import sys
    import tempfile
    import time
    from collections import Counter
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_08_us_vix_daily" / "us_vix_daily.csv"
    HEADER = ["date", "us_vix_index", "value_type", "source", "observed_on", "confirmed_by"]
    FIRST_VIX = date(1990, 1, 2)
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    TOL = 0.005
    DATE_RE = re.compile(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{2,4}$")

    URLS = {
        "CBOE_VIX_HISTORY": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv",
                             "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"),
        "FRED_VIXCLS": ("https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS",),
    }
    AGENTS = ("Mozilla/5.0 (compatible; AcademicVIXResearchCollector/1.0)",
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36",
              None)

    # Closes checked by hand in Cboe's file and in FRED (2026 values also match press reports).
    ANCHORS = {date(1990, 1, 2): 17.24, date(1990, 8, 23): 36.47, date(2008, 11, 20): 80.86,
               date(2020, 3, 16): 82.69, date(2024, 8, 5): 38.57, date(2025, 4, 8): 52.33,
               date(2026, 11, 20): 35.89, date(2026, 11, 26): 26.80}

    MANUAL_HELP = """Save these two files with your browser into one folder:
  https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv
  https://fred.stlouisfed.org/graph/fredgraph.csv?id=VIXCLS
then run:  python 08_download_us_vix_daily.py --input-dir <that folder>"""


    # ---------------------------------------------------------------- download
    def fetch(urls):
        errors = []
        for url in urls:
            for agent in AGENTS:
                headers = {"Accept": "text/csv,text/plain,*/*"}
                if agent:
                    headers["User-Agent"] = agent
                for attempt in range(2):
                    try:
                        with urlopen(Request(url, headers=headers), timeout=60) as resp:
                            raw = resp.read()
                        if raw[:2] == b"\x1f\x8b":
                            raw = gzip.decompress(raw)
                        text = raw.decode("utf-8-sig", "replace")
                        if text.lstrip()[:1] != "<":
                            return text
                        errors.append(f"web page instead of data from {url}")
                        break
                    except HTTPError as exc:
                        errors.append(f"HTTP {exc.code} from {url} ({'own agent' if agent else 'default agent'})")
                        if exc.code in (401, 403, 404, 429):
                            break
                    except (URLError, OSError) as exc:
                        errors.append(f"{type(exc).__name__} for {url}: {exc}")
                    time.sleep(2 * (attempt + 1))
        raise RuntimeError("; ".join(errors[-3:]))


    # ---------------------------------------------------------------- parsing
    def num(text, strict=True):
        text = (text or "").strip()
        if text in ("", ".", "NaN", "nan", "ND", "N/A"):
            return None
        value = float(text)
        if 1 < value < 200:
            return value
        if strict:
            raise ValueError(f"implausible VIX value {value}")
        return None


    def date_reader(samples):
        """Dates may be YYYY-MM-DD (FRED), MM/DD/YYYY (Cboe) or DD-MM-YYYY (after an Excel re-save)."""
        parts = [re.split(r"[/\-.]", s.strip()) for s in samples]
        short = [p for p in parts if len(p[0]) <= 2]
        day_first = any(int(p[0]) > 12 for p in short)
        if day_first and any(int(p[1]) > 12 for p in short):
            raise ValueError("dates mix day-first and month-first formats")

        def read(text):
            p = re.split(r"[/\-.]", text.strip())
            if len(p[0]) == 4:
                return date(int(p[0]), int(p[1]), int(p[2]))
            d, m = (p[0], p[1]) if day_first else (p[1], p[0])
            y = int(p[2]) + (0 if len(p[2]) == 4 else 1900 if int(p[2]) >= 50 else 2000)
            return date(y, int(m), int(d))
        return read


    def read_table(text):
        if text.lstrip()[:1] == "<":
            raise ValueError("received a web page, not a data file (site blocked the request)")
        rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
        for i, row in enumerate(rows):
            head = [c.strip().upper() for c in row]
            if "DATE" in head or "OBSERVATION_DATE" in head:
                di = head.index("DATE") if "DATE" in head else head.index("OBSERVATION_DATE")
                body = [r for r in rows[i + 1:] if len(r) == len(head) and DATE_RE.match(r[di].strip())]
                return head, body
        raise ValueError("no header row with a DATE column")


    def parse_cboe(text):
        """date -> (close, day low, day high)."""
        head, rows = read_table(text)
        if "CLOSE" not in head:
            raise ValueError("no CLOSE column; not Cboe's VIX_History.csv")
        di, ci = head.index("DATE"), head.index("CLOSE")
        li, hi = (head.index(k) if k in head else ci for k in ("LOW", "HIGH"))
        to_date, out = date_reader([r[di] for r in rows]), {}
        for r in rows:
            close = num(r[ci])
            if close is None:
                continue
            low, high = num(r[li], False) or close, num(r[hi], False) or close
            out[to_date(r[di])] = (close, min(low, close), max(high, close))
        return out


    def parse_fred(text):
        """date -> (close, close, close)."""
        head, rows = read_table(text)
        if "VIXCLS" not in head:
            raise ValueError("no VIXCLS column; not FRED's VIX file")
        di, vi = head.index("DATE") if "DATE" in head else head.index("OBSERVATION_DATE"), head.index("VIXCLS")
        to_date, out = date_reader([r[di] for r in rows]), {}
        for r in rows:
            value = num(r[vi])
            if value is not None:
                out[to_date(r[di])] = (value, value, value)
        return out


    PARSERS = {"CBOE_VIX_HISTORY": parse_cboe, "FRED_VIXCLS": parse_fred}


    def check_anchors(name, series):
        hits = 0
        for day, value in ANCHORS.items():
            if day in series:
                if abs(series[day][0] - value) > TOL:
                    raise ValueError(f"{day} reads {series[day][0]}, but Cboe published {value}")
                hits += 1
        if hits < 2:
            raise ValueError(f"only {hits} of the hand-checked dates found; file is incomplete or not VIX")


    # ---------------------------------------------------------------- combine
    def combine(sources):
        cboe, fred = sources.get("CBOE_VIX_HISTORY", {}), sources.get("FRED_VIXCLS", {})
        picked, stats = {}, Counter()
        for day in set(cboe) | set(fred):
            c, f = cboe.get(day), fred.get(day)
            if c and f:
                close, low, high = c
                if abs(close - f[0]) <= TOL:
                    picked[day], key = (close, "CBOE_VIX_HISTORY", "FRED_VIXCLS"), "agree"
                elif low - TOL <= f[0] <= high + TOL:
                    picked[day], key = (f[0], "FRED_VIXCLS", f"CBOE_DAY_RANGE (Cboe file close {close:.2f})"), "fred_in_range"
                else:
                    picked[day], key = (close, "CBOE_VIX_HISTORY", f"FRED_DIFFERS (FRED {f[0]:.2f})"), "fred_outside"
            else:
                name = "CBOE_VIX_HISTORY" if c else "FRED_VIXCLS"
                picked[day], key = ((c or f)[0], name, "SINGLE_SOURCE"), "only_" + name
            stats[key] += 1
        shared = stats["agree"] + stats["fred_in_range"] + stats["fred_outside"]
        if shared > 100 and stats["agree"] < 0.8 * shared:
            raise ValueError(f"Cboe and FRED agree on only {stats['agree']} of {shared} shared days; "
                             "a file is misaligned or not the VIX close")
        return picked, stats


    def coverage_problem(picked, start, end):
        days = sorted(d for d in picked if d <= end)
        if not days:
            return "no VIX closes found"
        if days[0] > max(start, FIRST_VIX) + timedelta(7):
            return f"data begin only on {days[0]} (VIX begins {FIRST_VIX})"
        if (end - days[-1]).days > 4:
            return f"data stop on {days[-1]}, before {end}"
        gaps = [(a, b) for a, b in zip(days, days[1:]) if b >= start and (b - a).days > 7]
        if gaps:
            return "gaps longer than a week: " + ", ".join(f"{a} to {b}" for a, b in gaps[:5])
        return None


    def build_daily(picked, start, end):
        rows, last, day = [], None, min(picked)
        while day <= end:
            if day in picked:
                last = day
            if day >= start:
                value, source, confirmed = picked[last]
                rows.append([day.isoformat(), f"{value:.2f}",
                             "DAILY_OBSERVED" if last == day else "CARRIED_FORWARD",
                             source, last.isoformat(), confirmed])
            day += timedelta(1)
        return rows


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    # ---------------------------------------------------------------- run
    def load(input_dir=None):
        found = {}
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if not (path.is_file() and path.suffix.lower() in (".csv", ".txt")):
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                for name, parser in PARSERS.items():
                    try:
                        series = parser(text)
                    except (ValueError, IndexError):
                        continue
                    print(f"  {path.name}: {name}")
                    if len(series) > len(found.get(name, {})):
                        found[name] = series
        else:
            for name, urls in URLS.items():
                try:
                    found[name] = PARSERS[name](fetch(urls))
                    print(f"  {name}: downloaded")
                except RuntimeError as exc:
                    print(f"  {name}: not reached ({exc})")
                except (ValueError, IndexError) as exc:
                    print(f"  {name}: downloaded but unreadable ({exc})")
        sources = {}
        for name, series in found.items():
            try:
                check_anchors(name, series)
                sources[name] = series
                print(f"  {name}: {len(series)} closes, {min(series)} to {max(series)}, check dates OK")
            except ValueError as exc:
                print(f"  {name}: not used - {exc}")
        return sources


    def run(start, end, input_dir=None, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        sources = load(input_dir)
        if not sources:
            raise RuntimeError("No source could be used.\n" + MANUAL_HELP)
        if len(sources) == 1:
            print(f"  NOTE: only {next(iter(sources))} is available, so days cannot be cross-checked.")

        print("Step 2/3  Cross-checking and building the daily calendar")
        picked, stats = combine({n: {d: v for d, v in s.items() if d <= end} for n, s in sources.items()})
        problem = coverage_problem(picked, start, end)
        if problem:
            raise RuntimeError(f"{problem}. Nothing was written.\n{MANUAL_HELP}")
        if start < FIRST_VIX:
            print(f"  VIX begins on {FIRST_VIX}; the file starts there.")
        start = max(start, min(picked))
        rows = build_daily(picked, start, end)
        assert all(r[1] for r in rows) and len(rows) == (end - start).days + 1

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        types = Counter(r[2] for r in rows)
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values")
        print(f"  DAILY_OBSERVED {types['DAILY_OBSERVED']}, CARRIED_FORWARD {types['CARRIED_FORWARD']}")
        if len(sources) == 2:
            print(f"  Cboe and FRED agree on {stats['agree']} days; FRED close used on {stats['fred_in_range']} "
                  f"(inside Cboe's day range); Cboe kept on {stats['fred_outside']}")
            print(f"  Days in one source only: Cboe {stats['only_CBOE_VIX_HISTORY']}, FRED {stats['only_FRED_VIXCLS']}")
        changed = sorted(d for d, v in picked.items() if v[2].startswith(("CBOE_DAY_RANGE", "FRED_DIFFERS")))
        if changed:
            print("  Days where the two differed: " + ", ".join(d.isoformat() for d in changed[-10:]))
        print(f"  Last close: {rows[-1][1]} (observed {rows[-1][4]})")
        return rows


    # ---------------------------------------------------------------- self-test
    def self_test():
        days = [date(1990, 1, 2) + timedelta(i) for i in range(270)]
        days = [d for d in days if d.weekday() < 5]
        closes = {d: 15 + (d.toordinal() % 7) for d in days}
        closes.update({date(1990, 1, 2): 17.24, date(1990, 8, 23): 36.47})
        gap, fred_only, in_rng, out_rng = date(1990, 3, 1), date(1990, 3, 8), date(1990, 4, 5), date(1990, 4, 6)
        cboe_lines = ["DATE,OPEN,HIGH,LOW,CLOSE"] + [
            f"{d:%m/%d/%Y},{v:.6f},{v + 1:.6f},{v - 1:.6f},{v:.6f}"
            for d, v in closes.items() if d not in (gap, fred_only)]
        fred_vals = {**closes, in_rng: closes[in_rng] + 0.4, out_rng: closes[out_rng] + 3}
        fred_lines = ["observation_date,VIXCLS"] + [
            f"{d:%d-%m-%Y},{'' if d == gap else f'{v:.2f}'}" for d, v in fred_vals.items()]

        # Parsing: Cboe month-first, FRED re-saved day-first; bad files rejected.
        cboe, fred = parse_cboe("\n".join(cboe_lines)), parse_fred("\n".join(fred_lines))
        assert cboe[date(1990, 8, 23)][0] == 36.47 and fred[date(1990, 8, 23)][0] == 36.47
        for bad in ("<html>Access denied</html>", "observation_date,OTHER\n1990-01-02,17.24"):
            try:
                parse_fred(bad)
                raise AssertionError("bad file accepted")
            except ValueError:
                pass
        try:
            check_anchors("x", {date(1990, 1, 2): (18.0,), date(1990, 8, 23): (36.47,)})
            raise AssertionError("wrong anchor accepted")
        except ValueError:
            pass

        # Combining rules.
        picked, stats = combine({"CBOE_VIX_HISTORY": cboe, "FRED_VIXCLS": fred})
        assert picked[in_rng][1] == "FRED_VIXCLS" and picked[in_rng][2].startswith("CBOE_DAY_RANGE")
        assert picked[out_rng][1] == "CBOE_VIX_HISTORY" and picked[out_rng][2].startswith("FRED_DIFFERS")
        assert picked[fred_only][2] == "SINGLE_SOURCE" and gap not in picked

        # Full run from a folder, then the calendar: no blanks, no look-ahead.
        end = days[-1]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "VIX_History.csv").write_text("\n".join(cboe_lines))
            (folder / "fredgraph.csv").write_text("\n".join(fred_lines))
            out = folder / "out" / "us_vix_daily.csv"
            run(DEFAULT_START, end, folder, out)
            rows = list(csv.DictReader(out.open()))
            assert rows[0]["date"] == "1990-01-02" and rows[-1]["date"] == end.isoformat()
            assert all(r["us_vix_index"] and r["observed_on"] <= r["date"] for r in rows)
            gap_row = next(r for r in rows if r["date"] == gap.isoformat())
            assert gap_row["value_type"] == "CARRIED_FORWARD" and gap_row["observed_on"] == "1990-02-28"
            sat = next(r for r in rows if r["date"] == "1990-01-06")
            assert sat["observed_on"] == "1990-01-05" and sat["value_type"] == "CARRIED_FORWARD"
            try:
                run(DEFAULT_START, end + timedelta(30), folder, out)
                raise AssertionError("short data accepted")
            except RuntimeError:
                pass
        holes = {d: v for d, v in picked.items() if not date(1990, 5, 1) <= d <= date(1990, 5, 20)}
        assert "gaps longer" in coverage_problem(holes, date(1990, 1, 2), end)
        print("\nSELF-TEST PASS: both file formats, Excel-style dates, web-page and wrong-value rejection,")
        print("source agreement rules, carry-forward without look-ahead, gap and end-date checks.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 08: daily US Cboe VIX, 1990 to 30 Nov 2026")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with VIX_History.csv and/or FRED VIXCLS csv saved in a browser")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 09  India CPI
#     original script: dataset_09__india_cpi/09_download_india_cpi_daily.py
# ================================================================================================
@indicator('09', 'India CPI', 'dataset_09__india_cpi', 'dataset_09_india_cpi_daily/india_cpi_daily.csv')
def dataset_09_india_cpi(here):
    """Dataset 09 - India CPI, daily calendar 1990-01-01 to 2026-11-30, no blank cells.

    CPI is compiled once a month, so no source publishes a "daily CPI". Each day here carries
    the latest CPI figure that had been PUBLISHED before that day. The day after each official
    release the value steps up, so the file never uses a number before the public could see it.

    Output (one file in one folder, beside this script):
      dataset_09_india_cpi_daily/india_cpi_daily.csv
      date,
      oecd_cpi_index_2015_100, oecd_cpi_yoy_pct, oecd_reference_month, oecd_released_on, oecd_source,
      india_cpi_mospi_2024_100, india_cpi_mospi_yoy_pct, mospi_reference_month, mospi_released_on,
      mospi_index_source, mospi_yoy_source

    Sources
      OECD_SDMX   OECD Data Explorer API, India CPI all items, 2015=100 (1957 to latest month).
                  OECD's India CPI is the Labour Bureau's CPI for Industrial Workers (CPI-IW), rebased.
      FRED        FRED series INDCPIALLMINMEI, OECD's older copy of the same series (to March 2025);
                  used to cross-check OECD month by month.
      MoSPI/PIB   Official CPI (Combined) press releases on pib.gov.in:
                  - December 2025 release: 2012=100 indices (Jan 2013 to Dec 2025) and official
                    year-on-year inflation (Jan 2014 to Dec 2025).
                  - October 2026 release (and September 2026 release as a cross-check): 2024=100
                    indices from Jan 2025 and official inflation from Jan 2026.
                  - MoSPI's published linking factor 0.5267 puts 2012-base months on the 2024 base.

    Release timing used (value enters on the day AFTER release, as releases come after market hours)
      MoSPI CPI   12th of the next month at 4:00 PM IST, or the next working day.
      CPI-IW/OECD last working day of the next month (Labour Bureau schedule).

    MoSPI's CPI began in 2011 (its 2012-base series in Jan 2013). For earlier months the MoSPI
    columns carry CPI-IW (the official all-India CPI of that time), rescaled to join the MoSPI
    level, and are marked CPI_IW_BACKCAST so they can be filtered out.

    Python 3.9+, standard library only.
      python 09_download_india_cpi_daily.py
      python 09_download_india_cpi_daily.py --self-test
      python 09_download_india_cpi_daily.py --input-dir saved_files   (pages/files saved in a browser)
    """

    import argparse
    import csv
    import gzip
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from datetime import date, timedelta
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_09_india_cpi_daily" / "india_cpi_daily.csv"
    HEADER = ["date", "oecd_cpi_index_2015_100", "oecd_cpi_yoy_pct", "oecd_reference_month",
              "oecd_released_on", "oecd_source", "india_cpi_mospi_2024_100", "india_cpi_mospi_yoy_pct",
              "mospi_reference_month", "mospi_released_on", "mospi_index_source", "mospi_yoy_source"]
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    LINK_FACTOR = 0.5267            # MoSPI: All-India Combined, 2012=100 -> 2024=100 (PIB, 12 Feb 2026)

    OECD_URLS = tuple(
        "https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/"
        f"IND.M.N.CPI.IX._T.N._Z?startPeriod=1987-01&format={fmt}" for fmt in ("jsondata", "csvfile"))
    FRED_URLS = ("https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDCPIALLMINMEI",)
    PIB_2012_URLS = ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=2213736&lang=1&reg=6",
                     "https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2213736&lang=1&reg=3")
    PIB_2024_URLS = (  # October 2026 release first, then September 2026 release (cross-check)
        ("https://www.pib.gov.in/PressReleasePage.aspx?PRID=2335416&reg=3&lang=1",
         "https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2335416&reg=3&lang=1"),
        ("https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2322244&lang=2&reg=48",
         "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2322244&reg=3&lang=1"),
    )
    AGENTS = ("Mozilla/5.0 (compatible; AcademicCPIDataCollector/2.0)",
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36",
              None)

    # Values checked by hand in the official publications.
    OECD_ANCHORS = {"1990-01": 14.42748, "2000-01": 35.73704, "2013-01": 84.53937,
                    "2025-03": 157.5517, "2026-09": 171.3237}
    M2012_INDEX_ANCHORS = {"2013-01": 104.6, "2020-04": 151.4, "2024-12": 195.4, "2025-12": 198.0}
    M2012_YOY_ANCHORS = {"2014-01": 8.60, "2025-10": 0.25, "2025-12": 1.33}
    M2024_INDEX_ANCHORS = {"2025-01": 101.67, "2026-01": 104.45, "2026-09": 109.49, "2026-10": 110.05}
    M2024_YOY_ANCHORS = {"2026-01": 2.74, "2026-09": 5.54, "2026-10": 6.09}

    MONTHS = {m: i for i, m in enumerate(
        ("JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
         "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"), 1)}
    SHORT = {m[:3]: i for m, i in MONTHS.items()}
    FIXED_HOLIDAYS = {(1, 26), (4, 14), (8, 15), (10, 2), (12, 25)}

    MANUAL_HELP = """If a site blocks the script, open these pages in a browser, save each one
(Ctrl+S, "Webpage, HTML only" for PIB pages) into one folder, then run with --input-dir <folder>:
  """ + OECD_URLS[0] + """
  """ + FRED_URLS[0] + """
  """ + PIB_2012_URLS[0] + """
  """ + PIB_2024_URLS[0][0]


    # ---------------------------------------------------------------- helpers
    def ym_add(ym, k):
        t = int(ym[:4]) * 12 + int(ym[5:7]) - 1 + k
        return f"{t // 12:04d}-{t % 12 + 1:02d}"


    def first_day(ym):
        return date(int(ym[:4]), int(ym[5:7]), 1)


    def mospi_release(ym):
        """12th of the next month, moved to the next working day."""
        day = first_day(ym_add(ym, 1)).replace(day=12)
        while day.weekday() >= 5 or (day.month, day.day) in FIXED_HOLIDAYS:
            day += timedelta(1)
        return day


    def cpi_iw_release(ym):
        """Last working day of the next month."""
        day = first_day(ym_add(ym, 2)) - timedelta(1)
        while day.weekday() >= 5 or (day.month, day.day) in FIXED_HOLIDAYS:
            day -= timedelta(1)
        return day


    def cell_num(text):
        text = (text or "").replace(",", "").replace(" ", " ").strip().rstrip("*#@ ").strip()
        try:
            return float(text)
        except ValueError:
            return None


    def check(name, series, anchors, tol, need=2):
        hits = 0
        for key, value in anchors.items():
            if key in series:
                if abs(series[key] - value) > tol:
                    raise ValueError(f"{name}: {key} reads {series[key]}, official figure is {value}")
                hits += 1
        if hits < need:
            raise ValueError(f"{name}: only {hits} hand-checked months found; file incomplete or wrong")


    # ---------------------------------------------------------------- download
    def fetch(urls):
        errors = []
        for url in urls:
            for agent in AGENTS:
                headers = {"Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
                if agent:
                    headers["User-Agent"] = agent
                for attempt in range(2):
                    try:
                        with urlopen(Request(url, headers=headers), timeout=90) as resp:
                            raw = resp.read()
                        if raw[:2] == b"\x1f\x8b":
                            raw = gzip.decompress(raw)
                        return raw.decode("utf-8-sig", "replace")
                    except HTTPError as exc:
                        errors.append(f"HTTP {exc.code} from {url.split('?')[0]}")
                        if exc.code in (401, 403, 404, 429):
                            break
                    except (URLError, OSError) as exc:
                        errors.append(f"{type(exc).__name__}: {exc}")
                    time.sleep(2 * (attempt + 1))
        raise RuntimeError("; ".join(errors[-3:]))


    # ---------------------------------------------------------------- parsers
    def parse_oecd(text):
        """OECD SDMX-JSON or SDMX-CSV -> {YYYY-MM: index}."""
        text = text.lstrip()
        out = {}
        if text.startswith("<"):
            raise ValueError("web page, not an OECD data file")
        if text.startswith("{"):
            doc = json.loads(text)
            if doc.get("errors"):
                raise ValueError(f"OECD error: {doc['errors']}")
            data = doc.get("data", doc)
            structure = data.get("structure") or (data.get("structures") or [None])[0]
            dims = structure["dimensions"]["observation"]
            tpos = next(i for i, d in enumerate(dims) if d["id"] == "TIME_PERIOD")
            periods = [v["id"] for v in dims[tpos]["values"]]
            dataset = data["dataSets"][0]
            series = list(dataset.get("series", {}).values())
            if len(series) > 1:
                raise ValueError("OECD returned more than one series")
            observations = series[0]["observations"] if series else dataset.get("observations", {})
            for key, value in observations.items():
                parts = key.split(":")
                idx = int(parts[tpos] if len(parts) == len(dims) else parts[-1])
                value = value[0] if isinstance(value, list) else value
                if value is not None:
                    out[periods[idx][:7]] = float(value)
        else:
            rows = list(csv.reader(io.StringIO(text)))
            head = [c.strip().upper() for c in rows[0]] if rows else []
            if "TIME_PERIOD" not in head or "OBS_VALUE" not in head:
                raise ValueError("not an OECD SDMX file")
            ti, vi = head.index("TIME_PERIOD"), head.index("OBS_VALUE")
            for r in rows[1:]:
                if len(r) > max(ti, vi) and cell_num(r[vi]) is not None:
                    out[r[ti].strip()[:7]] = cell_num(r[vi])
        if not out or not all(re.fullmatch(r"\d{4}-\d{2}", k) for k in out):
            raise ValueError("OECD file has no monthly values")
        return out


    def parse_fred(text):
        if text.lstrip().startswith("<"):
            raise ValueError("web page, not FRED's CSV file")
        rows = [r for r in csv.reader(io.StringIO(text)) if r]
        head = [c.strip().upper() for c in rows[0]] if rows else []
        if len(head) < 2 or "INDCPIALLMINMEI" not in head:
            raise ValueError("not FRED's INDCPIALLMINMEI file")
        vi, out = head.index("INDCPIALLMINMEI"), {}
        for r in rows[1:]:
            p = re.split(r"[/\-.]", r[0].strip())
            if len(p) != 3 or cell_num(r[vi]) is None:
                continue
            y, m = (p[0], p[1]) if len(p[0]) == 4 else (p[2], p[1])     # ISO or day-first (Excel)
            out[f"{int(y):04d}-{int(m):02d}"] = cell_num(r[vi])
        return out


    class Page(HTMLParser):
        def __init__(self, text):
            super().__init__(convert_charrefs=True)
            self.rows, self.text, self._row, self._cell, self._skip = [], [], None, None, 0
            self.feed(text)
            self.upper = " ".join(" ".join(self.text).split()).upper()

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._skip += 1
            elif tag == "tr":
                self._row = []
            elif tag in ("td", "th") and self._row is not None:
                self._cell = []

        def handle_endtag(self, tag):
            if tag in ("script", "style") and self._skip:
                self._skip -= 1
            elif tag in ("td", "th") and self._cell is not None:
                self._row.append(" ".join("".join(self._cell).split()))
                self._cell = None
            elif tag == "tr" and self._row is not None:
                if self._row:
                    self.rows.append(self._row)
                self._row = None

        def handle_data(self, data):
            if not self._skip:
                self.text.append(data)
                if self._cell is not None:
                    self._cell.append(data)


    def parse_pib_2012(text):
        """MoSPI 2012-base release -> (index {YYYY-MM}, official yoy {YYYY-MM})."""
        page = Page(text)
        if not re.search(r"BASE\s*2012\s*=\s*100", page.upper) or "CONSUMER PRICE INDEX" not in page.upper:
            raise ValueError("not a MoSPI CPI release on base 2012")
        index, yoy = {}, {}
        for row in page.rows:
            if len(row) < 13 or not re.fullmatch(r"20\d\d", row[0].strip()):
                continue
            vals = [cell_num(c) for c in row[1:13]]
            nums = [v for v in vals if v is not None]
            if not nums:
                continue
            target, lo, hi = (index, 50, 400) if min(nums) > 50 else (yoy, -30, 50)
            for month, value in enumerate(vals, 1):
                if value is None or not lo < value < hi:
                    continue
                key = f"{row[0].strip()}-{month:02d}"
                if key in target and abs(target[key] - value) > 1e-9:
                    raise ValueError(f"page gives two different values for {key}")
                target[key] = value
        if not index or not yoy:
            raise ValueError("2012-base time-series tables not found on the page")
        return index, yoy


    def parse_pib_2024(text):
        """MoSPI 2024-base release -> (release month, index {YYYY-MM}, official yoy {YYYY-MM})."""
        page = Page(text)
        head = re.search(r"BASE\s*(?:YEAR\s*)?2024\s*=\s*100\s+FOR\s+([A-Z]+)\s*,?\s*(\d{4})", page.upper)
        if not head or head.group(1) not in MONTHS:
            raise ValueError("not a MoSPI CPI release on base 2024")
        release = f"{head.group(2)}-{MONTHS[head.group(1)]:02d}"
        index, yoy = {}, {}
        for row in page.rows:
            mark = re.fullmatch(r"([A-Za-z]{3})[-\s'’]?(\d{2})\s*\**", row[0].strip()) if row else None
            if not mark or mark.group(1).upper() not in SHORT or len(row) < 4:
                continue
            ym = f"20{mark.group(2)}-{SHORT[mark.group(1).upper()]:02d}"
            combined = cell_num(row[3])
            if combined is None or not 50 < combined < 300:
                continue
            if ym in index and abs(index[ym] - combined) > 1e-9:
                raise ValueError(f"page gives two different values for {ym}")
            index[ym] = combined
            rate = cell_num(row[6]) if len(row) > 6 else None
            if rate is not None:
                yoy[ym] = rate
        if release not in index:
            raise ValueError(f"release for {release} has no index for that month")
        return release, index, yoy


    # ---------------------------------------------------------------- loading
    def load(input_dir=None):
        src = {"oecd": {}, "fred": {}, "pib2012": None, "pib2024": []}

        def take(kind, value, label):
            if kind == "pib2024":
                src["pib2024"].append(value)
            elif kind == "pib2012":
                src["pib2012"] = value
            else:
                src[kind] = value
            print(f"  {label}: read")

        parsers = (("oecd", parse_oecd), ("fred", parse_fred), ("pib2012", parse_pib_2012),
                   ("pib2024", parse_pib_2024))
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if path.is_file() and path.suffix.lower() in (".csv", ".json", ".htm", ".html", ".txt"):
                    text = path.read_text(encoding="utf-8-sig", errors="replace")
                    for kind, parser in parsers:
                        try:
                            take(kind, parser(text), f"{path.name} -> {kind}")
                            break
                        except (ValueError, KeyError, IndexError, StopIteration, TypeError, csv.Error):
                            continue
        else:
            jobs = [("oecd", OECD_URLS, "OECD API"), ("fred", FRED_URLS, "FRED"),
                    ("pib2012", PIB_2012_URLS, "MoSPI Dec 2025 release (2012=100)")]
            jobs += [("pib2024", urls, f"MoSPI release {i + 1} (2024=100)") for i, urls in enumerate(PIB_2024_URLS)]
            for kind, urls, label in jobs:
                problems = []
                for url in urls:                     # try each address until one gives a readable page
                    try:
                        take(kind, dict(parsers)[kind](fetch((url,))), label)
                        break
                    except RuntimeError as exc:
                        problems.append(f"not reached ({exc})")
                    except (ValueError, KeyError, IndexError, StopIteration, TypeError, csv.Error) as exc:
                        problems.append(f"unreadable ({exc})")
                else:
                    print(f"  {label}: " + "; ".join(problems))
        return src


    # ---------------------------------------------------------------- monthly series
    def oecd_monthly(src):
        sdmx, fred = src["oecd"], src["fred"]
        for name, series, anchors in (("OECD API", sdmx, OECD_ANCHORS),
                                      ("FRED", fred, {k: v for k, v in OECD_ANCHORS.items() if k <= "2025-03"})):
            if series:
                check(name, series, anchors, 0.0006)
        if not sdmx and not fred:
            raise RuntimeError("No OECD/FRED CPI data could be read.\n" + MANUAL_HELP)
        shared = [k for k in sdmx if k in fred]
        differ = [k for k in shared if abs(sdmx[k] - fred[k]) > 0.0006]
        if shared and len(differ) > 0.02 * len(shared):
            raise RuntimeError(f"OECD API and FRED differ on {len(differ)} of {len(shared)} months")
        records = {}
        for ym in sorted(set(sdmx) | set(fred)):
            value = sdmx.get(ym, fred.get(ym))
            source = ("OECD_SDMX+FRED" if ym in sdmx and ym in fred and ym not in differ
                      else "OECD_SDMX" if ym in sdmx else "FRED_OECD_MEI")
            prior = sdmx.get(ym_add(ym, -12), fred.get(ym_add(ym, -12)))
            if prior:
                records[ym] = {"index": value, "yoy": 100 * (value / prior - 1), "source": source,
                               "released": cpi_iw_release(ym)}
        return records, len(shared), differ


    def mospi_monthly(src, oecd):
        if not src["pib2012"]:
            raise RuntimeError("MoSPI 2012-base release (Dec 2025) could not be read.\n" + MANUAL_HELP)
        if not src["pib2024"]:
            raise RuntimeError("No MoSPI 2024-base release could be read.\n" + MANUAL_HELP)
        old_index, old_yoy = src["pib2012"]
        check("MoSPI 2012-base index", old_index, M2012_INDEX_ANCHORS, 0.051)
        check("MoSPI 2012-base inflation", old_yoy, M2012_YOY_ANCHORS, 0.005)
        releases = sorted(src["pib2024"], key=lambda r: r[0], reverse=True)
        latest, new_index, new_yoy = releases[0]
        check(f"MoSPI 2024-base release {latest}", new_index, M2024_INDEX_ANCHORS, 0.005)
        check(f"MoSPI 2024-base release {latest}", new_yoy, M2024_YOY_ANCHORS, 0.005, need=1)
        revised = []
        for month, idx, _ in releases[1:]:          # earlier releases must agree, except revisions
            revised += [k for k in idx if k in new_index and abs(idx[k] - new_index[k]) > 0.005]
        for official, index_series, first in ((old_yoy, old_index, "2014-01"), (new_yoy, new_index, "2026-01")):
            for ym, rate in official.items():       # official inflation must match the index table
                prior = index_series.get(ym_add(ym, -12))
                if ym >= first and prior and abs(100 * (index_series[ym] / prior - 1) - rate) > 0.3:
                    raise ValueError(f"MoSPI inflation for {ym} does not match its index table")

        if "2013-01" not in old_index:
            raise ValueError("MoSPI 2012-base table does not start in January 2013")
        base_2013 = old_index["2013-01"] * LINK_FACTOR
        records = {}
        for ym in sorted(set(oecd) | set(old_index) | set(new_index)):
            if ym >= "2025-01":
                if ym not in new_index:
                    continue
                index, index_src = new_index[ym], "MOSPI_2024_BASE"
            elif ym >= "2013-01":
                if ym not in old_index:
                    continue
                index, index_src = old_index[ym] * LINK_FACTOR, "MOSPI_2012_BASE_LINKED"
            elif ym in oecd and "2013-01" in oecd:
                index, index_src = base_2013 * oecd[ym]["index"] / oecd["2013-01"]["index"], "CPI_IW_BACKCAST"
            else:
                continue
            if ym >= "2026-01" and ym in new_yoy:
                yoy, yoy_src = new_yoy[ym], "MOSPI_OFFICIAL_2024_BASE"
            elif ym >= "2026-01" and ym_add(ym, -12) in new_index:
                yoy, yoy_src = 100 * (new_index[ym] / new_index[ym_add(ym, -12)] - 1), "MOSPI_2024_BASE_COMPUTED"
            elif "2014-01" <= ym < "2026-01" and ym in old_yoy:
                yoy, yoy_src = old_yoy[ym], "MOSPI_OFFICIAL_2012_BASE"
            elif "2014-01" <= ym < "2026-01" and ym in old_index and ym_add(ym, -12) in old_index:
                yoy = 100 * (old_index[ym] / old_index[ym_add(ym, -12)] - 1)
                yoy_src = "MOSPI_2012_BASE_COMPUTED"            # e.g. Apr-May 2020, not released (Covid)
            elif ym < "2014-01" and ym in oecd:
                yoy, yoy_src = oecd[ym]["yoy"], "CPI_IW_BACKCAST"
            else:
                continue
            released = mospi_release(ym) if ym >= "2014-01" else cpi_iw_release(ym)
            records[ym] = {"index": index, "yoy": yoy, "index_src": index_src, "yoy_src": yoy_src,
                           "released": released}
        return records, latest, sorted(set(revised))


    # ---------------------------------------------------------------- daily calendar
    def mospi_rule(ym):
        return mospi_release(ym) if ym >= "2014-01" else cpi_iw_release(ym)


    def coverage_problem(name, records, rule, start, end):
        """The figure in force on `start` and every later month published by `end` must be present."""
        before = [ym for ym, r in records.items() if r["released"] < start]
        if not before:
            return f"{name}: no figure published before {start}"
        expected = f"{end.year:04d}-{end.month:02d}"
        while rule(expected) >= end:                 # latest month officially published before `end`
            expected = ym_add(expected, -1)
        missing, ym = [], max(before)
        while ym < expected:
            ym = ym_add(ym, 1)
            if ym not in records:
                missing.append(ym)
        if missing:
            return (f"{name}: no figure for {', '.join(missing[:6])} (published before {end}); "
                    f"latest found is {max(records)}")
        return None


    def daily_values(records, start, end):
        order = sorted(records.items(), key=lambda kv: kv[1]["released"])
        pos, current, out, day = 0, None, [], start
        while day <= end:
            while pos < len(order) and order[pos][1]["released"] < day:
                if current is None or order[pos][0] > current:
                    current = order[pos][0]
                pos += 1
            out.append(current)
            day += timedelta(1)
        return out


    def build_rows(oecd, mospi, start, end):
        o_refs, m_refs = daily_values(oecd, start, end), daily_values(mospi, start, end)
        rows, day = [], start
        for o_ref, m_ref in zip(o_refs, m_refs):
            o, m = oecd[o_ref], mospi[m_ref]
            rows.append([day.isoformat(), f"{o['index']:.4f}", f"{o['yoy']:.2f}", o_ref,
                         o["released"].isoformat(), o["source"], f"{m['index']:.4f}", f"{m['yoy']:.2f}",
                         m_ref, m["released"].isoformat(), m["index_src"], m["yoy_src"]])
            day += timedelta(1)
        return rows


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE):
        print("Step 1/4  Reading sources")
        src = load(input_dir)

        print("Step 2/4  Checking sources and building monthly series")
        oecd, shared, differ = oecd_monthly(src)
        mospi, latest_release, revised = mospi_monthly(src, oecd)
        print(f"  OECD: {min(oecd)} to {max(oecd)}; OECD API and FRED agree on "
              f"{shared - len(differ)} of {shared} shared months")
        print(f"  MoSPI: {min(k for k, r in mospi.items() if r['index_src'] != 'CPI_IW_BACKCAST')} to "
              f"{max(mospi)} (latest release read: {latest_release}); later revisions: {revised or 'none'}")

        print("Step 3/4  Building the daily calendar")
        for name, records, rule in (("OECD CPI", oecd, cpi_iw_release), ("MoSPI CPI", mospi, mospi_rule)):
            problem = coverage_problem(name, records, rule, start, end)
            if problem:
                raise RuntimeError(f"{problem}. Nothing was written.\n{MANUAL_HELP}")
        rows = build_rows(oecd, mospi, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(cell for cell in r) for r in rows)

        print("Step 4/4  Writing")
        write_csv(rows, out_file)
        last = rows[-1]
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {last[0]}, no blank cells")
        print(f"  On {last[0]}: OECD/CPI-IW {last[1]} ({last[3]}, YoY {last[2]}%), "
              f"MoSPI {last[6]} ({last[8]}, YoY {last[7]}%)")
        backcast = sum(1 for r in rows if r[10] == "CPI_IW_BACKCAST")
        print(f"  MoSPI columns use the CPI-IW backcast on {backcast} days (before MoSPI's series)")
        return rows


    # ---------------------------------------------------------------- self-test
    def _sdmx_json(series):
        periods = sorted(series)
        obs = {str(i): [series[p], 0] for i, p in enumerate(periods)}
        return json.dumps({"data": {"dataSets": [{"series": {"0:0:0:0:0:0:0:0": {"observations": obs}}}],
                                    "structure": {"dimensions": {"observation": [
                                        {"id": "TIME_PERIOD", "values": [{"id": p} for p in periods]}]}}}})


    def _pib_2012_html(index, yoy):
        head = "<tr><th>Year</th>" + "".join(f"<th>{m.title()[:3]}</th>" for m in MONTHS) + "</tr>"
        def table(series, years, fmt):
            body = "".join("<tr><td>%d</td>%s</tr>" % (y, "".join(
                f"<td>{fmt % series[f'{y}-{m:02d}'] if f'{y}-{m:02d}' in series else '-'}</td>"
                for m in range(1, 13))) for y in years)
            return f"<table>{head}{body}</table>"
        return ("<html><body><p>CONSUMER PRICE INDEX NUMBERS ON BASE 2012=100 FOR THE MONTH OF DECEMBER, 2025</p>"
                + table(index, range(2013, 2026), "%.1f") + table(yoy, range(2014, 2026), "%.2f")
                + "</body></html>")


    def _pib_2024_html(release, index, yoy):
        name = [m for m, i in MONTHS.items() if i == int(release[5:])][0]
        rows = "".join(
            f"<tr><td>{[m for m in SHORT if SHORT[m] == int(k[5:])][0].title()}-{k[2:4]}</td>"
            f"<td>{v:.2f}</td><td>{v:.2f}</td><td>{v:.2f}</td><td></td><td></td>"
            f"<td>{'%.2f' % yoy[k] if k in yoy else ''}</td></tr>" for k, v in sorted(index.items()) if k <= release)
        return (f"<html><body><p>PRESS RELEASE OF CONSUMER PRICE INDEX ON BASE 2024=100 FOR {name}, "
                f"{release[:4]}</p><table><tr><td>Month</td><td>Index</td></tr>{rows}</table></body></html>")


    def self_test():
        nonlocal OECD_ANCHORS, M2012_INDEX_ANCHORS, M2012_YOY_ANCHORS, M2024_INDEX_ANCHORS, M2024_YOY_ANCHORS
        saved = (OECD_ANCHORS, M2012_INDEX_ANCHORS, M2012_YOY_ANCHORS, M2024_INDEX_ANCHORS, M2024_YOY_ANCHORS)
        months = [ym_add("1987-01", i) for i in range(12 * 40)]
        oecd = {ym: round(10 * 1.005 ** i, 5) for i, ym in enumerate(months) if ym <= "2026-10"}
        fred = {k: v for k, v in oecd.items() if k <= "2025-03"}
        old_index = {ym: round(100 * 1.004 ** i, 1) for i, ym in enumerate(m for m in months if "2013-01" <= m <= "2025-12")}
        old_yoy = {ym: round(100 * (old_index[ym] / old_index[ym_add(ym, -12)] - 1), 2)
                   for ym in old_index if ym >= "2014-01" and ym not in ("2020-04", "2020-05")}
        new_index = {ym: round(101 * 1.003 ** i, 2) for i, ym in enumerate(m for m in months if "2025-01" <= m <= "2026-10")}
        new_yoy = {ym: round(100 * (new_index[ym] / new_index[ym_add(ym, -12)] - 1), 2) for ym in new_index if ym >= "2026-01"}
        OECD_ANCHORS = {k: oecd[k] for k in ("1990-01", "2025-03", "2026-09")}
        M2012_INDEX_ANCHORS = {k: old_index[k] for k in ("2013-01", "2024-12")}
        M2012_YOY_ANCHORS = {k: old_yoy[k] for k in ("2014-01", "2025-12")}
        M2024_INDEX_ANCHORS = {k: new_index[k] for k in ("2025-01", "2026-09", "2026-10")}
        M2024_YOY_ANCHORS = {k: new_yoy[k] for k in ("2026-01", "2026-10")}
        try:
            # Parsers, including FRED re-saved by Excel (day-first dates) and rejection of wrong pages.
            assert parse_oecd(_sdmx_json(oecd))["2026-10"] == oecd["2026-10"]
            excel_fred = "observation_date,INDCPIALLMINMEI\n" + "\n".join(
                f"01-{k[5:]}-{k[:4]},{v}" for k, v in fred.items())
            assert parse_fred(excel_fred) == fred
            i12, y12 = parse_pib_2012(_pib_2012_html(old_index, old_yoy))
            assert i12 == old_index and y12 == old_yoy
            rel, i24, y24 = parse_pib_2024(_pib_2024_html("2026-10", new_index, new_yoy))
            assert rel == "2026-10" and i24 == new_index and y24 == new_yoy
            for bad in ("<html>Access denied</html>", "observation_date,OTHER\n2020-01-01,1"):
                for parser in (parse_fred, parse_pib_2012, parse_pib_2024):
                    try:
                        parser(bad)
                        raise AssertionError("wrong page accepted")
                    except ValueError:
                        pass
            # Release rules: known MoSPI dates (15 Apr 2025 after Ambedkar Jayanti, 13 Jul 2026, 14 Dec 2026)
            assert mospi_release("2025-03") == date(2025, 4, 15) and mospi_release("2026-06") == date(2026, 7, 13)
            assert mospi_release("2026-11") == date(2026, 12, 14) and cpi_iw_release("2026-09") == date(2026, 10, 30)

            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder / "oecd.json").write_text(_sdmx_json(oecd))
                (folder / "fred.csv").write_text(excel_fred)
                (folder / "dec2025.html").write_text(_pib_2012_html(old_index, old_yoy))
                (folder / "oct2026.html").write_text(_pib_2024_html("2026-10", new_index, new_yoy))
                (folder / "sep2026.html").write_text(_pib_2024_html("2026-09", new_index, new_yoy))
                out = folder / "out" / "india_cpi_daily.csv"
                run(DEFAULT_START, DEFAULT_END, folder, out)
                rows = list(csv.DictReader(out.open()))
                assert len(rows) == 13483 and all(all(r.values()) for r in rows)
                by_date = {r["date"]: r for r in rows}
                # No look-ahead: Oct 2026 MoSPI enters on 13 Nov (release 12 Nov, 4 PM).
                assert by_date["2026-11-12"]["mospi_reference_month"] == "2026-09"
                assert by_date["2026-11-13"]["mospi_reference_month"] == "2026-10"
                assert by_date["2026-11-30"]["oecd_reference_month"] == "2026-09"
                assert all(r["mospi_released_on"] < r["date"] and r["oecd_released_on"] < r["date"] for r in rows)
                assert by_date["1990-01-01"]["mospi_index_source"] == "CPI_IW_BACKCAST"
                assert by_date["2020-06-20"]["mospi_yoy_source"] == "MOSPI_2012_BASE_COMPUTED"   # May 2020
                assert by_date["2014-03-01"]["mospi_yoy_source"] == "MOSPI_OFFICIAL_2012_BASE"
                link = round(old_index["2013-01"] * LINK_FACTOR, 4)
                assert by_date["2013-03-05"]["india_cpi_mospi_2024_100"] == f"{link:.4f}"
                # Missing the newest MoSPI release must stop the run.
                (folder / "oct2026.html").unlink()
                try:
                    run(DEFAULT_START, DEFAULT_END, folder, out)
                    raise AssertionError("missing October 2026 release accepted")
                except RuntimeError:
                    pass
        finally:
            OECD_ANCHORS, M2012_INDEX_ANCHORS, M2012_YOY_ANCHORS, M2024_INDEX_ANCHORS, M2024_YOY_ANCHORS = saved
        print("\nSELF-TEST PASS: OECD JSON, FRED (incl. Excel dates), both MoSPI page layouts, wrong-page")
        print("rejection, release dates, no look-ahead, linking, backcast flags, missing-release check.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 09: India CPI (OECD/CPI-IW and MoSPI), daily")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with OECD/FRED files and PIB pages saved in a browser")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 10  US 10-year Treasury yield
#     original script: dataset_10_us_10y_treasury_yield/10_download_us_10y_treasury_daily.py
# ================================================================================================
@indicator('10', 'US 10-year Treasury yield', 'dataset_10_us_10y_treasury_yield', 'dataset_10_us_10y_treasury_daily/us_10y_treasury_yield_daily.csv')
def dataset_10_us_10y_treasury_yield(here):
    """Dataset 10 - US 10-year Treasury yield (constant maturity), daily, no blank days.

    Output (one file in one folder, beside this script):
      dataset_10_us_10y_treasury_daily/us_10y_treasury_yield_daily.csv
      date, us_10y_treasury_yield_pct, value_type, source, observed_on, confirmed_by

    Sources
      TREASURY     US Department of the Treasury, Daily Treasury Par Yield Curve Rates, "10 Yr"
                   (official publisher, daily from 2 Jan 1990; yearly CSV files, XML feed as backup).
      FRED_DGS10   Federal Reserve H.15 series DGS10 on FRED (the same Treasury yields, daily from 1962).
      FRED_GS10    H.15 monthly average (GS10); used only to check every month's daily values.

    How each day gets its value
      Treasury and FRED agree          -> value, source TREASURY, confirmed_by FRED_DGS10
      they differ                      -> Treasury value (the originator), confirmed_by FRED_DIFFERS (x)
      only one has the day             -> that value, confirmed_by SINGLE_SOURCE
      no trading (weekend, US holiday) -> last published yield, value_type CARRIED_FORWARD,
                                          observed_on shows its date (no future data is used)

    Yields are percent per year, end-of-day (about 3:30 PM New York). For Indian-market models note
    that a US close is known only after Indian markets have shut that day.

    Python 3.9+, standard library only.
      python 10_download_us_10y_treasury_daily.py
      python 10_download_us_10y_treasury_daily.py --self-test
      python 10_download_us_10y_treasury_daily.py --input-dir saved_files   (if downloads are blocked)
    """

    import argparse
    import csv
    import gzip
    import io
    import os
    import re
    import statistics
    import sys
    import tempfile
    import time
    from collections import Counter, defaultdict
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_10_us_10y_treasury_daily" / "us_10y_treasury_yield_daily.csv"
    HEADER = ["date", "us_10y_treasury_yield_pct", "value_type", "source", "observed_on", "confirmed_by"]
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    TREASURY_FIRST_YEAR = 1990
    TOL = 0.005

    TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                    "daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
    TREASURY_XML = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
                    "?data=daily_treasury_yield_curve&field_tdr_date_value={y}")
    FRED_DGS10 = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS10"
    FRED_GS10 = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GS10"
    BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    RESEARCH = "AcademicResearchCollector/1.0 (FRED CSV)"
    AGENTS = {"treasury": (BROWSER, RESEARCH, None), "fred": (RESEARCH, BROWSER, None)}

    # Closing yields checked by hand in both Treasury's file and FRED.
    DAILY_ANCHORS = {date(1990, 1, 2): 7.94, date(1990, 1, 18): 8.32, date(2020, 3, 9): 0.54,
                     date(2020, 8, 4): 0.52, date(2026, 11, 13): 5.15, date(2026, 11, 30): 4.93}
    MONTHLY_ANCHORS = {"1990-01": 8.21, "2020-04": 0.66, "2026-09": 4.99, "2026-11": 4.97}

    MANUAL_HELP = f"""If downloads are blocked, save this file with a browser into one folder:
  {FRED_DGS10}
(optionally also {FRED_GS10} and Treasury's yearly CSV files), then run:
  python 10_download_us_10y_treasury_daily.py --input-dir <that folder>"""


    # ---------------------------------------------------------------- download
    def fetch(url, kind):
        errors = []
        for agent in AGENTS[kind]:
            headers = {"Accept": "text/csv,application/xml,text/plain,*/*"}
            if agent:
                headers["User-Agent"] = agent
            for attempt in range(2):
                try:
                    with urlopen(Request(url, headers=headers), timeout=60) as resp:
                        raw = resp.read()
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    text = raw.decode("utf-8-sig", "replace")
                    if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                        errors.append("web page instead of data")
                        break
                    return text
                except HTTPError as exc:
                    errors.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 404, 429):
                        break
                except (URLError, OSError) as exc:
                    errors.append(f"{type(exc).__name__}: {exc}")
                time.sleep(2 * (attempt + 1))
        raise RuntimeError("; ".join(errors[-3:]))


    # ---------------------------------------------------------------- parsing
    DATE_RE = re.compile(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}$")


    def num(text):
        text = (text or "").strip()
        if text in ("", ".", "N/A", "NA", "ND"):
            return None
        value = float(text)
        if not -1 < value < 25:
            raise ValueError(f"implausible yield {value}")
        return value


    def date_reader(samples):
        """YYYY-MM-DD, MM/DD/YYYY (Treasury) or DD-MM-YYYY (after an Excel re-save)."""
        short = [re.split(r"[/\-.]", s.strip()) for s in samples]
        short = [p for p in short if len(p[0]) <= 2]
        day_first = any(int(p[0]) > 12 for p in short)

        def read(text):
            p = re.split(r"[/\-.]", text.strip())
            if len(p[0]) == 4:
                return date(int(p[0]), int(p[1]), int(p[2]))
            d, m = (p[0], p[1]) if day_first else (p[1], p[0])
            return date(int(p[2]), int(m), int(d))
        return read


    def read_columns(text, value_name):
        if text.lstrip()[:1] == "<":
            raise ValueError("web page, not a CSV file")
        rows = [r for r in csv.reader(io.StringIO(text)) if r and any(c.strip() for c in r)]
        head = [c.strip().upper() for c in rows[0]] if rows else []
        date_col = next((i for i, h in enumerate(head) if h in ("DATE", "OBSERVATION_DATE")), None)
        if date_col is None or value_name not in head:
            raise ValueError(f"no DATE / {value_name} columns")
        vi = head.index(value_name)
        body = [r for r in rows[1:] if len(r) > max(date_col, vi) and DATE_RE.match(r[date_col].strip())]
        to_date = date_reader([r[date_col] for r in body])
        out = {}
        for r in body:
            value = num(r[vi])
            if value is not None:
                out[to_date(r[date_col])] = value
        return out


    def parse_treasury_csv(text):
        return read_columns(text, "10 YR")


    def parse_treasury_xml(text):
        if "BC_10YEAR" not in text:
            raise ValueError("not Treasury's yield-curve XML")
        out = {}
        for block in re.findall(r"<m:properties>(.*?)</m:properties>", text, re.S):
            day = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})", block)
            value = re.search(r"<d:BC_10YEAR[^>/]*>([^<]*)</d:BC_10YEAR>", block)
            if day and value and num(value.group(1)) is not None:
                out[date.fromisoformat(day.group(1))] = num(value.group(1))
        return out


    def parse_dgs10(text):
        return read_columns(text, "DGS10")


    def parse_gs10(text):
        return {f"{d:%Y-%m}": v for d, v in read_columns(text, "GS10").items()}


    def check_anchors(name, series):
        hits = 0
        for day, value in DAILY_ANCHORS.items():
            if day in series:
                if abs(series[day] - value) > TOL:
                    raise ValueError(f"{day} reads {series[day]}, but the published yield is {value}")
                hits += 1
        if hits < 2:
            raise ValueError(f"only {hits} hand-checked dates found; file incomplete or wrong column")


    # ---------------------------------------------------------------- loading
    def load(input_dir, start, end):
        treasury, fred, gs10 = {}, {}, {}
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if not (path.is_file() and path.suffix.lower() in (".csv", ".xml", ".txt")):
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                for name, parser, store in (("Treasury CSV", parse_treasury_csv, treasury),
                                            ("Treasury XML", parse_treasury_xml, treasury),
                                            ("FRED DGS10", parse_dgs10, fred), ("FRED GS10", parse_gs10, gs10)):
                    try:
                        store.update(parser(text))
                        print(f"  {path.name}: {name}")
                        break
                    except (ValueError, IndexError, csv.Error):
                        continue
        else:
            def year_file(y):
                problem = "no data in file"
                for url, parser in ((TREASURY_CSV.format(y=y), parse_treasury_csv),
                                    (TREASURY_XML.format(y=y), parse_treasury_xml)):
                    try:
                        data = parser(fetch(url, "treasury"))
                        if data:
                            return y, data, None
                    except (RuntimeError, ValueError, csv.Error) as exc:
                        problem = str(exc)
                return y, {}, problem

            years = range(max(start.year, TREASURY_FIRST_YEAR), end.year + 1)
            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(year_file, years))
            for y, data, problem in results:
                treasury.update(data)
            missing = [(y, problem) for y, data, problem in results if not data]
            print(f"  Treasury: {len(years) - len(missing)} of {len(years)} yearly files read"
                  + (f"; not read: {', '.join(str(y) for y, _ in missing[:6])}{' ...' if len(missing) > 6 else ''}"
                     f" ({missing[0][1]})" if missing else ""))
            for name, url, parser, store in (("FRED DGS10", FRED_DGS10, parse_dgs10, fred),
                                             ("FRED GS10", FRED_GS10, parse_gs10, gs10)):
                try:
                    store.update(parser(fetch(url, "fred")))
                    print(f"  {name}: downloaded")
                except (RuntimeError, ValueError, csv.Error) as exc:
                    print(f"  {name}: not used ({exc})")
        sources = {}
        for name, series in (("TREASURY", treasury), ("FRED_DGS10", fred)):
            if not series:
                continue
            try:
                check_anchors(name, series)
                sources[name] = series
                print(f"  {name}: {len(series)} daily yields, {min(series)} to {max(series)}, check dates OK")
            except ValueError as exc:
                print(f"  {name}: not used - {exc}")
        return sources, gs10


    # ---------------------------------------------------------------- combine and build
    def combine(sources):
        tsy, fred = sources.get("TREASURY", {}), sources.get("FRED_DGS10", {})
        picked, stats = {}, Counter()
        for day in set(tsy) | set(fred):
            t, f = tsy.get(day), fred.get(day)
            if t is not None and f is not None:
                if abs(t - f) <= TOL:
                    picked[day], key = (t, "TREASURY", "FRED_DGS10"), "agree"
                else:
                    picked[day], key = (t, "TREASURY", f"FRED_DIFFERS ({f:.2f})"), "differ"
            elif t is not None:
                picked[day], key = (t, "TREASURY", "SINGLE_SOURCE"), "only_treasury"
            else:
                picked[day], key = (f, "FRED_DGS10", "SINGLE_SOURCE"), "only_fred"
            stats[key] += 1
        shared = stats["agree"] + stats["differ"]
        if shared > 250 and stats["differ"] > 0.02 * shared:
            raise RuntimeError(f"Treasury and FRED differ on {stats['differ']} of {shared} days; "
                               "a file is misaligned or not the 10-year yield")
        return picked, stats


    def monthly_check(picked, gs10, start, end):
        """Every complete month: average of daily yields must equal H.15's monthly GS10."""
        if not gs10:
            return None
        check_months = {k: v for k, v in gs10.items() if k <= f"{end:%Y-%m}"}
        for key, value in MONTHLY_ANCHORS.items():
            if key in check_months and abs(check_months[key] - value) > TOL:
                raise RuntimeError(f"FRED GS10 {key} reads {check_months[key]}, published {value}")
        by_month = defaultdict(list)
        for day, (value, _, _) in picked.items():
            by_month[f"{day:%Y-%m}"].append(value)
        last_full = f"{end:%Y-%m}" if (end + timedelta(1)).day == 1 else f"{end.replace(day=1) - timedelta(1):%Y-%m}"
        months = [m for m in check_months if m in by_month and f"{start:%Y-%m}" <= m <= last_full]
        bad = [m for m in months if abs(statistics.fmean(by_month[m]) - check_months[m]) > 0.011]
        if months and len(bad) > 0.25 * len(months):
            raise RuntimeError(f"daily yields disagree with the H.15 monthly averages in {len(bad)} months")
        return len(months), bad


    def coverage_problem(picked, start, end):
        days = sorted(d for d in picked if d <= end)
        if not days:
            return "no yields found"
        if days[0] > max(start, date(TREASURY_FIRST_YEAR, 1, 2)) + timedelta(7):
            return f"data begin only on {days[0]}"
        if (end - days[-1]).days > 4:
            return f"data stop on {days[-1]}, before {end}"
        gaps = [(a, b) for a, b in zip(days, days[1:]) if b >= start and (b - a).days > 7]
        if gaps:
            return "gaps longer than a week: " + ", ".join(f"{a} to {b}" for a, b in gaps[:5])
        return None


    def build_daily(picked, start, end):
        rows, last, day = [], None, min(picked)
        while day <= end:
            if day in picked:
                last = day
            if day >= start:
                value, source, confirmed = picked[last]
                rows.append([day.isoformat(), f"{value:.2f}",
                             "DAILY_OBSERVED" if last == day else "CARRIED_FORWARD",
                             source, last.isoformat(), confirmed])
            day += timedelta(1)
        return rows


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        sources, gs10 = load(input_dir, start, end)
        if not sources:
            raise RuntimeError("No source could be used.\n" + MANUAL_HELP)
        if len(sources) == 1:
            print(f"  NOTE: only {next(iter(sources))} is available, so days cannot be cross-checked.")

        print("Step 2/3  Cross-checking and building the daily calendar")
        window = start - timedelta(31)                 # keep the last close before `start` for carrying
        picked, stats = combine({n: {d: v for d, v in s.items() if window <= d <= end} for n, s in sources.items()})
        problem = coverage_problem(picked, start, end)
        if problem:
            raise RuntimeError(f"{problem}. Nothing was written.\n{MANUAL_HELP}")
        monthly = monthly_check(picked, gs10, start, end)
        if min(picked) > start:
            print(f"  First yield available is {min(picked)}; the file starts there.")
            start = min(picked)
        rows = build_daily(picked, start, end)
        assert all(r[1] for r in rows) and len(rows) == (end - start).days + 1

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        types = Counter(r[2] for r in rows)
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values")
        print(f"  DAILY_OBSERVED {types['DAILY_OBSERVED']}, CARRIED_FORWARD {types['CARRIED_FORWARD']}")
        if len(sources) == 2:
            print(f"  Treasury and FRED agree on {stats['agree']} days, differ on {stats['differ']}; "
                  f"Treasury only {stats['only_treasury']}, FRED only {stats['only_fred']}")
        if monthly:
            checked, bad = monthly
            print(f"  Monthly check vs H.15 GS10: {checked - len(bad)} of {checked} months match"
                  + (f" (differ: {', '.join(bad[:8])})" if bad else ""))
        else:
            print("  Monthly check vs H.15 GS10: skipped (GS10 not available)")
        print(f"  Last yield: {rows[-1][1]}% (observed {rows[-1][4]})")
        return rows


    # ---------------------------------------------------------------- self-test
    def self_test():
        nonlocal DAILY_ANCHORS, MONTHLY_ANCHORS
        saved = DAILY_ANCHORS, MONTHLY_ANCHORS
        days = [date(1989, 12, 1) + timedelta(i) for i in range(400)]
        days = [d for d in days if d.weekday() < 5 and (d.month, d.day) not in ((1, 1), (12, 25))]
        values = {d: round(7 + (d.toordinal() % 50) / 25, 2) for d in days}
        end = date(1990, 12, 31)
        gap, fred_only, differ = date(1990, 3, 1), date(1990, 3, 8), date(1990, 4, 5)
        tsy = {d: v for d, v in values.items() if d.year >= 1990 and d not in (gap, fred_only)}
        fred = {d: v for d, v in values.items() if d != gap}
        fred[differ] = round(values[differ] + 0.07, 2)
        by_month = defaultdict(list)
        for d, v in values.items():
            if d != gap and d.year == 1990:
                by_month[f"{d:%Y-%m}"].append(tsy.get(d, fred.get(d)))
        gs10 = {m: round(statistics.fmean(v), 2) for m, v in by_month.items()}
        DAILY_ANCHORS = {d: values[d] for d in (date(1990, 1, 2), date(1990, 6, 1))}
        MONTHLY_ANCHORS = {"1990-01": gs10["1990-01"]}
        try:
            cols = '"1 Mo","3 Mo","10 Yr","30 Yr"'
            csv_text = f"Date,{cols}\n" + "\n".join(
                f"{d:%m/%d/%Y},1.00,1.10,{v:.2f},9.00" for d, v in sorted(tsy.items(), reverse=True))
            xml_text = "<feed>" + "".join(
                f"<entry><content><m:properties><d:Id>1</d:Id><d:NEW_DATE m:type=\"Edm.DateTime\">{d}T00:00:00"
                f"</d:NEW_DATE><d:BC_10YEAR m:type=\"Edm.Double\">{v}</d:BC_10YEAR></m:properties></content></entry>"
                for d, v in tsy.items()) + "</feed>"
            assert parse_treasury_csv(csv_text) == tsy and parse_treasury_xml(xml_text) == tsy
            fred_text = "observation_date,DGS10\n" + "\n".join(
                f"{d:%d-%m-%Y},{'' if d == gap else f'{fred[d]:.2f}'}" for d in sorted(values))   # Excel-style dates
            assert parse_dgs10(fred_text) == fred
            for bad in ("<html>blocked</html>", "DATE,WRONG\n1990-01-02,7.94"):
                for parser in (parse_treasury_csv, parse_dgs10, parse_gs10):
                    try:
                        parser(bad)
                        raise AssertionError("bad file accepted")
                    except ValueError:
                        pass
            try:
                check_anchors("x", {date(1990, 1, 2): 1.0, date(1990, 6, 1): values[date(1990, 6, 1)]})
                raise AssertionError("wrong column accepted")
            except ValueError:
                pass
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder / "treasury_1990.csv").write_text(csv_text)
                (folder / "fredgraph_dgs10.csv").write_text(fred_text)
                (folder / "fredgraph_gs10.csv").write_text(
                    "observation_date,GS10\n" + "\n".join(f"{m}-01,{v:.2f}" for m, v in gs10.items()))
                out = folder / "out" / "us_10y.csv"
                run(DEFAULT_START, end, folder, out)
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert len(rows) == 365 and all(all(r.values()) for r in rows.values())
                assert rows["1990-01-01"]["observed_on"] == "1989-12-29"            # FRED's last 1989 close
                assert rows["1990-01-02"]["confirmed_by"] == "FRED_DGS10"
                assert rows[str(gap)]["value_type"] == "CARRIED_FORWARD" and rows[str(gap)]["observed_on"] == "1990-02-28"
                assert rows[str(fred_only)]["source"] == "FRED_DGS10" and rows[str(fred_only)]["confirmed_by"] == "SINGLE_SOURCE"
                assert rows[str(differ)]["source"] == "TREASURY" and rows[str(differ)]["confirmed_by"].startswith("FRED_DIFFERS")
                assert rows["1990-01-06"]["value_type"] == "CARRIED_FORWARD"
                assert all(r["observed_on"] <= r["date"] for r in rows.values())
                try:
                    run(DEFAULT_START, end + timedelta(30), folder, out)
                    raise AssertionError("short data accepted")
                except RuntimeError:
                    pass
        finally:
            DAILY_ANCHORS, MONTHLY_ANCHORS = saved
        print("\nSELF-TEST PASS: Treasury CSV and XML, FRED (incl. Excel dates), wrong-file rejection,")
        print("agreement rules, monthly GS10 check, carry-forward without look-ahead, end-date check.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 10: daily US 10-year Treasury yield, 1990 to 30 Nov 2026")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with FRED DGS10 (and optional GS10 / Treasury) files saved in a browser")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 11  India share prices (OECD, SENSEX)
#     original script: dataset_11_india_share_prices_oecd/11_download_india_share_prices_daily.py
# ================================================================================================
@indicator('11', 'India share prices (OECD, SENSEX)', 'dataset_11_india_share_prices_oecd', 'dataset_11_india_share_prices_daily/india_share_price_index_daily.csv')
def dataset_11_india_share_prices_oecd(here):
    """Dataset 11 - India share-price index (OECD definition, 2015=100), daily, no blank days.

    What the OECD India share-price index is
      OECD's monthly "Share Prices for India" (FRED SPASTT01INM661N) is the monthly average of the
      BSE SENSEX daily closes, rebased so that 2015 = 100: OECD = SENSEX monthly average / 273.569.
      (Checked: July 1997, April-July 2018 and November 2026 all give 273.57.)
      So the genuine daily version is the daily SENSEX close divided by the same factor.

    Output (one file in one folder, beside this script):
      dataset_11_india_share_prices_daily/india_share_price_index_daily.csv
      date, india_oecd_share_price_index_2015_100, bse_sensex_level, value_type, source, observed_on, confirmed_by

    Sources
      BSE          BSE Ltd. official index archive, SENSEX daily close (yearly CSV downloads).
      YAHOO_BSESN  Yahoo Finance ^BSESN (BSE's SENSEX feed), daily from 1 July 1997; cross-check / backup.
      OECD         OECD Data Explorer API (to latest month) and FRED SPASTT01INM661N: monthly index used to
                   fix the scaling factor, to check every month of daily data, and for months that no
                   daily source covers.

    How each day gets its value
      BSE and Yahoo agree             -> BSE close, confirmed_by YAHOO_BSESN
      they differ                     -> BSE close (official), confirmed_by YAHOO_DIFFERS (x)
      only one has the day            -> that close, confirmed_by SINGLE_SOURCE
      no trading (weekend/holiday)    -> last close, value_type CARRIED_FORWARD (no future data used)
      month with no daily data at all -> previous month's OECD average, value_type
                                         MONTHLY_AVERAGE_PREVIOUS_MONTH (known by then; no look-ahead)

    Python 3.9+, standard library only (if the optional package curl_cffi is installed, BSE access is
    more reliable). Run:
      python 11_download_india_share_prices_daily.py
      python 11_download_india_share_prices_daily.py --self-test
      python 11_download_india_share_prices_daily.py --input-dir saved_files   (files saved in a browser)
    """

    import argparse
    import csv
    import gzip
    import http.cookiejar
    import io
    import json
    import os
    import re
    import statistics
    import sys
    import tempfile
    import time
    from collections import Counter, defaultdict
    from datetime import date, datetime, timedelta, timezone
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import HTTPCookieProcessor, Request, build_opener

    OUT_FILE = here / "dataset_11_india_share_prices_daily" / "india_share_price_index_daily.csv"
    HEADER = ["date", "india_oecd_share_price_index_2015_100", "bse_sensex_level", "value_type", "source",
              "observed_on", "confirmed_by"]
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    K_REFERENCE = 273.569            # SENSEX monthly average per OECD index point (2015 = 100)

    BSE_HOME = "https://www.bseindia.com/"
    BSE_URL = ("https://api.bseindia.com/BseIndiaAPI/api/ProduceCSVForDate/w"
               "?strIndex=SENSEX&dtFromDate={frm}&dtToDate={to}&period=D")
    YAHOO_URLS = tuple(f"https://{host}.finance.yahoo.com/v8/finance/chart/%5EBSESN"
                       "?period1={p1}&period2={p2}&interval=1d&events=history" for host in ("query1", "query2"))
    OECD_URL = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/"
                "IND.M.SHARE.IX._Z._Z._Z._Z.N?startPeriod=1988-01&format=jsondata")
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SPASTT01INM661N"
    CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    BSE_HEADERS = {"User-Agent": CHROME, "Accept": "text/csv,application/json,text/plain,*/*",
                   "Accept-Language": "en-IN,en;q=0.9", "Referer": BSE_HOME, "Origin": BSE_HOME.rstrip("/")}

    # Values checked by hand (SENSEX closes in Yahoo/BSE; OECD monthly values in OECD/FRED).
    DAILY_ANCHORS = {date(1997, 7, 1): 4300.86, date(2009, 5, 18): 14284.21, date(2020, 3, 23): 25981.24,
                     date(2026, 11, 2): 75692.78, date(2026, 11, 30): 85021.02}
    OECD_ANCHORS = {"1990-01": 2.730531, "2000-01": 19.75834, "2015-01": 103.3338, "2026-08": 284.5038,
                    "2026-11": 298.1671}

    MANUAL_HELP = f"""If a site blocks the script, save files with a browser into one folder and run with --input-dir:
  - BSE: www.bseindia.com > Indices > Historical Data > BSE SENSEX > Daily > choose dates > download CSV
    (one or more files; this gives the official daily closes, including 1990-1997)
  - {OECD_URL}
  - {FRED_URL}"""

    MONTH_NAMES = {m: i for i, m in enumerate(("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG",
                                               "SEP", "OCT", "NOV", "DEC"), 1)}


    # ---------------------------------------------------------------- download
    def http_get(url, headers, opener=None, timeout=90):
        opener = opener or build_opener()
        with opener.open(Request(url, headers=headers), timeout=timeout) as resp:
            raw = resp.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8-sig", "replace")


    def fetch(urls, headers):
        errors = []
        for url in urls:
            for attempt in range(2):
                try:
                    text = http_get(url, headers)
                    if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                        raise ValueError("web page instead of data")
                    return text
                except HTTPError as exc:
                    errors.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 404):
                        break
                except (URLError, OSError, ValueError) as exc:
                    errors.append(str(exc))
                time.sleep(3 * (attempt + 1))
        raise RuntimeError("; ".join(errors[-3:]))


    class BseClient:
        """Official BSE archive. Needs the bseindia.com cookie and Referer; uses curl_cffi if installed."""

        def __init__(self):
            try:
                from curl_cffi import requests as cffi          # optional, not required
                self.session = cffi.Session(impersonate="chrome")
                self.session.headers.update(BSE_HEADERS)
                self.session.get(BSE_HOME, timeout=30)
                self.get = lambda url: self.session.get(url, timeout=90).text
            except Exception:
                opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
                try:
                    http_get(BSE_HOME, BSE_HEADERS, opener, timeout=30)
                except (HTTPError, URLError, OSError):
                    pass
                self.get = lambda url: http_get(url, BSE_HEADERS, opener)

        def year(self, y, end):
            """Returns {date: close}; raises PermissionError when BSE refuses the request."""
            last = min(date(y, 12, 31), end)
            try:
                text = self.get(BSE_URL.format(frm=f"01/01/{y}", to=f"{last:%d/%m/%Y}"))
            except HTTPError as exc:
                raise (PermissionError if exc.code in (401, 403, 429) else ValueError)(f"HTTP {exc.code}")
            except Exception as exc:                        # urllib or curl_cffi network errors
                raise ValueError(f"request failed: {exc}")
            if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                raise PermissionError("BSE returned a web page (access refused)")
            try:
                return parse_daily_file(text)
            except ValueError:
                return {}                                   # no SENSEX rows for that year


    # ---------------------------------------------------------------- parsing
    def num(text):
        text = str(text or "").replace(",", "").replace('"', "").strip()
        if text in ("", "-", "null", "None", "NaN"):
            return None
        return float(text)


    def date_parser(samples):
        """Dates as YYYY-MM-DD, DD/MM/YYYY (BSE, Indian order), DD-Mon-YYYY, '22 May 2026' or /Date(ms)/."""
        numeric = [re.split(r"[/\-. ]", s.strip()) for s in samples if re.match(r"^\d{1,2}[/\-. ]\d{1,2}[/\-. ]\d{4}$", s.strip())]
        month_first = any(int(p[1]) > 12 for p in numeric) and not any(int(p[0]) > 12 for p in numeric)

        def read(text):
            s = text.strip().strip('"')
            if m := re.search(r"/Date\((\d+)", s):
                return datetime.fromtimestamp(int(m.group(1)) / 1000 + 19800, timezone.utc).date()
            if m := re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s):
                return date(int(m[1]), int(m[2]), int(m[3]))
            if m := re.match(r"^(\d{1,2})[/\-. ](\d{1,2})[/\-. ](\d{4})$", s):
                d, mo = (m[2], m[1]) if month_first else (m[1], m[2])
                return date(int(m[3]), int(mo), int(d))
            if m := re.match(r"^(\d{1,2})[\-\s]+([A-Za-z]{3,9})[\-\s,]+(\d{2,4})$", s):
                y = int(m[3]) + (0 if len(m[3]) == 4 else 1900 if int(m[3]) > 50 else 2000)
                return date(y, MONTH_NAMES[m[2][:3].upper()], int(m[1]))
            if m := re.match(r"^([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})$", s):
                return date(int(m[3]), MONTH_NAMES[m[1][:3].upper()], int(m[2]))
            raise ValueError(f"unknown date format {text!r}")
        return read


    def parse_daily_file(text):
        """BSE CSV/JSON download (or any file with Date and Close columns) -> {date: close}."""
        stripped = text.lstrip()
        if stripped[:1] == "<":
            raise ValueError("web page, not a data file")
        if stripped[:1] in "[{":
            data = json.loads(stripped)
            if isinstance(data, dict):
                data = next((v for v in data.values() if isinstance(v, list)), [])
            rows = [{str(k).upper(): v for k, v in item.items()} for item in data if isinstance(item, dict)]
            dkey = next((k for k in (rows[0] if rows else {}) if "DATE" in k or k in ("DT", "TDATE")), None)
            ckey = next((k for k in (rows[0] if rows else {}) if "CLOSE" in k), None)
            pairs = [(str(r[dkey]), r[ckey]) for r in rows] if dkey and ckey else []
        else:
            table = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
            idx = next((i for i, r in enumerate(table[:20])
                        if any(c.strip().upper() in ("DATE", "TRADE DATE", "OBSERVATION_DATE") for c in r)
                        and any(c.strip().upper() in ("CLOSE", "CLOSE PRICE", "CLOSING") for c in r)), None)
            if idx is None:
                raise ValueError("no Date and Close columns")
            head = [c.strip().upper() for c in table[idx]]
            di = next(i for i, h in enumerate(head) if h in ("DATE", "TRADE DATE", "OBSERVATION_DATE"))
            ci = next(i for i, h in enumerate(head) if h in ("CLOSE", "CLOSE PRICE", "CLOSING"))
            pairs = [(r[di], r[ci]) for r in table[idx + 1:] if len(r) > max(di, ci) and r[di].strip()]
        if not pairs:
            raise ValueError("no rows with a date and a close")
        read = date_parser([p[0] for p in pairs])
        out = {}
        for d, c in pairs:
            value = num(c)
            if value is not None:
                if not 50 < value < 500000:
                    raise ValueError(f"implausible SENSEX close {value} on {d}")
                out[read(d)] = value
        return out


    def parse_yahoo(text):
        doc = json.loads(text)
        result = (doc.get("chart") or {}).get("result") or []
        if not result:
            raise ValueError(f"Yahoo gave no data: {(doc.get('chart') or {}).get('error')}")
        res = result[0]
        if (res.get("meta") or {}).get("symbol") not in ("^BSESN", None):
            raise ValueError("Yahoo returned a different symbol")
        offset = (res.get("meta") or {}).get("gmtoffset", 19800)
        closes = res["indicators"]["quote"][0]["close"]
        out = {}
        for ts, value in zip(res.get("timestamp") or [], closes):
            if value is not None:
                out[datetime.fromtimestamp(ts + offset, timezone.utc).date()] = round(float(value), 2)
        return out


    def parse_oecd(text):
        """OECD SDMX-JSON -> {YYYY-MM: index}."""
        doc = json.loads(text)
        if doc.get("errors"):
            raise ValueError(f"OECD error: {doc['errors']}")
        data = doc.get("data", doc)
        structure = data.get("structure") or (data.get("structures") or [None])[0]
        dims = structure["dimensions"]["observation"]
        tpos = next(i for i, d in enumerate(dims) if d["id"] == "TIME_PERIOD")
        periods = [v["id"] for v in dims[tpos]["values"]]
        series = list(data["dataSets"][0].get("series", {}).values())
        if len(series) != 1:
            raise ValueError("OECD did not return exactly one series")
        out = {}
        for key, value in series[0]["observations"].items():
            parts = key.split(":")
            value = value[0] if isinstance(value, list) else value
            if value is not None:
                out[periods[int(parts[tpos] if len(parts) == len(dims) else parts[-1])][:7]] = float(value)
        return out


    def parse_fred(text):
        rows = [r for r in csv.reader(io.StringIO(text)) if r]
        head = [c.strip().upper() for c in rows[0]] if rows else []
        if "SPASTT01INM661N" not in head:
            raise ValueError("not FRED's SPASTT01INM661N file")
        vi = head.index("SPASTT01INM661N")
        out = {}
        for r in rows[1:]:
            p = re.split(r"[/\-.]", r[0].strip())
            if len(p) == 3 and num(r[vi]) is not None:
                y, m = (p[0], p[1]) if len(p[0]) == 4 else (p[2], p[1])
                out[f"{int(y):04d}-{int(m):02d}"] = num(r[vi])
        return out


    def check_daily_anchors(name, series):
        hits = 0
        for day, value in DAILY_ANCHORS.items():
            if day in series:
                if abs(series[day] - value) > 0.06:
                    raise ValueError(f"{day} reads {series[day]}, but SENSEX closed at {value}")
                hits += 1
        return hits


    # ---------------------------------------------------------------- loading
    def load(input_dir, start, end):
        bse, yahoo, oecd, fred = {}, {}, {}, {}
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if not (path.is_file() and path.suffix.lower() in (".csv", ".json", ".txt")):
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                for name, parser, store in (("Yahoo ^BSESN", parse_yahoo, yahoo), ("OECD", parse_oecd, oecd),
                                            ("FRED", parse_fred, fred), ("BSE SENSEX", parse_daily_file, bse)):
                    try:
                        data = parser(text)
                    except (ValueError, KeyError, IndexError, TypeError, StopIteration, csv.Error):
                        continue
                    if parser is parse_daily_file and "ADJ CLOSE" in text[:300].upper():
                        name, store = "Yahoo ^BSESN (CSV)", yahoo      # a Yahoo download, not BSE's own file
                    store.update(data)
                    print(f"  {path.name}: {name}")
                    break
        else:
            client, failures, refused = BseClient(), [], 0
            for y in range(start.year - 1 if start.month == 1 else start.year, end.year + 1):
                try:
                    bse.update(client.year(y, end))
                except PermissionError as exc:
                    failures.append(y)
                    refused += 1
                    if refused >= 3 and not bse:
                        print(f"  BSE: refused ({exc}); using the other sources")
                        break
                except ValueError:
                    failures.append(y)
                time.sleep(0.5)
            if bse:
                print(f"  BSE: {len(bse)} daily closes" + (f"; years not read: {failures}" if failures else ""))
            p1 = int(datetime(start.year - 1, 12, 1, tzinfo=timezone.utc).timestamp())
            p2 = int(datetime.combine(end + timedelta(2), datetime.min.time(), timezone.utc).timestamp())
            for name, call, store in (
                    ("Yahoo ^BSESN", lambda: parse_yahoo(fetch([u.format(p1=p1, p2=p2) for u in YAHOO_URLS],
                                                               {"User-Agent": CHROME, "Accept": "application/json"})), yahoo),
                    ("OECD API", lambda: parse_oecd(fetch([OECD_URL], {"User-Agent": CHROME})), oecd),
                    ("FRED", lambda: parse_fred(fetch([FRED_URL], {"User-Agent": "AcademicResearchCollector/1.0 (FRED CSV)"})), fred)):
                try:
                    store.update(call())
                    print(f"  {name}: {len(store)} values")
                except (RuntimeError, ValueError, KeyError, IndexError, TypeError, StopIteration, csv.Error) as exc:
                    print(f"  {name}: not used ({exc})")
        return bse, yahoo, oecd, fred


    # ---------------------------------------------------------------- build
    def monthly_oecd(oecd, fred):
        for name, series in (("OECD API", oecd), ("FRED", fred)):
            hits = 0
            for key, value in OECD_ANCHORS.items():
                if key in series:
                    if abs(series[key] - value) > 0.0005:
                        raise RuntimeError(f"{name} {key} reads {series[key]}, published {value}")
                    hits += 1
            if series and hits < 2:
                raise RuntimeError(f"{name}: too few hand-checked months; wrong series")
        shared = [k for k in oecd if k in fred]
        differ = [k for k in shared if abs(oecd[k] - fred[k]) > 0.0005 * max(1, oecd[k])]
        if shared and len(differ) > 0.02 * len(shared):
            raise RuntimeError(f"OECD API and FRED differ on {len(differ)} of {len(shared)} months")
        merged = {k: (oecd.get(k, fred.get(k)), "OECD_API+FRED" if k in oecd and k in fred and k not in differ
                      else "OECD_API" if k in oecd else "FRED") for k in set(oecd) | set(fred)}
        return merged, len(shared), differ


    def combine_daily(bse, yahoo):
        picked, stats = {}, Counter()
        for day in set(bse) | set(yahoo):
            b, y = bse.get(day), yahoo.get(day)
            if b is not None and y is not None:
                if abs(b - y) <= max(0.06, 2e-6 * b):
                    picked[day], key = (b, "BSE", "YAHOO_BSESN"), "agree"
                else:
                    picked[day], key = (b, "BSE", f"YAHOO_DIFFERS ({y:.2f})"), "differ"
            elif b is not None:
                picked[day], key = (b, "BSE", "SINGLE_SOURCE"), "only_bse"
            else:
                picked[day], key = (y, "YAHOO_BSESN", "SINGLE_SOURCE"), "only_yahoo"
            stats[key] += 1
        shared = stats["agree"] + stats["differ"]
        if shared > 250 and stats["differ"] > 0.05 * shared:
            raise RuntimeError(f"BSE and Yahoo differ on {stats['differ']} of {shared} days; a file is misaligned")
        # Drop isolated bad ticks in single-source data: a jump of >20% (SENSEX's largest real daily move
        # is about 17%) that fully reverses the next day. Hand-checked dates are never dropped.
        days = sorted(picked)
        dropped = []
        for a, d, b in zip(days, days[1:], days[2:]):
            va, vd, vb = picked[a][0], picked[d][0], picked[b][0]
            if (picked[d][2] == "SINGLE_SOURCE" and d not in DAILY_ANCHORS and abs(vd / va - 1) > 0.20
                    and abs(vd / vb - 1) > 0.20 and abs(vb / va - 1) < 0.05):
                dropped.append(d)
        for d in dropped:
            del picked[d]
        return picked, stats, dropped


    def scale_factor(picked, oecd_m):
        """SENSEX monthly average / OECD index; median over months with full daily data."""
        by_month = defaultdict(list)
        for day, (close, _, _) in picked.items():
            by_month[f"{day:%Y-%m}"].append(close)
        ratios = {m: statistics.fmean(v) / oecd_m[m][0] for m, v in by_month.items() if m in oecd_m and len(v) >= 12}
        if len(ratios) < 12:
            raise RuntimeError("too few months with both daily SENSEX data and OECD values to check the scale")
        k = statistics.median(ratios.values())
        if abs(k / K_REFERENCE - 1) > 0.01:
            raise RuntimeError(f"daily data give {k:.2f} SENSEX points per OECD point, expected {K_REFERENCE}; "
                               "the daily file is not BSE SENSEX")
        off = sorted((m for m, r in ratios.items() if abs(r / k - 1) > 0.01))
        if len(off) > 0.15 * len(ratios):
            raise RuntimeError(f"daily averages disagree with OECD in {len(off)} of {len(ratios)} months")
        return k, len(ratios), off


    def build_rows(picked, oecd_m, k, start, end):
        first_daily = min(picked)
        gaps = [(a, b) for a, b in zip(sorted(picked), sorted(picked)[1:]) if a >= start - timedelta(10) and (b - a).days > 10]
        if any((b - a).days > 45 for a, b in gaps):
            raise RuntimeError("daily data have gaps over 45 days: " + ", ".join(f"{a} to {b}" for a, b in gaps[:5]))
        rows, last, day = [], None, start - timedelta(10)
        while day <= end:
            if day in picked:
                last = day
            if day >= start:
                if last is not None:
                    close, source, confirmed = picked[last]
                    rows.append([day.isoformat(), f"{close / k:.4f}", f"{close:.2f}",
                                 "DAILY_OBSERVED" if last == day else "CARRIED_FORWARD", source, last.isoformat(), confirmed])
                else:                                   # before any daily data: previous month's OECD average
                    prev = f"{(day.replace(day=1) - timedelta(1)):%Y-%m}"
                    if prev not in oecd_m:
                        raise RuntimeError(f"no daily data and no OECD value for {prev} (needed for {day})")
                    value, src = oecd_m[prev]
                    rows.append([day.isoformat(), f"{value:.4f}", f"{value * k:.2f}",
                                 "MONTHLY_AVERAGE_PREVIOUS_MONTH", "OECD_MONTHLY", prev, src])
            day += timedelta(1)
        return rows, first_daily, gaps


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        bse, yahoo, oecd, fred = load(input_dir, start, end)
        daily = {}
        for name, series in (("BSE", bse), ("Yahoo", yahoo)):
            try:
                if series and check_daily_anchors(name, series) == 0 and name == "Yahoo":
                    raise ValueError("no hand-checked dates found")
                daily[name] = {d: v for d, v in series.items() if start - timedelta(40) <= d <= end}
            except ValueError as exc:
                print(f"  {name}: not used - {exc}")
        if not oecd and not fred:
            raise RuntimeError("No OECD monthly data could be read.\n" + MANUAL_HELP)
        if not any(daily.values()):
            raise RuntimeError("No daily SENSEX data could be read.\n" + MANUAL_HELP)

        print("Step 2/3  Cross-checking and building the daily calendar")
        oecd_m, shared, differ = monthly_oecd(oecd, fred)
        picked, stats, dropped = combine_daily(daily.get("BSE", {}), daily.get("Yahoo", {}))
        if (end - max(picked)).days > 6:
            raise RuntimeError(f"daily data stop on {max(picked)}, before {end}. Nothing was written.\n{MANUAL_HELP}")
        k, checked, off = scale_factor(picked, oecd_m)
        rows, first_daily, gaps = build_rows(picked, oecd_m, k, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(r) for r in rows)

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        types = Counter(r[3] for r in rows)
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values")
        print("  " + ", ".join(f"{t} {n}" for t, n in types.items()))
        print(f"  Scale: {k:.3f} SENSEX points = 1 OECD index point (OECD's own factor {K_REFERENCE})")
        print(f"  Monthly check: {checked - len(off)} of {checked} months of daily data average to the OECD value "
              f"within 1%" + (f" (outside: {', '.join(off[:8])})" if off else ""))
        if stats["agree"] + stats["differ"]:
            print(f"  BSE and Yahoo agree on {stats['agree']} days, differ on {stats['differ']}; "
                  f"BSE only {stats['only_bse']}, Yahoo only {stats['only_yahoo']}")
        else:
            print(f"  Daily closes from one source only (BSE {stats['only_bse']}, Yahoo {stats['only_yahoo']} days)")
        print(f"  OECD API and FRED agree on {shared - len(differ)} of {shared} months")
        if types.get("MONTHLY_AVERAGE_PREVIOUS_MONTH"):
            print(f"  Daily data begin {first_daily}; earlier days use the previous month's OECD average. "
                  "Save BSE's SENSEX history in a browser and use --input-dir to make them daily.")
        if dropped:
            print(f"  Dropped {len(dropped)} one-day spikes in single-source data: {[str(d) for d in dropped[:5]]}")
        if gaps:
            print(f"  Gaps over 10 days in daily data (carried forward): {[f'{a}..{b}' for a, b in gaps[:5]]}")
        print(f"  Last value: {rows[-1][1]} (SENSEX {rows[-1][2]}, {rows[-1][5]})")
        return rows


    # ---------------------------------------------------------------- self-test
    def self_test():
        nonlocal DAILY_ANCHORS, OECD_ANCHORS
        saved = DAILY_ANCHORS, OECD_ANCHORS
        days = [date(1989, 11, 1) + timedelta(i) for i in range((date(2026, 12, 4) - date(1989, 11, 1)).days)]
        days = [d for d in days if d.weekday() < 5 and (d.month, d.day) not in ((1, 1), (1, 26), (8, 15), (10, 2))]
        closes = {d: round(700 * 1.00035 ** i * (1 + 0.01 * ((i * 7) % 5 - 2)), 2) for i, d in enumerate(days)}
        by_month = defaultdict(list)
        for d, c in closes.items():
            by_month[f"{d:%Y-%m}"].append(c)
        oecd = {m: round(statistics.fmean(v) / K_REFERENCE, 4) for m, v in by_month.items()}
        yahoo = {d: c for d, c in closes.items() if d >= date(1997, 7, 1)}
        bse = dict(closes)
        differ_day = date(2005, 3, 10)
        yahoo[differ_day] = round(closes[differ_day] + 25, 2)
        spike = date(2003, 6, 11)
        yahoo[spike] = round(closes[spike] * 1.4, 2)
        del bse[spike]
        DAILY_ANCHORS = {d: closes[d] for d in (date(1998, 1, 5), date(2026, 11, 30))}
        OECD_ANCHORS = {k: oecd[k] for k in ("1990-01", "2015-01", "2026-11")}
        try:
            bse_csv = "Date,Open,High,Low,Close\n" + "\n".join(
                f"{d:%d-%b-%Y},{c:.2f},{c:.2f},{c:.2f},\"{c:,.2f}\"" for d, c in sorted(bse.items(), reverse=True))
            assert parse_daily_file(bse_csv) == bse
            assert parse_daily_file("Date,Close\n" + "\n".join(f"{d:%d/%m/%Y},{c}" for d, c in bse.items())) == bse
            yahoo_json = json.dumps({"chart": {"result": [{"meta": {"symbol": "^BSESN", "gmtoffset": 19800},
                "timestamp": [int(datetime(d.year, d.month, d.day, 3, 45, tzinfo=timezone.utc).timestamp()) for d in yahoo],
                "indicators": {"quote": [{"close": list(yahoo.values())}]}}], "error": None}})
            assert parse_yahoo(yahoo_json) == yahoo
            sdmx = json.dumps({"data": {"dataSets": [{"series": {"0:0": {"observations": {
                str(i): [oecd[m], 0] for i, m in enumerate(sorted(oecd))}}}}], "structure": {"dimensions": {
                "observation": [{"id": "TIME_PERIOD", "values": [{"id": m} for m in sorted(oecd)]}]}}}})
            assert parse_oecd(sdmx) == oecd
            fred_csv = "observation_date,SPASTT01INM661N\n" + "\n".join(f"{m}-01,{v}" for m, v in sorted(oecd.items()) if m <= "2026-08")
            for bad in ("<html>Access Denied</html>", "Date,Open\n01/01/1990,700"):
                try:
                    parse_daily_file(bad)
                    raise AssertionError("bad file accepted")
                except ValueError:
                    pass
            with tempfile.TemporaryDirectory() as tmp:
                folder, out = Path(tmp), Path(tmp) / "out" / "x.csv"
                (folder / "oecd.json").write_text(sdmx)
                (folder / "fred.csv").write_text(fred_csv)
                (folder / "yahoo.json").write_text(yahoo_json)
                run(DEFAULT_START, DEFAULT_END, folder, out)          # no BSE file: monthly before July 1997
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert len(rows) == 13483 and all(all(r.values()) for r in rows.values())
                assert rows["1990-03-15"]["value_type"] == "MONTHLY_AVERAGE_PREVIOUS_MONTH"
                assert rows["1990-03-15"]["observed_on"] == "1990-02"
                assert rows["1990-03-15"]["india_oecd_share_price_index_2015_100"] == f"{oecd['1990-02']:.4f}"
                assert rows["1997-07-01"]["value_type"] == "DAILY_OBSERVED"
                assert rows[str(spike)]["value_type"] == "CARRIED_FORWARD"       # bad tick removed
                (folder / "bse_sensex.csv").write_text(bse_csv)
                run(DEFAULT_START, DEFAULT_END, folder, out)          # with BSE: fully daily
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert all(r["value_type"] != "MONTHLY_AVERAGE_PREVIOUS_MONTH" for r in rows.values())
                assert rows["1990-01-01"]["observed_on"] == "1989-12-29"
                assert rows[str(differ_day)]["confirmed_by"].startswith("YAHOO_DIFFERS")
                assert rows["2000-01-04"]["confirmed_by"] == "YAHOO_BSESN"
                assert rows["1993-05-01"]["value_type"] == "CARRIED_FORWARD" and rows["1993-05-01"]["source"] == "BSE"
                sample = rows["2026-11-30"]
                assert abs(float(sample["india_oecd_share_price_index_2015_100"]) * K_REFERENCE - closes[date(2026, 11, 30)]) < 1
                assert all(r["observed_on"] <= r["date"] for r in rows.values())
        finally:
            DAILY_ANCHORS, OECD_ANCHORS = saved
        print("\nSELF-TEST PASS: BSE CSV formats, Yahoo JSON, OECD JSON, FRED, wrong-file rejection, scale check,")
        print("BSE/Yahoo agreement rules, spike removal, monthly fallback without look-ahead, carry-forward.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 11: India share-price index (OECD/SENSEX), daily")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with BSE SENSEX CSVs and/or OECD/FRED/Yahoo files saved in a browser")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 12  US stock indices (NASDAQ, S&P 500, Dow, Nasdaq-100, Russell 2000)
#     original script: dataset_12_us_nasdaq_composite/12_download_us_stock_indices_daily.py
# ================================================================================================
@indicator('12', 'US stock indices (NASDAQ, S&P 500, Dow, Nasdaq-100, Russell 2000)', 'dataset_12_us_nasdaq_composite', 'dataset_12_us_stock_indices_daily/us_stock_indices_daily.csv')
def dataset_12_us_nasdaq_composite(here):
    """Dataset 12 - US stock indices, daily closes, every calendar day 1990-01-01 to 2026-11-30, no blanks.

    Indices (official daily closing values, price indices without dividends)
      NASDAQ Composite, S&P 500, Dow Jones Industrial Average, Nasdaq-100, Russell 2000

    Output (one file in one folder, beside this script)
      dataset_12_us_stock_indices_daily/us_stock_indices_daily.csv
      date, the 5 index closes, value_type, and for each index: observed_on, source, confirmed_by

    Sources (the first listed is preferred when sources differ)
      NASDAQ Composite  FRED NASDAQCOM (Nasdaq, Inc.)      | Nasdaq.com API COMP        | Yahoo ^IXIC
      S&P 500           FRED SP500 (S&P DJI, last 10 yrs)  | Cboe SPX history file      | Yahoo ^GSPC
      Dow Jones         FRED DJIA (S&P DJI, last 10 yrs)   | MeasuringWorth daily DJIA  | Yahoo ^DJI (from 1992)
      Nasdaq-100        FRED NASDAQ100 (Nasdaq, Inc.)      | Nasdaq.com API NDX (1996+) | Yahoo ^NDX
      Russell 2000      Cboe RUT history file (from Nov 2020)                           | Yahoo ^RUT
      Most days are confirmed by two or three sources. Two stretches rest on one source, checked against
      hand-checked closes: the Dow in 1990-1991 (MeasuringWorth) and the Russell 2000 before Nov 2020 (Yahoo;
      FRED dropped Russell data in 2019).

    value_type: DAILY_OBSERVED (all five closed that day), CARRIED_FORWARD (no trading: last close),
    PARTLY_OBSERVED (a source lacks that day for one index; its last close is carried, see *_observed_on).

    Checks before anything is written
      - every source must match hand-checked closes (e.g. S&P 500 359.69 on 1990-01-02, 7344.73 on 2026-11-30)
      - FRED's Nasdaq files are skipped from Oct 2002 to Jul 2005: there they hold the day's high or low, not
        the close (FRED NASDAQCOM 2003-12-31 = 1996.62 = that day's low; the close was 2003.37)
      - year by year, a source that differs by >0.5% from every other source on >5% of days is not used
        for that year
      - each day: sources that agree confirm each other; if they differ the majority (then the more
        official source) wins and the other value is shown in confirmed_by
      - no index may have a gap of more than 7 days between closes (the longest US closure, Sep 2001)
      - data must reach the end date; otherwise the run stops and nothing is written

    Days without trading (weekends, US holidays) carry the last close forward: value_type CARRIED_FORWARD.
    No future value is ever used. Timing for Indian funds: the US close (4 PM New York) is 1:30-2:30 AM IST
    the next day, after Indian NAVs are struck, so use the previous day's row to predict Indian NAVs.

    Python 3.9+, standard library only (if the optional package curl_cffi is installed, Yahoo and Nasdaq
    access is more reliable). Run:
      python 12_download_us_stock_indices_daily.py
      python 12_download_us_stock_indices_daily.py --self-test
      python 12_download_us_stock_indices_daily.py --input-dir saved_files   (files saved in a browser)
    """

    import argparse
    import csv
    import gzip
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from collections import Counter
    from datetime import date, datetime, timedelta, timezone
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.parse import quote
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_12_us_stock_indices_daily" / "us_stock_indices_daily.csv"
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

    # index key: (CSV column for the close, prefix for its provenance columns, label)
    INDEXES = {
        "nasdaq":  ("us_nasdaq_composite_index", "nasdaq_composite", "NASDAQ Composite"),
        "sp500":   ("us_sp500_index", "sp500", "S&P 500"),
        "dow":     ("us_dow_jones_industrial_average", "dow_jones", "Dow Jones Industrial Average"),
        "ndx":     ("us_nasdaq_100_index", "nasdaq_100", "Nasdaq-100"),
        "russell": ("us_russell_2000_index", "russell_2000", "Russell 2000"),
    }
    # source: (index key, kind, code). Within an index, earlier = more official = preferred.
    SOURCE_INFO = {
        "FRED_NASDAQCOM":      ("nasdaq", "fred", "NASDAQCOM"),
        "NASDAQ_COMP":         ("nasdaq", "nasdaq", "COMP"),
        "YAHOO_IXIC":          ("nasdaq", "yahoo", "^IXIC"),
        "FRED_SP500":          ("sp500", "fred", "SP500"),
        "CBOE_SPX":            ("sp500", "cboe", "SPX"),
        "YAHOO_GSPC":          ("sp500", "yahoo", "^GSPC"),
        "FRED_DJIA":           ("dow", "fred", "DJIA"),
        "MEASURINGWORTH_DJIA": ("dow", "mw", "DJIA"),
        "YAHOO_DJI":           ("dow", "yahoo", "^DJI"),
        "FRED_NASDAQ100":      ("ndx", "fred", "NASDAQ100"),
        "NASDAQ_NDX":          ("ndx", "nasdaq", "NDX"),
        "YAHOO_NDX":           ("ndx", "yahoo", "^NDX"),
        "CBOE_RUT":            ("russell", "cboe", "RUT"),
        "YAHOO_RUT":           ("russell", "yahoo", "^RUT"),
    }
    SOURCES = {k: [n for n, info in SOURCE_INFO.items() if info[0] == k] for k in INDEXES}

    # Closing values checked by hand against at least two places (news reports, MeasuringWorth,
    # Cboe, Nasdaq, FRED, Yahoo). A source that contradicts any of them is not used.
    ANCHORS = {
        "nasdaq":  {date(1990, 1, 2): 459.33, date(2000, 3, 10): 5048.62, date(2003, 12, 31): 2003.37,
                    date(2020, 3, 23): 6860.67,
                    date(2026, 11, 20): 22617.73, date(2026, 11, 30): 24479.21},
        "sp500":   {date(1990, 1, 2): 359.69, date(2009, 3, 9): 676.53, date(2020, 3, 23): 2237.40,
                    date(2026, 11, 20): 6910.39, date(2026, 11, 30): 7344.73},
        "dow":     {date(1990, 1, 2): 2810.15, date(2009, 3, 9): 6547.05, date(2020, 3, 23): 18591.93,
                    date(2026, 11, 20): 48147.33, date(2026, 11, 30): 50823.73},
        "ndx":     {date(1990, 1, 2): 227.72, date(2003, 12, 31): 1467.92, date(2020, 3, 23): 7006.92,
                    date(2026, 11, 27): 26726.39,
                    date(2026, 11, 30): 27065.43},
        "russell": {date(1989, 12, 29): 168.31, date(1999, 12, 31): 504.75, date(2026, 11, 20): 2581.79,
                    date(2026, 11, 30): 2751.26},
    }

    # FRED's copies of the Nasdaq indices hold daily highs or lows instead of closes in this stretch
    # (checked: NASDAQCOM 2003-12-31 = 1996.62 and NASDAQ100 = 1459.06, the day's lows; Nasdaq.com and
    # Yahoo give the closes 2003.37 and 1467.92). Nasdaq.com and Yahoo cover these days.
    FRED_NASDAQ_BAD = (date(2002, 10, 1), date(2005, 7, 31))

    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={code}&cosd={a}&coed={b}"
    CBOE_URLS = ("https://cdn.cboe.com/api/global/us_indices/daily_prices/{code}_History.csv",
                 "https://cdn-api.cboe.com/api/global/us_indices/daily_prices/{code}_History.csv")
    MW_URL = ("https://www.measuringworth.com/datasets/DJA/export.php?monthStartD={a.month}&dayStartD={a.day}"
              "&yearStartD={a.year}&monthEndD={b.month}&dayEndD={b.day}&yearEndD={b.year}")
    YAHOO_URLS = tuple(f"https://{h}.finance.yahoo.com/v8/finance/chart/{{code}}?period1={{p1}}&period2={{p2}}"
                       "&interval=1d&events=history" for h in ("query1", "query2"))
    NASDAQ_URL = ("https://api.nasdaq.com/api/quote/{code}/historical?assetclass=index"
                  "&fromdate={a}&todate={b}&limit=2000")
    HEADERS = {
        "fred": {"User-Agent": "AcademicResearchCollector/1.0 (FRED CSV)", "Accept": "text/csv,*/*"},
        "cboe": {"User-Agent": CHROME, "Accept": "text/csv,*/*"},
        "mw": {"User-Agent": CHROME, "Accept": "text/csv,text/plain,*/*",
               "Referer": "https://www.measuringworth.com/datasets/DJA/"},
        "yahoo": {"User-Agent": CHROME, "Accept": "application/json,text/plain,*/*", "Accept-Language": "en-US,en;q=0.9"},
        "nasdaq": {"User-Agent": CHROME, "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9",
                   "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"},
    }

    MANUAL_HELP = """If a site blocks the script, open these links in a browser, save each one into a single folder
(any file names), then run:  python 12_download_us_stock_indices_daily.py --input-dir <that folder>
  FRED (CSV):  https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQCOM   (also id=NASDAQ100, id=SP500, id=DJIA)
  Cboe (CSV):  https://cdn.cboe.com/api/global/us_indices/daily_prices/SPX_History.csv   (also RUT_History.csv)
  MeasuringWorth Dow (CSV, needed for 1990-1991):  https://www.measuringworth.com/datasets/DJA/export.php?monthStartD=11&dayStartD=1&yearStartD=1989&monthEndD=1&dayEndD=31&yearEndD=1992
  Yahoo (save as .json):  https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC?period1=625881600&period2=1796256000&interval=1d
                          (same link with %5EDJI, %5EIXIC, %5ENDX, %5ERUT instead of %5EGSPC)
  Nasdaq (save as .json, optional):  https://api.nasdaq.com/api/quote/COMP/historical?assetclass=index&fromdate=1989-11-01&todate=2026-11-30&limit=12000   (also NDX)
Saved files are used first; anything still missing is downloaded (add --offline to skip downloading)."""


    # ---------------------------------------------------------------- download
    class Http:
        """urllib, or curl_cffi (browser-like TLS) when that optional package is installed."""

        def __init__(self):
            self.session = None
            try:
                from curl_cffi import requests as cffi          # optional
                self.session = cffi.Session(impersonate="chrome")
            except Exception:
                pass

        def get(self, url, headers, timeout=90):
            if self.session is not None:
                try:
                    resp = self.session.get(url, headers={k: v for k, v in headers.items() if k != "User-Agent"},
                                            timeout=timeout)
                    if resp.status_code >= 400:
                        raise HTTPError(url, resp.status_code, "refused", None, None)
                    return resp.text
                except HTTPError:
                    raise
                except Exception:
                    pass                                        # fall back to urllib
            with urlopen(Request(url, headers=headers), timeout=timeout) as resp:
                raw = resp.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return raw.decode("utf-8-sig", "replace")


    def fetch(urls, headers, http, timeout=90):
        errors = []
        for url in urls:
            for attempt in range(2):
                try:
                    text = http.get(url, headers, timeout)
                    if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                        raise ValueError("web page instead of data")
                    return text
                except HTTPError as exc:
                    errors.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 404):
                        break
                    time.sleep(15 if exc.code == 429 else 3)
                except (URLError, OSError, ValueError) as exc:
                    errors.append(str(exc)[:80])
                    time.sleep(3)
        raise RuntimeError("; ".join(errors[-3:]))


    def epoch(d):
        return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp())


    def download(name, a, b, http):
        kind, code = SOURCE_INFO[name][1:]
        if kind == "fred":
            found, data = classify_table(fetch([FRED_URL.format(code=code, a=a, b=b)], HEADERS[kind], http))
        elif kind == "cboe":
            found, data = classify_table(fetch([u.format(code=code) for u in CBOE_URLS], HEADERS[kind], http))
        elif kind == "mw":                                      # small pieces: one long request times out
            found, data, s, errors = name, {}, a, []
            while s <= b and len(errors) < 3:
                e = min(date(s.year + 3, 1, 1) - timedelta(1), b)
                try:
                    data.update(classify_table(fetch([MW_URL.format(a=s, b=e)], HEADERS[kind], http, 150))[1])
                except (RuntimeError, ValueError) as exc:
                    errors.append(f"{s.year}-{e.year}: {str(exc)[:60]}")
                    if s == a:
                        raise RuntimeError(errors[0])           # 1989-1991 is the part only this site has
                s = e + timedelta(1)
                time.sleep(1)
        elif kind == "yahoo":
            urls = [u.format(code=quote(code), p1=epoch(a), p2=epoch(b + timedelta(1))) for u in YAHOO_URLS]
            found, data = parse_yahoo(fetch(urls, HEADERS[kind], http))
        else:                                                   # Nasdaq API, in 5-year pieces
            found, data, s = name, {}, a
            while s <= b:
                e = max(min(date(s.year + 5, 1, 1) - timedelta(1), b), s + timedelta(1))   # API needs to > from
                piece_name, piece = parse_nasdaq(fetch([NASDAQ_URL.format(code=code, a=s, b=e)], HEADERS[kind], http))
                if piece and piece_name != name:
                    raise ValueError(f"Nasdaq returned {piece_name}")
                data.update(piece)
                s = e + timedelta(1)
                time.sleep(0.5)
        if found != name:
            raise ValueError(f"expected {name}, got {found}")
        return data


    # ---------------------------------------------------------------- parsing
    def num(text):
        text = str(text if text is not None else "").replace(",", "").replace('"', "").replace("$", "").strip()
        if text in ("", ".", "-", "--", "null", "None", "NaN", "N/A"):
            return None
        return float(text)


    def read_date(text):
        s = str(text).strip().strip('"')
        if m := re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s):
            return date(int(m[1]), int(m[2]), int(m[3])), True
        if m := re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s):                 # US order: month/day/year
            return date(int(m[3]), int(m[1]), int(m[2])), False
        raise ValueError(f"unknown date {text!r}")


    def classify_table(text):
        """Two-column CSV (FRED, Cboe or MeasuringWorth) -> (source name, {date: close})."""
        if text.lstrip()[:1] in ("<", "{", "["):
            raise ValueError("not a CSV table")
        rows = [r for r in csv.reader(io.StringIO(text)) if any(c.strip() for c in r)]
        idx = next((i for i, r in enumerate(rows[:6]) if len(r) >= 2
                    and r[0].strip().upper() in ("DATE", "OBSERVATION_DATE")), None)
        if idx is None:
            raise ValueError("no date/value header")
        code = rows[idx][1].strip().upper()
        out, iso = {}, None
        for r in rows[idx + 1:]:
            try:
                d, iso = read_date(r[0])
                value = num(r[1])
            except (ValueError, IndexError):
                continue                                        # footer or note line
            if value is not None:
                out[d] = value
        if not out:
            raise ValueError("no dated values")
        preamble = " ".join(",".join(r) for r in rows[:idx]).upper()
        if "MEASURINGWORTH" in preamble or (code == "DJIA" and iso is False):
            name = "MEASURINGWORTH_DJIA"
        else:
            name = f"FRED_{code}" if iso else f"CBOE_{code}"
        if name not in SOURCE_INFO:
            raise ValueError(f"unknown series {code}")
        return name, out


    def parse_yahoo(text):
        doc = json.loads(text)
        chart = doc.get("chart") if isinstance(doc, dict) else None
        if not isinstance(chart, dict):
            raise ValueError("not a Yahoo chart file")
        result = chart.get("result") or []
        if not result:
            raise ValueError(f"Yahoo gave no data: {chart.get('error')}")
        res = result[0]
        code = (res.get("meta") or {}).get("symbol", "")
        name = next((n for n, info in SOURCE_INFO.items() if info[1] == "yahoo" and info[2] == code), None)
        if name is None:
            raise ValueError(f"Yahoo symbol {code} is not one of the five indices")
        closes = res["indicators"]["quote"][0]["close"]
        out = {}
        for ts, value in zip(res.get("timestamp") or [], closes):
            if value is not None:                               # New York trading date
                out[datetime.fromtimestamp(ts - 5 * 3600, timezone.utc).date()] = round(float(value), 2)
        return name, out


    def parse_nasdaq(text):
        doc = json.loads(text)
        data = doc.get("data") if isinstance(doc, dict) else None
        if not isinstance(data, dict) or "tradesTable" not in data:
            status = doc.get("status") if isinstance(doc, dict) else None
            raise ValueError(f"not Nasdaq data {status.get('bCodeMessage') if isinstance(status, dict) else ''}")
        code = str(data.get("symbol") or "").upper()
        out = {}
        for row in (data.get("tradesTable") or {}).get("rows") or []:
            if all(num(row.get(k)) in (None, 0.0) for k in ("open", "high", "low")):
                continue                                        # holiday or stale copy row
            value = num(row.get("close"))
            if value:
                out[read_date(row["date"])[0]] = value
        name = f"NASDAQ_{code}" if code else None
        if out and name not in SOURCE_INFO:
            raise ValueError(f"Nasdaq symbol {code} not used")
        return name, out


    def parse_any(text):
        for parser in (parse_yahoo, parse_nasdaq, classify_table):
            try:
                return parser(text)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, csv.Error):
                continue
        raise ValueError("not a recognised data file")


    # ---------------------------------------------------------------- loading and checking
    def load(input_dir, start, end, offline):
        a, b = start - timedelta(45), min(end + timedelta(3), date.today())
        found = {}
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if not (path.is_file() and path.suffix.lower() in (".csv", ".json", ".txt", ".htm", ".html", "")):
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                if path.suffix.lower() in (".htm", ".html") and "{" in text:
                    text = text[text.index("{"):text.rindex("}") + 1]     # JSON page saved as a web page
                try:
                    name, data = parse_any(text)
                except ValueError:
                    continue
                if name and data:
                    found.setdefault(name, {}).update(data)
                    print(f"  {path.name}: {name}")
        if not offline:
            http = Http()
            for name in SOURCE_INFO:
                if name in found:
                    continue
                try:
                    found[name] = download(name, a, b, http)
                    print(f"  {name}: {len(found[name])} rows")
                except (RuntimeError, ValueError, KeyError, IndexError, TypeError, AttributeError, csv.Error) as exc:
                    print(f"  {name}: not used ({str(exc)[:120]})")
                time.sleep(1)
        lo, hi = FRED_NASDAQ_BAD
        return {n: {d: v for d, v in data.items() if a <= d <= end and d.weekday() < 5 and v > 0
                    and not (n in ("FRED_NASDAQCOM", "FRED_NASDAQ100") and lo <= d <= hi)}
                for n, data in found.items()}


    def check_anchors(name, data):
        key = SOURCE_INFO[name][0]
        bad = [f"{d} reads {data[d]}, published close {v}" for d, v in ANCHORS[key].items()
               if d in data and abs(data[d] - v) > 0.06]
        return bad


    def agree(x, y):
        return abs(x - y) <= max(0.051, 2e-6 * max(x, y))


    def bad_years(series):
        """{source: {year: example}} where the source differs by >0.5% from every other source on >5% of days."""
        out = {}
        for n in series:
            verdicts = {}
            for m in series:
                if m == n:
                    continue
                count = {}
                for d, v in series[n].items():
                    w = series[m].get(d)
                    if w:
                        c = count.setdefault(d.year, [0, 0, None])
                        c[0] += 1
                        if abs(v / w - 1) > 0.005:
                            c[1] += 1
                            c[2] = c[2] or f"{d} {v:.2f} vs {m} {w:.2f}"
                for year, (shared, big, example) in count.items():
                    if shared >= 20:
                        verdicts.setdefault(year, []).append(example if big > 0.05 * shared else None)
            out[n] = {y: v[0] for y, v in verdicts.items() if all(v)}
        return out


    def year_ranges(years):
        years, out = sorted(years), []
        for y in years:
            if out and y == out[-1][1] + 1:
                out[-1][1] = y
            else:
                out.append([y, y])
        return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


    def drop_bad_years(label, series):
        bad, kept = bad_years(series), {}
        for year in sorted({y for b in bad.values() for y in b}):
            present = [n for n in series if any(d.year == year for d in series[n])]
            flagged = [n for n in present if year in bad[n]]
            if flagged == present:                              # cannot tell which is right: keep the most official
                kept.setdefault(flagged[0], []).append(year)
                del bad[flagged[0]][year]
        for n, years in kept.items():
            print(f"  {label}: sources disagree in {year_ranges(years)}; kept {n} (most official)")
        for n, years in bad.items():
            if years:
                print(f"  {n}: not used for {year_ranges(years)} (differs from the other sources, "
                      f"e.g. {years[min(years)]})")
                series[n] = {d: v for d, v in series[n].items() if d.year not in years}
        return {n: s for n, s in series.items() if s}


    def combine(key, series):
        order = [n for n in SOURCES[key] if n in series]
        picked, stats, last = {}, Counter(), None
        for day in sorted(set().union(*(series[n] for n in order))):
            values = [(n, series[n][day]) for n in order if day in series[n]]
            if len(values) == 1:
                n, v = values[0]
                if last is not None and v == last and SOURCE_INFO[n][1] in ("cboe", "nasdaq"):
                    stats["holiday_copy"] += 1                  # these files repeat the last close on some holidays
                    continue
                picked[day] = (v, n, "SINGLE_SOURCE")
                stats["single"] += 1
            else:
                groups = []
                for n, v in values:
                    group = next((g for g in groups if agree(g[0][1], v)), None)
                    group.append((n, v)) if group else groups.append([(n, v)])
                best = max(groups, key=lambda g: (len(g), -order.index(g[0][0])))   # majority, then most official
                agreeing = "+".join(m for m, _ in best[1:])
                differing = [f"{m}_DIFFERS ({w:.2f})" for g in groups if g is not best for m, w in g]
                picked[day] = (best[0][1], best[0][0], "; ".join(filter(None, [agreeing, *differing])))
                stats["agree" if len(groups) == 1 else "differ"] += 1
            last = picked[day][0]
        # isolated bad ticks in single-source data: a jump of >25% that fully reverses next day
        days = sorted(picked)
        spikes = [d for a, d, b in zip(days, days[1:], days[2:])
                  if picked[d][2] == "SINGLE_SOURCE" and d not in ANCHORS[key]
                  and abs(picked[d][0] / picked[a][0] - 1) > 0.25 and abs(picked[d][0] / picked[b][0] - 1) > 0.25
                  and abs(picked[b][0] / picked[a][0] - 1) < 0.05]
        for d in spikes:
            del picked[d]
        return picked, stats, spikes


    def coverage_problem(label, picked, start, end):
        days = sorted(picked)
        if not days or days[0] > start:
            return f"{label}: no close on or before {start}"
        if (end - days[-1]).days > 6:
            return f"{label}: closes stop on {days[-1]}, before {end}"
        gaps = [f"{a}..{b}" for a, b in zip(days, days[1:]) if b > start and (b - a).days > 7]
        if gaps:
            return f"{label}: missing closes between {', '.join(gaps[:5])}"
        return None


    # ---------------------------------------------------------------- build
    def build_rows(picked_all, start, end):
        keys = list(INDEXES)
        last = dict.fromkeys(keys)
        rows, day = [], start - timedelta(45)
        while day <= end:
            observed = 0
            for k in keys:
                if day in picked_all[k]:
                    last[k], observed = day, observed + 1
            if day >= start:
                row = [day.isoformat()] + [f"{picked_all[k][last[k]][0]:.2f}" for k in keys]
                row.append("DAILY_OBSERVED" if observed == len(keys) else "CARRIED_FORWARD" if observed == 0
                           else "PARTLY_OBSERVED")
                for k in keys:
                    _, source, confirmed = picked_all[k][last[k]]
                    row += [last[k].isoformat(), source, confirmed]
                rows.append(row)
            day += timedelta(1)
        return rows


    def header():
        cols = ["date"] + [v[0] for v in INDEXES.values()] + ["value_type"]
        for _, prefix, _ in INDEXES.values():
            cols += [f"{prefix}_observed_on", f"{prefix}_source", f"{prefix}_confirmed_by"]
        return cols


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(header())
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, offline=False, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        loaded = load(input_dir, start, end, offline)

        print("Step 2/3  Checking and combining")
        picked_all, report, problems = {}, [], []
        for key, (_, _, label) in INDEXES.items():
            series = {}
            for name in SOURCES[key]:
                data = loaded.get(name)
                if not data:
                    continue
                bad = check_anchors(name, data)
                if bad:
                    print(f"  {name}: dropped, {bad[0]}")
                else:
                    series[name] = data
            series = drop_bad_years(label, series)
            if not series:
                problems.append(f"{label}: no usable source")
                continue
            picked, stats, spikes = combine(key, {n: series[n] for n in series})
            problem = coverage_problem(label, picked, start, end)
            if problem:
                problems.append(problem)
            picked_all[key] = picked
            report.append((label, list(series), picked, stats, spikes))
        if problems:
            raise RuntimeError("Nothing was written:\n  " + "\n  ".join(problems) + "\n" + MANUAL_HELP)
        rows = build_rows(picked_all, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(r) for r in rows)

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        types = Counter(r[6] for r in rows)
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values ("
              + ", ".join(f"{t} {n}" for t, n in types.items()) + ")")
        for label, used, picked, stats, spikes in report:
            notes = [p[2] for d, p in picked.items() if d >= start]
            single = notes.count("SINGLE_SOURCE")
            differ = sum("DIFFERS" in n for n in notes)
            print(f"  {label}: {len(notes)} trading days; sources {', '.join(used)}")
            print(f"     confirmed by 2+ sources {len(notes) - single - differ}, sources differ {differ}, "
                  f"one source only {single}" + (f"; dropped one-day spikes {[str(d) for d in spikes]}" if spikes else ""))
        last_row = dict(zip(header(), rows[-1]))
        print("  Last row: " + ", ".join(f"{v[2]} {last_row[v[0]]}" for v in INDEXES.values()))
        print("  Note: US closes come after Indian NAV cut-off; for Indian funds use the previous day's row.")
        return rows


    # ---------------------------------------------------------------- self-test
    def self_test():
        nonlocal ANCHORS
        saved = ANCHORS
        holidays = {(1, 1), (7, 4), (12, 25)}
        days = [date(1989, 11, 1) + timedelta(i) for i in range((date(2026, 12, 4) - date(1989, 11, 1)).days)]
        hol = date(2026, 11, 26)                                # a weekday holiday (Thanksgiving)
        days = [d for d in days if d.weekday() < 5 and (d.month, d.day) not in holidays and d != hol]
        base = {"nasdaq": 450, "sp500": 350, "dow": 2700, "ndx": 220, "russell": 165}
        true = {k: {d: round(b * 1.00028 ** i * (1 + 0.004 * ((i * 7) % 5 - 2)), 2) for i, d in enumerate(days)}
                for k, b in base.items()}
        ANCHORS = {k: {d: true[k][d] for d in (date(1990, 1, 2), date(2009, 3, 9), date(2026, 11, 30))} for k in base}

        def fred(code, k, first=date(1989, 11, 1), low=None):
            rows = [f"{d},{true[k][d] * (0.99 if low and low[0] <= d <= low[1] else 1):.3f}" for d in days if d >= first]
            rows.append(f"{hol},")
            return f"observation_date,{code}\n" + "\n".join(rows) + "\n"

        def cboe(code, k, first=date(1989, 11, 1)):
            rows = [f"{d:%m/%d/%Y},{true[k][d]:.6f}" for d in days if d >= first]
            rows += [f"{hol:%m/%d/%Y},{true[k][date(2026, 11, 25)]:.6f}", f"12/06/2026,{true[k][date(2026, 12, 3)]:.6f}"]
            return f"DATE,{code}\n" + "\n".join(rows) + "\n"

        def yahoo(code, k, first=date(1989, 11, 1), shift=0, edit=None):
            values = {d: true[k][d] for d in days if d >= first}
            values.update(edit or {})
            ds = sorted(values)
            ts = [epoch(d + timedelta(shift)) + 14 * 3600 + 1800 for d in ds]
            return json.dumps({"chart": {"result": [{"meta": {"symbol": code, "gmtoffset": -18000}, "timestamp": ts,
                                                      "indicators": {"quote": [{"close": [values[d] for d in ds]}]}}],
                                         "error": None}})

        def nasdaq(code, k, first, off_year=None):
            rows = [{"date": f"{d:%m/%d/%Y}",
                     "close": f"{round(true[k][d] * (1.01 if d.year == off_year else 1), 1 if d.year < 1998 else 2):,.2f}",
                     "open": "1.00", "high": "1.00", "low": "1.00"} for d in days if d >= first]
            rows.append({"date": f"{hol:%m/%d/%Y}", "close": "9.99", "open": "0.00", "high": "0.00", "low": "0.00"})
            return json.dumps({"data": {"symbol": code, "tradesTable": {"rows": rows[::-1]}}, "status": {"rCode": 200}})

        mw_rows = "\n".join(f'"{d.month}/{d.day}/{d.year}","{true["dow"][d]:.2f}"' for d in days)
        files = {
            "a.csv": fred("NASDAQCOM", "nasdaq", low=(date(2002, 12, 1), date(2005, 4, 30))),   # FRED's real defect
            "b.json": nasdaq("COMP", "nasdaq", date(1989, 11, 1), off_year=2012),                # 1% off in 2012
            "c.json": yahoo("^IXIC", "nasdaq"),
            "d.csv": fred("SP500", "sp500", date(2016, 12, 1)), "e.csv": cboe("SPX", "sp500"),
            "f.json": yahoo("^GSPC", "sp500", edit={date(2005, 3, 10): true["sp500"][date(2005, 3, 10)] + 3}),
            "g.csv": fred("DJIA", "dow", date(2016, 12, 1)),
            "h.csv": '"Citation: Samuel H. Williamson, MeasuringWorth, 2026. "\n"Date","DJIA"\n' + mw_rows + "\n",
            "i.json": yahoo("^DJI", "dow", date(1992, 1, 2)),
            "j.csv": fred("NASDAQ100", "ndx"), "k.json": nasdaq("NDX", "ndx", date(1996, 7, 1)),
            "l.json": yahoo("^NDX", "ndx", shift=1),            # dates shifted by a day: must be dropped
            "m.csv": cboe("RUT", "russell", date(2020, 11, 27)),
            "n.json": yahoo("^RUT", "russell", edit={date(2003, 6, 11): true["russell"][date(2003, 6, 11)] * 1.5}),
            "old_v1_monthly.csv": "month,us_nasdaq_composite_monthly_avg_index\n2000-01,4013.49\n",
            "verification.json": json.dumps({"status": "PASS"}),
        }
        try:
            assert classify_table(files["h.csv"])[0] == "MEASURINGWORTH_DJIA"
            assert classify_table(files["e.csv"])[0] == "CBOE_SPX" and classify_table(files["d.csv"])[0] == "FRED_SP500"
            assert parse_nasdaq(files["b.json"])[1][date(1990, 1, 2)] == round(true["nasdaq"][date(1990, 1, 2)], 1)
            assert hol not in parse_nasdaq(files["b.json"])[1]
            for bad in ("<html>Access Denied</html>", '{"data":null,"status":{"rCode":400}}', "month,value\n2000-01,5\n"):
                try:
                    parse_any(bad)
                    raise AssertionError("bad file accepted")
                except ValueError:
                    pass
            with tempfile.TemporaryDirectory() as tmp:
                folder, out = Path(tmp), Path(tmp) / "out" / "x.csv"
                for fname, text in files.items():
                    (folder / fname).write_text(text)
                run(DEFAULT_START, DEFAULT_END, folder, True, out)
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert len(rows) == 13483 and all(all(r.values()) for r in rows.values())
                assert all(r["date"] >= r[f"{p}_observed_on"] for r in rows.values() for _, p, _ in INDEXES.values())
                r = rows["1990-01-01"]
                assert r["value_type"] == "CARRIED_FORWARD" and r["sp500_observed_on"] == "1989-12-29"
                r = rows["1990-01-02"]
                assert r["value_type"] == "DAILY_OBSERVED" and float(r["us_sp500_index"]) == true["sp500"][date(1990, 1, 2)]
                assert r["sp500_source"] == "CBOE_SPX" and r["sp500_confirmed_by"] == "YAHOO_GSPC"
                assert r["dow_jones_source"] == "MEASURINGWORTH_DJIA" and r["dow_jones_confirmed_by"] == "SINGLE_SOURCE"
                assert r["nasdaq_composite_confirmed_by"] == "NASDAQ_COMP+YAHOO_IXIC"
                assert r["nasdaq_100_confirmed_by"] == "SINGLE_SOURCE"          # shifted Yahoo ^NDX was dropped
                assert "YAHOO_GSPC_DIFFERS" in rows["2005-03-10"]["sp500_confirmed_by"]
                assert rows["2003-06-11"]["russell_2000_observed_on"] == "2003-06-10"   # spike removed
                assert rows["2018-05-02"]["sp500_source"] == "FRED_SP500"
                assert rows["2018-05-02"]["sp500_confirmed_by"] == "CBOE_SPX+YAHOO_GSPC"
                assert rows["2026-11-26"]["value_type"] == "CARRIED_FORWARD"   # Cboe holiday copy not counted
                assert rows["2026-11-26"]["sp500_observed_on"] == "2026-11-25"
                assert rows["2026-11-30"]["russell_2000_confirmed_by"] == "YAHOO_RUT"
                r = rows["2003-12-31"]                                   # FRED's high/low stretch is skipped
                assert r["nasdaq_composite_source"] == "NASDAQ_COMP" and r["nasdaq_composite_confirmed_by"] == "YAHOO_IXIC"
                assert float(r["us_nasdaq_composite_index"]) == true["nasdaq"][date(2003, 12, 31)]
                r = rows["2012-06-15"]                                   # Nasdaq's off year is dropped, others kept
                assert r["nasdaq_composite_source"] == "FRED_NASDAQCOM" and r["nasdaq_composite_confirmed_by"] == "YAHOO_IXIC"
                assert rows["2011-06-15"]["nasdaq_composite_confirmed_by"] == "NASDAQ_COMP+YAHOO_IXIC"
                assert float(rows["2026-11-30"]["us_dow_jones_industrial_average"]) == true["dow"][date(2026, 11, 30)]
                # a source contradicting a hand-checked close is dropped
                (folder / "f.json").write_text(yahoo("^GSPC", "sp500", edit={date(2009, 3, 9): true["sp500"][date(2009, 3, 9)] + 1}))
                run(DEFAULT_START, DEFAULT_END, folder, True, out)
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert rows["2009-03-09"]["sp500_source"] == "CBOE_SPX"
                assert not any("YAHOO_GSPC" in r["sp500_confirmed_by"] for r in rows.values())
                # no Yahoo Russell: 1990-2020 has no source, so the run must stop and keep the old file
                before = out.read_text()
                (folder / "n.json").unlink()
                try:
                    run(DEFAULT_START, DEFAULT_END, folder, True, out)
                    raise AssertionError("incomplete data accepted")
                except RuntimeError as exc:
                    assert "Russell 2000" in str(exc)
                assert out.read_text() == before
        finally:
            ANCHORS = saved
        print("\nSELF-TEST PASS: FRED, Cboe, MeasuringWorth, Yahoo and Nasdaq formats; v1 files ignored; hand-checked")
        print("closes; FRED 2002-2005 defect skipped; bad source-years dropped; majority rule; holiday copies;")
        print("spike removal; carry-forward; gaps stop the run.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 12: US stock indices (NASDAQ, S&P 500, Dow, Nasdaq-100, Russell 2000), daily")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with files saved in a browser (FRED/Cboe/MeasuringWorth CSV, Yahoo/Nasdaq JSON)")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir files, no downloads")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 13  US nonfarm payrolls
#     original script: dataset_13_us_nonfarm_payrolls/13_download_us_nonfarm_payrolls_daily.py
# ================================================================================================
@indicator('13', 'US nonfarm payrolls', 'dataset_13_us_nonfarm_payrolls', 'dataset_13_us_nonfarm_payrolls_daily/us_nonfarm_payrolls_daily.csv')
def dataset_13_us_nonfarm_payrolls(here):
    """Dataset 13 - US total nonfarm payrolls, daily, 1990-01-01 to 2026-11-30, no blank values.

    Payrolls are a monthly number, published once a month in the BLS "Employment Situation" report
    (8:30 AM New York time). This file turns it into a daily series with no look-ahead: every calendar
    day shows the latest number that had been PUBLISHED on or before that day.

    Output (one file in one folder, beside this script)
      dataset_13_us_nonfarm_payrolls_daily/us_nonfarm_payrolls_daily.csv
      date
      us_total_nonfarm_payroll_thousands_persons   level of the latest month, as published
      us_payroll_monthly_change_thousands_persons  the headline jobs number, as published
      reference_month, released_on, is_release_day
      value_basis        AS_PUBLISHED (ALFRED archive) or REVISED_FALLBACK (archive copy not received)
      revised_payroll_thousands_persons, revised_monthly_change_thousands_persons
                         the same month as revised today (includes later revisions = look-ahead)
      revised_source, revised_confirmed_by

    Sources
      ALFRED (St. Louis Fed archive of every published version of PAYEMS): the numbers exactly as
        published on each release day, e.g. Oct 2026 +165k on 2026-11-06, Apr 2020 -20,500k on
        2020-05-08 (corrected to -20,537k on 2020-05-11), Oct and Nov 2025 published together on
        2025-12-16 after the government shutdown
      BLS LABSTAT file or BLS public API, series CES0000000001: today's official revised values
      FRED PAYEMS and the newest ALFRED version: the same revised values, compared month by month

    Checks before anything is written
      - all 450 release dates 1989-2026 are built in (BLS rule + exceptions + 3 corrections, checked
        against ALFRED); each downloaded version must hold the month due on that date
      - first prints must match hand-checked headlines (+165k Oct 2026, +29k Sep 2026, -105k Oct 2025,
        +64k Nov 2025, +119k Sep 2025, +50k Dec 2025, -20,500k Apr 2020, +2,509k May 2020, +4,800k Jun 2020,
        +26k Mar 1990, +210k Nov 1989)
      - BLS, FRED and ALFRED must agree on revised values; any difference is shown in revised_confirmed_by
      - every release up to the end date must have data; otherwise the run stops and nothing is written

    Timing for Indian funds: the report comes out at 6:00-7:00 PM IST, after Indian NAVs are struck,
    so use the previous day's row to predict Indian NAVs. Use the revised_* columns for analysis only,
    not for back-testing a forecast.

    Python 3.9+, standard library only (optional: curl_cffi). Run:
      python 13_download_us_nonfarm_payrolls_daily.py
      python 13_download_us_nonfarm_payrolls_daily.py --self-test
      python 13_download_us_nonfarm_payrolls_daily.py --input-dir saved_files
    """

    import argparse
    import csv
    import gzip
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_13_us_nonfarm_payrolls_daily" / "us_nonfarm_payrolls_daily.csv"
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

    ALFRED_PAGE = "https://alfred.stlouisfed.org/series/downloaddata?seid=PAYEMS"
    ALFRED_CSV = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={ids}&vintage_date={dates}&cosd={cosd}&coed={coed}"
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=PAYEMS"
    BLS_FILE = "https://download.bls.gov/pub/time.series/ce/ce.data.00a.TotalNonfarm.Employment"
    BLS_API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
    BLS_ID = "CES0000000001"
    FRED_HEADERS = {"User-Agent": "AcademicResearchCollector/1.0 (FRED CSV)", "Accept": "text/csv,text/html,*/*"}
    BLS_HEADERS = {"User-Agent": CHROME, "Accept": "text/plain,*/*", "Accept-Language": "en-US,en;q=0.9",
                   "Referer": "https://download.bls.gov/pub/time.series/ce/"}

    # BLS publishes on the 3rd Friday after the week that contains the 12th. These months differ
    # (holidays, December data, shutdowns). Rule + exceptions + CORRECTIONS = all 450 ALFRED
    # release dates from 1989-09-01 to KNOWN_UNTIL.
    EXCEPTIONS = {
        "1991-12": "1992-01-10", "1992-06": "1992-07-02", "1992-12": "1993-01-08", "1995-12": "1996-01-19",
        "1996-12": "1997-01-10", "1997-06": "1997-07-03", "1997-12": "1998-01-09", "1998-06": "1998-07-02",
        "1998-10": "1998-11-05", "1998-12": "1999-01-08", "2002-12": "2003-01-10", "2003-06": "2003-07-03",
        "2003-12": "2004-01-09", "2008-06": "2008-07-03", "2008-12": "2009-01-09", "2009-06": "2009-07-02",
        "2009-12": "2010-01-08", "2013-09": "2013-10-22", "2013-10": "2013-11-08", "2013-12": "2014-01-10",
        "2014-06": "2014-07-03", "2014-12": "2015-01-09", "2015-06": "2015-07-02", "2015-12": "2016-01-08",
        "2019-12": "2020-01-10", "2020-06": "2020-07-02", "2020-12": "2021-01-08", "2024-12": "2025-01-10",
        "2025-06": "2025-07-03", "2025-09": "2025-11-20", "2025-10": "2025-12-16", "2025-11": "2025-12-16",
        "2025-12": "2026-01-09", "2026-01": "2026-02-11", "2026-06": "2026-07-02",
    }
    CORRECTIONS = (date(2002, 12, 9), date(2003, 10, 10), date(2020, 5, 11))
    KNOWN_FROM, KNOWN_UNTIL = "1989-08", "2026-11"          # months whose release dates are built in

    # First-print headline changes (thousands), checked in BLS releases, ALFRED and news reports.
    FIRST_PRINT_ANCHORS = {
        "1989-11": ("1989-12-08", 210), "1990-03": ("1990-04-06", 26),
        "2020-04": ("2020-05-08", -20500), "2020-05": ("2020-06-05", 2509), "2020-06": ("2020-07-02", 4800),
        "2025-09": ("2025-11-20", 119), "2025-10": ("2025-12-16", -105), "2025-11": ("2025-12-16", 64),
        "2025-12": ("2026-01-09", 50), "2026-09": ("2026-10-02", 29), "2026-10": ("2026-11-06", 165),
    }
    # Revised levels move with every benchmark, so only a wide identity check is used for them.
    REVISED_RANGES = {"1990-01": (105000, 113000), "2020-04": (125000, 136000), "2026-01": (150000, 166000)}

    MANUAL_HELP = """If a site blocks the script, open these links in a browser, save each file into one folder, then run:
  python 13_download_us_nonfarm_payrolls_daily.py --input-dir <that folder>
  FRED (CSV):      https://fred.stlouisfed.org/graph/fredgraph.csv?id=PAYEMS
  BLS (text file): https://download.bls.gov/pub/time.series/ce/ce.data.00a.TotalNonfarm.Employment
The as-published numbers come from ALFRED; if it blocks the script, run again later.
Releases it does not send use revised values on the official date (value_basis = REVISED_FALLBACK)."""


    # ---------------------------------------------------------------- calendar helpers
    def month_key(d):
        return f"{d.year:04d}-{d.month:02d}"


    def prev_month(m):
        y, mm = map(int, m.split("-"))
        return f"{y - (mm == 1):04d}-{12 if mm == 1 else mm - 1:02d}"


    def next_month(m):
        y, mm = map(int, m.split("-"))
        return f"{y + (mm == 12):04d}-{1 if mm == 12 else mm + 1:02d}"


    def iter_months(first, last):
        m = first
        while m <= last:
            yield m
            m = next_month(m)


    def expected_release(m):
        if m in EXCEPTIONS:
            return date.fromisoformat(EXCEPTIONS[m])
        d12 = date(int(m[:4]), int(m[5:]), 12)
        return d12 + timedelta((5 - d12.weekday()) % 7) + timedelta(20)   # Saturday of that week + 20 days


    def month_due(day):
        """Latest month whose report was due on or before this day."""
        m = prev_month(month_key(day))
        while expected_release(m) > day:
            m = prev_month(m)
        return m


    def release_dates(page_dates, end):
        """Built-in dates (verified) plus, after them, ALFRED's list or the BLS rule."""
        known = {expected_release(m) for m in iter_months(KNOWN_FROM, KNOWN_UNTIL)} | set(CORRECTIONS)
        last_known = max(known)
        later = [d for d in page_dates if d > last_known]
        if not later:
            later = [expected_release(m) for m in iter_months(next_month(KNOWN_UNTIL), month_key(end + timedelta(60)))]
        return sorted(known | set(later)), last_known


    # ---------------------------------------------------------------- download
    class Http:
        """urllib, or curl_cffi (browser-like TLS) when that optional package is installed."""

        def __init__(self):
            self.session = None
            try:
                from curl_cffi import requests as cffi
                self.session = cffi.Session(impersonate="chrome")
            except Exception:
                pass

        def get(self, url, headers, timeout=90, body=None):
            if self.session is not None and body is None:
                try:
                    resp = self.session.get(url, headers={k: v for k, v in headers.items() if k != "User-Agent"},
                                            timeout=timeout)
                    if resp.status_code >= 400:
                        raise HTTPError(url, resp.status_code, "refused", None, None)
                    return resp.text
                except HTTPError:
                    raise
                except Exception:
                    pass
            with urlopen(Request(url, data=body, headers=headers), timeout=timeout) as resp:
                raw = resp.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return raw.decode("utf-8-sig", "replace")


    def fetch(url, headers, http, body=None, html_ok=False, tries=3):
        errors = []
        for _ in range(tries):
            try:
                text = http.get(url, headers, body=body)
                if not html_ok and text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                    raise ValueError("web page instead of data")
                return text
            except HTTPError as exc:
                errors.append(f"HTTP {exc.code}")
                if exc.code in (401, 403, 404):
                    break
                time.sleep(10 if exc.code == 429 else 3)
            except (URLError, OSError, ValueError) as exc:
                errors.append(str(exc)[:80])
                time.sleep(3)
        raise RuntimeError("; ".join(errors[-2:]))


    # ---------------------------------------------------------------- parsers
    def cell(text):
        text = str(text).replace(",", "").strip()
        if text in ("", ".", "#N/A", "NA", "-"):
            return None
        value = float(text)
        if not 1000 < value < 500000:
            raise ValueError(f"implausible payroll level {value}")
        return int(round(value))


    def parse_fred(text):
        rows = list(csv.reader(io.StringIO(text)))
        if not rows or [c.strip().upper() for c in rows[0][:2]] not in (["OBSERVATION_DATE", "PAYEMS"], ["DATE", "PAYEMS"]):
            raise ValueError("not a FRED PAYEMS file")
        out = {r[0][:7]: cell(r[1]) for r in rows[1:] if len(r) > 1}
        return {m: v for m, v in out.items() if v is not None}


    def parse_alfred(text):
        """ALFRED CSV (columns PAYEMS_YYYYMMDD) -> {version date: {month: thousands}}."""
        rows = list(csv.reader(io.StringIO(text)))
        if not rows or rows[0][0].strip().lower() != "observation_date":
            raise ValueError("not an ALFRED file")
        cols = {}
        for i, name in enumerate(rows[0][1:], 1):
            m = re.fullmatch(r"PAYEMS_(\d{4})(\d{2})(\d{2})", name.strip())
            if m:
                cols[i] = date(int(m[1]), int(m[2]), int(m[3]))
        if not cols:
            raise ValueError("no PAYEMS version columns")
        out = {v: {} for v in cols.values()}
        for r in rows[1:]:
            for i, v in cols.items():
                value = cell(r[i]) if i < len(r) else None
                if value is not None:
                    out[v][r[0][:7]] = value
        return out


    def parse_alfred_page(text):
        """ALFRED series page -> release dates listed in its version menus."""
        if "PAYEMS" not in text or "<option" not in text:
            raise ValueError("not the ALFRED PAYEMS page")
        found = re.findall(r"<option[^>]*?(?:value=\"(\d{4}-\d{2}-\d{2})\")?[^>]*>\s*(\d{4}-\d{2}-\d{2})?\s*</option>", text)
        dates = sorted({date.fromisoformat(a or b) for a, b in found if a or b})
        if len(dates) < 100:
            raise ValueError("release list not found on the page")
        return dates


    def parse_bls_file(text):
        if not text.lstrip().lower().startswith("series_id"):
            raise ValueError("not a BLS LABSTAT file")
        out = {}
        for line in text.splitlines()[1:]:
            p = [x.strip() for x in line.split("\t")]
            if len(p) >= 4 and p[0] == BLS_ID and re.fullmatch(r"M(0[1-9]|1[0-2])", p[2]) and cell(p[3]):
                out[f"{p[1]}-{p[2][1:]}"] = cell(p[3])
        if not out:
            raise ValueError(f"{BLS_ID} not in the file")
        return out


    def parse_bls_api(text):
        doc = json.loads(text)
        if not isinstance(doc, dict) or "Results" not in doc:
            raise ValueError("not a BLS API answer")
        if doc.get("status") != "REQUEST_SUCCEEDED":
            raise ValueError("BLS API: " + " ".join(doc.get("message") or [])[:100])
        out = {}
        for series in (doc["Results"] or {}).get("series", []):
            if series.get("seriesID") == BLS_ID:
                for row in series.get("data", []):
                    if re.fullmatch(r"M(0[1-9]|1[0-2])", row.get("period", "")) and cell(row["value"]):
                        out[f"{row['year']}-{row['period'][1:]}"] = cell(row["value"])
        return out


    def parse_any(text):
        for name, parser in (("FRED", parse_fred), ("ALFRED", parse_alfred), ("PAGE", parse_alfred_page),
                             ("BLS_FILE", parse_bls_file), ("BLS_API", parse_bls_api)):
            try:
                return name, parser(text)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, csv.Error):
                continue
        raise ValueError("not recognised")


    def load(input_dir, start, end, offline):
        got = {"FRED": {}, "BLS_FILE": {}, "BLS_API": {}, "PAGE": [], "ALFRED": {}}
        if input_dir:
            seen = {}
            for path in sorted(Path(input_dir).iterdir()):
                if not path.is_file():
                    continue
                try:
                    name, data = parse_any(path.read_text(encoding="utf-8-sig", errors="replace"))
                except ValueError:
                    continue                                       # v1 files and others are skipped
                if name == "ALFRED":
                    for v, d in data.items():
                        got["ALFRED"].setdefault(v, {}).update(d)
                elif name == "PAGE":
                    got["PAGE"] = sorted(set(got["PAGE"]) | set(data))
                else:
                    got[name].update(data)
                seen[name] = seen.get(name, 0) + 1
            print("  saved files used: " + (", ".join(f"{n} x{c}" for n, c in seen.items()) or "none"))
        if offline:
            return got
        http = Http()
        for name, url, parser in (("FRED", FRED_URL, parse_fred), ("BLS_FILE", BLS_FILE, parse_bls_file)):
            try:
                got[name] = parser(fetch(url, FRED_HEADERS if name == "FRED" else BLS_HEADERS, http))
                print(f"  {name}: {len(got[name])} months, to {max(got[name])}")
            except (RuntimeError, ValueError) as exc:
                print(f"  {name}: not used ({str(exc)[:100]})")
        if not got["BLS_FILE"]:                                      # official API: 10 years per request
            try:
                for y in range(start.year - 1, end.year + 1, 10):
                    body = json.dumps({"seriesid": [BLS_ID], "startyear": str(y), "endyear": str(min(y + 9, end.year))})
                    got["BLS_API"].update(parse_bls_api(fetch(BLS_API, {"User-Agent": CHROME, "Content-Type": "application/json"},
                                                              http, body.encode())))
                print(f"  BLS_API: {len(got['BLS_API'])} months")
            except (RuntimeError, ValueError, KeyError) as exc:
                print(f"  BLS_API: not used ({str(exc)[:100]})")
        try:                                                         # needed for releases after the built-in dates
            got["PAGE"] = parse_alfred_page(fetch(ALFRED_PAGE, FRED_HEADERS, http, html_ok=True))
        except (RuntimeError, ValueError) as exc:
            print(f"  ALFRED release list: not read ({str(exc)[:60]}); built-in release dates used")
        dates, last_known = release_dates(got["PAGE"], end)
        first = max([d for d in dates if d <= start] or dates[:1])
        wanted = [d for d in dates if first <= d <= end and d not in got["ALFRED"]]
        print(f"  ALFRED: downloading {len(wanted)} published versions, 5 per request (about 3 minutes) ...")
        for i in range(0, len(wanted), 5):
            group = wanted[i:i + 5]
            try:
                got["ALFRED"].update(fetch_alfred(group, http, tries=2))
            except (RuntimeError, ValueError) as exc:
                for v in group:                                      # one at a time if a group fails
                    try:
                        got["ALFRED"].update(fetch_alfred([v], http))
                    except (RuntimeError, ValueError):
                        pass
                if i == 10 and not got["ALFRED"]:
                    print(f"  ALFRED: not reachable ({str(exc)[:80]})")
                    return got
            time.sleep(1)
        missing = [v for v in wanted if v not in got["ALFRED"]]
        if missing:                                                  # one more try for lost versions
            time.sleep(20)
            for v in missing:
                try:
                    got["ALFRED"].update(fetch_alfred([v], http))
                except (RuntimeError, ValueError):
                    pass
        newest = max(d for d in [x for x in dates if x <= last_known] + got["PAGE"] if d <= date.today())
        try:                                                         # newest version, full history = today's series
            got["ALFRED"].update(fetch_alfred([newest], http, full=True))
        except (RuntimeError, ValueError):
            pass
        print(f"  ALFRED: {sum(first <= v <= end for v in got['ALFRED'])} of {len(wanted)} versions received")
        return got


    def fetch_alfred(group, http, tries=3, full=False):
        cosd = date(1939, 1, 1) if full else date(group[0].year - 1, group[0].month, 1)
        url = ALFRED_CSV.format(ids=",".join(["PAYEMS"] * len(group)), dates=",".join(map(str, group)),
                                cosd=cosd, coed=group[-1].replace(day=1))
        data = parse_alfred(fetch(url, FRED_HEADERS, http, tries=tries))
        if set(data) != set(group) or not all(data.values()):
            raise ValueError("ALFRED returned other versions")
        return data


    # ---------------------------------------------------------------- checks and building
    def revised_series(got, newest):
        """{month: (value, source, confirmed_by)}: official BLS first, then FRED, then newest ALFRED version."""
        sources = [("BLS_LABSTAT", got["BLS_FILE"]) if got["BLS_FILE"] else ("BLS_API", got["BLS_API"]),
                   ("FRED_PAYEMS", got["FRED"]), ("ALFRED_LATEST", newest)]
        sources = [(n, s) for n, s in sources if s]
        out = {}
        for m in sorted(set().union(*(s for _, s in sources))) if sources else []:
            have = [(n, s[m]) for n, s in sources if m in s]
            name, value = have[0]
            notes = ["+".join(n for n, v in have[1:] if v == value)]
            differ = [f"{n}={v}" for n, v in have[1:] if v != value]
            notes += ["DIFFERS " + " ".join(differ)] if differ else []
            out[m] = (value, name, " ".join(x for x in notes if x) or "SINGLE_SOURCE")
        return out


    def check_alfred(alfred):
        """Drop versions that do not hold the month due that day; reject all if a headline anchor fails."""
        latest = {}
        for v, d in alfred.items():
            top = max(d)
            if v <= expected_release(KNOWN_UNTIL) and top != month_due(v):
                print(f"  ALFRED version {v} ends at {top}, expected {month_due(v)}: not used")
                continue
            if prev_month(top) not in d:
                continue
            latest[v] = top
        first_print = {}
        for v in sorted(latest):
            first_print.setdefault(latest[v], v)
        for m, (day, change) in FIRST_PRINT_ANCHORS.items():
            v = date.fromisoformat(day)
            if v in latest and m in alfred[v] and prev_month(m) in alfred[v]:
                got = alfred[v][m] - alfred[v][prev_month(m)]
                if got != change or (first_print.get(m) != v and m != "2025-10"):
                    print(f"  ALFRED not used: {m} first print {got:+} on {first_print.get(m)}, "
                          f"BLS published {change:+} on {day}")
                    return {}
        return latest


    def build(got, start, end):
        dates, last_known = release_dates(got["PAGE"], end)
        alfred = got["ALFRED"]
        latest = check_alfred(alfred)
        revised = revised_series(got, alfred[max(latest)] if latest else {})
        if not revised:
            raise RuntimeError("Nothing was written: no FRED, BLS or ALFRED payroll data\n" + MANUAL_HELP)
        for m, (lo, hi) in REVISED_RANGES.items():
            if m in revised and not lo <= revised[m][0] <= hi:
                raise RuntimeError(f"Nothing was written: {m} payrolls {revised[m][0]} is not the PAYEMS series")
        differ = [m for m, r in revised.items() if "DIFFERS" in r[2] and m >= month_key(start)]
        if differ:
            print(f"  revised values differ between sources in {len(differ)} months (official BLS used), e.g. {differ[:3]}")

        before = [d for d in dates if d <= start]
        if not before:
            raise RuntimeError(f"Nothing was written: no release date on or before {start}")
        releases = []                         # (date, month, level, change, basis)
        for r in [d for d in dates if before[-1] <= d <= end]:
            if r in latest:
                m = latest[r]
                releases.append((r, m, alfred[r][m], alfred[r][m] - alfred[r][prev_month(m)], "AS_PUBLISHED"))
            else:
                m = month_due(r)
                if m not in revised or prev_month(m) not in revised:
                    raise RuntimeError(f"Nothing was written: no data for {m} (released {r})\n" + MANUAL_HELP)
                releases.append((r, m, revised[m][0], revised[m][0] - revised[prev_month(m)][0], "REVISED_FALLBACK"))
        fallback = [r for r in releases if r[4] != "AS_PUBLISHED"]
        print(f"  {len(releases)} releases: {len(releases) - len(fallback)} as published"
              + (f", {len(fallback)} with revised values (ALFRED copy not received), e.g. {fallback[0][0]}" if fallback else ""))
        if end > last_known and not got["PAGE"]:
            print(f"  note: release dates after {last_known} follow the BLS rule (ALFRED list not available)")

        rows, i, day = [], 0, start
        while day <= end:
            while i + 1 < len(releases) and releases[i + 1][0] <= day:
                i += 1
            r, m, level, change, basis = releases[i]
            rv, rsrc, rconf = revised.get(m, (level, "NONE", "NOT_IN_REVISED_SOURCES"))
            rchange = rv - revised[prev_month(m)][0] if prev_month(m) in revised else change
            rows.append([day.isoformat(), level, change, m, r.isoformat(), int(r == day), basis, rv, rchange, rsrc, rconf])
            day += timedelta(1)
        return rows, len(fallback)


    HEADER = ["date", "us_total_nonfarm_payroll_thousands_persons", "us_payroll_monthly_change_thousands_persons",
              "reference_month", "released_on", "is_release_day", "value_basis",
              "revised_payroll_thousands_persons", "revised_monthly_change_thousands_persons",
              "revised_source", "revised_confirmed_by"]


    def run(start, end, input_dir=None, offline=False, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        got = load(input_dir, start, end, offline)
        print("Step 2/3  Checking")
        rows, n_fallback = build(got, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(str(c) != "" for c in r) for r in rows)
        print("Step 3/3  Writing")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(HEADER)
            w.writerows(rows)
        os.replace(tmp, out_file)
        last = rows[-1]
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {last[0]}, no blank values; {sum(r[5] for r in rows)} release days")
        print(f"  last row: {last[3]} payrolls {last[1]} thousand, change {last[2]:+} (released {last[4]}, {last[6]}); "
              f"revised today {last[7]}, change {last[8]:+}")
        if n_fallback:
            print(f"  {n_fallback} releases use revised values; run again later to get them as published.")
        print("  For Indian funds use the previous day's row (report: 8:30 AM New York = evening IST).")
        return rows


    # ---------------------------------------------------------------- self-test
    def fake_sources():
        """Synthetic sources shaped like the real ones (anchors true, ALFRED first column trimmed)."""
        months = list(iter_months("1939-01", KNOWN_UNTIL))
        points = [("1939-01", 30000), ("1990-01", 109000), ("2020-03", 151500), ("2020-04", 131000), (KNOWN_UNTIL, 159200)]
        revised = {}
        for (m0, v0), (m1, v1) in zip(points, points[1:]):
            span = list(iter_months(m0, m1))
            revised.update({m: round(v0 + (v1 - v0) * i / (len(span) - 1)) for i, m in enumerate(span)})
        dates = [d for d in release_dates([], DEFAULT_END)[0] if d <= expected_release(KNOWN_UNTIL)]
        vintages, known = {}, months[:months.index("1989-07") + 1]
        for r in dates:
            if r in CORRECTIONS:
                vintages[r] = dict(vintages[max(vintages)])
                vintages[r][known[-1]] -= 37
                continue
            known += [m for m in iter_months(next_month(known[-1]), KNOWN_UNTIL) if expected_release(m) == r]
            vintages[r] = {k: revised[k] + (60 if k == known[-1] else 20 if k == known[-2] else 0) for k in known}
        for m, (day, change) in FIRST_PRINT_ANCHORS.items():
            v = date.fromisoformat(day)
            vintages[v][m] = vintages[v][prev_month(m)] + change
        vintages[date(2020, 5, 11)] = dict(vintages[date(2020, 5, 8)], **{"2020-04": vintages[date(2020, 5, 8)]["2020-04"] - 37})
        vintages[max(dates)] = {k: revised[k] for k in vintages[max(dates)]}     # newest version = today's series
        return revised, vintages


    def alfred_csv(vintages, group, full=False):
        cosd = "1939-01" if full else month_key(date(group[0].year - 1, group[0].month, 1))
        coed = month_key(group[-1])
        lines = ["observation_date," + ",".join(f"PAYEMS_{v:%Y%m%d}" for v in group)]
        for m in sorted(set().union(*(vintages[v] for v in group))):
            vals = [str(vintages[v].get(m, "")) if (j or cosd <= m <= coed) else "" for j, v in enumerate(group)]
            lines.append(f"{m}-01," + ",".join(vals))
        return "\n".join(lines) + "\n"


    def self_test():
        revised, vintages = fake_sources()
        fred = "observation_date,PAYEMS\n" + "\n".join(f"{m}-01,{v}" for m, v in revised.items()) + "\n"
        bls = "series_id\tyear\tperiod\tvalue\tfootnote_codes\n" + "\n".join(
            f"{BLS_ID}    \t{m[:4]}\tM{m[5:]}\t{v + (5 if m == '2001-05' else 0):>12}\t" for m, v in revised.items()) + "\n"
        vs = [v for v in sorted(vintages) if v >= date(1989, 12, 8)]
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp) / "in", Path(tmp) / "out" / "x.csv"
            folder.mkdir()
            (folder / "fred.csv").write_text(fred)
            (folder / "bls.txt").write_text(bls)
            (folder / "v1_monthly.csv").write_text("month,us_total_nonfarm_payroll_thousands_persons\n2000-01,131011\n")

            def write_alfred(skip=()):
                for f in folder.glob("alfred_*.csv"):
                    f.unlink()
                for i in range(0, len(vs), 5):
                    if i not in skip:
                        (folder / f"alfred_{i:03d}.csv").write_text(alfred_csv(vintages, vs[i:i + 5]))

            def go():
                return {r[0]: r for r in run(DEFAULT_START, DEFAULT_END, folder, True, out)}

            write_alfred()
            rows = go()
            assert len(rows) == 13483
            file_rows = list(csv.reader(out.open()))
            assert file_rows[0] == HEADER and all(all(c != "" for c in r) for r in file_rows)
            assert {r[6] for r in rows.values()} == {"AS_PUBLISHED"}
            r = rows["1990-01-01"]
            assert r[3] == "1989-11" and r[4] == "1989-12-08" and r[2] == 210
            assert rows["1990-01-04"][3] == "1989-11" and rows["1990-01-05"][3] == "1989-12" and rows["1990-01-05"][5] == 1
            r = rows["2026-11-30"]
            assert r[3] == "2026-10" and r[4] == "2026-11-06" and r[2] == 165 and r[7] == revised["2026-10"]
            assert rows["2026-11-05"][3] == "2026-09" and rows["2026-11-05"][2] == 29
            assert rows["2025-12-16"][3] == "2025-11" and rows["2025-12-16"][2] == 64        # two months, one day
            assert rows["2025-12-15"][3] == "2025-09" and rows["2025-11-19"][3] == "2025-08"
            assert rows["2020-05-08"][2] == -20500 and rows["2020-05-11"][2] == -20537      # correction that day
            assert rows["2001-06-30"][9] == "BLS_LABSTAT" and "DIFFERS FRED_PAYEMS" in rows["2001-06-30"][10]
            assert rows["2010-06-30"][10].startswith("FRED_PAYEMS") and "DIFFERS" not in rows["2010-06-30"][10]
            # one request lost -> those 5 releases use revised values, the rest stay as published
            write_alfred(skip=(200,))
            rows = go()
            lost = [r for r in rows.values() if r[6] == "REVISED_FALLBACK"]
            assert lost and len({r[4] for r in lost}) == 5 and all(r[1] == revised[r[3]] for r in lost)
            # wrong headline in ALFRED -> archive rejected, every release uses revised values on its date
            good = vintages[date(2026, 11, 6)]["2026-10"]
            vintages[date(2026, 11, 6)]["2026-10"] += 1
            write_alfred()
            rows = go()
            r = rows["2026-11-30"]
            assert r[6] == "REVISED_FALLBACK" and r[3] == "2026-10" and r[4] == "2026-11-06" and r[1] == revised["2026-10"]
            assert rows["2025-12-16"][3] == "2025-11" and rows["2013-10-22"][3] == "2013-09"
            vintages[date(2026, 11, 6)]["2026-10"] = good
            # no FRED and no BLS -> revised values from the newest ALFRED version
            (folder / "fred.csv").unlink()
            (folder / "bls.txt").unlink()
            (folder / "alfred_latest.csv").write_text(alfred_csv(vintages, [max(vintages)], full=True))
            write_alfred()
            rows = go()
            assert rows["2026-11-30"][9] == "ALFRED_LATEST" and rows["2026-11-30"][7] == revised["2026-10"]
            # nothing usable -> stop, old file kept
            before = out.read_text()
            for f in folder.glob("alfred_*.csv"):
                f.unlink()
            try:
                go()
                raise AssertionError("empty input accepted")
            except RuntimeError:
                pass
            assert out.read_text() == before
        print("\nSELF-TEST PASS: release dates, as-published values, double release, correction, anchors,")
        print("lost requests, rejected archive, BLS/FRED/ALFRED cross-check, v1 files ignored, empty input stops.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 13: US nonfarm payrolls, daily, as published")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with files saved in a browser (FRED CSV, BLS text file, ALFRED CSV)")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir files")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 14  US 3-month Treasury yield
#     original script: dataset_14_us_3m_treasury_yield/14_download_us_3m_treasury_yield_daily.py
# ================================================================================================
@indicator('14', 'US 3-month Treasury yield', 'dataset_14_us_3m_treasury_yield', 'dataset_14_us_3m_treasury_yield_daily/us_3m_treasury_yield_daily.csv')
def dataset_14_us_3m_treasury_yield(here):
    """Dataset 14 - US 3-month Treasury yield (constant maturity), daily, no blank days.

    Output (one file in one folder, beside this script):
      dataset_14_us_3m_treasury_yield_daily/us_3m_treasury_yield_daily.csv
      date, us_3m_treasury_constant_maturity_yield_pct, value_type, source, observed_on, confirmed_by
      13,483 rows: every calendar day from 1990-01-01 to 2026-11-30.

    Sources (three official publications of the same yield)
      TREASURY      US Department of the Treasury, Daily Treasury Par Yield Curve Rates, "3 Mo"
                    (the producer of the yield; yearly CSV files from 2 Jan 1990, XML feed as backup)
      FED_H15       Federal Reserve Board H.15, series RIFLGFCM03_N.B (Data Download Program file;
                    the Fed plans to retire this file on 31 Mar 2027, after which Treasury + FRED remain)
      FRED_DGS3MO   the same H.15 series on FRED (St. Louis Fed), daily from 1981
      FRED_GS3M     H.15 monthly average; used only to check every month of the daily values

    How each day gets its value
      two or three sources agree        -> that value; confirmed_by lists the sources that agree
      sources differ                    -> the value most sources share (Treasury wins a tie);
                                           confirmed_by also shows "DIFFERS name=value"
      only one source has the day       -> that value, confirmed_by SINGLE_SOURCE
      no trading (weekend, US holiday)  -> last published yield, value_type CARRIED_FORWARD,
                                           observed_on shows its date (no future data is used)
    Treasury's file leaves the 3-month blank on some days when the yield was zero (e.g. 10 and 18 Dec
    2008); H.15 and FRED publish 0.00 for those days, so they are filled with the official value.

    Checks: hand-checked yields (1990, 2008, 2020, Nov 2026) for every source; a source that differs
    from the others on more than 2% of days is dropped; every month's average must match H.15's
    monthly GS3M; no gap longer than a week; nothing is written if a check fails.

    Yields are percent per year, end of day (about 3:30 PM New York = 1:00-2:00 AM IST next day).
    For Indian mutual fund NAVs, use the previous day's row.

    Python 3.9+, standard library only.
      python 14_download_us_3m_treasury_yield_daily.py
      python 14_download_us_3m_treasury_yield_daily.py --self-test
      python 14_download_us_3m_treasury_yield_daily.py --input-dir saved_files   (if downloads are blocked)
    """

    import argparse
    import csv
    import gzip
    import io
    import os
    import re
    import statistics
    import sys
    import tempfile
    import time
    from collections import Counter, defaultdict
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_14_us_3m_treasury_yield_daily" / "us_3m_treasury_yield_daily.csv"
    HEADER = ["date", "us_3m_treasury_constant_maturity_yield_pct", "value_type", "source", "observed_on", "confirmed_by"]
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    TREASURY_FIRST_YEAR = 1990
    TOL = 0.005
    PRIORITY = ("TREASURY", "FED_H15", "FRED_DGS3MO")

    TREASURY_CSV = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
                    "daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
    TREASURY_XML = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
                    "?data=daily_treasury_yield_curve&field_tdr_date_value={y}")
    FED_H15 = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series=bf17364827e38702b42a58cf8eaa3f78"
               "&lastobs=&from=&to=&filetype=csv&label=include&layout=seriescolumn&type=package")
    FRED_DGS3MO = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DGS3MO"
    FRED_GS3M = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=GS3M"
    H15_ID = "RIFLGFCM03_N.B"
    BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    RESEARCH = "AcademicResearchCollector/1.0 (FRED CSV)"
    AGENTS = {"browser": (BROWSER, RESEARCH, None), "fred": (RESEARCH, BROWSER, None)}

    # Closing yields checked by hand in Treasury's file, the Fed's H.15 file and FRED (Dec 2026).
    DAILY_ANCHORS = {date(1989, 12, 29): 7.80, date(1990, 1, 2): 7.83, date(1990, 1, 3): 7.89,
                     date(2001, 9, 13): 2.74, date(2008, 12, 10): 0.00, date(2008, 12, 19): 0.02,
                     date(2020, 3, 23): 0.02, date(2026, 11, 20): 4.32, date(2026, 11, 30): 4.32}
    MONTHLY_ANCHORS = {"1990-01": 7.90, "2008-12": 0.03, "2020-04": 0.14, "2026-09": 4.09,
                       "2026-10": 4.23, "2026-11": 4.29}
    # Last close before 1 Jan 1990 (FED_H15 and FRED agree); used only if no source supplies it.
    BUILT_IN_START = (date(1989, 12, 29), 7.80)

    MANUAL_HELP = f"""If downloads are blocked, save these files with a browser into one folder:
  {FRED_DGS3MO}
  {FED_H15}
(optionally also {FRED_GS3M} and Treasury's yearly CSV files), then run:
  python 14_download_us_3m_treasury_yield_daily.py --input-dir <that folder>"""


    # ---------------------------------------------------------------- download
    def fetch(url, kind, timeout=90):
        errors = []
        for agent in AGENTS[kind]:
            headers = {"Accept": "text/csv,application/xml,text/plain,*/*", "Accept-Language": "en-US,en;q=0.9"}
            if agent:
                headers["User-Agent"] = agent
            for attempt in range(2):
                try:
                    with urlopen(Request(url, headers=headers), timeout=timeout) as resp:
                        raw = resp.read()
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    text = raw.decode("utf-8-sig", "replace")
                    if text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                        errors.append("web page instead of data")
                        break
                    return text
                except HTTPError as exc:
                    errors.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 404, 429):
                        break
                except (URLError, OSError) as exc:
                    errors.append(f"{type(exc).__name__}: {exc}")
                time.sleep(2 * (attempt + 1))
        raise RuntimeError("; ".join(errors[-3:]))


    # ---------------------------------------------------------------- parsing
    DATE_RE = re.compile(r"^\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}$")


    def num(text):
        text = (text or "").strip()
        if text in ("", ".", "N/A", "NA", "ND", "NC"):
            return None
        value = float(text)
        if not -1 < value < 25:
            raise ValueError(f"implausible yield {value}")
        return value


    def date_reader(samples):
        """YYYY-MM-DD, MM/DD/YYYY (Treasury) or DD-MM-YYYY (after an Excel re-save)."""
        short = [re.split(r"[/\-.]", s.strip()) for s in samples]
        short = [p for p in short if len(p[0]) <= 2]
        day_first = any(int(p[0]) > 12 for p in short)

        def read(text):
            p = re.split(r"[/\-.]", text.strip())
            if len(p[0]) == 4:
                return date(int(p[0]), int(p[1]), int(p[2]))
            d, m = (p[0], p[1]) if day_first else (p[1], p[0])
            return date(int(p[2]), int(m), int(d))
        return read


    def read_columns(text, value_name):
        if text.lstrip()[:1] == "<":
            raise ValueError("web page, not a CSV file")
        rows = [r for r in csv.reader(io.StringIO(text)) if r and any(c.strip() for c in r)]
        head = [c.strip().upper() for c in rows[0]] if rows else []
        date_col = next((i for i, h in enumerate(head) if h in ("DATE", "OBSERVATION_DATE")), None)
        if date_col is None or value_name not in head:
            raise ValueError(f"no DATE / {value_name} columns")
        vi = head.index(value_name)
        body = [r for r in rows[1:] if len(r) > max(date_col, vi) and DATE_RE.match(r[date_col].strip())]
        to_date = date_reader([r[date_col] for r in body])
        out = {}
        for r in body:
            value = num(r[vi])
            if value is not None:
                out[to_date(r[date_col])] = value
        return out


    def parse_treasury_csv(text):
        return read_columns(text, "3 MO")


    def parse_treasury_xml(text):
        if "BC_3MONTH" not in text:
            raise ValueError("not Treasury's yield-curve XML")
        out = {}
        for block in re.findall(r"<m:properties>(.*?)</m:properties>", text, re.S):
            day = re.search(r"<d:NEW_DATE[^>]*>(\d{4}-\d{2}-\d{2})", block)
            value = re.search(r"<d:BC_3MONTH[^>/]*>([^<]*)</d:BC_3MONTH>", block)
            if day and value and num(value.group(1)) is not None:
                out[date.fromisoformat(day.group(1))] = num(value.group(1))
        return out


    def parse_h15(text):
        """Fed Data Download Program CSV: label rows, then one column per series."""
        rows = list(csv.reader(io.StringIO(text)))
        ids = next((r for r in rows[:12] if r and r[0].strip().lower().startswith("unique identifier")), None)
        col = next((i for i, c in enumerate(ids or []) if c.strip().endswith(H15_ID)), None)
        if col is None:
            raise ValueError(f"not the Fed H.15 file with {H15_ID}")
        out = {}
        for r in rows:
            if r and re.fullmatch(r"\d{4}-\d{2}-\d{2}", r[0].strip()) and len(r) > col:
                value = num(r[col])
                if value is not None:
                    out[date.fromisoformat(r[0].strip())] = value
        return out


    def parse_dgs3mo(text):
        return read_columns(text, "DGS3MO")


    def parse_gs3m(text):
        return {f"{d:%Y-%m}": v for d, v in read_columns(text, "GS3M").items()}


    def check_anchors(series):
        hits = 0
        for day, value in DAILY_ANCHORS.items():
            if day in series:
                if abs(series[day] - value) > TOL:
                    raise ValueError(f"{day} reads {series[day]}, but the published yield is {value}")
                hits += 1
        if hits < 2:
            raise ValueError(f"only {hits} hand-checked dates found; file incomplete or wrong column")


    # ---------------------------------------------------------------- loading
    def load(input_dir, start, end, offline=False):
        found = {"TREASURY": {}, "FED_H15": {}, "FRED_DGS3MO": {}, "GS3M": {}}
        parsers = (("TREASURY", parse_treasury_csv), ("TREASURY", parse_treasury_xml), ("FED_H15", parse_h15),
                   ("FRED_DGS3MO", parse_dgs3mo), ("GS3M", parse_gs3m))
        if input_dir:
            used = Counter()
            for path in sorted(Path(input_dir).iterdir()):
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8-sig", errors="replace")
                for name, parser in parsers:
                    try:
                        data = parser(text)
                    except (ValueError, IndexError, csv.Error):
                        continue
                    if data:
                        found[name].update(data)
                        used[name] += 1
                        break                              # v1 files and others are skipped
            print("  saved files used: " + (", ".join(f"{n} x{c}" for n, c in used.items()) or "none"))
        if not offline:
            have = {d.year for d in found["TREASURY"]}
            years = [y for y in range(max(start.year, TREASURY_FIRST_YEAR), end.year + 1) if y not in have]
            if years:
                def year_file(y):
                    problem = "no data in file"
                    for url, parser in ((TREASURY_CSV.format(y=y), parse_treasury_csv),
                                        (TREASURY_XML.format(y=y), parse_treasury_xml)):
                        try:
                            data = parser(fetch(url, "browser"))
                            if data:
                                return y, data, None
                        except (RuntimeError, ValueError, csv.Error) as exc:
                            problem = str(exc)
                    return y, {}, problem

                with ThreadPoolExecutor(max_workers=6) as pool:
                    results = list(pool.map(year_file, years))
                for y, data, problem in results:
                    found["TREASURY"].update(data)
                missing = [(y, problem) for y, data, problem in results if not data]
                print(f"  TREASURY: {len(years) - len(missing)} of {len(years)} yearly files read"
                      + (f"; not read: {', '.join(str(y) for y, _ in missing[:6])}{' ...' if len(missing) > 6 else ''}"
                         f" ({missing[0][1]})" if missing else ""))
            for name, url, kind, parser in (("FED_H15", FED_H15, "browser", parse_h15),
                                            ("FRED_DGS3MO", FRED_DGS3MO, "fred", parse_dgs3mo),
                                            ("GS3M", FRED_GS3M, "fred", parse_gs3m)):
                if found[name]:
                    continue
                try:
                    found[name] = parser(fetch(url, kind, timeout=150))
                    print(f"  {name}: downloaded")
                except (RuntimeError, ValueError, csv.Error) as exc:
                    print(f"  {name}: not used ({exc})")
        sources = {}
        for name in PRIORITY:
            series = found[name]
            if not series:
                continue
            try:
                check_anchors(series)
                sources[name] = series
                print(f"  {name}: {len(series)} daily yields, {min(series)} to {max(series)}, check dates OK")
            except ValueError as exc:
                print(f"  {name}: not used - {exc}")
        return sources, found["GS3M"]


    # ---------------------------------------------------------------- combine and build
    def disagreement(a, b):
        shared = set(a) & set(b)
        return sum(abs(a[d] - b[d]) > TOL for d in shared), len(shared)


    def drop_misaligned(sources):
        """A source that differs from every other source on more than 2% of shared days is dropped."""
        if len(sources) < 2:
            return sources
        bad = []
        for name in sources:
            rates = [n / s for n, s in (disagreement(sources[name], sources[o]) for o in sources if o != name) if s > 250]
            if rates and min(rates) > 0.02:
                bad.append(name)
        if len(bad) == len(sources):
            raise RuntimeError("the sources disagree on many days; a file is misaligned or not the 3-month yield")
        for name in bad:
            print(f"  {name}: dropped, differs from the other sources on many days")
        return {n: s for n, s in sources.items() if n not in bad}


    def combine(sources):
        picked, stats = {}, Counter()
        for day in set().union(*sources.values()):
            vals = {n: sources[n][day] for n in PRIORITY if n in sources and day in sources[n]}
            groups = [[m for m in vals if abs(vals[m] - vals[n]) <= TOL] for n in vals]
            best = max(groups, key=len)                       # first in PRIORITY wins a tie
            source = best[0]
            others = [f"{m}={v:.2f}" for m, v in vals.items() if m not in best]
            confirmed = "+".join(best[1:]) or ("SINGLE_SOURCE" if len(vals) == 1 else "")
            if others:
                confirmed = (confirmed + " " if confirmed else "") + "DIFFERS " + " ".join(others)
            picked[day] = (vals[source], source, confirmed)
            stats["differ" if others else "single" if len(vals) == 1 else f"agree_{len(best)}"] += 1
        return picked, stats


    def monthly_check(picked, gs3m, start, end):
        """Every complete month: average of daily yields must equal H.15's monthly GS3M."""
        if not gs3m:
            return None
        check_months = {k: v for k, v in gs3m.items() if k <= f"{end:%Y-%m}"}
        for key, value in MONTHLY_ANCHORS.items():
            if key in check_months and abs(check_months[key] - value) > TOL:
                raise RuntimeError(f"FRED GS3M {key} reads {check_months[key]}, published {value}")
        by_month = defaultdict(list)
        for day, (value, _, _) in picked.items():
            by_month[f"{day:%Y-%m}"].append(value)
        last_full = f"{end:%Y-%m}" if (end + timedelta(1)).day == 1 else f"{end.replace(day=1) - timedelta(1):%Y-%m}"
        months = [m for m in check_months if m in by_month and f"{start:%Y-%m}" <= m <= last_full]
        bad = [m for m in months if abs(statistics.fmean(by_month[m]) - check_months[m]) > 0.011]
        if months and len(bad) > 0.25 * len(months):
            raise RuntimeError(f"daily yields disagree with the H.15 monthly averages in {len(bad)} months")
        return len(months), bad


    def coverage_problem(picked, start, end):
        days = sorted(d for d in picked if d <= end)
        if not days:
            return "no yields found"
        if days[0] > start:
            return f"no yield on or before {start}"
        if (end - days[-1]).days > 4:
            return f"data stop on {days[-1]}, before {end}"
        gaps = [(a, b) for a, b in zip(days, days[1:]) if b >= start and (b - a).days > 7]
        if gaps:
            return "gaps longer than a week: " + ", ".join(f"{a} to {b}" for a, b in gaps[:5])
        return None


    def build_daily(picked, start, end):
        rows, last, day = [], None, min(picked)
        while day <= end:
            if day in picked:
                last = day
            if day >= start:
                value, source, confirmed = picked[last]
                rows.append([day.isoformat(), f"{value:.2f}",
                             "DAILY_OBSERVED" if last == day else "CARRIED_FORWARD",
                             source, last.isoformat(), confirmed])
            day += timedelta(1)
        return rows


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE, offline=False):
        print("Step 1/3  Reading sources")
        sources, gs3m = load(input_dir, start, end, offline)
        if not sources:
            raise RuntimeError("No source could be used.\n" + MANUAL_HELP)

        print("Step 2/3  Cross-checking and building the daily calendar")
        window = start - timedelta(31)                 # keep the last close before `start` for carrying
        sources = drop_misaligned({n: {d: v for d, v in s.items() if window <= d <= end} for n, s in sources.items()})
        if len(sources) == 1:
            print(f"  NOTE: only {next(iter(sources))} is available, so days cannot be cross-checked.")
        picked, stats = combine(sources)
        day0, value0 = BUILT_IN_START
        if start == DEFAULT_START and not any(d <= start for d in picked):
            picked[day0] = (value0, "BUILT_IN", "FED_H15+FRED_DGS3MO_CHECKED_BY_HAND")
            print(f"  {day0}: no source sent the last 1989 close; the hand-checked {value0:.2f} is used for 1990-01-01")
        problem = coverage_problem(picked, start, end)
        if problem:
            raise RuntimeError(f"{problem}. Nothing was written.\n{MANUAL_HELP}")
        monthly = monthly_check(picked, gs3m, start, end)
        rows = build_daily(picked, start, end)
        assert all(r[1] for r in rows) and len(rows) == (end - start).days + 1

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        types = Counter(r[2] for r in rows)
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values")
        print(f"  DAILY_OBSERVED {types['DAILY_OBSERVED']}, CARRIED_FORWARD {types['CARRIED_FORWARD']}")
        print(f"  trading days: all three agree {stats['agree_3']}, two agree {stats['agree_2']}, "
              f"sources differ {stats['differ']}, one source only {stats['single']}")
        if monthly:
            checked, bad = monthly
            print(f"  Monthly check vs H.15 GS3M: {checked - len(bad)} of {checked} months match"
                  + (f" (differ: {', '.join(bad[:8])})" if bad else ""))
        else:
            print("  Monthly check vs H.15 GS3M: skipped (GS3M not available)")
        print(f"  Last yield: {rows[-1][1]}% (observed {rows[-1][4]})")
        print("  For Indian funds use the previous day's row (US close = after Indian markets shut).")
        return rows


    # ---------------------------------------------------------------- self-test
    def self_test():
        nonlocal DAILY_ANCHORS, MONTHLY_ANCHORS
        saved = DAILY_ANCHORS, MONTHLY_ANCHORS
        days = [date(1989, 12, 1) + timedelta(i) for i in range(400)]
        days = [d for d in days if d.weekday() < 5 and (d.month, d.day) not in ((1, 1), (12, 25))]
        values = {d: round(7 + (d.toordinal() % 50) / 25, 2) for d in days}
        end = date(1990, 12, 31)
        gap, h15_only, differ, zero = date(1990, 3, 1), date(1990, 3, 8), date(1990, 4, 5), date(1990, 5, 10)
        values[zero] = 0.0
        tsy = {d: v for d, v in values.items() if d.year >= 1990 and d not in (gap, h15_only, zero)}  # blank at zero
        h15 = {d: v for d, v in values.items() if d != gap}
        fred = {d: v for d, v in values.items() if d not in (gap, h15_only)}
        tsy[differ] = round(values[differ] + 0.07, 2)                  # Treasury outvoted by H.15 + FRED
        by_month = defaultdict(list)
        for d, v in values.items():
            if d != gap and d.year == 1990:
                by_month[f"{d:%Y-%m}"].append(v)
        gs3m = {m: round(statistics.fmean(v), 2) for m, v in by_month.items()}
        DAILY_ANCHORS = {d: values[d] for d in (date(1990, 1, 2), date(1990, 6, 1))}
        MONTHLY_ANCHORS = {"1990-01": gs3m["1990-01"]}
        try:
            cols = '"1 Mo","1.5 Month","3 Mo","10 Yr"'
            csv_text = f"Date,{cols}\n" + "\n".join(
                f"{d:%m/%d/%Y},1.00,1.05,{v:.2f},9.00" for d, v in sorted(tsy.items(), reverse=True))
            xml_text = "<feed>" + "".join(
                f"<entry><content><m:properties><d:Id>1</d:Id><d:NEW_DATE m:type=\"Edm.DateTime\">{d}T00:00:00"
                f"</d:NEW_DATE><d:BC_3MONTH m:type=\"Edm.Double\">{v}</d:BC_3MONTH></m:properties></content></entry>"
                for d, v in tsy.items()) + "</feed>"
            assert parse_treasury_csv(csv_text) == tsy and parse_treasury_xml(xml_text) == tsy
            h15_text = ('"Series Description","1-month","3-month"\n"Unit:","Percent:_Per_Year","Percent:_Per_Year"\n'
                        '"Multiplier:","1","1"\n"Currency:","NA","NA"\n'
                        '"Unique Identifier:","H15/H15/RIFLGFCM01_N.B","H15/H15/RIFLGFCM03_N.B"\n'
                        '"Time Period","RIFLGFCM01_N.B","RIFLGFCM03_N.B"\n'
                        + "\n".join(f"{d},ND,{'ND' if d not in h15 else f'{h15[d]:.2f}'}" for d in sorted(values)) + "\n")
            assert parse_h15(h15_text) == h15
            fred_text = "observation_date,DGS3MO\n" + "\n".join(
                f"{d:%d-%m-%Y},{f'{fred[d]:.2f}' if d in fred else ''}" for d in sorted(values))   # Excel-style dates
            assert parse_dgs3mo(fred_text) == fred
            for bad in ("<html>blocked</html>", "DATE,WRONG\n1990-01-02,7.83"):
                for parser in (parse_treasury_csv, parse_dgs3mo, parse_gs3m, parse_h15):
                    try:
                        parser(bad)
                        raise AssertionError("bad file accepted")
                    except (ValueError, IndexError):
                        pass
            try:
                check_anchors({date(1990, 1, 2): 1.0, date(1990, 6, 1): values[date(1990, 6, 1)]})
                raise AssertionError("wrong column accepted")
            except ValueError:
                pass
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                (folder / "treasury_1990.csv").write_text(csv_text)
                (folder / "h15_package.csv").write_text(h15_text)
                (folder / "fredgraph_dgs3mo.csv").write_text(fred_text)
                (folder / "fredgraph_gs3m.csv").write_text(
                    "observation_date,GS3M\n" + "\n".join(f"{m}-01,{v:.2f}" for m, v in gs3m.items()))
                (folder / "us_3m_treasury_monthly_v1.csv").write_text("month,us_3m_treasury_constant_maturity_yield_pct\n1990-01,7.90\n")
                out = folder / "out" / "us_3m.csv"
                run(DEFAULT_START, end, folder, out, offline=True)
                rows = {r["date"]: r for r in csv.DictReader(out.open())}
                assert len(rows) == 365 and all(all(r.values()) for r in rows.values())
                assert rows["1990-01-01"]["observed_on"] == "1989-12-29" and rows["1990-01-01"]["source"] == "FED_H15"
                assert rows["1990-01-02"]["confirmed_by"] == "FED_H15+FRED_DGS3MO"
                assert rows[str(gap)]["value_type"] == "CARRIED_FORWARD" and rows[str(gap)]["observed_on"] == "1990-02-28"
                assert rows[str(h15_only)]["source"] == "FED_H15" and rows[str(h15_only)]["confirmed_by"] == "SINGLE_SOURCE"
                r = rows[str(differ)]
                assert r["source"] == "FED_H15" and float(r[HEADER[1]]) == values[differ] and "DIFFERS TREASURY" in r["confirmed_by"]
                r = rows[str(zero)]
                assert r[HEADER[1]] == "0.00" and r["value_type"] == "DAILY_OBSERVED" and r["confirmed_by"] == "FRED_DGS3MO"
                assert rows["1990-01-06"]["value_type"] == "CARRIED_FORWARD"
                assert all(r["observed_on"] <= r["date"] for r in rows.values())
                try:
                    run(DEFAULT_START, end + timedelta(30), folder, out, offline=True)
                    raise AssertionError("short data accepted")
                except RuntimeError:
                    pass
                # only Treasury (starts 1990-01-02) -> hand-checked 1989-12-29 close used for 1990-01-01
                for name in ("h15_package.csv", "fredgraph_dgs3mo.csv"):
                    (folder / name).unlink()
                rows = {r[0]: r for r in run(DEFAULT_START, end, folder, out, offline=True)}
                assert rows["1990-01-01"][3] == "BUILT_IN" and rows["1990-01-01"][1] == "7.80"
                assert rows["1990-01-02"][3] == "TREASURY" and rows["1990-01-02"][5] == "SINGLE_SOURCE"
        finally:
            DAILY_ANCHORS, MONTHLY_ANCHORS = saved
        print("\nSELF-TEST PASS: Treasury CSV and XML, Fed H.15 file, FRED (incl. Excel dates), wrong-file rejection,")
        print("majority vote, zero yields Treasury leaves blank, monthly GS3M check, carry-forward without")
        print("look-ahead, built-in 1989 close, end-date check, v1 files ignored.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 14: daily US 3-month Treasury yield, 1990 to 30 Nov 2026")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with files saved in a browser (FRED, Fed H.15, Treasury)")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir files")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, offline=args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 15  US headline CPI
#     original script: dataset_15_us_headline_cpi/15_download_us_headline_cpi_daily.py
# ================================================================================================
@indicator('15', 'US headline CPI', 'dataset_15_us_headline_cpi', 'dataset_15_us_headline_cpi_daily/us_headline_cpi_daily.csv')
def dataset_15_us_headline_cpi(here):
    """Dataset 15 - US headline CPI-U (all items, NOT seasonally adjusted), daily, 1990-01-01 to 2026-11-30.

    CPI is a monthly number published by the Bureau of Labor Statistics (BLS) about two weeks after the
    month ends (8:30 AM New York time). This file turns it into a daily series with no look-ahead: every
    calendar day shows the latest CPI that had been PUBLISHED on or before that day. No value is blank.

    Output (one file in one folder, beside this script)
      dataset_15_us_headline_cpi_daily/us_headline_cpi_daily.csv
      date
      us_headline_cpi_nsa_index     latest published CPI-U, all items, NSA (1982-84 = 100)
      reference_month, released_on, is_release_day
      us_headline_cpi_nsa_mom_pct   % change from the previous published month (mom_base_month)
      us_headline_cpi_nsa_yoy_pct   12-month % change of yoy_reference_month (the latest month that has one)
      value_basis                   AS_PUBLISHED (ALFRED archive) or CURRENT_FALLBACK (archive copy not received)
      confirmed_by                  current BLS / FRED values that equal it (or LATER_CORRECTED name=value)

    Two real gaps in the official data, handled without inventing numbers
      October 2025: BLS collected no prices (government shutdown) and never published that index. September
        2025 (released 24 Oct 2025) stays the latest value until November 2025 is released on 18 Dec 2025;
        November's monthly change is then measured from September (mom_base_month = 2025-09).
      October 2026: BLS published no 12-month change (no October 2025 base). For the October 2026 rows the
        yoy column keeps September 2026's 12-month change, and yoy_reference_month says 2026-09.

    Sources
      ALFRED (St. Louis Fed archive of every published version of CPIAUCNS): release dates and the index
        exactly as first published (e.g. Aug 2000 was 172.7 on 15 Sep 2000; BLS corrected it to 172.8 on
        28 Sep 2000)
      BLS LABSTAT file or BLS public API, series CUUR0000SA0: today's official index
      FRED CPIAUCNS: the same index, compared month by month with BLS

    Checks before anything is written
      - 445 release dates 1989-2026 are built in (from ALFRED, checked against BLS release notices);
        every downloaded version must end with the month due on that date
      - first prints must match hand-checked values (125.9 Nov 1989, 149.7 Nov 1994, 172.7 Aug 2000,
        324.122 Nov 2025, 337.511 Oct 2026, ...); current values must match too (127.4 Jan 1990, ...)
      - BLS, FRED and ALFRED must agree; differences are shown in confirmed_by
      - every release up to the end date must have data; otherwise nothing is written

    Timing for Indian funds: CPI comes out at 6:00-7:00 PM IST, after Indian NAVs are struck, so use the
    previous day's row to predict Indian NAVs.

    Python 3.9+, standard library only (optional: curl_cffi). Run:
      python 15_download_us_headline_cpi_daily.py
      python 15_download_us_headline_cpi_daily.py --self-test
      python 15_download_us_headline_cpi_daily.py --input-dir saved_files
    """

    import argparse
    import csv
    import gzip
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from datetime import date, timedelta
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_15_us_headline_cpi_daily" / "us_headline_cpi_daily.csv"
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    SERIES, BLS_ID = "CPIAUCNS", "CUUR0000SA0"

    ALFRED_PAGE = "https://alfred.stlouisfed.org/series/downloaddata?seid=CPIAUCNS"
    ALFRED_CSV = "https://alfred.stlouisfed.org/graph/alfredgraph.csv?id={ids}&vintage_date={dates}&cosd={cosd}&coed={coed}"
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCNS"
    BLS_FILE = "https://download.bls.gov/pub/time.series/cu/cu.data.1.AllItems"
    BLS_API = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
    FRED_HEADERS = {"User-Agent": "AcademicResearchCollector/1.0 (FRED CSV)", "Accept": "text/csv,text/html,*/*"}
    BLS_HEADERS = {"User-Agent": CHROME, "Accept": "text/plain,*/*", "Accept-Language": "en-US,en;q=0.9",
                   "Referer": "https://download.bls.gov/pub/time.series/cu/"}

    # ALFRED vintage dates of CPIAUCNS (each = a BLS release), Nov 1989 data to Nov 2026 data.
    RELEASE_TABLE = (
        "1989:1219",
        "1990:0118,0221,0320,0417,0516,0615,0718,0816,0918,1018,1116,1218",
        "1991:0116,0220,0319,0412,0514,0614,0717,0814,0913,1017,1114,1213",
        "1992:0116,0219,0317,0410,0513,0612,0714,0813,0915,1015,1113,1213",
        "1993:0115,0218,0317,0409,0513,0615,0714,0813,0914,1015,1110,1210",
        "1994:0113,0217,0316,0413,0513,0614,0713,0812,0913,1014,1116,1214",
        "1995:0111,0215,0316,0412,0512,0613,0714,0811,0913,1013,1115,1214",
        "1996:0201,0228,0315,0412,0514,0612,0716,0813,0913,1016,1114,1212",
        "1997:0114,0219,0319,0415,0515,0617,0716,0814,0916,1016,1118,1216",
        "1998:0113,0224,0319,0414,0514,0616,0714,0818,0917,1016,1117,1215",
        "1999:0114,0219,0318,0413,0514,0616,0715,0817,0915,1019,1117,1214",
        "2000:0114,0218,0317,0414,0516,0614,0718,0816,0915,0928,1018,1116,1215",
        "2001:0117,0221,0321,0417,0516,0615,0718,0816,0918,1019,1116,1214",
        "2002:0116,0220,0321,0416,0515,0618,0719,0816,0918,1018,1119,1217",
        "2003:0116,0221,0321,0416,0516,0617,0716,0815,0916,1016,1118,1216",
        "2004:0115,0220,0317,0414,0514,0615,0716,0817,0916,1019,1117,1217",
        "2005:0119,0223,0323,0420,0518,0615,0714,0816,0915,1014,1116,1215",
        "2006:0118,0222,0316,0419,0517,0614,0719,0816,0915,1018,1116,1215",
        "2007:0118,0221,0316,0417,0515,0615,0718,0815,0919,1017,1115,1214",
        "2008:0116,0220,0314,0416,0514,0613,0716,0814,0916,1016,1119,1216",
        "2009:0116,0220,0318,0415,0515,0617,0715,0814,0916,1015,1118,1216",
        "2010:0115,0219,0318,0414,0519,0617,0716,0813,0917,1015,1117,1215",
        "2011:0114,0217,0317,0415,0513,0615,0715,0818,0915,1019,1116,1216",
        "2012:0119,0217,0316,0413,0515,0614,0717,0815,0914,1016,1115,1214",
        "2013:0116,0221,0315,0416,0516,0618,0716,0815,0917,1030,1120,1217",
        "2014:0116,0220,0318,0415,0515,0617,0722,0819,0917,1022,1120,1217",
        "2015:0116,0226,0324,0417,0522,0618,0717,0819,0916,1015,1117,1215",
        "2016:0120,0219,0316,0414,0517,0616,0715,0816,0916,1018,1117,1215",
        "2017:0118,0215,0315,0414,0512,0614,0714,0811,0914,1013,1115,1213",
        "2018:0112,0214,0313,0411,0510,0612,0712,0810,0913,1011,1114,1212",
        "2019:0111,0213,0312,0410,0510,0612,0711,0813,0912,1010,1113,1211",
        "2020:0114,0213,0311,0410,0512,0610,0714,0812,0911,1013,1112,1210",
        "2021:0113,0210,0310,0413,0512,0610,0713,0811,0914,1013,1110,1210",
        "2022:0112,0210,0310,0412,0511,0610,0713,0810,0913,1013,1110,1213",
        "2023:0112,0214,0314,0412,0510,0613,0712,0810,0913,1012,1114,1212",
        "2024:0111,0213,0312,0410,0515,0612,0711,0814,0911,1010,1113,1211",
        "2025:0115,0212,0312,0410,0513,0611,0715,0812,0911,1024,1218",
        "2026:0113,0213,0311,0410,0512,0610,0714,0812,0911,1014,1110,1210",
    )
    FIRST_MONTH = "1989-11"
    CORRECTIONS = {date(2000, 9, 28)}                       # BLS corrected Jan-Aug 2000; no new month that day
    NOT_PUBLISHED = {"2025-10"}                             # no prices collected (2025 shutdown)
    # ALFRED lists Sunday 13 Dec 1992; BLS's schedule (Sept 1992 CPI Detailed Report) gave Friday 11 Dec.
    PUBLISHED_ON_FIX = {date(1992, 12, 13): date(1992, 12, 11)}

    # Hand-checked: release dates (BLS notices), first prints (ALFRED), current values (BLS + FRED).
    RELEASE_ANCHORS = {"1994-11": "1994-12-14", "2002-11": "2002-12-17", "2025-09": "2025-10-24",
                       "2025-11": "2025-12-18", "2025-12": "2026-01-13", "2026-10": "2026-11-10"}
    FIRST_PRINT_ANCHORS = {"1989-11": ("1989-12-19", 125.9), "1989-12": ("1990-01-18", 126.1),
                           "1994-11": ("1994-12-14", 149.7), "2000-08": ("2000-09-15", 172.7),
                           "2025-11": ("2025-12-18", 324.122), "2026-10": ("2026-11-10", 337.511)}
    CORRECTION_ANCHOR = ("2000-08", "2000-09-28", 172.8)
    CURRENT_ANCHORS = {"1990-01": 127.4, "2000-08": 172.8, "2025-09": 324.8, "2025-11": 324.122,
                       "2026-09": 336.94, "2026-10": 337.511}

    MANUAL_HELP = """If a site blocks the script, open these links in a browser, save each file into one folder, then run:
  python 15_download_us_headline_cpi_daily.py --input-dir <that folder>
  FRED (CSV):      https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCNS
  BLS (text file): https://download.bls.gov/pub/time.series/cu/cu.data.1.AllItems
The as-published numbers come from ALFRED; if it blocks the script, run again later.
Releases it does not send use the current index on the official date (value_basis = CURRENT_FALLBACK)."""


    # ---------------------------------------------------------------- calendar helpers
    def month_key(d):
        return f"{d.year:04d}-{d.month:02d}"


    def prev_month(m):
        y, mm = map(int, m.split("-"))
        return f"{y - (mm == 1):04d}-{12 if mm == 1 else mm - 1:02d}"


    def next_month(m):
        y, mm = map(int, m.split("-"))
        return f"{y + (mm == 12):04d}-{1 if mm == 12 else mm + 1:02d}"


    def year_ago(m):
        return f"{int(m[:4]) - 1:04d}{m[4:]}"


    def builtin_releases():
        """[(ALFRED vintage date, date BLS published it, month)] in date order."""
        out, m = [], FIRST_MONTH
        for row in RELEASE_TABLE:
            y, days = row.split(":")
            for md in days.split(","):
                v = date(int(y), int(md[:2]), int(md[2:]))
                if out and v not in CORRECTIONS:
                    m = next_month(m)
                    while m in NOT_PUBLISHED:
                        m = next_month(m)
                out.append((v, PUBLISHED_ON_FIX.get(v, v), m))
        return out


    RELEASES = builtin_releases()
    assert RELEASES[-1] == (date(2026, 12, 10), date(2026, 12, 10), "2026-11")
    assert all(next((p for _, p, mm in RELEASES if mm == m), None) == date.fromisoformat(d) for m, d in RELEASE_ANCHORS.items())


    def release_schedule(page_dates):
        """Built-in releases plus later ALFRED dates (next months in order)."""
        out, last = list(RELEASES), RELEASES[-1]
        m = last[2]
        for v in sorted(d for d in page_dates if d > last[0]):
            m = next_month(m)
            out.append((v, v, m))
        return out


    # ---------------------------------------------------------------- download
    class Http:
        """urllib, or curl_cffi (browser-like TLS) when that optional package is installed."""

        def __init__(self):
            self.session = None
            try:
                from curl_cffi import requests as cffi
                self.session = cffi.Session(impersonate="chrome")
            except Exception:
                pass

        def get(self, url, headers, timeout=120, body=None):
            if self.session is not None and body is None:
                try:
                    resp = self.session.get(url, headers={k: v for k, v in headers.items() if k != "User-Agent"},
                                            timeout=timeout)
                    if resp.status_code >= 400:
                        raise HTTPError(url, resp.status_code, "refused", None, None)
                    return resp.text
                except HTTPError:
                    raise
                except Exception:
                    pass
            with urlopen(Request(url, data=body, headers=headers), timeout=timeout) as resp:
                raw = resp.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return raw.decode("utf-8-sig", "replace")


    def fetch(url, headers, http, body=None, html_ok=False, tries=3):
        errors = []
        for _ in range(tries):
            try:
                text = http.get(url, headers, body=body)
                if not html_ok and text.lstrip()[:15].lower().startswith(("<!doctype", "<html")):
                    raise ValueError("web page instead of data")
                return text
            except HTTPError as exc:
                errors.append(f"HTTP {exc.code}")
                if exc.code in (401, 403, 404):
                    break
                time.sleep(10 if exc.code == 429 else 3)
            except (URLError, OSError, ValueError) as exc:
                errors.append(str(exc)[:80])
                time.sleep(3)
        raise RuntimeError("; ".join(errors[-2:]))


    # ---------------------------------------------------------------- parsers
    def cell(text):
        text = str(text).replace(",", "").strip()
        if text in ("", ".", "-", "#N/A", "NA", "N/A"):
            return None
        value = float(text)
        if not 1 < value < 2000:
            raise ValueError(f"implausible CPI level {value}")
        return value


    def parse_fred(text):
        rows = list(csv.reader(io.StringIO(text)))
        if not rows or [c.strip().upper() for c in rows[0][:2]] not in (["OBSERVATION_DATE", SERIES], ["DATE", SERIES]):
            raise ValueError("not a FRED CPIAUCNS file")
        out = {r[0][:7]: cell(r[1]) for r in rows[1:] if len(r) > 1}
        return {m: v for m, v in out.items() if v is not None}


    def parse_alfred(text):
        """ALFRED CSV (columns CPIAUCNS_YYYYMMDD) -> {version date: {month: index}}."""
        rows = list(csv.reader(io.StringIO(text)))
        if not rows or rows[0][0].strip().lower() != "observation_date":
            raise ValueError("not an ALFRED file")
        cols = {}
        for i, name in enumerate(rows[0][1:], 1):
            m = re.fullmatch(SERIES + r"_(\d{4})(\d{2})(\d{2})", name.strip())
            if m:
                cols[i] = date(int(m[1]), int(m[2]), int(m[3]))
        if not cols:
            raise ValueError("no CPIAUCNS version columns")
        out = {v: {} for v in cols.values()}
        for r in rows[1:]:
            for i, v in cols.items():
                value = cell(r[i]) if i < len(r) else None
                if value is not None:
                    out[v][r[0][:7]] = value
        return out


    def parse_alfred_page(text):
        if SERIES not in text or "<option" not in text:
            raise ValueError("not the ALFRED CPIAUCNS page")
        found = re.findall(r"<option[^>]*?(?:value=\"(\d{4}-\d{2}-\d{2})\")?[^>]*>\s*(\d{4}-\d{2}-\d{2})?\s*</option>", text)
        dates = sorted({date.fromisoformat(a or b) for a, b in found if a or b})
        if len(dates) < 100:
            raise ValueError("release list not found on the page")
        return dates


    def parse_bls_file(text):
        if not text.lstrip().lower().startswith("series_id"):
            raise ValueError("not a BLS LABSTAT file")
        out = {}
        for line in text.splitlines()[1:]:
            p = [x.strip() for x in line.split("\t")]
            if len(p) >= 4 and p[0] == BLS_ID and re.fullmatch(r"M(0[1-9]|1[0-2])", p[2]):
                value = cell(p[3])
                if value is not None:
                    out[f"{p[1]}-{p[2][1:]}"] = value
        if not out:
            raise ValueError(f"{BLS_ID} not in the file")
        return out


    def parse_bls_api(text):
        doc = json.loads(text)
        if not isinstance(doc, dict) or "Results" not in doc:
            raise ValueError("not a BLS API answer")
        if doc.get("status") != "REQUEST_SUCCEEDED":
            raise ValueError("BLS API: " + " ".join(doc.get("message") or [])[:100])
        out = {}
        for series in (doc["Results"] or {}).get("series", []):
            if series.get("seriesID") == BLS_ID:
                for row in series.get("data", []):
                    if re.fullmatch(r"M(0[1-9]|1[0-2])", row.get("period", "")) and cell(row["value"]) is not None:
                        out[f"{row['year']}-{row['period'][1:]}"] = cell(row["value"])
        return out


    def parse_any(text):
        for name, parser in (("FRED", parse_fred), ("ALFRED", parse_alfred), ("PAGE", parse_alfred_page),
                             ("BLS_FILE", parse_bls_file), ("BLS_API", parse_bls_api)):
            try:
                return name, parser(text)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, csv.Error):
                continue
        raise ValueError("not recognised")


    # ---------------------------------------------------------------- loading
    def fetch_alfred(group, http, tries=3, full=False):
        g0 = group[0]
        cosd = date(1913, 1, 1) if full else date(g0.year - 3, g0.month, 1)
        url = ALFRED_CSV.format(ids=",".join([SERIES] * len(group)), dates=",".join(map(str, group)),
                                cosd=cosd, coed=group[-1].replace(day=1))
        data = parse_alfred(fetch(url, FRED_HEADERS, http, tries=tries))
        if set(data) != set(group) or not all(data.values()):
            raise ValueError("ALFRED returned other versions")
        return data


    def load(input_dir, start, end, offline):
        got = {"FRED": {}, "BLS_FILE": {}, "BLS_API": {}, "PAGE": [], "ALFRED": {}}
        if input_dir:
            seen = {}
            for path in sorted(Path(input_dir).iterdir()):
                if not path.is_file():
                    continue
                try:
                    name, data = parse_any(path.read_text(encoding="utf-8-sig", errors="replace"))
                except ValueError:
                    continue                                       # v1 files and others are skipped
                if name == "ALFRED":
                    for v, d in data.items():
                        got["ALFRED"].setdefault(v, {}).update(d)
                elif name == "PAGE":
                    got["PAGE"] = sorted(set(got["PAGE"]) | set(data))
                else:
                    got[name].update(data)
                seen[name] = seen.get(name, 0) + 1
            print("  saved files used: " + (", ".join(f"{n} x{c}" for n, c in seen.items()) or "none"))
        if offline:
            return got
        http = Http()
        for name, url, parser in (("FRED", FRED_URL, parse_fred), ("BLS_FILE", BLS_FILE, parse_bls_file)):
            try:
                got[name] = parser(fetch(url, FRED_HEADERS if name == "FRED" else BLS_HEADERS, http))
                print(f"  {name}: {len(got[name])} months, to {max(got[name])}")
            except (RuntimeError, ValueError) as exc:
                print(f"  {name}: not used ({str(exc)[:100]})")
        if not got["BLS_FILE"]:                                      # official API: 10 years per request
            try:
                for y in range(start.year - 2, end.year + 1, 10):
                    body = json.dumps({"seriesid": [BLS_ID], "startyear": str(y), "endyear": str(min(y + 9, end.year))})
                    got["BLS_API"].update(parse_bls_api(fetch(BLS_API, {"User-Agent": CHROME, "Content-Type": "application/json"},
                                                              http, body.encode())))
                print(f"  BLS_API: {len(got['BLS_API'])} months")
            except (RuntimeError, ValueError, KeyError) as exc:
                print(f"  BLS_API: not used ({str(exc)[:100]})")
        try:                                                         # needed only for releases after the built-in list
            got["PAGE"] = parse_alfred_page(fetch(ALFRED_PAGE, FRED_HEADERS, http, html_ok=True))
        except (RuntimeError, ValueError) as exc:
            print(f"  ALFRED release list: not read ({str(exc)[:60]}); built-in release dates used")
        schedule = release_schedule(got["PAGE"])
        first = max([r for r in schedule if r[1] <= start] or schedule[:1])
        wanted = [v for v, p, m in schedule if first[1] <= p <= end and v not in got["ALFRED"]]
        print(f"  ALFRED: downloading {len(wanted)} published versions, 5 per request (about 3 minutes) ...")
        for i in range(0, len(wanted), 5):
            group = wanted[i:i + 5]
            try:
                got["ALFRED"].update(fetch_alfred(group, http, tries=2))
            except (RuntimeError, ValueError) as exc:
                for v in group:                                      # one at a time if a group fails
                    try:
                        got["ALFRED"].update(fetch_alfred([v], http))
                    except (RuntimeError, ValueError):
                        pass
                if i == 10 and not got["ALFRED"]:
                    print(f"  ALFRED: not reachable ({str(exc)[:80]})")
                    return got
            time.sleep(1)
        missing = [v for v in wanted if v not in got["ALFRED"]]
        if missing:                                                  # one more try for lost versions
            time.sleep(20)
            for v in missing:
                try:
                    got["ALFRED"].update(fetch_alfred([v], http))
                except (RuntimeError, ValueError):
                    pass
        newest = max(v for v, p, m in schedule if v <= date.today())
        try:                                                         # newest version, full history = today's series
            got["ALFRED"].update(fetch_alfred([newest], http, full=True))
        except (RuntimeError, ValueError):
            pass
        print(f"  ALFRED: {sum(v in got['ALFRED'] for v in wanted)} of {len(wanted)} versions received")
        return got


    # ---------------------------------------------------------------- checks and building
    def current_series(got, newest):
        """{month: (value, source, also_agree)}: official BLS first, then FRED, then newest ALFRED version."""
        sources = [("BLS_LABSTAT", got["BLS_FILE"]) if got["BLS_FILE"] else ("BLS_API", got["BLS_API"]),
                   ("FRED_CPIAUCNS", got["FRED"]), ("ALFRED_LATEST", newest)]
        sources = [(n, s) for n, s in sources if s]
        out = {}
        for m in sorted(set().union(*(s for _, s in sources))) if sources else []:
            have = [(n, s[m]) for n, s in sources if m in s]
            out[m] = (have[0][1], [(n, v) for n, v in have])
        return out


    def check_alfred(alfred, schedule):
        """Keep versions that end with the month due that day; reject all if a hand-checked value fails."""
        due = {v: m for v, p, m in schedule}
        good = {}
        for v, d in alfred.items():
            if v in due and max(d) != due[v]:
                print(f"  ALFRED version {v} ends at {max(d)}, expected {due[v]}: not used")
            elif v in due:
                good[v] = d
        for m, (day, value) in list(FIRST_PRINT_ANCHORS.items()) + [(CORRECTION_ANCHOR[0], CORRECTION_ANCHOR[1:])]:
            v = date.fromisoformat(day)
            if v in good and m in good[v] and abs(good[v][m] - value) > 0.0005:
                print(f"  ALFRED not used: {m} reads {good[v][m]} in the {day} version, published {value}")
                return {}
        return good


    def stats(data, m):
        """Index, % change from the previous published month, 12-month % change (latest month that has one)."""
        base = prev_month(m)
        while base not in data and base > prev_month(prev_month(prev_month(m))):
            base = prev_month(base)
        k = m
        while not (k in data and year_ago(k) in data) and k > prev_month(prev_month(prev_month(m))):
            k = prev_month(k)
        if base not in data or year_ago(k) not in data:
            raise KeyError(m)
        return data[m], 100 * (data[m] / data[base] - 1), base, 100 * (data[k] / data[year_ago(k)] - 1), k


    def build(got, start, end):
        schedule = release_schedule(got["PAGE"])
        alfred = check_alfred(got["ALFRED"], schedule)
        current = current_series(got, alfred[max(alfred)] if alfred else {})
        flat = {m: v for m, (v, _) in current.items()}
        if not flat:
            raise RuntimeError("Nothing was written: no BLS, FRED or ALFRED CPI data\n" + MANUAL_HELP)
        for m, value in CURRENT_ANCHORS.items():
            if m in flat and abs(flat[m] - value) > 0.0005:
                raise RuntimeError(f"Nothing was written: {m} reads {flat[m]}, but the published CPI-U NSA is {value}")
        differ = [m for m, (_, have) in current.items() if len({v for _, v in have}) > 1 and m >= "1989"]
        if differ:
            print(f"  current sources differ in {len(differ)} months (official BLS used), e.g. {differ[:3]}")
        if any(m in flat for m in NOT_PUBLISHED):
            print(f"  note: a source now shows a value for {sorted(NOT_PUBLISHED)}; it is not used")

        before = [r for r in schedule if r[1] <= start]
        if not before:
            raise RuntimeError(f"Nothing was written: no release on or before {start}")
        releases = []                         # (published_on, month, index, mom, mom_base, yoy, yoy_month, basis, confirmed)
        for v, published, m in [r for r in schedule if before[-1][1] <= r[1] <= end]:
            data, basis = (alfred[v], "AS_PUBLISHED") if v in alfred else (flat, "CURRENT_FALLBACK")
            data = {k: x for k, x in data.items() if k not in NOT_PUBLISHED}
            try:
                index, mom, base, yoy, yoy_m = stats(data, m)
            except KeyError:
                raise RuntimeError(f"Nothing was written: no CPI for {m} (released {published})\n" + MANUAL_HELP)
            same = [n for n, x in current.get(m, (0, []))[1] if abs(x - index) < 0.0005]
            later = [f"{n}={x:g}" for n, x in current.get(m, (0, []))[1] if abs(x - index) >= 0.0005]
            confirmed = " ".join(["+".join(same)] * bool(same) + ["LATER_CORRECTED " + " ".join(later)] * bool(later)) or "SINGLE_SOURCE"
            releases.append((published, m, index, mom, base, yoy, yoy_m, basis, confirmed))
        fallback = [r for r in releases if r[7] != "AS_PUBLISHED"]
        print(f"  {len(releases)} releases: {len(releases) - len(fallback)} as published"
              + (f", {len(fallback)} with current values (ALFRED copy not received or not used), e.g. {fallback[0][0]}" if fallback else ""))

        rows, i, day = [], 0, start
        while day <= end:
            while i + 1 < len(releases) and releases[i + 1][0] <= day:
                i += 1
            p, m, index, mom, base, yoy, yoy_m, basis, confirmed = releases[i]
            rows.append([day.isoformat(), f"{index:.3f}", m, p.isoformat(), int(p == day), f"{mom:.4f}", base,
                         f"{yoy:.4f}", yoy_m, basis, confirmed])
            day += timedelta(1)
        return rows, len(fallback)


    HEADER = ["date", "us_headline_cpi_nsa_index", "reference_month", "released_on", "is_release_day",
              "us_headline_cpi_nsa_mom_pct", "mom_base_month", "us_headline_cpi_nsa_yoy_pct", "yoy_reference_month",
              "value_basis", "confirmed_by"]


    def run(start, end, input_dir=None, offline=False, out_file=OUT_FILE):
        print("Step 1/3  Reading sources")
        got = load(input_dir, start, end, offline)
        print("Step 2/3  Checking")
        rows, n_fallback = build(got, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(str(c) != "" for c in r) for r in rows)
        print("Step 3/3  Writing")
        out_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_file.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(HEADER)
            w.writerows(rows)
        os.replace(tmp, out_file)
        last = rows[-1]
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {last[0]}, no blank values; {sum(r[4] for r in rows)} release days")
        print(f"  last row: CPI-U {last[1]} for {last[2]} (released {last[3]}, {last[9]}); "
              f"change {float(last[5]):+.2f}% from {last[6]}; 12-month {float(last[7]):.2f}% ({last[8]})")
        if n_fallback:
            print(f"  {n_fallback} releases use current values; run again later to get them as published.")
        print("  For Indian funds use the previous day's row (CPI: 8:30 AM New York = evening IST).")
        return rows


    # ---------------------------------------------------------------- self-test
    def fake_sources():
        """Synthetic sources shaped like the real ones: anchors true, Oct 2025 missing, 2000 correction."""
        cur, m, i = {}, "1985-01", 0
        while m <= "2026-11":
            cur[m] = round(105 + i * 0.5, 3)
            m, i = next_month(m), i + 1
        cur.update({k: v for k, (_, v) in FIRST_PRINT_ANCHORS.items()})
        cur.update(CURRENT_ANCHORS)
        cur["2024-11"] = 315.493
        for k in NOT_PUBLISHED:
            del cur[k]
        vintages = {}
        for v, p, mm in RELEASES:
            d = {k: x for k, x in cur.items() if k <= mm}
            if v < CORRECTIONS_DATE:
                d.update({k: round(x - 0.1, 3) for k, x in d.items() if "2000-01" <= k <= "2000-08"})
            vintages[v] = d
        return cur, vintages


    CORRECTIONS_DATE = min(CORRECTIONS)


    def alfred_csv(vintages, group, full=False):
        g0 = group[0]
        cosd = "1913-01" if full else month_key(date(g0.year - 3, g0.month, 1))
        coed = month_key(group[-1])
        lines = ["observation_date," + ",".join(f"{SERIES}_{v:%Y%m%d}" for v in group)]
        for m in sorted(set().union(*(vintages[v] for v in group))):
            vals = [f"{vintages[v][m]:.3f}" if m in vintages[v] and (j or cosd <= m <= coed) else "" for j, v in enumerate(group)]
            lines.append(f"{m}-01," + ",".join(vals))
        return "\n".join(lines) + "\n"


    def self_test():
        cur, vintages = fake_sources()
        fred = "observation_date,CPIAUCNS\n" + "\n".join(
            f"{m}-01,{cur[m]:.3f}" if m in cur else f"{m}-01," for m in sorted(set(cur) | NOT_PUBLISHED)) + "\n"
        bls = "series_id\tyear\tperiod\tvalue\tfootnote_codes\n" + "\n".join(
            f"{BLS_ID}      \t{m[:4]}\tM{m[5:]}\t{(f'{cur[m]:.3f}' if m in cur else '-'):>12}\t{'' if m in cur else 'X'}"
            for m in sorted(set(cur) | NOT_PUBLISHED)) + f"\n{BLS_ID}      \t2025\tM13\t     321.943\t\n"
        vs = [v for v, p, m in RELEASES if v >= date(1989, 12, 19)]
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp) / "in", Path(tmp) / "out" / "x.csv"
            folder.mkdir()
            (folder / "fred.csv").write_text(fred)
            (folder / "bls.txt").write_text(bls)
            (folder / "us_headline_cpi_monthly_v1.csv").write_text(
                "month,us_headline_cpi_nsa_index_1982_84_100\n2025-10,\n2025-11,324.122\n")

            def write_alfred(skip=()):
                for f in folder.glob("alfred_*.csv"):
                    f.unlink()
                for i in range(0, len(vs), 5):
                    if i not in skip:
                        (folder / f"alfred_{i:03d}.csv").write_text(alfred_csv(vintages, vs[i:i + 5]))

            def go():
                return {r[0]: r for r in run(DEFAULT_START, DEFAULT_END, folder, True, out)}

            write_alfred()
            rows = go()
            assert len(rows) == 13483
            file_rows = list(csv.reader(out.open()))
            assert file_rows[0] == HEADER and all(all(c != "" for c in r) for r in file_rows)
            assert {r[9] for r in rows.values()} == {"AS_PUBLISHED"}
            r = rows["1990-01-01"]
            assert r[1] == "125.900" and r[2] == "1989-11" and r[3] == "1989-12-19"
            assert rows["1990-01-17"][2] == "1989-11" and rows["1990-01-18"][2] == "1989-12" and rows["1990-01-18"][4] == 1
            assert rows["1992-12-11"][4] == 1 and rows["1992-12-11"][2] == "1992-11" and rows["1992-12-10"][2] == "1992-10"
            r = rows["2000-09-20"]
            assert r[1] == "172.700" and r[2] == "2000-08" and r[10].startswith("LATER_CORRECTED")
            r = rows["2000-09-28"]
            assert r[1] == "172.800" and r[4] == 1 and r[3] == "2000-09-28" and r[10].startswith("BLS_LABSTAT+FRED_CPIAUCNS")
            assert rows["2025-12-17"][2] == "2025-09" and rows["2025-12-17"][3] == "2025-10-24"
            r = rows["2025-12-18"]
            assert r[1] == "324.122" and r[2] == "2025-11" and r[6] == "2025-09" and r[8] == "2025-11"
            assert abs(float(r[7]) - 100 * (324.122 / 315.493 - 1)) < 1e-4
            r = rows["2026-11-30"]
            assert r[1] == "337.511" and r[2] == "2026-10" and r[3] == "2026-11-10" and r[8] == "2026-09"
            assert abs(float(r[7]) - 100 * (336.94 / cur["2025-09"] - 1)) < 1e-4
            # one request lost -> those 5 releases use current values, the rest stay as published
            write_alfred(skip=(200,))
            rows = go()
            lost = [r for r in rows.values() if r[9] == "CURRENT_FALLBACK"]
            assert lost and len({r[3] for r in lost}) == 5
            # wrong first print -> archive rejected, current values on the official dates
            vintages[date(2026, 11, 10)]["2026-10"] += 1
            write_alfred()
            rows = go()
            assert rows["2026-11-30"][9] == "CURRENT_FALLBACK" and rows["2026-11-30"][1] == "337.511"
            assert rows["2000-09-20"][1] == "172.800" and rows["2025-12-18"][6] == "2025-09"
            vintages[date(2026, 11, 10)]["2026-10"] -= 1
            # no FRED and no BLS -> current values from the newest ALFRED version
            (folder / "fred.csv").unlink()
            (folder / "bls.txt").unlink()
            write_alfred()
            (folder / "alfred_latest.csv").write_text(alfred_csv(vintages, [max(vintages)], full=True))
            rows = go()
            assert rows["2026-11-30"][10] == "ALFRED_LATEST" and rows["2026-11-30"][9] == "AS_PUBLISHED"
            # nothing usable -> stop, old file kept
            before = out.read_text()
            for f in folder.glob("alfred_*.csv"):
                f.unlink()
            try:
                go()
                raise AssertionError("empty input accepted")
            except RuntimeError:
                pass
            assert out.read_text() == before
        print("\nSELF-TEST PASS: release dates, as-published values, 2000 correction, Oct 2025 gap,")
        print("Oct 2026 12-month change, lost requests, rejected archive, BLS/FRED/ALFRED cross-check,")
        print("v1 files ignored, empty input stops the run.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 15: US headline CPI-U NSA, daily, as published")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with files saved in a browser (FRED CSV, BLS text file, ALFRED CSV)")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir files")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 16  India RBI policy rates (repo, Bank Rate, CRR, SLR)
#     original script: dataset_16_india_rbi_policy_repo/16_download_india_rbi_policy_rates_daily.py
# ================================================================================================
@indicator('16', 'India RBI policy rates (repo, Bank Rate, CRR, SLR)', 'dataset_16_india_rbi_policy_repo', 'dataset_16_india_rbi_policy_rates_daily/india_rbi_policy_rates_daily.csv')
def dataset_16_india_rbi_policy_repo(here):
    """Dataset 16 - India RBI policy repo rate + Bank Rate, CRR and SLR, daily, no blank days.

    Output (one file in one folder, beside this script):
      dataset_16_india_rbi_policy_rates_daily/india_rbi_policy_rates_daily.csv
      13,483 rows: every calendar day from 1990-01-01 to 2026-11-30.

    Columns
      india_rbi_repo_rate_pct   RBI repo rate in force that day (per cent)
      repo_rate_basis           POLICY_REPO           from 2011-05-03 (single policy rate)
                                LAF_REPO_FIXED_RATE   2004-03-29 to 2011-05-02
                                LAF_REPO_AUCTION_ERA  2001-04-27 to 2004-03-28 (RBI note: variable-rate auctions)
                                BANK_RATE_PROXY       before 2001-04-27: India had no LAF repo rate yet,
                                                      so the Bank Rate (RBI's signal rate then) is used
      india_bank_rate_pct       Bank Rate (since 2012 it moves with the MSF rate)
      india_crr_pct             Cash Reserve Ratio, per cent of banks' NDTL (drives bank liquidity)
      india_slr_pct             Statutory Liquidity Ratio (drives bank demand for government bonds)
      *_since                   the day the value in that row took effect
      changed_today             which of REPO, BANK_RATE, CRR, SLR changed that day (NONE if none)
      confirmed_by              the sources that give the same values for that day

    Why Bank Rate, CRR and SLR: the repo sets money-market and debt-fund yields; the Bank Rate carries the
    policy signal back to 1990 (before the repo existed) and marks the MSF ceiling since 2012; CRR and SLR
    set how much cash and bond demand banks have, which moves liquid, gilt and banking-stock funds. All
    are defined for every day since 1990, so the file has no gaps.

    Sources (all Reserve Bank of India)
      HB2010          Handbook of Statistics 2009-10, Table 46 (1935 to 2010)
      HB2017          Handbook of Statistics 2016-17, Table 47 (2003 to 2017)
      HB2026          Handbook of Statistics 2025-26, Table 40 (2008 to Dec 2025)
      RBI_CHRONOLOGY  RBI chronology of Bank Rate, CRR and SLR changes (1935 to 2002)
      RBI_MPC         MPC resolutions Dec 2025 to Dec 2026 (repo and Bank Rate)
      RBI_WSS         Weekly Statistical Supplement "Ratios and Rates" (weekly check of all four, 2026)
      BUILT_IN        every effective date since 1981, copied from the tables above and checked by hand
                      (Dec 2026); used when a page cannot be read and as one vote in each comparison

    How each day gets its value
      Each source gives the rate in force on each day it covers. Most sources agreeing wins; a tie
      goes to BUILT_IN. A source that disagrees on more than 2% of its days is dropped. Known RBI
      table slips are out-voted this way (e.g. Handbook 2009-10 dates the June 2003 CRR cut to
      25 Aug 2003; Handbook 2016-17 and the policy statement give 14 Jun 2003).
    Point in time: twice in Oct 2008 RBI cut the CRR with retrospective effect (announced 15 Oct for
    11 Oct; announced 1 Nov for 25 Oct). Those days keep the CRR that was known on the day, so the file
    never shows a value before it was announced; confirmed_by marks them PIT.

    Timing: repo and Bank Rate changes are announced about 10:00 IST and apply the same day, so a row
    can be used for that day's NAV. CRR and SLR changes are announced before their effective dates.

    Checks: hand-checked anchor values (1990, 1991, 1997, 2001, 2003, 2008, 2011, 2020, 2025, 2026);
    every day must have all four values; nothing is written if a check fails.

    Python 3.9+, standard library only.
      python 16_download_india_rbi_policy_rates_daily.py
      python 16_download_india_rbi_policy_rates_daily.py --self-test
      python 16_download_india_rbi_policy_rates_daily.py --input-dir saved_pages   (pages saved in a browser)
    """

    import argparse
    import csv
    import gzip
    import html
    import os
    import re
    import sys
    import tempfile
    import time
    from bisect import bisect_right
    from collections import Counter
    from datetime import date, timedelta
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = here / "dataset_16_india_rbi_policy_rates_daily" / "india_rbi_policy_rates_daily.csv"
    HEADER = ["date", "india_rbi_repo_rate_pct", "repo_rate_basis", "india_bank_rate_pct", "india_crr_pct",
              "india_slr_pct", "repo_rate_since", "bank_rate_since", "crr_since", "slr_since",
              "changed_today", "confirmed_by"]
    FIELDS = ("repo", "bank", "crr", "slr")
    LABEL = {"repo": "REPO", "bank": "BANK_RATE", "crr": "CRR", "slr": "SLR"}
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    KNOWN_THROUGH = date(2026, 12, 11)        # built-in list checked up to this day (next MPC: 3-5 Feb 2027)
    INTERNAL_START = date(1981, 1, 1)
    LAF_START = date(2001, 4, 27)
    BASIS = ((date(2011, 5, 3), "POLICY_REPO"), (date(2004, 3, 29), "LAF_REPO_FIXED_RATE"),
             (LAF_START, "LAF_REPO_AUCTION_ERA"), (date.min, "BANK_RATE_PROXY"))
    LIMITS = {"repo": (2, 20), "bank": (2, 20), "crr": (0, 20), "slr": (15, 40), "reverse": (0, 20),
              "msf": (0, 20), "sdf": (0, 20)}
    MAX_DIFF_SHARE = 0.02

    HANDBOOK_URLS = ("https://www.rbi.org.in/scripts/PublicationsView.aspx?id=12737",   # Handbook 2009-10, Table 46
                     "https://www.rbi.org.in/scripts/PublicationsView.aspx?id=17822",   # Handbook 2016-17, Table 47
                     "https://www.rbi.org.in/scripts/PublicationsView.aspx?id=23865")   # Handbook 2025-26, Table 40
    CHRONO_URL = "https://www.rbi.org.in/scripts/chro_bankrate.aspx"
    MPC_URL = "https://www.rbi.org.in/Scripts/BS_PressReleaseDisplay.aspx?prid={}"
    WSS_URL = "https://www.rbi.org.in/Scripts/WSSView.aspx?Id={}"
    # MPC decision day: (press release id, repo, Bank Rate) - checked by hand on rbi.org.in, Dec 2026
    MPC_RELEASES = {date(2025, 12, 5): (61749, 5.25, 5.50), date(2026, 2, 6): (62169, 5.25, 5.50),
                    date(2026, 4, 8): (62514, 5.25, 5.50), date(2026, 6, 5): (62863, 5.25, 5.50),
                    date(2026, 8, 5): (63287, 5.25, 5.50), date(2026, 10, 7): (63742, 5.50, 5.75),
                    date(2026, 12, 4): (64116, 6.00, 6.25)}
    WSS_IDS = (28837, 28882)                  # WSS of Oct and 4 Dec 2026 (weeks to 27 Nov 2026)
    CHRONO_MIN_VALID = date(2003, 2, 28)      # chronology page lists changes up to Nov 2002
    # CRR cuts RBI made with retrospective effect: (field, effective, announced, value known until then).
    # RBI notification of 10 Oct 2008 (CRR 7.50 from 11 Oct), press releases 2008-2009/500 (15 Oct 2008:
    # 6.50 from 11 Oct) and 2008-2009/603 (1 Nov 2008: 6.00 from 25 Oct).
    PIT_FIXES = (("crr", date(2008, 10, 11), date(2008, 10, 15), 7.50), ("crr", date(2008, 10, 25), date(2008, 11, 1), 6.50))
    BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    AGENTS = (BROWSER, "Mozilla/5.0 (AcademicPolicyResearch/1.0)")

    # Effective date and rate (per cent). Copied from RBI Handbook 2009-10 Table 46 (to 2003),
    # Handbook 2016-17 Table 47 (2003-2008), Handbook 2025-26 Table 40 (2008-2025), the RBI chronology
    # page (1981-2002) and the MPC resolutions of 7 Oct and 4 Dec 2026. CRR and SLR had no change in
    # 2026 (RBI WSS, 27 Nov 2026: CRR 3.00, SLR 18.00). Only changes are listed.
    BUILT_IN_TEXT = {
        "repo": """
        27-04-2001 9  30-04-2001 8.75  07-06-2001 8.5  28-03-2002 8  12-11-2002 7.5  07-03-2003 7.1
        19-03-2003 7  31-03-2004 6  26-10-2005 6.25  24-01-2006 6.5  08-06-2006 6.75  25-07-2006 7
        31-10-2006 7.25  31-01-2007 7.5  31-03-2007 7.75  12-06-2008 8  25-06-2008 8.5  30-07-2008 9
        20-10-2008 8  03-11-2008 7.5  08-12-2008 6.5  05-01-2009 5.5  05-03-2009 5  21-04-2009 4.75
        19-03-2010 5  20-04-2010 5.25  02-07-2010 5.5  27-07-2010 5.75  16-09-2010 6  02-11-2010 6.25
        25-01-2011 6.5  17-03-2011 6.75  03-05-2011 7.25  16-06-2011 7.5  26-07-2011 8  16-09-2011 8.25
        25-10-2011 8.5  17-04-2012 8  29-01-2013 7.75  19-03-2013 7.5  03-05-2013 7.25  20-09-2013 7.5
        29-10-2013 7.75  28-01-2014 8  15-01-2015 7.75  04-03-2015 7.5  02-06-2015 7.25  29-09-2015 6.75
        05-04-2016 6.5  04-10-2016 6.25  02-08-2017 6  06-06-2018 6.25  01-08-2018 6.5  07-02-2019 6.25
        04-04-2019 6  06-06-2019 5.75  07-08-2019 5.4  04-10-2019 5.15  27-03-2020 4.4  22-05-2020 4
        04-05-2022 4.4  08-06-2022 4.9  05-08-2022 5.4  30-09-2022 5.9  07-12-2022 6.25  08-02-2023 6.5
        07-02-2025 6.25  09-04-2025 6  06-06-2025 5.5  05-12-2025 5.25  07-10-2026 5.5  04-12-2026 6
        """,
        "bank": """
        12-07-1981 10  04-07-1991 11  09-10-1991 12  16-04-1997 11  26-06-1997 10  22-10-1997 9
        17-01-1998 11  19-03-1998 10.5  03-04-1998 10  29-04-1998 9  02-03-1999 8  02-04-2000 7
        22-07-2000 8  17-02-2001 7.5  02-03-2001 7  23-10-2001 6.5  30-10-2002 6.25  29-04-2003 6
        13-02-2012 9.5  17-04-2012 9  29-01-2013 8.75  19-03-2013 8.5  03-05-2013 8.25  15-07-2013 10.25
        20-09-2013 9.5  07-10-2013 9  29-10-2013 8.75  28-01-2014 9  15-01-2015 8.75  04-03-2015 8.5
        02-06-2015 8.25  29-09-2015 7.75  05-04-2016 7  04-10-2016 6.75  06-04-2017 6.5  02-08-2017 6.25
        06-06-2018 6.5  01-08-2018 6.75  07-02-2019 6.5  04-04-2019 6.25  06-06-2019 6  07-08-2019 5.65
        04-10-2019 5.4  27-03-2020 4.65  22-05-2020 4.25  04-05-2022 4.65  08-06-2022 5.15
        05-08-2022 5.65  30-09-2022 6.15  07-12-2022 6.5  08-02-2023 6.75  07-02-2025 6.5
        09-04-2025 6.25  06-06-2025 5.75  05-12-2025 5.5  07-10-2026 5.75  04-12-2026 6.25
        """,
        "crr": """
        01-07-1989 15  17-04-1993 14.5  15-05-1993 14  11-06-1994 14.5  09-07-1994 14.75  06-08-1994 15
        11-11-1995 14.5  09-12-1995 14  27-04-1996 13.5  11-05-1996 13  06-07-1996 12  26-10-1996 11.5
        09-11-1996 11  04-01-1997 10.5  18-01-1997 10  25-10-1997 9.75  22-11-1997 9.5  06-12-1997 10
        17-01-1998 10.5  28-03-1998 10.25  11-04-1998 10  29-08-1998 11  13-03-1999 10.5  08-05-1999 10
        06-11-1999 9.5  20-11-1999 9  08-04-2000 8.5  22-04-2000 8  29-07-2000 8.25  12-08-2000 8.5
        24-02-2001 8.25  10-03-2001 8  19-05-2001 7.5  03-11-2001 5.75  29-12-2001 5.5  01-06-2002 5
        16-11-2002 4.75  14-06-2003 4.5  18-09-2004 4.75  02-10-2004 5  23-12-2006 5.25  06-01-2007 5.5
        17-02-2007 5.75  03-03-2007 6  14-04-2007 6.25  28-04-2007 6.5  04-08-2007 7  10-11-2007 7.5
        26-04-2008 7.75  10-05-2008 8  24-05-2008 8.25  05-07-2008 8.5  19-07-2008 8.75  30-08-2008 9
        11-10-2008 6.5  25-10-2008 6  08-11-2008 5.5  17-01-2009 5  13-02-2010 5.5  27-02-2010 5.75
        24-04-2010 6  28-01-2012 5.5  10-03-2012 4.75  22-09-2012 4.5  03-11-2012 4.25  09-02-2013 4
        28-03-2020 3  27-03-2021 3.5  22-05-2021 4  21-05-2022 4.5  14-12-2024 4.25  28-12-2024 4
        06-09-2025 3.75  04-10-2025 3.5  01-11-2025 3.25  29-11-2025 3
        """,
        "slr": """
        02-01-1988 38  22-09-1990 38.5  09-01-1993 38.25  06-02-1993 38  06-03-1993 37.75
        21-08-1993 37.5  18-09-1993 37.25  16-10-1993 34.75  20-08-1994 34.25  17-09-1994 33.75
        29-10-1994 31.5  25-10-1997 25  08-11-2008 24  07-11-2009 25  18-12-2010 24  11-08-2012 23
        14-06-2014 22.5  09-08-2014 22  07-02-2015 21.5  02-04-2016 21.25  09-07-2016 21
        01-10-2016 20.75  07-01-2017 20.5  24-06-2017 20  14-10-2017 19.5  05-01-2019 19.25
        13-04-2019 19  06-07-2019 18.75  12-10-2019 18.5  04-01-2020 18.25  11-04-2020 18
        """,
    }
    # Values checked by hand against the RBI pages (Dec 2026); the finished file must match them.
    ANCHORS = {date(1990, 1, 1): {"repo": 10.0, "bank": 10.0, "crr": 15.0, "slr": 38.0},
               date(1990, 9, 22): {"slr": 38.5}, date(1991, 10, 9): {"bank": 12.0},
               date(1997, 10, 25): {"crr": 9.75, "slr": 25.0}, date(2001, 4, 27): {"repo": 9.0},
               date(2003, 3, 3): {"repo": 7.5, "bank": 6.25, "crr": 4.75, "slr": 25.0},
               date(2003, 7, 1): {"crr": 4.5}, date(2008, 10, 20): {"repo": 8.0, "crr": 6.5},
               date(2011, 5, 3): {"repo": 7.25}, date(2020, 5, 22): {"repo": 4.0, "bank": 4.25},
               date(2025, 12, 5): {"repo": 5.25, "bank": 5.5, "crr": 3.0, "slr": 18.0},
               date(2026, 10, 7): {"repo": 5.5, "bank": 5.75},
               date(2026, 11, 27): {"repo": 5.5, "bank": 5.75, "crr": 3.0, "slr": 18.0}}

    _URLS = "\n  ".join(HANDBOOK_URLS)
    MANUAL_HELP = f"""The file can always be built from the built-in RBI list. For live confirmation when downloads are
blocked, open these pages in a browser, save each one (Ctrl+S, "Webpage, HTML only") into one folder:
  {_URLS}
  {CHRONO_URL}
  {MPC_URL.format(MPC_RELEASES[date(2026, 10, 7)][0])}   (and the other MPC ids in MPC_RELEASES)
  {WSS_URL.format(WSS_IDS[-1])}
then run:  python 16_download_india_rbi_policy_rates_daily.py --input-dir <that folder>"""


    # ---------------------------------------------------------------- download
    def fetch(url, timeout=60):
        errors = []
        for agent in AGENTS:
            headers = {"User-Agent": agent, "Accept": "text/html,*/*", "Accept-Language": "en-IN,en;q=0.9"}
            for attempt in range(2 if agent == AGENTS[0] else 1):
                if attempt:
                    time.sleep(3)
                try:
                    with urlopen(Request(url, headers=headers), timeout=timeout) as resp:
                        raw = resp.read()
                    if raw[:2] == b"\x1f\x8b":
                        raw = gzip.decompress(raw)
                    text = raw.decode("utf-8", "replace")
                    if kind_of(text) is None:
                        errors.append("page without RBI rate data (blocked or moved)")
                        break
                    return text
                except HTTPError as exc:
                    errors.append(f"HTTP {exc.code}")
                    if exc.code in (401, 403, 404, 429):
                        break
                except (URLError, OSError) as exc:
                    errors.append(f"{type(exc).__name__}: {exc}")
        raise RuntimeError("; ".join(dict.fromkeys(errors[-2:])))


    # ---------------------------------------------------------------- page reading
    class TableReader(HTMLParser):
        """Every table of a page as rows of (text, colspan, rowspan); nested tables kept apart."""

        def __init__(self, text):
            super().__init__(convert_charrefs=True)
            self.tables, self.stack = [], []
            self.feed(text)
            self.close()
            while self.stack:
                self._end_table()

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                self.stack.append({"rows": [], "row": None, "cell": None})
            elif self.stack and tag == "tr":
                self._end_row()
                self.stack[-1]["row"] = []
            elif self.stack and tag in ("td", "th"):
                top = self.stack[-1]
                self._end_cell()
                if top["row"] is None:
                    top["row"] = []
                a = dict(attrs)
                span = [int(a[k]) if str(a.get(k, "")).strip().isdigit() else 1 for k in ("colspan", "rowspan")]
                top["cell"] = [[], max(span[0], 1), max(span[1], 1)]
            elif tag == "br":
                self.handle_data(" ")

        def handle_endtag(self, tag):
            if not self.stack:
                return
            if tag in ("td", "th"):
                self._end_cell()
            elif tag == "tr":
                self._end_row()
            elif tag == "table":
                self._end_table()

        def handle_data(self, data):
            if self.stack and self.stack[-1]["cell"] is not None:
                self.stack[-1]["cell"][0].append(data)

        def _end_cell(self):
            top = self.stack[-1]
            if top["cell"] is not None:
                text, colspan, rowspan = top["cell"]
                top["row"].append((" ".join("".join(text).split()), colspan, rowspan))
                top["cell"] = None

        def _end_row(self):
            top = self.stack[-1]
            self._end_cell()
            if top["row"]:
                top["rows"].append(top["row"])
            top["row"] = None

        def _end_table(self):
            self._end_row()
            self.tables.append(self.stack.pop()["rows"])


    def grid(rows):
        """Lay table rows on a grid (colspan and rowspan honoured); returns lists of cell texts."""
        out, carry = [], {}
        for row in rows:
            line, col, cells = {}, 0, list(row)
            while cells or any(c >= col for c in carry):
                if col in carry:
                    text, left = carry.pop(col)
                    line[col] = text
                    if left > 1:
                        carry[col] = (text, left - 1)
                    col += 1
                elif cells:
                    text, colspan, rowspan = cells.pop(0)
                    for k in range(colspan):
                        line[col + k] = text if k == 0 else ""
                        if rowspan > 1:
                            carry[col + k] = (line[col + k], rowspan - 1)
                    col += colspan
                else:
                    col += 1
            out.append([line.get(c, "") for c in range(max(line) + 1)] if line else [])
        return out


    def decode_saved(raw):
        """Saved page -> HTML text ('Webpage, Single File' .mhtml is unpacked)."""
        if b"multipart/related" in raw[:4000].lower():
            import email
            for part in email.message_from_bytes(raw).walk():
                if part.get_content_type() == "text/html":
                    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        return raw.decode("utf-8-sig", "replace")


    def plain(text):
        text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
        return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", text)).split())


    MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


    def dmy(text):
        m = re.fullmatch(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", re.sub(r"\s+", "", text or ""))
        try:
            return date(int(m[3]), int(m[2]), int(m[1])) if m else None
        except ValueError:
            return None


    def page_date(flat):
        m = re.search(r"Date\s*:\s*([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})", flat)
        return date(int(m[3]), MONTHS[m[1].lower()], int(m[2])) if m and m[1].lower() in MONTHS else None


    def rate(cell, field, when):
        """'6.25', '15 @', '38.5 + #', '3.00% of NDTL' -> number; '-' -> None."""
        s = (cell or "").strip()
        if s in ("", "-", "–", "—", "..", "NA"):
            return None
        m = re.match(r"(\d{1,2}(?:\.\d{1,3})?)(?![\d.])", s)
        if not m or re.search(r"\d", s[m.end():]):
            if when < INTERNAL_START:
                return None                                  # pre-1981 text such as "(a) 5% of DL"
            raise ValueError(f"unexpected {field} cell {s!r} on {when}")
        value = float(m[1])
        lo, hi = LIMITS[field]
        if not lo <= value <= hi:
            raise ValueError(f"implausible {field} {value} on {when}")
        return value


    def changes_only(events):
        out = {}
        for field, ev in events.items():
            prev, kept = None, {}
            for d in sorted(ev):
                if ev[d] != prev:
                    kept[d] = prev = ev[d]
            out[field] = kept
        return out


    def kind_of(text):
        flat = plain(text).lower()
        if "major monetary policy rates and reserve requirements" in flat:
            return "handbook"
        if "chronology of bankrate" in flat:
            return "chronology"
        if "resolution of the monetary policy committee" in flat and "policy repo rate" in flat:
            return "mpc"
        if "ratios and rates" in flat and "policy repo rate" in flat and "cash reserve ratio" in flat:
            return "wss"
        return None


    LAYOUTS = {6: ("bank", "repo", "reverse", "crr", "slr"),
               7: ("bank", "repo", "reverse", "msf", "crr", "slr"),
               8: ("bank", "repo", "reverse", "sdf", "msf", "crr", "slr")}
    HEADING = {6: "fix range", 7: "marginal standing facility", 8: "standing deposit facility"}


    def parse_handbook(text):
        """RBI Handbook table 'Major Monetary Policy Rates and Reserve Requirements' -> (name, as-of, events)."""
        if kind_of(text) != "handbook":
            raise ValueError("not an RBI Handbook policy-rate table")
        rows = [r for t in TableReader(text).tables for r in t]
        data = [(dmy(r[0][0]), [c[0] for c in r[1:]]) for r in rows if r and dmy(r[0][0])]
        if len(data) < 20:
            raise ValueError("table rows not found")
        width = Counter(len(c) + 1 for _, c in data).most_common(1)[0][0]
        first = next(i for i, r in enumerate(rows) if any(c[0].lower().startswith("effective date") for c in r))
        heading = " ".join(c[0] for r in rows[first:first + 3] for c in r).lower()
        if width not in LAYOUTS or HEADING[width] not in heading or (width == 6 and "marginal" in heading):
            raise ValueError(f"unexpected table layout ({width} columns)")
        events = {f: {} for f in FIELDS}
        for d, cells in data:
            if len(cells) + 1 != width:
                continue
            for name, cell in zip(LAYOUTS[width], cells):
                value = rate(cell, name, d)
                if name in events and value is not None and not (name == "repo" and d < LAF_START):
                    events[name][d] = value
        asof = page_date(plain(text)) or max(d for d, _ in data)
        return f"HB{asof.year}", asof, changes_only(events)


    def parse_chronology(text):
        """RBI 'Chronology of Bankrate, CRR and SLR Changes' -> (name, valid-until, events)."""
        if kind_of(text) != "chronology":
            raise ValueError("not the RBI chronology page")
        events = {f: {} for f in FIELDS}
        for table in TableReader(text).tables:
            g = grid(table)
            head = next((i for i, r in enumerate(g) if sum(c.lower().startswith("effective date") for c in r) >= 3), None)
            if head is None:
                continue
            cols = [i for i, c in enumerate(g[head]) if c.lower().startswith("effective date")][:3]
            for r in g[head + 1:]:
                for field, c in zip(("bank", "crr", "slr"), cols):
                    raw = r[c].strip() if 0 < c < len(r) else ""
                    d = None if raw.startswith("(") else dmy(raw)        # (dates in brackets) = announcements
                    value = rate(r[c - 1], field, d) if d else None
                    if value is not None:
                        events[field][d] = value
            break
        if (events["bank"].get(date(1991, 7, 4)), events["crr"].get(date(1989, 7, 1)),
                events["slr"].get(date(1990, 9, 22))) != (11.0, 15.0, 38.5):
            raise ValueError("chronology table layout not understood")
        last = max(max(ev) for ev in events.values() if ev)
        return "RBI_CHRONOLOGY", max(CHRONO_MIN_VALID, last), changes_only(events)


    def parse_mpc(text):
        """MPC resolution press release -> (decision day, repo, Bank Rate)."""
        flat = plain(text)
        if kind_of(text) != "mpc":
            raise ValueError("not an MPC resolution")
        body = flat[max(flat.find("Monetary Policy Decisions"), 0):]
        day = page_date(flat)
        repo = re.search(r"policy repo rate under the liquidity adjustment facility \(LAF\)[^.]{0,80}?"
                         r"(\d{1,2}\.\d{1,2})\s*per\s*cent", body, re.I)
        bank = re.search(r"Bank Rate[^.%]{0,60}?(\d{1,2}\.\d{1,2})\s*per\s*cent", body)
        if not (day and repo and bank):
            raise ValueError("decision sentence not found")
        return day, float(repo[1]), float(bank[1])


    def parse_wss(text):
        """WSS 'Ratios and Rates' -> {field: {week-ended day: value}} for this year's weeks."""
        if kind_of(text) != "wss":
            raise ValueError("not a WSS Ratios and Rates page")
        pub = page_date(plain(text))
        labels = {"cash reserve ratio": "crr", "statutory liquidity ratio": "slr",
                  "policy repo rate": "repo", "bank rate": "bank"}
        weeks, found = None, {}
        for table in TableReader(text).tables:
            for r in grid(table):
                stamps = [c for c in r if re.fullmatch(r"[A-Z][a-z]{2,4}\.?\s*\d{1,2}", c)]
                if len(stamps) >= 3:
                    weeks = stamps
                field = labels.get(r[0].rstrip(" *#@").lower()) if r else None
                if field and weeks and field not in found:
                    nums = [float(c) for c in r[1:] if re.fullmatch(r"\d{1,2}\.\d{1,2}", c)]
                    if len(nums) == len(weeks):
                        found[field] = list(zip(weeks, nums))[1:]     # column 1 = same week a year earlier
        if not pub or len(found) != 4:
            raise ValueError("Ratios and Rates rows not found")
        events = {f: {} for f in FIELDS}
        for field, pairs in found.items():
            for stamp, value in pairs:
                mon, day = MONTHS[stamp[:3].lower()], int(re.search(r"\d+$", stamp)[0])
                events[field][date(pub.year if mon <= pub.month else pub.year - 1, mon, day)] = value
        return events


    def built_in():
        events = {}
        for field, text in BUILT_IN_TEXT.items():
            tokens = text.split()
            events[field] = {dmy(tokens[i]): float(tokens[i + 1]) for i in range(0, len(tokens), 2)}
        return events


    # ---------------------------------------------------------------- sources
    class Source:
        """Rate in force on each day from a list of effective dates (or only on listed days if points)."""

        def __init__(self, name, events, valid_until=None, points=False, rank=5):
            self.name, self.points, self.rank, self.valid_until = name, points, rank, valid_until
            self.events = {f: dict(events.get(f, {})) for f in FIELDS}
            self.days = {f: sorted(ev) for f, ev in self.events.items()}

        def value(self, field, d):
            ev, days = self.events[field], self.days[field]
            if not days:
                return None
            if self.points:
                return ev.get(d)
            if d < days[0] or d > self.valid_until:
                return None
            return ev[days[bisect_right(days, d) - 1]]


    def read_pages(input_dir, offline):
        pages = []
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if path.suffix.lower() not in (".html", ".htm", ".aspx", ".mhtml", ".mht", ".txt") or not path.is_file():
                    continue
                text = decode_saved(path.read_bytes())
                if kind_of(text):
                    pages.append((path.name, text))
            print(f"  {input_dir}: {len(pages)} RBI page(s) recognised")
        saved = len(pages)
        if not offline:
            urls = list(HANDBOOK_URLS) + [CHRONO_URL] + [MPC_URL.format(v[0]) for v in MPC_RELEASES.values()] \
                + [WSS_URL.format(i) for i in WSS_IDS]
            failed = []
            for k, url in enumerate(urls):
                if k == 4 and len(failed) == 4:
                    failed.append(f"{len(urls) - 4} more pages not tried (RBI site not reachable)")
                    break
                try:
                    pages.append((url, fetch(url)))
                except RuntimeError as exc:
                    failed.append(f"{url.split('/')[-1]} ({exc})")
            print(f"  downloaded {len(pages) - saved} of {len(urls)} RBI pages")
            for item in failed[:6]:
                print(f"    not read: {item}")
        return pages


    def load(input_dir, offline):
        voters, checks, mpc, wss = {}, {}, {}, {f: {} for f in FIELDS}
        for origin, text in read_pages(input_dir, offline):
            kind = kind_of(text)
            try:
                if kind == "handbook":
                    name, asof, events = parse_handbook(text)
                    if name not in voters:
                        voters[name] = Source(name, events, asof, rank=1 + (3000 - asof.year) / 10000)
                        print(f"  {name}: {sum(map(len, events.values()))} rate changes, table dated {asof}")
                elif kind == "chronology":
                    name, until, events = parse_chronology(text)
                    if name not in voters:
                        voters[name] = Source(name, events, until, rank=4)
                        print(f"  {name}: {sum(map(len, events.values()))} rate changes to {until}")
                elif kind == "mpc":
                    day, repo, bank = parse_mpc(text)
                    mpc[day] = (repo, bank)
                    if day in MPC_RELEASES and MPC_RELEASES[day][1:] != (repo, bank):
                        print(f"  NOTE {origin}: MPC page says repo {repo}, Bank Rate {bank}; "
                              f"hand-checked {MPC_RELEASES[day][1:]}")
                elif kind == "wss":
                    for field, ev in parse_wss(text).items():
                        wss[field].update(ev)
            except ValueError as exc:
                print(f"  skipped {origin}: {exc}")
        if mpc:
            events = {"repo": {d: v[0] for d, v in mpc.items()}, "bank": {d: v[1] for d, v in mpc.items()}}
            complete = set(MPC_RELEASES) <= set(mpc)
            src = Source("RBI_MPC", changes_only(events) if complete else events, KNOWN_THROUGH, points=not complete, rank=3)
            (voters if complete else checks)["RBI_MPC"] = src
            print(f"  RBI_MPC: {len(mpc)} decisions" + ("" if complete else " (incomplete list: used as a check only)"))
        if any(wss.values()):
            checks["RBI_WSS"] = Source("RBI_WSS", wss, points=True)
            print(f"  RBI_WSS: {len(wss['repo'])} weekly values per rate (check only)")
        voters["BUILT_IN"] = Source("BUILT_IN", built_in(), KNOWN_THROUGH, rank=0)
        return voters, checks


    # ---------------------------------------------------------------- combining
    def daterange(lo, hi):
        for k in range((hi - lo).days + 1):
            yield lo + timedelta(k)


    def display(name, sources):
        return (name == "BUILT_IN", sources[name].rank if name in sources else 9, name)


    def vote(voters, lo, hi):
        """chosen[field][day] = (value, agreeing names, [(name, other value)]); a tie goes to the best rank."""
        order = sorted(voters.values(), key=lambda s: s.rank)
        chosen = {f: {} for f in FIELDS}
        for d in daterange(lo, hi):
            for f in FIELDS:
                if f == "repo" and d < LAF_START:
                    continue
                seen = [(s, s.value(f, d)) for s in order]
                seen = [(s.name, round(v, 2)) for s, v in seen if v is not None]
                if not seen:
                    continue
                counts = Counter(v for _, v in seen)
                top = max(counts.values())
                value = next(v for _, v in seen if counts[v] == top)           # tie -> best-ranked source
                agree = sorted((n for n, v in seen if v == value), key=lambda n: display(n, voters))
                chosen[f][d] = (value, agree, [(n, v) for n, v in seen if v != value])
        for d, item in chosen["bank"].items():                                # before LAF: Bank Rate proxy
            if d < LAF_START:
                chosen["repo"][d] = item
        return chosen


    def combine(voters, start, end):
        voters = dict(voters)
        while True:
            chosen = vote(voters, INTERNAL_START, end)
            worst = None
            for name, s in voters.items():
                if name == "BUILT_IN":
                    continue
                for f in FIELDS:
                    days = [d for d in daterange(max(start, s.days[f][0]), min(end, s.valid_until))
                            if f != "repo" or d >= LAF_START] if s.days[f] else []
                    bad = sum(1 for d in days if d in chosen[f] and round(s.value(f, d), 2) != chosen[f][d][0])
                    if len(days) >= 30 and bad / len(days) > MAX_DIFF_SHARE and (worst is None or bad > worst[2]):
                        worst = (name, f, bad, len(days))
            if not worst:
                return chosen, voters
            print(f"  dropped {worst[0]}: its {worst[1]} differs from the other sources on {worst[2]} of {worst[3]} days")
            del voters[worst[0]]


    def point_in_time(chosen):
        """Days before a retrospective change was announced keep the value known on that day."""
        notes = {}
        for field, effective, announced, known in PIT_FIXES:
            for d in daterange(effective, announced - timedelta(1)):
                if d in chosen[field]:
                    official = chosen[field][d][0]
                    chosen[field][d] = (known, ["PIT"], [])
                    notes[d] = f"PIT {field} {known:.2f} (RBI set {official:.2f} on {announced} with effect from {effective})"
        return notes


    def basis(d):
        return next(label for since, label in BASIS if d >= since)


    def build_rows(chosen, checks, notes, start, end):
        rows, since, prev = [], {}, {}
        for d in daterange(INTERNAL_START, end):
            cur = {f: (chosen[f][d][0], basis(d) if f == "repo" else "") if d in chosen[f] else None for f in FIELDS}
            for f in FIELDS:
                if cur[f] is not None and cur[f] != prev.get(f):
                    since[f] = d
            if d >= start:
                if any(v is None for v in cur.values()):
                    raise RuntimeError(f"no source covers {d} for " + ", ".join(f for f in FIELDS if cur[f] is None))
                changed = [LABEL[f] for f in FIELDS if prev.get(f) is not None and cur[f] != prev[f]]
                rows.append([d.isoformat(), f"{cur['repo'][0]:.2f}", cur["repo"][1], f"{cur['bank'][0]:.2f}",
                             f"{cur['crr'][0]:.2f}", f"{cur['slr'][0]:.2f}"]
                            + [since[f].isoformat() for f in FIELDS]
                            + ["|".join(changed) or "NONE", confirmation(chosen, checks, notes, d)])
            prev = cur
        return rows


    def confirmation(chosen, checks, notes, d):
        groups, differ = {}, []
        for f in FIELDS:
            value, agree, other = chosen[f][d]
            agree, other = list(agree), list(other)
            for name, s in checks.items():
                v = s.value(f, d)
                if v is not None:
                    (agree.append(name) if round(v, 2) == value else other.append((name, v)))
            groups.setdefault("+".join(agree), []).append(f)
            differ += [f"{n} {f}={v:.2f}" for n, v in other if not (f == "repo" and d < LAF_START)]
        text = next(iter(groups)) if len(groups) == 1 else "; ".join(f"{','.join(fs)}={n}" for n, fs in groups.items())
        if differ:
            text += " | DIFFERS " + ", ".join(sorted(set(differ)))
        if d in notes:
            text += " | " + notes[d]
        return text


    def check_anchors(rows):
        by_day = {r[0]: r for r in rows}
        col = {"repo": 1, "bank": 3, "crr": 4, "slr": 5}
        for d, expected in ANCHORS.items():
            row = by_day.get(d.isoformat())
            for f, v in expected.items():
                if row and abs(float(row[col[f]]) - v) > 1e-9:
                    raise RuntimeError(f"{d} {f} is {row[col[f]]}, hand-checked RBI value is {v:.2f}. Nothing was written.")


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=out_file.parent, suffix=".tmp")
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE, offline=False):
        if end > KNOWN_THROUGH:
            raise RuntimeError(f"--end {end} is after {KNOWN_THROUGH}, the last day the built-in RBI list is checked to. "
                               "Add newer RBI decisions to BUILT_IN_TEXT and move KNOWN_THROUGH first.")
        if start < INTERNAL_START or start > end:
            raise RuntimeError(f"--start must be between {INTERNAL_START} and --end")
        print("Step 1/3  Reading RBI sources")
        voters, checks = load(input_dir, offline)
        if len(voters) == 1:
            print("  NOTE: no RBI page could be read; values come from the built-in RBI list.\n" + MANUAL_HELP)

        print("Step 2/3  Cross-checking and building the daily calendar")
        chosen, voters = combine(voters, start, end)
        notes = point_in_time(chosen)
        rows = build_rows(chosen, checks, notes, start, end)
        assert len(rows) == (end - start).days + 1 and all(all(r) for r in rows)
        check_anchors(rows)

        print("Step 3/3  Writing")
        write_csv(rows, out_file)
        single = sum(1 for r in rows if r[-1].split(" |")[0] == "BUILT_IN")
        used = sorted(voters, key=lambda n: display(n, voters))
        differ = sum(1 for r in rows if "DIFFERS" in r[-1])
        events = Counter(x for r in rows for x in r[10].split("|") if x != "NONE")
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {rows[-1][0]}, no blank values")
        print(f"  sources used: {', '.join(used)}"
              + (f"; checks: {', '.join(checks)}" if checks else ""))
        print("  changes in range: " + ", ".join(f"{LABEL[f]} {events[LABEL[f]]}" for f in FIELDS))
        print(f"  days with every value from the built-in list only: {single}; "
              f"days where one source was out-voted: {differ}")
        last = rows[-1]
        print(f"  {last[0]}: repo {last[1]}% ({last[2]}), Bank Rate {last[3]}%, CRR {last[4]}%, SLR {last[5]}%")
        return rows


    # ---------------------------------------------------------------- self-test
    def _page(title, body, when):
        return (f"<html><body><table><tr><td><h2>Date : {when:%b %d, %Y}</h2><h2>{title}</h2>{body}"
                "</td></tr></table></body></html>")


    def _handbook(events, width, first, asof, title_no, quirks=()):
        names = LAYOUTS[width]
        days = sorted({d for f in FIELDS for d in events[f] if first <= d <= asof} | {first})
        head = {6: "Fix Range LAF Rates", 7: "Marginal Standing Facility", 8: "Standing Deposit Facility Rate"}[width]
        rows = [f"<tr><td>Effective Date</td><td>Bank Rate</td><td colspan=2>{head}</td></tr>",
                "<tr>" + "".join(f"<td>{i}</td>" for i in range(1, width + 1)) + "</tr>"]
        if width == 6:
            rows.append("<tr><td>16-09-1962</td><td>-</td><td>-</td><td>-</td><td>3.00% of NDTL</td><td>-</td></tr>"
                        "<tr><td>05-07-1935</td><td>3.50</td><td>-</td><td>-</td>"
                        "<td>(a) 5% of DL, (b)2% of TL</td><td>-</td></tr>")
        src = Source("x", events, asof)
        for d in days:
            cells = []
            for name in names:
                v = src.value(name, d) if name in FIELDS else None
                show = v is not None and (d == first or d in events[name])
                cells.append(f"{v:.2f}" if show and not (name == "repo" and d < LAF_START) else "-")
            stamp = d.strftime("%d-%m -%Y") if d in quirks else f"{d:%d-%m-%Y}"
            rows.append(f"<tr><td>{stamp}</td>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
            if len(rows) % 40 == 0:
                rows.append("<tr><td>(Continued)</td></tr>")
        title = f"Table {title_no} : Major Monetary Policy Rates and Reserve Requirements"
        return _page(title, "<table>" + "".join(rows) + "</table>", asof)


    def _chronology(events):
        cols = [sorted((d, v) for d, v in events[f].items() if d <= date(2002, 12, 31)) for f in ("bank", "crr", "slr")]
        cols[1] = [(date(1935, 7, 5), "(a)5% of DL")] + cols[1] + [(date(1992, 4, 21), "15 @")]
        n = max(map(len, cols))
        rows = ["<tr><td colspan=2>Bank Rate</td><td rowspan=999></td><td colspan=2>Cash Reserve Ratio*</td>"
                "<td rowspan=999></td><td colspan=2>Statutory Liquidity Ratio**</td></tr>",
                "<tr>" + "<td>Rate</td><td>Effective Date</td>" * 3 + "</tr>"]
        for i in range(n):
            cells = []
            for k, col in enumerate(cols):
                if i < len(col):
                    d, v = col[i]
                    stamp = f"({d:%d-%m-%Y})" if v == "15 @" else (f"{d.day}/{d.month}/{d.year}" if i % 2
                                                                   else f"{d:%d-%m-%Y}" if i % 3 else f"{d:%d.%m.%Y}")
                    cells.append(f"<td>{v if isinstance(v, str) else f'{v:g}' + (' @' if k == 1 and v == 15 else '')}</td>"
                                 f"<td>{stamp}</td>")
                else:
                    cells.append("<td></td><td></td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        return ("<html><body><h1>Chronology Of Events</h1><table>" + "".join(rows) + "</table>"
                "<p>Chronology of Bankrate, CRR and SLR Changes</p></body></html>")


    def _mpc(day, repo, bank):
        return _page("Monetary Policy Statement, Resolution of the Monetary Policy Committee",
                     f"<p>Monetary Policy Decisions</p><p>the MPC voted to keep the policy repo rate under the liquidity "
                     f"adjustment facility (LAF) at {repo:.2f} per cent. Consequently, the marginal standing facility "
                     f"(MSF) rate and the Bank Rate remain at {bank:.2f} per cent.</p>", day)


    def _wss(pub, weeks, values):
        head = "<tr><td>Item/Week Ended</td><td>2025</td><td colspan=5>2026</td></tr><tr>" + "".join(
            f"<td>{w}</td>" for w in weeks) + "</tr>"
        body = "".join(f"<tr><td>{label}</td>" + "".join(f"<td>{v:.2f}</td>" for v in vals) + "</tr>"
                       for label, vals in values.items())
        return _page("Ratios and Rates", f"<table>{head}{body}</table>", pub)


    def self_test():
        nonlocal ANCHORS
        ev = built_in()
        hb10 = {f: dict(v) for f, v in ev.items()}
        hb10["crr"].pop(date(2003, 6, 14))                         # RBI's 2009-10 table: CRR cut dated 25 Aug 2003
        hb10["crr"][date(2003, 8, 25)] = 4.5
        hb10["bank"][date(2003, 4, 30)] = hb10["bank"].pop(date(2003, 4, 29))
        hb10["bank"].update({date(1974, 7, 23): 9.0})
        hb10["slr"].update({date(1985, 7, 6): 37.0, date(1987, 4, 25): 37.5})
        hb10["crr"].update({date(1987, 10, 24): 10.0, date(1988, 7, 30): 11.0})
        pages = {"hb2010.html": _handbook(hb10, 6, date(1935, 7, 5), date(2010, 9, 15), 46,
                                          quirks={date(2006, 1, 24), date(2009, 1, 5)}),
                 "hb2017.html": _handbook(ev, 7, date(2003, 3, 3), date(2017, 9, 15), 47),
                 "hb2026.html": _handbook(ev, 8, date(2008, 4, 26), date(2026, 7, 31), 40),
                 "chronology.html": _chronology(hb10)}
        for day, (_, repo, bank) in MPC_RELEASES.items():
            pages[f"mpc_{day}.html"] = _mpc(day, repo, bank)
        pages["wss.html"] = _wss(date(2026, 12, 4), ["Nov. 28", "Oct. 30", "Nov. 6", "Nov. 13", "Nov. 20", "Nov. 27"],
                                 {"Cash Reserve Ratio": [3.25] + [3.0] * 5, "Statutory Liquidity Ratio": [18.0] * 6,
                                  "Policy Repo Rate": [5.5] * 6, "Fixed Reverse Repo Rate": [3.35] * 6,
                                  "Bank Rate": [5.75] * 6})
        name, asof, parsed = parse_handbook(pages["hb2010.html"])
        assert name == "HB2010" and parsed["crr"][date(2003, 8, 25)] == 4.5 and parsed["repo"][date(2006, 1, 24)] == 6.5
        assert min(parsed["repo"]) == LAF_START and parsed["slr"][date(1990, 9, 22)] == 38.5
        assert parse_chronology(pages["chronology.html"])[2]["crr"][date(1989, 7, 1)] == 15.0
        assert parse_mpc(pages[f"mpc_{date(2026, 10, 7)}.html"]) == (date(2026, 10, 7), 5.5, 5.75)
        assert parse_wss(pages["wss.html"])["crr"] == {date(2026, m, d): 3.0 for m, d in
                                                       ((10, 30), (11, 6), (11, 13), (11, 20), (11, 27))}
        empty_wss = _page("Ratios and Rates", "Policy Repo Rate Cash Reserve Ratio", DEFAULT_END)
        for bad in ("<html>Access Denied</html>", empty_wss):
            for parser in (parse_handbook, parse_chronology, parse_mpc, parse_wss):
                try:
                    parser(bad)
                    raise AssertionError("bad page accepted")
                except ValueError:
                    pass
        with tempfile.TemporaryDirectory() as tmp:
            folder, out = Path(tmp), Path(tmp) / "out" / "rbi.csv"
            for fname, text in pages.items():
                (folder / fname).write_text(text, encoding="utf-8")
            (folder / "india_rbi_repo_monthly_observed_v1.csv").write_text("month,repo\n2026-09,5.25\n")
            (folder / "verification.json").write_text("{}")
            mpc_day = date(2026, 8, 5)                                      # one page saved as "Webpage, Single File"
            html_part = (folder / f"mpc_{mpc_day}.html").read_text(encoding="utf-8")
            (folder / f"mpc_{mpc_day}.html").unlink()
            (folder / "mpc_aug.mhtml").write_bytes(
                ('From: <Saved by Blink>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/related; boundary="B"\r\n\r\n'
                 '--B\r\nContent-Type: text/html\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\n'
                 + __import__("quopri").encodestring(html_part.encode()).decode() + '\r\n--B--\r\n').encode())
            rows = {r[0]: dict(zip(HEADER, r)) for r in run(DEFAULT_START, DEFAULT_END, folder, out, offline=True)}
            assert len(rows) == 13483 and all(all(r.values()) for r in rows.values())
            assert list(csv.reader(out.open()))[0] == HEADER
            r = rows["1990-01-01"]
            assert (r["india_rbi_repo_rate_pct"], r["repo_rate_basis"], r["repo_rate_since"]) == \
                ("10.00", "BANK_RATE_PROXY", "1981-07-12")
            assert (r["crr_since"], r["slr_since"], r["changed_today"]) == ("1989-07-01", "1988-01-02", "NONE")
            assert r["confirmed_by"] == "HB2010+RBI_CHRONOLOGY+BUILT_IN", r["confirmed_by"]
            r = rows["2001-04-27"]
            assert (r["india_rbi_repo_rate_pct"], r["repo_rate_basis"], r["changed_today"]) == \
                ("9.00", "LAF_REPO_AUCTION_ERA", "REPO")
            assert rows["2004-03-29"]["repo_rate_basis"] == "LAF_REPO_FIXED_RATE"
            assert rows["2011-05-03"]["repo_rate_basis"] == "POLICY_REPO"
            r = rows["2003-07-01"]
            assert r["india_crr_pct"] == "4.50" and "DIFFERS HB2010 crr=4.75" in r["confirmed_by"]
            assert rows["2003-04-29"]["india_bank_rate_pct"] == "6.00" and rows["2003-04-29"]["changed_today"] == "BANK_RATE"
            assert [rows[d]["india_crr_pct"] for d in ("2008-10-10", "2008-10-11", "2008-10-14", "2008-10-15", "2008-10-25",
                                                       "2008-10-31", "2008-11-01", "2008-11-08")] == \
                ["9.00", "7.50", "7.50", "6.50", "6.50", "6.50", "6.00", "5.50"]
            assert [rows[d]["changed_today"] for d in ("2008-10-11", "2008-10-15", "2008-10-25", "2008-11-01")] == \
                ["CRR", "CRR", "NONE", "CRR"]
            assert "crr=PIT" in rows["2008-10-12"]["confirmed_by"] and "PIT crr 7.50" in rows["2008-10-12"]["confirmed_by"]
            assert rows["2008-10-15"]["crr_since"] == "2008-10-15" and rows["2008-10-31"]["crr_since"] == "2008-10-15"
            r = rows["2026-10-07"]
            assert (r["india_rbi_repo_rate_pct"], r["india_bank_rate_pct"], r["changed_today"]) == ("5.50", "5.75", "REPO|BANK_RATE")
            assert r["confirmed_by"] == "repo,bank=RBI_MPC+BUILT_IN; crr,slr=BUILT_IN", r["confirmed_by"]
            assert rows["2026-11-27"]["confirmed_by"] == "repo,bank=RBI_MPC+BUILT_IN+RBI_WSS; crr,slr=BUILT_IN+RBI_WSS", \
                rows["2026-11-27"]["confirmed_by"]
            assert rows["2017-01-02"]["confirmed_by"] == "HB2026+HB2017+BUILT_IN"
            assert all(r["repo_rate_since"] <= r["date"] for r in rows.values())
            # a source with a systematic error is dropped; the values stay right
            bad = {f: dict(v) for f, v in ev.items()}
            bad["crr"] = {d: v + 0.25 for d, v in bad["crr"].items()}
            (folder / "hb2017.html").write_text(_handbook(bad, 7, date(2003, 3, 3), date(2017, 9, 15), 47), encoding="utf-8")
            (folder / f"mpc_{date(2026, 4, 8)}.html").unlink()              # incomplete MPC list -> check only
            again = {r[0]: r for r in run(DEFAULT_START, DEFAULT_END, folder, out, offline=True)}
            assert all(again[d][1:6] == [rows[d][h] for h in HEADER[1:6]] for d in rows)
            assert again["2026-10-07"][-1] == "repo,bank=BUILT_IN+RBI_MPC; crr,slr=BUILT_IN", again["2026-10-07"][-1]
            # nothing readable -> built-in list alone, same values
            empty = folder / "empty"
            empty.mkdir()
            alone = run(DEFAULT_START, DEFAULT_END, empty, out, offline=True)
            assert all(r[1:6] == [rows[r[0]][h] for h in HEADER[1:6]] for r in alone)
            pit = next(r for r in alone if r[0] == "2008-10-12")
            assert alone[0][-1] == "BUILT_IN" and pit[-1].startswith("repo,bank,slr=BUILT_IN; crr=PIT | PIT crr"), pit
            for args, saved in (((DEFAULT_START, KNOWN_THROUGH + timedelta(1)), ANCHORS),
                                ((DEFAULT_START, DEFAULT_END), {**ANCHORS, date(2026, 11, 27): {"repo": 5.25}})):
                ANCHORS = saved
                try:
                    run(*args, empty, out, offline=True)
                    raise AssertionError("bad run accepted")
                except RuntimeError:
                    pass
                finally:
                    ANCHORS = _ANCHORS
        print("\nSELF-TEST PASS: three RBI Handbook layouts (incl. '24-01 -2006' dates), chronology grid with")
        print("spans and bracketed announcement dates, MPC resolutions, WSS weekly check, majority vote with")
        print("known RBI table slips out-voted, faulty source dropped, point-in-time CRR fix (Oct 2008),")
        print("repo basis labels, built-in fallback, anchor and end-date checks, v1 files ignored.")


    _ANCHORS = ANCHORS


    def main():
        ap = argparse.ArgumentParser(description="Dataset 16: daily RBI repo rate, Bank Rate, CRR and SLR, 1990 to 30 Nov 2026")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with RBI pages saved in a browser")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir pages and the built-in list")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, offline=args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 17  India IIP
#     original script: dataset_17_india_iip_complete/17_india_iip_daily.py
# ================================================================================================
@indicator('17', 'India IIP', 'dataset_17_india_iip_complete', 'dataset_17_india_iip_daily/india_iip_daily.csv')
def dataset_17_india_iip_complete(here):
    """Dataset 17 | India industrial production | 1 Jan 1990 to 30 Nov 2026.

    Run with Python 3.9+ on Windows, macOS or Linux. Only the standard library is used.
        python 17_india_iip_daily.py
        python 17_india_iip_daily.py --offline
        python 17_india_iip_daily.py --self-test
        python 17_india_iip_daily.py --no-imf --output-dir OECD_only

    One CSV is written atomically. There are no API keys, source files, log files or
    external packages to install. A rerun replaces the same output. The default
    folder is next to this script. Progress and any source changes go to the console.

    READ THIS BEFORE USING THE CSV
    * Each date is an Indian calendar day, including holidays. Both statistical
      series are MONTHLY. A value is held until the next update. This does not
      measure daily production or increase the number of independent observations.
    * For a start-of-day NAV forecast, keep rows with mospi_preopen_dated == 1
      and use mospi_preopen_yoy_pct. These values come from documents dated strictly
      BEFORE the row date. The first such day is 2010-03-13. The preopen index
      itself has base breaks. Use the base label or the growth measure.
    * mospi_general_iip is the end-of-day general index. mospi_month is its
      production month. mospi_from is a document date only for DATED_RELEASE.
      The dated record contains the latest month's estimate in each publication,
      including the initial March 2017 new-series release. Later revisions of an
      older month never overwrite that earlier estimate. The 2026-11-30 release
      at 16:00 IST covers October. No November output was known by that date.
    * Both MoSPI YoY fields are 100*(index / previous-year index - 1), rounded
      to 6 decimals. Dated estimates use the comparator in that same publication.
      These calculations can differ from an agency's rounded headline. Do not take
      pct_change across base changes. Do not use end-of-day fields for a trade
      before the release or include the current NAV if predicting that NAV.
    * Before the first dated release, historical observations are aligned to the
      end of the second calendar month after production. That is an assumption.
      CSO_1980_RECONSTRUCTED and MOSPI_1993_REVISED are historical research data.
      They are excluded by the dated-row filter. The 1980-81 series is reconstructed
      to its original one-decimal precision from published April 1988-March 1989
      observations and archived YoY changes. Every step must round-trip and all
      annual means are checked. No linear interpolation, zero fill or backward fill.
    * oecd_industry_except_construction_or_imf_revised is a retrospective comparison
      for mospi_month. intl_source discloses OECD or an IMF IFS industrial production
      proxy before April 1994. The IMF series is not an OECD measurement. The base
      of 100 is 2015 for OECD and 2010 for IMF. --no-imf restricts the calendar to
      days with OECD coverage in both international columns. No bases are rescaled.
    * intl_index_lag90d uses the last month ending at least 90 days before the
      row date. This is a timing sensitivity check, not a verified release schedule.
      Both international columns use a later revised snapshot and are unsuitable
      for strict point-in-time tests. The same-month comparison can include OECD
      data published after 30 Nov 2026. The calendar ends on that date.
    * mospi_revised_history is a separate retrospective check for mospi_month
      on its labeled base. It uses the Dec 12 download of the MoSPI monthly API,
      or the reconstruction before April 1998. Do not feed this into a backtest.
      In the dated series the April 2026 estimate was compiled using WPI.
      From the May 2026 release the ministry adopted Output PPI and revised the
      history, including April 2026. Both have base 2022-23. The deflator change
      is identified in mospi_series and mospi_preopen_series for those months.
    * Use a chronological train/test split. Join by ISO date, many NAVs to one
      calendar row. Exclude identifiers, future targets and retrospective fields.

    SOURCES AND REPRODUCIBILITY
    The dated register below links every observation and year-ago comparison to
    MoSPI Statement I or the equivalent CSO/PIB sectoral table. Dates come from
    the documents, not web upload dates. An optional --audit-releases verifies
    each PDF's SHA-256 or parses the PIB table again. It downloads about 200
    documents in memory. The ordinary run downloads the structured sources and
    the final two PIB releases. A frozen extract checked on 2026-12-12 keeps
    the fixed study reproducible when sites are unavailable or revise history.
    Only exact matches to this edition are accepted live. --require-live makes
    a failed or changed ordinary live source fatal. --offline uses the embedded
    numeric extracts without any network access. No program code is downloaded.

    CSO/RBI DBIE 638 and 219, compiled by Measure of India, vintage 2026-10-09,
    CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Growth data transformed
    to index levels here. Source https://measure.thisindianlife.today/data/iip-1980/
    Ministry of Finance, Economic Survey, Table 3.4, printed page 40, PDF p.146.
    RBI Handbook of Statistics on the Indian Economy, Table 27, cross-check.
    MoSPI IIP monthly API https://api.mospi.gov.in/iip and the dated links below.
    OECD (2026), Production, sales, work started and orders, OECD Data Explorer,
    https://data-explorer.oecd.org/ (accessed 2026-12-12). India, monthly,
    PRVM, IX, BTE, N, _Z, _Z, N. Not seasonally or calendar adjusted.
    IMF, International Financial Statistics M.IN.AIP_IX, via DBnomics.
    FRED INDPRINTO01IXOBM is an older OECD snapshot that ends March 2024.
    The April 2023-March 2024 differences are retained as revisions, not averaged.
    """

    import argparse
    import bisect
    import csv
    import hashlib
    import io
    import json
    import math
    import os
    import re
    import sys
    import tempfile
    import time
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from dataclasses import dataclass
    from datetime import date, timedelta
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError
    from urllib.parse import urlparse
    from urllib.request import Request, urlopen

    ROOT = here
    START, END = date(1990, 1, 1), date(2026, 11, 30)
    OUT = ROOT / "dataset_17_india_iip_daily"
    NAME = "india_iip_daily.csv"
    DAY = timedelta(days=1)
    MON = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    FIRST_OECD = "1994-04"
    FIRST_QE = "2010-01"
    LAST_MONTH = "2026-10"
    PRESS = "https://www.mospi.gov.in/"
    MOSPI = "https://api.mospi.gov.in/api/iip/getIIPMonthly"
    OECD = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_INDSERV,/"
            "IND.M.PRVM.IX.BTE.N._Z._Z.N?format=csvfilewithlabels")
    IMF = "https://api.db.nomics.world/v22/series/IMF/IFS/M.IN.AIP_IX?observations=1"
    GROWTH = "https://measure.thisindianlife.today/data/iip-1980.json"
    ANNUAL = "https://measure.thisindianlife.today/data/iip-annual-1980.json"
    RBI = "https://www.rbi.org.in/scripts/PublicationsView.aspx?id=23201"
    SURVEY = ("https://www.indiabudget.gov.in/MissingDocs/CENTRAL%20BUDGET-1991-92July/"
              "CENTRAL%20BUDGET-1992-92.pdf#page=146")
    FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=INDPRINTO01IXOBM"
    SEED = (169.9,173.3,179.1,169.6,169.4,171.6,174.6,181.0,194.5,192.7,186.3,208.8)
    RBI_FY = (180.9,196.4,212.6,213.9,218.9,232.0)  # FY 1988-89 through 1993-94
    WINDOWS = {
        "1993-94": ("1994-04","2011-06"), "2004-05": ("2005-04","2017-03"),
        "2011-12": ("2012-04","2026-03"), "2022-23": ("2023-04","2026-10"),
        "OECD": (FIRST_OECD,LAST_MONTH), "IMF": ("1989-01","1994-03"),
        "GROWTH": ("1989-04","1998-03"), "ANNUAL": ("1988-04","1997-04")
    }


    def require(ok, msg):
        if not ok:
            raise ValueError(msg)


    def shift(month, n):
        y, m = map(int, month.split("-"))
        y, m = divmod(y*12 + m-1 + n, 12)
        return f"{y:04d}-{m+1:02d}"


    def span(first, last, step=1):
        while first <= last:
            yield first
            first = shift(first, step)


    def eom(month):
        return date.fromisoformat(shift(month, 1)+"-01") - DAY


    def monthof(d):
        return d.isoformat()[:7]


    def index_value(v):
        x = float(v)
        require(math.isfinite(x) and 0 < x < 1000, f"Invalid production index {v}")
        return x


    def series_window(key, series):
        a, b = WINDOWS[key]
        keys = list(span(a, b, 12 if key == "ANNUAL" else 1))
        missing = [m for m in keys if m not in series]
        require(not missing, f"{key} missing reference months {missing[:5]}")
        data = {}
        for m in keys:
            x = float(series[m])
            if key == "GROWTH":
                require(math.isfinite(x) and -100 < x < 200, f"Bad growth at {m}")
            else:
                index_value(x)
            data[m] = x
        return data


    def put(d, m, v):
        require(m not in d, f"Duplicate source period {m}")
        d[m] = v


    def download(url, timeout=24, trials=2):
        """HTTPS with normal certificate verification, bounded responses and retry."""
        host = urlparse(url).hostname
        require(url.startswith("https://") and host, "HTTPS source required")
        for attempt in range(trials):
            try:
                req = Request(url, headers={"User-Agent": "Mozilla/5.0 (India IIP research / 17)",
                                           "Accept": "*/*", "Accept-Encoding": "identity"})
                with urlopen(req, timeout=timeout) as res:
                    target = urlparse(res.geturl())
                    require(target.scheme == "https" and
                            target.hostname.removeprefix("www.") == host.removeprefix("www."),
                            "Unexpected redirect")
                    blob = res.read(12_000_001)
                    require(30 < len(blob) <= 12_000_000, "Unexpected response length")
                    return blob
            except (OSError, HTTPError) as exc:
                if attempt + 1 == trials or getattr(exc, "code", None) in (400,401,403,404):
                    raise
                time.sleep(1.5 * (attempt+1))


    def read_oecd():
        result = {}
        expected = dict(REF_AREA="IND", FREQ="M", MEASURE="PRVM", UNIT_MEASURE="IX",
                        ACTIVITY="BTE", ADJUSTMENT="N", TRANSFORMATION="_Z",
                        TIME_HORIZ="_Z", METHODOLOGY="N", BASE_PER="2015", UNIT_MULT="0")
        for row in csv.DictReader(io.StringIO(download(OECD).decode("utf-8-sig"))):
            require(all(row.get(k)==v for k,v in expected.items()), "Wrong OECD series or base")
            m = row["TIME_PERIOD"]
            if FIRST_OECD <= m <= LAST_MONTH:
                require(row["OBS_STATUS"] in {"A","B","P"}, "Unusable OECD observation "+m)
                put(result, m, index_value(row["OBS_VALUE"]))
        return series_window("OECD", result)


    def read_mospi(base):
        out = {}
        for page in range(1, 41):
            url = f"{MOSPI}?base_year={base}&type=General&Format=JSON&limit=200&page={page}"
            body = json.loads(download(url))
            meta = body["meta_data"]
            require(body["statusCode"] and int(meta["page"])==page, "MoSPI pagination failed")
            for r in body["data"]:
                require(r["base_year"] == base and r["type"] == r["category"] == "General"
                        and not r.get("sub_category"), "MoSPI series identity mismatch")
                m = f'{int(r["year"]):04d}-{MON.index(r["month"][:3].lower())+1:02d}'
                if WINDOWS[base][0] <= m <= WINDOWS[base][1]:
                    put(out, m, index_value(r["index"]))
            if page >= int(meta["totalPages"]):
                break
        else:
            raise ValueError("Too many MoSPI pages")
        return series_window(base, out)


    def read_imf():
        doc = json.loads(download(IMF))["series"]["docs"][0]
        require(doc["provider_code"]=="IMF" and doc["dataset_code"]=="IFS" and
                doc["series_code"]=="M.IN.AIP_IX" and doc["@frequency"]=="monthly",
                "Wrong IMF IFS series")
        require(len(doc["period"])==len(doc["value"]), "Truncated IFS data")
        data = {}
        for m,v in zip(doc["period"],doc["value"]):
            if m <= "2010-12":
                put(data,m,v)
        check = [index_value(data[m]) for m in span("2010-01","2010-12")]
        require(abs(sum(check)/12-100)<0.001, "Unexpected IMF base")
        return series_window("IMF",data)


    def read_old(key):
        annual = key == "ANNUAL"
        obj = json.loads(download(ANNUAL if annual else GROWTH))
        meta = obj["meta"]
        require(meta["base"]=="1980-81=100" and meta["mock"] is False and meta["geo"]=="IND"
                and meta["frequency"] == ("annual" if annual else "monthly"),
                "Wrong historical series")
        values = obj["series"]["general_index" if annual else "general"]["data"]
        require(len(values) == len(obj["dates"]), "Truncated historical series")
        pairs = {}
        for d, x in zip(obj["dates"], values):
            put(pairs, monthof(date.fromisoformat(d)), x)
        return series_window(key,pairs)


    def read_rbi():
        import html
        txt = html.unescape(download(RBI).decode("utf-8", "ignore"))
        txt = " ".join(re.sub("<[^>]+>", " ", txt).split())
        fragment = txt.split("1980-81 = 100",1)[1].split("1993-94 = 100",1)[0]
        for year, avg in enumerate(RBI_FY,1988):
            fy = f"{year}-{(year+1)%100:02d}"
            match = re.search(fy + r"\s+(?:[\d.]+\s+){3}([\d.]+)",fragment)
            require(match and float(match[1])==avg, "RBI FY check failed "+fy)
        return "6 published fiscal averages matched"


    def read_fred(oecd):
        x = {}
        for r in csv.DictReader(io.StringIO(download(FRED).decode("utf-8-sig"))):
            m = r["observation_date"][:7]
            if FIRST_OECD <= m <= "2024-03":
                put(x,m,index_value(r["INDPRINTO01IXOBM"]))
        require(len(x)==360, "Incomplete FRED cross-check")
        diffs = [m for m,v in x.items() if abs(oecd[m]-v)>0.00001]
        require(not any(m < "2023-04" for m in diffs), "Unexplained earlier OECD/FRED difference")
        return f"{360-len(diffs)}/360 match, {len(diffs)} vintage differences"


    class PIBTable(HTMLParser):
        """Read only visible table cells and the posting date, without browser libraries."""
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.rows, self.words, self.row, self.cell = [], [], [], None
            self.skip = 0

        def handle_starttag(self, tag, attrs):
            if tag in ("script","style"):
                self.skip += 1
            elif tag=="tr":
                self.row = []
            elif tag in ("td","th"):
                self.cell = []

        def handle_data(self, s):
            if self.skip:
                return
            self.words.append(s)
            if self.cell is not None:
                self.cell.append(s)

        def handle_endtag(self, tag):
            if tag in ("style","script"):
                self.skip = max(0,self.skip-1)
            elif tag in ("td","th") and self.cell is not None:
                field = " ".join("".join(self.cell).split())
                if field:
                    self.row.append(field)
                self.cell = None
            elif tag=="tr" and self.row:
                self.rows.append(self.row)
                self.row = []


    @dataclass(frozen=True)
    class Observation:
        month: str
        effective: date
        level: float
        prior: float
        base: str
        status: str
        source: str
        digest: str = ""

        @property
        def yoy(self):
            return f"{100*(self.level/self.prior-1):.6f}"

        @property
        def method(self):
            if self.base != "2022-23":
                return "IIP_" + self.base
            return "IIP_2022-23_WPI" if self.month == "2026-04" else "IIP_2022-23_PPI"

        @property
        def url(self):
            if not self.source.startswith("PIB/"):
                return PRESS + self.source
            key = self.source.split("/")[1]
            if len(key)==6:
                return f"https://www.pib.gov.in/newsite/PrintRelease.aspx?lang=2&reg=48&relid={key}"
            if key in ("2329475","2343772"):
                lang = "2" if key=="2329475" else "1"
                return f"https://www.pib.gov.in/PressReleasePage.aspx?PRID={key}&lang={lang}&reg=48"
            return f"https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID={key}&lang=1&reg=3"


    def check_document(record, blob):
        if record.digest != "-":
            require(blob.startswith(b"%PDF") and hashlib.sha256(blob).hexdigest()==record.digest,
                    f"PDF changed for {record.month}, check {record.url}")
            return record
        p = PIBTable()
        p.feed(blob.decode("utf-8-sig",errors="replace"))
        text = " ".join(" ".join(p.words).split()).lower().replace("–","-")
        posted = re.search(r"(?:posted on:\s*)?(\d{1,2})[ -]([a-z]{3})[a-z]*[ -](20\d\d)\s+\d{1,2}:\d\d", text)
        require(posted and date(int(posted[3]),MON.index(posted[2])+1,int(posted[1]))==record.effective,
                f"PIB date mismatch for {record.month}")
        require("industrial production" in text and record.base in text, "Wrong PIB release")
        name = MON[int(record.month[-2:])-1]
        for i,row in enumerate(p.rows):
            if len(row)<7 or not row[0].lower().startswith(name) or "*" not in row[0]:
                continue
            header = " ".join(" ".join(r) for r in p.rows[max(0,i-23):i]).lower()
            if not all(k in header for k in ("general","mining","manufacturing")):
                continue
            if float(row[-1]) == record.level and float(row[-2]) == record.prior:
                return Observation(record.month,record.effective,index_value(row[-1]),index_value(row[-2]),
                                   record.base,record.status,record.source,record.digest)
        raise ValueError(f"General IIP pair changed or absent in {record.url}")


    def verify_document(record):
        return check_document(record,download(record.url,timeout=40))


    def parse_snapshot():
        require(hashlib.sha256(EXTRACT.encode("ascii")).hexdigest()==EXTRACT_HASH,
                "Embedded source observations have been modified")
        groups = {}
        for line in EXTRACT.splitlines():
            if not line.strip():
                continue
            key, start, *nums = line.split()
            d = groups.setdefault(key,{})
            for i, n in enumerate(nums):
                put(d,shift(start,i*(12 if key=="ANNUAL" else 1)),float(n))
        require(set(groups)==set(WINDOWS), "Incomplete source snapshot")
        groups = {key:series_window(key, data) for key,data in groups.items()}
        require(hashlib.sha256(REGISTER.encode("ascii")).hexdigest()==REGISTER_HASH,
                "Dated source register has been modified")
        events = {}
        for line in REGISTER.strip().splitlines():
            m, stamp, base, now, then, link, digest = line.split()
            when = date.fromisoformat(stamp)
            record = Observation(m,when,index_value(now),index_value(then),base,"DATED_RELEASE",link,digest)
            require(20 <= (when-eom(m)).days <= 50, "Check publication lag "+m)
            require(base == ("1993-94" if m<"2011-04" else "2004-05" if m<"2017-03"
                             else "2011-12" if m<"2026-04" else "2022-23"),"Wrong base "+m)
            require((digest=="-" and re.fullmatch(r"PIB/\d{6,7}",link)) or
                    (re.fullmatch(r"[a-f0-9]{64}",digest) and link.endswith(".pdf")),
                    "Missing release reference "+m)
            put(events,m,record)
        require(list(events)==list(span(FIRST_QE,LAST_MONTH)) and len(events)==202,
                "Missing, duplicated or out-of-sequence release")
        return groups,events


    def live_sources(data,events,required=False,skip_imf=False):
        """Re-pull published numbers. Never mix a new revision silently into this study."""
        jobs = {
            "OECD": read_oecd, "GROWTH": lambda:read_old("GROWTH"),
            "ANNUAL": lambda:read_old("ANNUAL"), "RBI":read_rbi,
            "FRED": lambda:read_fred(data["OECD"]),
        }
        if not skip_imf:
            jobs["IMF"] = read_imf
        for key in ("1993-94","2004-05","2011-12","2022-23"):
            jobs[key] = lambda k=key:read_mospi(k)
        for m in ("2026-09","2026-10"):
            jobs[m] = lambda t=m:verify_document(events[t])
        errors = []
        print("Checking online sources for the fixed study period...",flush=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            pending = {pool.submit(fn):key for key,fn in jobs.items()}
            for task in as_completed(pending):
                key = pending[task]
                try:
                    value = task.result()
                    if key in data:
                        changes = [m for m,x in data[key].items() if value[m]!=x]
                        require(not changes, f"{len(changes)} revisions including {changes[:3]}")
                        data[key] = value
                        message = f"{len(value)} observations match"
                    elif key in events:
                        events[key] = value
                        message = f"PIB date and same-base levels matched ({value.level})"
                    else:
                        message = value
                    print("  OK",key,message,flush=True)
                except Exception as exc:
                    errors.append(key)
                    print("  WARNING",key,str(exc)[:230],flush=True)
        if errors:
            require(not required,"Required live checks failed for "+", ".join(errors))
            print("Using the pinned edition for unavailable or changed inputs."
                  " Failed independent checks were skipped.",flush=True)
        return errors


    def audit_archive(events):
        print("Checking each dated source. This can take several minutes.",flush=True)
        errors = []
        def audit_one(item):
            try:
                verify_document(item)
                return None
            except Exception as exc:
                return f"{item.month} {item.url} {str(exc)[:100]}"
            finally:
                time.sleep(0.5)
        with ThreadPoolExecutor(max_workers=2) as pool:
            for n,result in enumerate(pool.map(audit_one,events.values()),1):
                if result:
                    errors.append(result)
                    print("Archive check failed",result,flush=True)
                if n%20==0:
                    print(n,"documents checked",flush=True)
        require(not errors, f"{len(errors)} documents could not be matched")
        print("All 202 source documents matched.")


    def early_history(data):
        # The starting levels are the General column of Table 3.4, FY 1988-89.
        # At this scale a two-decimal YoY interval admits at most one 0.1-point value.
        old = dict(zip(span("1988-04","1989-03"), SEED))
        for m,change in sorted(data["GROWTH"].items()):
            prior = old[shift(m,-12)]
            estimate = prior*(1+change/100)
            low, high = estimate-prior*0.00005, estimate+prior*0.00005
            a,b = math.ceil(10*low-1e-8),math.floor(10*high+1e-8)
            require(a==b, "Historical change does not identify a unique tenth for "+m)
            v = a/10
            require(abs(100*(v/prior-1)-change)<=0.00500001,"Growth check "+m)
            old[m] = index_value(v)
        for i,(start,annual) in enumerate(sorted(data["ANNUAL"].items())):
            fy_mean = sum(old[shift(start,j)] for j in range(12))/12
            require(abs(fy_mean-annual)<=0.00500001,"Annual cross-check "+start)
            if i < len(RBI_FY):
                require(abs(fy_mean-RBI_FY[i])<=0.050001,"RBI cross-check "+start)
        return old


    def domestic(data,events):
        old = early_history(data)
        rows = []
        for month in span("1989-09","2009-12"):
            if month < "1998-04":
                series,base = old,"1980-81"
                status,ref = "CSO_1980_RECONSTRUCTED","CSO_RBI_638"
            else:
                series,base = data["1993-94"],"1993-94"
                status,ref = "MOSPI_1993_REVISED","MOSPI_API"
            rows.append(Observation(month,eom(shift(month,2)),series[month],
                                    series[shift(month,-12)],base,status,ref))
        rows.extend(events.values())
        for left,right in zip(rows,rows[1:]):
            require(shift(left.month,1)==right.month and left.effective<right.effective,
                    "Missing or nonchronological update near "+right.month)
            require((right.effective-left.effective).days<=50,"Stale domestic observation")
        require(rows[0].effective<START and rows[-1].effective==END, "Calendar endpoints")
        return rows


    def international(data,m):
        if m < FIRST_OECD:
            return data["IMF"][m],"IMF_IFS_IIP_PROXY_2010"
        return data["OECD"][m],"OECD_BTE_NSA_2015"


    def lagged_month(d):
        cutoff = d-timedelta(days=90)
        m = monthof(cutoff)
        return m if eom(m)==cutoff else shift(m,-1)


    FIELDS = (
        "date","mospi_preopen_iip","mospi_preopen_yoy_pct","mospi_preopen_dated",
        "mospi_preopen_month","mospi_preopen_base","mospi_preopen_age_days",
        "mospi_general_iip","mospi_yoy_pct","mospi_month","mospi_base",
        "mospi_from","mospi_status","mospi_update_today","mospi_source",
        "oecd_industry_except_construction_or_imf_revised","intl_source",
        "intl_index_lag90d","intl_month_lag90d","intl_source_lag90d","intl_vintage",
        "mospi_revised_history","mospi_series","mospi_preopen_series"
    )


    def daily(data,events,no_imf=False):
        obs = domestic(data,events)
        dates = [o.effective for o in obs]
        output = []
        d = START
        while d<=END:
            i = bisect.bisect_right(dates,d)-1
            now = obs[i]
            prev = obs[bisect.bisect_left(dates,d)-1]
            require(prev.effective < d and now.effective <= d, "Future release used")
            lag = lagged_month(d)
            if no_imf and min(now.month,lag) < FIRST_OECD:
                d += DAY
                continue
            x,xkey = international(data,now.month)
            y,ykey = international(data,lag)
            age = (d-prev.effective).days
            require(1<=age<=50 and 90<=(d-eom(lag)).days<=120, "Unexpected age "+str(d))
            source = now.source if now.status!="DATED_RELEASE" or now.source.startswith("PIB/") else "MOSPI_"+now.month
            revised = now.level if now.base=="1980-81" else data[now.base][now.month]
            row = (d,prev.level,prev.yoy,int(prev.status=="DATED_RELEASE"),
                   prev.month,prev.base,age,now.level,now.yoy,now.month,now.base,
                   now.effective,now.status,int(now.effective==d),source,x,xkey,
                   y,lag,ykey,"REVISED_NOT_POINT_IN_TIME",revised,now.method,prev.method)
            output.append(tuple(map(str,row)))
            d += DAY
        return output


    def validate(rows,no_imf):
        """Reject calendar, numeric, publication and timing failures before replacement."""
        start = date(1994,7,29) if no_imf else START
        require(len(rows)==(END-start).days+1,"Unexpected calendar length")
        prior = None
        dated_updates = set()
        for n,row in enumerate(rows):
            expected = start + timedelta(days=n)
            require(len(row)==len(FIELDS) and row[0]==expected.isoformat(), "Calendar gap or duplicate")
            require(all(cell.strip().lower() not in {"","na","n/a","null","nan","none","inf","-inf","."}
                        for cell in row), f"Blank or placeholder at {expected}")
            if no_imf:
                require("IMF" not in row[16]+row[19],"IMF proxy in restricted run")
            for k in (1,7,15,17,21):
                index_value(row[k])
            for k in (2,8):
                require(math.isfinite(float(row[k])),"Nonfinite growth")
            require(row[3] in ("0","1") and row[13] in ("0","1"),"Invalid flag")
            when = date.fromisoformat(row[11])
            require(eom(row[9])<when<=expected and row[13]==str(int(when==expected)),
                    "Incorrect effective date")
            require(row[18]==lagged_month(expected),"International lag failure")
            require((row[9]<FIRST_OECD) == row[16].startswith("IMF"), "Wrong comparison series")
            require((row[18]<FIRST_OECD) == row[19].startswith("IMF"), "Wrong lagged series")
            if row[13]=="1" and row[12]=="DATED_RELEASE":
                dated_updates.add(row[9])
            if prior is not None:
                require(row[1:3]==prior[7:9] and row[4:6]==prior[9:11] and row[23]==prior[22],
                        "Pre-open value differs from yesterday's end-of-day information")
                require(int(row[3])==int(prior[12]=="DATED_RELEASE"),"Dated flag error")
                require(int(row[6])==(expected-date.fromisoformat(prior[11])).days,"Age mismatch")
                if row[13]=="0":
                    require(row[7:13]==prior[7:13],"Value changed without an update")
                else:
                    require(row[9]==shift(prior[9],1),"Lost release month")
            prior = row
        require(dated_updates==set(span(FIRST_QE,LAST_MONTH)),"Incomplete dated observations")
        require(rows[-1][1]=="124.3" and rows[-1][7]=="126.3" and rows[-1][9]=="2026-10",
                "Failed final publication check")


    def write_once(folder,rows,no_imf):
        folder.mkdir(parents=True,exist_ok=True)
        dest = folder / NAME
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w",dir=folder,delete=False,suffix=".tmp",
                                             encoding="utf-8",newline="") as f:
                temp = Path(f.name)
                out = csv.writer(f,lineterminator="\n")
                out.writerow(FIELDS)
                out.writerows(rows)
                f.flush()
                os.fsync(f.fileno())
            with temp.open(encoding="utf-8",newline="") as f:
                reader = csv.reader(f)
                require(tuple(next(reader))==FIELDS,"CSV headers changed")
                readback = [tuple(r) for r in reader]
            require(rows==readback,"CSV round-trip failed")
            validate(readback,no_imf)
            os.replace(temp,dest)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return dest


    def tests():
        d,events = parse_snapshot()
        full = daily(d,events)
        validate(full,False)
        by_date = {r[0]:r for r in full}
        require(len(full)==len(by_date)==13483,"Wrong row count")
        require("2000-02-29" in by_date and "2024-02-29" in by_date,"Leap day missing")
        require(by_date["2010-03-12"][3]=="0" and by_date["2010-03-13"][3]=="1",
                "First dated release was applied too early")
        require(by_date["2017-05-12"][5]=="2004-05" and by_date["2017-05-12"][10]=="2011-12",
                "2017 base transition")
        require(by_date["2026-06-01"][5]=="2011-12" and by_date["2026-06-01"][10]=="2022-23",
                "2026 base transition")
        require(by_date["2026-10-28"][1:2]==("123.3",) and by_date["2026-10-29"][1]=="124.3",
                "First estimates replaced by revisions")
        require(by_date["2026-06-29"][23]=="IIP_2022-23_WPI" and
                by_date["2026-06-29"][22]=="IIP_2022-23_PPI", "Deflator timing")
        require(by_date["2026-10-29"][21]=="123.8","Revised level not preserved")
        require(by_date["2026-11-30"][8]=="13.172043","Same-base growth calculation")
        exact = daily(d,events,True)
        validate(exact,True)
        require(all(row[16].startswith("OECD") and row[19].startswith("OECD") for row in exact),
                "Unexpected proxy")
        for error in ("gap","duplicate","blank","lookahead"):
            copy = full.copy()
            if error=="gap":
                copy.pop(222)
            elif error=="duplicate":
                copy[333] = copy[332]
            else:
                tmp = list(copy[-1])
                if error=="blank":
                    tmp[7] = ""
                else:
                    tmp[1] = tmp[7]
                copy[-1] = tuple(tmp)
            try:
                validate(copy,False)
            except ValueError:
                continue
            raise ValueError("Validation should have failed for "+error)
        print("PASS | 13,483 days | 202 dated releases | base and timing checks | bad input rejected")


    def main():
        p = argparse.ArgumentParser(description="Dataset 17. India IIP daily calendar, 1990-2026.")
        p.add_argument("--output-dir","--out",type=Path,default=OUT,help="Folder receiving india_iip_daily.csv")
        group = p.add_mutually_exclusive_group()
        group.add_argument("--offline", action="store_true",help="Use verified embedded sources")
        group.add_argument("--require-live",action="store_true",help="Stop if a regular live check fails")
        p.add_argument("--no-imf",action="store_true",help="Only OECD in both international fields, from 1994-07-29")
        p.add_argument("--self-test",action="store_true",help="Run offline validation tests and exit without writing")
        p.add_argument("--audit-releases",action="store_true",help="Also recheck all 202 source documents online")
        opt = p.parse_args()
        if opt.offline and opt.audit_releases:
            p.error("--audit-releases needs internet access")
        try:
            if opt.self_test:
                tests()
                return
            data,events = parse_snapshot()
            if opt.offline:
                print("Offline reproduction from verified source extracts, checked 2026-12-12.")
            else:
                live_sources(data,events,opt.require_live,opt.no_imf)
            if opt.audit_releases:
                audit_archive(events)
            rows = daily(data,events,opt.no_imf)
            validate(rows,opt.no_imf)
            path = write_once(opt.output_dir.expanduser().resolve(),rows,opt.no_imf)
            print(f"PASS | {rows[0][0]} to {rows[-1][0]} | {len(rows):,} dates, {len(FIELDS)} columns")
            print("No blank cells, duplicate dates or calendar gaps. 202 dated publications.")
            print("Monthly data held across days. International values are revised.")
            if not opt.no_imf:
                print("Before OECD coverage, the international source field identifies IMF proxy values.")
            print("For backtests, filter mospi_preopen_dated == 1 and use mospi_preopen_yoy_pct.")
            print("30 Nov 2026 | pre-open 124.3 (Sep) | end of day 126.3 (Oct)")
            print("CSV",path)
        except (ValueError,OSError,KeyError,csv.Error) as exc:
            p.exit(1,f"Dataset 17 stopped. {exc}\n")


    # Source key, first reference month, consecutive values (ANNUAL step = 12 months).
    EXTRACT_HASH = "352b6feb4b632587be6709703ea5dc09512bf3e1a58eb035a8ba7016ed7aa188"
    EXTRACT = """
1993-94 1994-04 99.9 101.4 101.6 103.4 103.8 103.6 104.9 109.6 118.2 120.6 115.2 127.0
1993-94 1995-04 115.3 114.9 113.0 116.6 116.7 120.0 116.9 123.1 132.5 135.1 131.8 144.2
1993-94 1996-04 128.4 129.8 124.3 125.0 126.9 124.7 127.1 125.8 137.6 137.1 134.8 148.5
1993-94 1997-04 133.8 134.8 132.4 135.2 133.7 135.4 136.0 139.1 147.4 148.0 144.3 154.2
1993-94 1998-04 140.4 140.6 139.6 140.3 140.0 139.7 136.0 146.4 153.7 155.6 149.4 161.2
1993-94 1999-04 147.0 151.0 146.3 149.0 150.2 149.9 147.4 152.0 166.1 163.2 161.6 174.5
1993-94 2000-04 156.5 160.0 154.9 156.4 157.5 158.6 157.2 163.1 171.9 170.5 166.3 178.5
1993-94 2001-04 160.4 162.5 159.0 160.4 162.2 161.7 162.2 167.0 177.1 176.9 170.3 184.2
1993-94 2002-04 167.0 169.2 166.2 171.8 172.2 171.8 173.6 173.9 188.0 188.8 182.2 195.0
1993-94 2003-04 174.0 180.0 177.3 183.1 182.1 184.7 184.4 188.2 202.0 203.9 197.3 210.7
1993-94 2004-04 194.3 197.5 196.0 204.6 203.9 208.7 209.7 209.1 226.9 225.2 216.1 241.5
1993-94 2005-04 210.3 220.0 219.7 213.9 219.2 223.5 229.8 221.0 238.7 244.0 233.4 261.0
1993-94 2006-04 230.2 243.6 240.5 241.4 241.8 250.9 242.0 256.2 272.9 274.7 261.2 304.2
1993-94 2007-04 258.3 272.0 262.1 262.5 268.4 269.4 270.9 268.2 293.7 291.7 287.0 320.7
1993-94 2008-04 273.2 283.9 280.0 280.6 273.4 288.3 271.8 278.0 295.2 297.3 287.6 323.5
1993-94 2009-04 277.7 288.7 304.1 300.9 302.1 312.0 299.3 309.5 348.2 347.2 331.1 373.8
1993-94 2010-04 323.9 323.9 325.9 346.3 324.3 327.3 335.4 320.7 357.2 361.2 343.2 402.8
1993-94 2011-04 338.1 335.0 340.0
2004-05 2005-04 99.1 103.1 104.0 102.4 104.1 104.4 107.3 104.6 116.8 118.5 112.4 126.7
2004-05 2006-04 108.8 114.8 114.2 117.6 114.3 118.2 117.7 125.5 132.8 134.9 127.8 144.9
2004-05 2007-04 128.2 136.9 136.7 136.6 134.6 134.0 140.7 137.9 150.7 152.5 149.3 161.9
2004-05 2008-04 142.3 146.7 148.4 144.3 141.9 148.6 146.2 139.7 148.3 144.4 138.5 153.5
2004-05 2009-04 139.6 144.3 145.7 146.7 149.4 151.0 149.6 148.5 162.4 163.6 157.5 176.5
2004-05 2010-04 157.8 156.5 156.6 161.3 156.1 160.3 166.6 158.0 175.6 175.9 168.0 193.1
2004-05 2011-04 166.2 166.2 171.4 167.2 161.4 164.3 158.3 167.5 180.3 177.6 175.2 187.6
2004-05 2012-04 164.1 170.3 168.0 167.1 164.7 163.1 171.6 165.8 179.3 182.0 176.2 194.2
2004-05 2013-04 166.5 166.0 164.9 171.4 165.4 167.5 169.6 163.6 179.5 184.0 172.7 193.3
2004-05 2014-04 172.7 175.3 172.0 173.0 166.2 171.8 165.1 172.1 185.9 189.2 181.0 198.1
2004-05 2015-04 177.9 179.7 179.3 180.5 176.6 178.2 181.4 166.3 184.2 186.2 184.5 198.7
2004-05 2016-04 175.5 182.0 183.2 175.9 175.3 179.5 178.0 175.6 184.0 192.5 182.3 205.3
2011-12 2012-04 99.3 105.0 102.3 101.5 99.9 99.0 103.7 98.3 107.1 107.2 101.4 115.2
2011-12 2013-04 102.6 106.0 101.3 104.7 104.3 105.7 105.7 101.9 110.9 112.3 106.7 118.5
2011-12 2014-04 106.6 111.0 109.7 110.4 108.0 110.2 106.0 109.4 115.3 114.3 109.9 121.3
2011-12 2015-04 107.3 113.0 110.8 111.8 112.0 112.6 115.5 110.3 118.9 118.9 117.8 127.6
2011-12 2016-04 113.7 121.3 119.7 116.8 116.5 118.2 120.3 115.9 121.7 123.1 119.2 133.2
2011-12 2017-04 117.3 124.8 119.3 118.0 122.1 123.1 122.5 125.8 130.6 132.3 127.4 140.3
2011-12 2018-04 122.6 129.6 127.7 125.7 128.0 128.8 132.8 126.1 133.9 134.4 127.6 144.1
2011-12 2019-04 126.5 135.4 129.3 131.8 126.2 122.9 124.0 128.8 134.5 137.4 134.2 117.2
2011-12 2020-04 54.0 90.2 107.9 117.9 117.2 124.1 129.6 126.7 137.4 136.6 129.9 145.6
2011-12 2021-04 126.1 115.1 122.8 131.5 132.4 129.5 135.0 128.0 138.8 139.3 131.4 148.8
2011-12 2022-04 134.5 137.8 138.3 134.4 131.5 133.8 129.5 137.7 145.9 147.4 139.3 151.7
2011-12 2023-04 140.7 145.6 143.9 142.7 145.8 142.3 144.9 141.1 152.3 153.6 147.1 160.0
2011-12 2024-04 148.0 154.7 151.0 149.8 145.8 146.9 150.3 148.1 158.0 161.6 151.1 166.3
2011-12 2025-04 151.8 157.6 153.3 156.2 151.7 153.7 151.1 158.7 170.7 169.9 158.8 173.2
2022-23 2023-04 100.4 105.2 104.6 103.0 106.9 104.9 106.6 101.1 109.0 111.1 109.7 119.0
2022-23 2024-04 107.5 112.9 112.2 111.0 109.1 109.8 112.6 107.1 115.7 118.1 112.9 125.9
2022-23 2025-04 112.7 116.7 114.7 117.0 114.2 116.5 111.6 114.6 123.5 123.0 117.9 129.7
2022-23 2026-04 118.2 122.5 124.8 125.6 123.1 123.8 126.3
OECD 1994-04 26.5833 26.98244 27.03567 27.51464 27.62108 27.56786 27.91379 29.16446 31.45291 32.09155 30.65461 33.79458
OECD 1995-04 30.68122 30.57478 30.06919 31.02715 31.05376 31.93189 31.10698 32.75679 35.25813 35.94998 35.07186 38.37148
OECD 1996-04 34.16712 34.53966 33.07611 33.26238 33.76797 33.18255 33.82119 33.47526 36.61523 36.48218 35.87015 39.51571
OECD 1997-04 35.60405 35.87015 35.23151 35.97659 35.57745 36.02981 36.18947 37.01438 39.223 39.38266 38.39809 41.03247
OECD 1998-04 37.36031 37.41353 37.14743 37.3337 37.25387 37.17404 36.18947 38.9569 40.89943 41.40501 39.7552 42.89517
OECD 1999-04 39.11656 40.18096 38.93029 39.64876 39.96808 39.88825 39.223 40.44706 44.19905 43.42737 43.00161 46.43428
OECD 2000-04 41.6445 42.57585 41.21875 41.61789 41.9106 42.20331 41.83077 43.40076 45.74243 45.36989 44.25227 47.49868
OECD 2001-04 42.68229 43.2411 42.30975 42.68229 43.16127 43.02822 43.16127 44.43854 47.12614 47.07293 45.31667 49.01545
OECD 2002-04 44.43854 45.02396 44.22566 45.71582 45.82226 45.71582 46.1948 46.27463 50.02662 50.2395 48.48325 51.88932
OECD 2003-04 46.30124 47.89783 47.17936 48.72274 48.45664 49.14849 49.06867 50.07984 53.75201 54.2576 52.50134 56.06707
OECD 2004-04 51.70305 52.55457 52.15541 54.44387 54.2576 55.53487 55.80097 55.64132 60.37788 59.92551 57.50401 64.26292
OECD 2005-04 53.68142 55.85191 56.32683 55.50108 56.39928 56.56746 58.14753 56.68977 63.29001 64.18246 60.90966 68.65187
OECD 2006-04 58.96687 62.21096 61.87785 63.71545 61.90652 64.02586 63.756 68.01309 71.93166 73.06223 69.24718 78.48947
OECD 2007-04 69.45705 74.14703 74.08315 74.03172 72.92319 72.58873 76.2397 74.72427 81.66302 82.63197 80.89804 87.70547
OECD 2008-04 77.11105 79.50329 80.38668 78.17728 76.85969 80.50095 79.19267 75.66051 80.337 78.21695 75.03934 83.18135
OECD 2009-04 75.62705 78.16357 78.95962 79.4892 80.95381 81.81334 81.07603 80.4532 87.97274 88.6452 85.34003 95.60988
OECD 2010-04 85.51773 84.81184 84.81767 87.38878 84.57153 86.847 90.2602 85.60091 95.13621 95.29874 91.01869 104.6173
OECD 2011-04 90.0435 90.0435 92.86074 90.58527 87.44296 89.01411 85.76344 90.7478 97.68256 96.21976 94.91949 101.6375
OECD 2012-04 87.76608 92.80401 90.41762 89.71054 88.29639 87.50092 91.65501 86.88223 94.66009 94.74847 89.62215 101.8193
OECD 2013-04 90.68277 93.68785 89.53377 92.53885 92.18531 93.4227 93.4227 90.06408 98.01871 99.2561 94.30655 104.736
OECD 2014-04 94.21816 98.10709 96.95809 97.57678 95.45555 97.40002 93.68785 96.69294 101.9076 101.0238 97.13486 107.2107
OECD 2015-04 94.83685 99.87479 97.93032 98.81417 98.99094 99.52125 102.0844 97.4884 105.0895 105.0895 104.1173 112.779
OECD 2016-04 100.4935 107.2107 105.7966 103.2334 102.9683 104.4708 106.3269 102.438 107.5643 108.8017 105.3546 117.7285
OECD 2017-04 103.6753 110.3042 105.443 104.294 107.9178 108.8017 108.2713 111.188 115.4305 116.9331 112.6022 124.0038
OECD 2018-04 108.3597 114.5467 112.8673 111.0997 113.1325 113.8396 117.375 111.4532 118.3472 118.7891 112.779 127.3624
OECD 2019-04 111.8067 119.673 114.2815 116.4911 111.5416 108.6249 109.5971 113.8396 118.8775 121.4407 118.6124 103.587
OECD 2020-04 47.72778 79.72306 95.36716 104.2056 103.587 109.6855 114.5467 111.9835 121.4407 120.7336 114.8118 128.6882
OECD 2021-04 111.4532 101.7309 108.5365 116.226 117.0214 114.4583 119.3194 113.1325 122.6781 123.12 116.1376 131.5165
OECD 2022-04 118.8775 121.7942 122.2361 118.7891 116.226 118.2588 114.4583 121.7058 128.9534 130.2791 123.12 134.0797
OECD 2023-04 122.0247 127.8586 127.1293 125.1847 129.9247 127.4939 129.5601 122.8755 132.477 135.0293 133.3278 144.6309
OECD 2024-04 130.6539 137.217 136.3663 134.9078 132.5986 133.4493 136.8524 130.1678 140.6201 143.537 137.217 153.017
OECD 2025-04 136.974 141.8355 139.4047 142.2001 138.797 141.5924 135.637 139.2832 150.1001 149.4924 143.2939 157.6355
OECD 2026-04 143.6586 148.8847 151.6801 152.6524 149.614 150.4647 153.5032
IMF 1989-01 32.5195395257196 31.4683343898517 35.3679663454907 30.094985744605 29.7897971567723 30.7392727633627 30.2645349600675 30.6884079987239 30.9427318219178 31.3666048605742 32.9773224074685 35.7409746195083
IMF 1990-01 36.5039460890899 35.0288679145656 43.2859147075924 33.4181503676712 34.2319866018915 34.6728145620942 34.0793923079752 33.9437529356051 33.7742037201426 33.2655560737549 34.2319866018915 37.6738356757815
IMF 1991-01 38.1994382437155 37.7586102835128 46.7955834676674 33.6894291124113 33.5537897400413 33.4520602107637 34.6389047190017 33.4351052892174 34.1133021510677 33.6385643477725 34.0793923079752 37.6060159895965
IMF 1992-01 39.7253811828786 39.1319589287596 45.4730995870595 35.3679663454907 34.7745440913717 34.4863104250854 33.9267980140589 34.3845808958078 36.2326673443498 35.4018761885832 36.1478927366185 38.2842128514468
IMF 1993-01 38.0468439497992 37.6568807542353 43.9302017263501 35.0966876007506 36.1478927366185 35.4018761885832 35.9613885996096 36.5039460890898 37.0125937354775 36.5209010106361 37.6738356757815 41.8617012977069
IMF 1994-01 41.6921520822443 40.2679386723587 45.1340011561343
GROWTH 1989-04 4.47 1.38 1.28 5.25 7.02 6.88 6.53 9.72 8.95 12.4 11.43 23.8
GROWTH 1990-04 10.99 14.63 12.02 12.94 10.7 7.85 5.48 2.82 5.99 4.76 6.7 6.92
GROWTH 1991-04 -0.2 -2.28 -2.76 2.28 -1.15 1.72 2.65 -0.44 -0.04 4.76 5.01 -2.24
GROWTH 1992-04 6.41 3.86 4.3 -1.5 2.67 7.95 4.47 7.23 3.43 -3.2 -3.1 -1.18
GROWTH 1993-04 -0.48 2.25 2.77 6.75 9.18 3.68 6.7 6.06 10.59 9.91 8.21 5.36
GROWTH 1994-04 6.72 8.09 10.29 11.12 9.35 9.24 11.94 10.38 7.63 9.41 10.5 7.93
GROWTH 1995-04 15.93 15.85 9.89 10.25 11.27 13.46 9.39 11.87 10.89 12.25 14.14 11.07
GROWTH 1996-04 11.06 12.5 12.5 9.45 9.61 5.09 10.08 4.03 5.58 3.12 3.38 2.08
GROWTH 1997-04 7.44 4.21 4.5 6.57 3.07 5.83 1.82 7.95 3.06 4.5 2.8 -0.73
ANNUAL 1988-04 180.9 196.42 212.63 213.88 218.9 232.0 253.71 284.47 304.63 317.28
"""


    # Reference month, publication, base, level, prior year, source path, PDF SHA-256.
    # PIB pages are checked by matching the date, base and the two General cells.
    REGISTER_HASH = "605aecb39c2790a1c12567036ce29165774c66cec8261e2fd8886ffb5780a319"
    REGISTER = """
2010-01 2010-03-12 1993-94 332.3 284.8 uploads/documents/t2_12mar10.pdf 29d132254c1e14e72e0ce79cb0495371ba78c137086c8a08bcf34b07bd4f472a
2010-02 2010-04-12 1993-94 318.5 276.8 sites/default/files/press_release/t2_12apr10.pdf db1baf5121d4b493e40d3a4becacc6034fd714e905c1b882da3e36eac0924fce
2010-03 2010-05-12 1993-94 347.3 305.9 sites/default/files/press_release/t2_12may10.pdf c6e5e50a16296e4765d8a7d512f8bad5959334f6b40b89e1b9bca868ab4e94c6
2010-04 2010-06-11 1993-94 316.7 269.3 sites/default/files/press_release/t2_11june10.pdf 848ae35180a73e94e0c6eb9bab8a559f33f5415ddb0ea5518c70cdf694ed8cec
2010-05 2010-07-12 1993-94 312.6 280.3 sites/default/files/press_release/t2_12july10.pdf 9d2295129135df0051bf3400d133947af98792333f74871601751ca0a70e23c8
2010-06 2010-08-12 1993-94 312.4 291.6 sites/default/files/press_release/t2_12aug10.pdf 1aaf1733ec00329ef7742f53abea5c8925378d8ad0189f9f630d540aa35eacc8
2010-07 2010-09-10 1993-94 330.8 290.8 uploads/documents/t2_10sept10.pdf 1f29abb0f92748448d69ef9c9e5993ba35d939b33cc85c623edafee323c8f03b
2010-08 2010-10-12 1993-94 309.1 292.8 uploads/documents/t2_12oct10.pdf cd686f96b3955097b4601640e5b6914d7ae1518c1dcf9d975aaef92a3f80e3c9
2010-09 2010-11-12 1993-94 325.6 312.0 uploads/documents/t2_12nov10.pdf 0032f8e5aae4cb7fb5a7ad198b5027fb2b66770d4491d96b712da81c0c6472f2
2010-10 2010-12-10 1993-94 331.5 299.3 sites/default/files/press_release/t2_10dec10.pdf 53fc47ad81dba4073d40c3a292a7658cf641978e4dbb5214d7882dc8d67f27be
2010-11 2011-01-12 1993-94 317.9 309.5 sites/default/files/press_release/t2_12jan11.pdf 2c8172652df0d2987ddc29cbea3d98eb44e99ec0f56a44a23ba08360289f39b5
2010-12 2011-02-11 1993-94 353.6 348.2 sites/default/files/press_release/t2_11feb11.pdf 1e04d288c8ac43d5bf622792b827bc803d66fa1aa4e3ecf63b20ab6f310f5857
2011-01 2011-03-11 1993-94 360.0 347.2 uploads/documents/t2_11mar11.pdf 3c23810045f7d3e7bd1867c630e4032d28a783f5171afcbab16bda9165e4b753
2011-02 2011-04-11 1993-94 342.9 331.1 uploads/documents/t2_11april11.pdf 87bf3f37f8b3b999756c4247de1dfb6f918d418a31aa0bca5a5d2cc6951bbebd
2011-03 2011-05-12 1993-94 401.2 373.8 uploads/documents/t2_12may11.pdf fc0f90cda170ec3ab1ff05f65f159e05687f455068156299d981f9267c06fb0f
2011-04 2011-06-10 2004-05 167.8 157.8 sites/default/files/press_release/t2_new%20_10june11.pdf eb25b35671a4f55228d9ad409255def721f85bb30c96eb4d5accaa40f0c76fa3
2011-05 2011-07-12 2004-05 165.3 156.5 uploads/documents/t2_new_12july11.pdf 1fd7c051dff9e793a7178d09e675260891dc098cfdb9814f9d74123109beaafd
2011-06 2011-08-12 2004-05 170.3 156.6 sites/default/files/press_release/t2_new_12aug11.pdf d253d2cabde7f8c5293eedb5138c10555b281dfe2bdb453a3cc606836ec35b1b
2011-07 2011-09-12 2004-05 166.6 161.3 sites/default/files/press_release/t2_new_12sep11.pdf 567cfa245601e78b9e1c80d914bc1d0d31e72b27687d436b71286eca4bfef99b
2011-08 2011-10-12 2004-05 162.4 156.1 sites/default/files/press_release/t2_new_12oct11.pdf e6bbf57e2863b39257adce29635696cd3b6b2168fb94b50c9ee05acf58b970e6
2011-09 2011-11-11 2004-05 163.2 160.3 sites/default/files/press_release/t2_new_11nov11.pdf ec84278fe522125648d3cf745c50286ca78e182442021ce9dae00047dd3f4484
2011-10 2011-12-12 2004-05 158.1 166.6 uploads/documents/t2_new_12dec11.pdf 65aa1cc2d8b8cfad7cfe2700c0d2f97622e5a692354b9376b3f2fa4759968835
2011-11 2012-01-12 2004-05 167.4 158.0 uploads/documents/t2_new_12jan12.pdf d0614fd08bed817777054f32c75281cf6d3f5510e84dc7e5a8796cf1149fc4c6
2011-12 2012-02-10 2004-05 178.8 175.6 sites/default/files/press_release/t2_new_10feb12.pdf 25affc4b7da77d086c7704f94d7d8134857f7fb9a876300269484b5550b02314
2012-01 2012-03-12 2004-05 187.9 175.9 sites/default/files/press_release/t2_new_12mar12.pdf fcf65c5c49ceb9e0a8efdefba1ac71e3f357af2d079f5773e66bca2ad2afea4a
2012-02 2012-04-12 2004-05 174.9 168.0 sites/default/files/press_release/t2_new_12apr12.pdf aadb1a4c9f543c8af11f85cd36888486654208f5c0937d567a01520a3293000d
2012-03 2012-05-11 2004-05 186.4 193.1 sites/default/files/press_release/t2_new_11may12.pdf 3061c7ccfc764c6faac2fef3ccdcefa1220e8c3a2495b9863df8ca84b1c2c0ee
2012-04 2012-06-12 2004-05 166.4 166.2 sites/default/files/press_release/t2_new_12june11.pdf cf6e66e40a96e659bbe9bbc54689a4b6b3c3c071205a48d91aa13810330374ba
2012-05 2012-07-12 2004-05 170.2 166.2 uploads/documents/t2_new_12july12.pdf c2fce6f8953ef53178d0c744237a3e9996318b140bed9305ac69672f025768fd
2012-06 2012-08-09 2004-05 168.3 171.4 uploads/documents/t2_new_9aug12.pdf a8c02a5d71092d7d9096fd103ce604a35f8d2e9d5f4d84b98b02fc88d5c8f14c
2012-07 2012-09-12 2004-05 167.3 167.2 sites/default/files/press_release/t2_new_12sep12.pdf b0150c267c0b30de0729b1a51b732cb0bdc35da94d4a2ded9429d2ae0992c59c
2012-08 2012-10-12 2004-05 165.7 161.4 sites/default/files/press_release/t2_new_12oct12.pdf 370865ab1b11bfc2b6c9cfe8df18f95866cd43bb030fd1d11b7a0cac3e72dd0d
2012-09 2012-11-12 2004-05 163.6 164.3 sites/default/files/press_release/t2_new_12nov12.pdf 1686da95727a158f06d3c5f04d7ead64a2ac622ce1b7044e76f7559d6efd07f8
2012-10 2012-12-12 2004-05 171.3 158.3 uploads/documents/t2_new_12dec12.pdf 58944bcef2da7a6a62cbbe58d18bf052001795beca1ed0ac58cec7768eda285e
2012-11 2013-01-11 2004-05 167.3 167.5 sites/default/files/press_release/t2_new_11jan13.pdf 789a16ef422933d3c6fd77cd3e872d4202b83b3d4d292d01eb6c47940286adb5
2012-12 2013-02-12 2004-05 179.3 180.3 sites/default/files/press_release/t2_new_12feb13.pdf ed0b71ec280cb78f55b2599e62521721767ca37a28916f228e66abddaf47e1ab
2013-01 2013-03-12 2004-05 181.8 177.6 sites/default/files/press_release/t2_new_12mar13.pdf 232166f50d5a15f5823d934add707831f1a2bb4535155394d925d59dcfea1d64
2013-02 2013-04-12 2004-05 176.2 175.2 sites/default/files/press_release/t2_new_12apr13.pdf 534def6d97bafe2542144ec1a869532685a76e53ac7674993beca64253ca611f
2013-03 2013-05-10 2004-05 192.3 187.6 sites/default/files/press_release/t2_new_10may13.pdf c2566452196d55f4f56b303f51de9c2f1d9d1b254092b40e37871f1c6e257958
2013-04 2013-06-12 2004-05 167.3 164.1 uploads/documents/t2_new_12jun13.pdf 3dab7132800575ecef3867d849093a8eac4239e627d75b3a9a207f0ea2d3f28c
2013-05 2013-07-12 2004-05 167.6 170.3 uploads/documents/t2_new_12july13.pdf 23d98f9b77220ecca007cf20c94383d180b302b33fc65384a39677aed052831f
2013-06 2013-08-12 2004-05 164.3 168.0 uploads/documents/t2_new_12aug13.pdf 2189d18c74b56f88e980cbc87f5c83dfb717e8653fe34f2c134026be1f0810b9
2013-07 2013-09-12 2004-05 171.5 167.1 uploads/documents/t2_new_12sep13.pdf 701ac02b49c09f29e7532b0f08d3ed47aeff58b46e89777b5ec57c33a8d0d3c2
2013-08 2013-10-11 2004-05 165.7 164.7 sites/default/files/press_release/t2_new_11oct13.pdf 677ca9369e72aba60af19b8f26aad46c55bc25ba519bd293625696c25422c0a5
2013-09 2013-11-12 2004-05 166.3 163.1 sites/default/files/press_release/t2_new_12nov13.pdf 7e95c15c52b76823466fe9318fe23072c15f34dbfc408ef14907ba12da2f3bcd
2013-10 2013-12-12 2004-05 168.5 171.6 sites/default/files/press_release/t2_new_12dec13.pdf 81f376a15efcd7fbf3fe8cfb6f071dc1ffc2ba5fd7dc66bd9d788b6caf5598aa
2013-11 2014-01-10 2004-05 162.4 165.8 sites/default/files/press_release/t2_new_10jan14.pdf 0de3c168047e24063597a7bbdf52447735afa3c970306d5ef9b171312cba2941
2013-12 2014-02-12 2004-05 178.3 179.3 sites/default/files/press_release/t2_new_12feb14.pdf 795ddef39a4e1d5efac65459fa14a069ed44c2f98a28a10ea9f37f2fe10a3b8e
2014-01 2014-03-12 2004-05 182.2 182.0 sites/default/files/press_release/t2_new_12mar14.pdf 33c278daa76eb93e3e8360c308a7a58b8db8f85505e4b1413a88e87d29cc4539
2014-02 2014-04-11 2004-05 172.8 176.2 uploads/documents/iip_pressrelease11apr14n.pdf 873150a5c56168689bcfab83440e82918fc60b7ecb7966663a63639d48594cbc
2014-03 2014-05-12 2004-05 193.2 194.2 uploads/documents/iip_pressrelease12may14a.pdf 751109c7bdc1242b616437d2118d205eabff005200dd29765e9c40d68bfe15a2
2014-04 2014-06-12 2004-05 172.1 166.5 uploads/documents/iip_pressrelease12jun14c.pdf f4c33950a0792bed92060e945e4f14fe01a35b91da5d3a1e86e199453814af9d
2014-05 2014-07-11 2004-05 173.8 166.0 uploads/documents/iip_11_july2014.pdf 9c289c3bf3e6efc57b98cc13c713bc01081f2a3d0762eafeb9b69c9e2c065344
2014-06 2014-08-12 2004-05 170.5 164.9 uploads/documents/iip_12aug14.pdf 7071f3dbc721cdc39551b711496d5a49bb2a831fe91ed509a093a08de71d38b0
2014-07 2014-09-12 2004-05 172.3 171.4 uploads/documents/iip_12sept14.pdf 90ca16e4412e7efded09eec6f5b2b7c51723fd0f091bcf84e88b32edc981f8ba
2014-08 2014-10-10 2004-05 166.1 165.4 uploads/documents/iip_10oct14.pdf ed19da4d833adf4017358134a3cf319a8c0d344d5c80a7ec88d68cec7707fc3d
2014-09 2014-11-12 2004-05 171.7 167.5 uploads/documents/iip_12nov14.pdf ebf76a932caf4e3520606a9afe35c11b5d0cdc76d49fd10b0a9c272eda81104e
2014-10 2014-12-12 2004-05 162.4 169.6 sites/default/files/press_release/iip_12dec14.pdf e92b34bfd20cfbc57ed14c6e0645db75072018bfb66da1cc01cd8d2928954964
2014-11 2015-01-12 2004-05 169.8 163.6 sites/default/files/press_release/iip_12jan15.pdf 1eae5cd3912b576884369c59e076ae95c3eacf58e851bc065b312d7101b2bf56
2014-12 2015-02-12 2004-05 182.6 179.5 uploads/documents/iip_12feb15.pdf a73ab774561addf46c05d0d8f3eb3fb5a67d21e8923c5e582838837858dd6935
2015-01 2015-03-12 2004-05 188.7 184.0 uploads/documents/iip_12mar15.pdf 83383ccc14776cbeed7c715130b8bb9bcfb3459466ca18bb27035b30269a3ad9
2015-02 2015-04-10 2004-05 181.3 172.7 uploads/documents/iip_10apr15.pdf 7e7378a33895d57e89e72f51627112f4f3b9f013983f20748dcde417778ca572
2015-03 2015-05-12 2004-05 197.3 193.3 PIB/121596 -
2015-04 2015-06-12 2004-05 179.7 172.7 sites/default/files/press_release/iip_12june15.pdf 8d409a8ea2a20a676e9fe6d78675fe5ebf41523a5781325542ebcfcbb5f3ef4c
2015-05 2015-07-10 2004-05 180.0 175.3 uploads/documents/iip_10july15.pdf 19e7c83626f62ef8896fc5ea8c92e574b1ee0a97bc058ec1a54f53e24b3d8eaf
2015-06 2015-08-12 2004-05 178.5 172.0 uploads/documents/iip_12aug15.pdf 452010eb712b6551ee8b3857bb06d5ec330233a05fb6953e200bc61af60814d8
2015-07 2015-09-11 2004-05 180.3 173.0 uploads/documents/iip_11sep15.pdf 44382b3acf4342ff1eaf6d6118abf27ffb1da9b752e733cd511bc769409ae97a
2015-08 2015-10-12 2004-05 176.9 166.2 sites/default/files/press_release/iip_12oct15.pdf f06f9a3440eb76cc18dfe3ad33f75aed70675c36d2f286bdc626b43545cc1928
2015-09 2015-11-12 2004-05 178.0 171.8 uploads/documents/iip_12nov15.pdf c44a5dc2f3c89db9bb4d58ea35e67d70f4290cd453999f1a878f2658ae7a5945
2015-10 2015-12-11 2004-05 181.3 165.1 uploads/documents/iip_11dec15.pdf 4355b9efa1d23b7e21bd2c48a07985c47ae903f4a198cc9d10d7c2f3e45abb5d
2015-11 2016-01-12 2004-05 166.6 172.1 PIB/134392 -
2015-12 2016-02-12 2004-05 183.4 185.9 PIB/136372 -
2016-01 2016-03-11 2004-05 186.3 189.2 uploads/documents/iip_11mar16.pdf 777bd7d6068eb288e574c3d69d04a1bf9df4240c080460d092593896a6daebdf
2016-02 2016-04-12 2004-05 184.6 181.0 uploads/documents/iip_12apr16.pdf 654a9e8855ccceecdb78a999e71a5ec6909c8fa6807c1ca8458883d691959f12
2016-03 2016-05-12 2004-05 198.2 198.1 uploads/documents/iip_12may16.pdf b21d0ecbfa71660a0861b03cb957beb840c634bdfd57582de588adccf3ada3f7
2016-04 2016-06-10 2004-05 176.4 177.9 PIB/146115 -
2016-05 2016-07-12 2004-05 181.8 179.7 uploads/documents/iip_12july16.pdf fac616a46014b9d7174a937cb3d317b95ca1ed8b2bed9b8028f0b2fbf7122d09
2016-06 2016-08-12 2004-05 183.0 179.3 uploads/documents/iip_12aug16.pdf 359e4eb634e5e82df46e2d1332b99dafc220fce3f8bddee6a644143e65be30de
2016-07 2016-09-12 2004-05 176.1 180.5 uploads/documents/iip_12sep16.pdf b9aea65e1f2078570fa205afb8a6c54faf646072c68404ac6b509342d8c9f106
2016-08 2016-10-10 2004-05 175.3 176.6 uploads/documents/iip_10oct16.pdf 882c19bbb2d6c9ffd42051ffa496a17446e5d0d50daa400d221eac59c540333d
2016-09 2016-11-11 2004-05 179.5 178.2 uploads/documents/iip_PR_11nov16f.pdf 06656f0b263f4361ad32515572c5bae27af997cec875a86e635e08bb1340780f
2016-10 2016-12-09 2004-05 178.0 181.4 uploads/documents/iip_PR_9dec16.pdf c89f1c213124ed6d56d059e1cd76a2ae6fa38c4b69e64c90804c673cddf6f1b4
2016-11 2017-01-12 2004-05 175.8 166.3 PIB/1480429 -
2016-12 2017-02-10 2004-05 183.5 184.2 uploads/documents/iip_PR_10feb17.pdf a7b48796d976b754723f4363e1b108f5e65f386b321600b5bb0d1c0caa97687a
2017-01 2017-03-10 2004-05 191.3 186.2 uploads/documents/iip_PR_10mar17.pdf 55eb59972b465ce7aa20097f6bb708afdca0061c15ce7cade202ec4b5ba5b98a
2017-02 2017-04-12 2004-05 182.3 184.5 uploads/documents/iip_PR_12apr17.pdf 373332cb43818622dd09638676ab6380c3ac6dc9ce443bd3fa61f0e71fb90763
2017-03 2017-05-12 2011-12 131.5 128.0 uploads/documents/iip_PR_12may17.pdf 3e1df80a442a7681874d87662cd02657096035c5e82eb612be2ca4b789b98654
2017-04 2017-06-12 2011-12 117.9 114.4 uploads/documents/iip_PR_12jun17.pdf bcfd65ae0a1efc76bbd6c956a82d5a9936822d42af356bc151452f4806a455f3
2017-05 2017-07-12 2011-12 124.3 122.2 uploads/documents/iip_PR_12jul17.pdf 41bb15a8156163bb71ffa4b7661c08533e3dd46fb11218ecaa3790f53959e907
2017-06 2017-08-11 2011-12 119.6 119.7 uploads/documents/iip_PR_11aug17.pdf 21d7646a123352180547789383f3f6ed4771650c0a0564b05d5d68ab4258a0fd
2017-07 2017-09-12 2011-12 118.2 116.8 uploads/documents/iip_PR_12sep17.pdf f27916356a219db2a3aaa8fbc598d8e68fa497dbdebb4d8fc58c38fded0add40
2017-08 2017-10-12 2011-12 121.5 116.5 uploads/documents/iip_PR_12oct17.pdf faab808119a3b9b34863f88c290741a816b329c3fdb423f9a526bee430431e00
2017-09 2017-11-10 2011-12 122.7 118.2 PIB/173378 -
2017-10 2017-12-12 2011-12 123.0 120.3 uploads/documents/iip_PR_12dec17.pdf 3eea96918dd99524303f2d2454d15c73e89572b3978dba04cb9f9f4a052d546a
2017-11 2018-01-12 2011-12 125.6 115.9 uploads/documents/iip_PR_12jan18.pdf d39a19a1ee1bb8110409b8eef8bac7271a36f3e12442413385808847a75abbaa
2017-12 2018-02-12 2011-12 130.3 121.7 uploads/documents/iip_PR_12feb18.pdf 72d567661acb720d3c0306979f23858634192e0a4dac4fdb2d16b4164e205b45
2018-01 2018-03-12 2011-12 132.3 123.1 uploads/documents/iip_PR_12mar18.pdf ef3255453a92031da2b096af464c447fdfa331c10ce026441c4df6148648a684
2018-02 2018-04-12 2011-12 127.7 119.2 uploads/documents/iip_PR_12apr18.pdf b395d912de8b0655b6c0c624b895dc216cae112dd47daf3ab65a79dc2f2afd9b
2018-03 2018-05-11 2011-12 139.0 133.2 uploads/documents/iip_PR_11may18.pdf dd60ac4a5fdbfab1ca2ab79dd55d6959b24d9fcee54f12816bce39d0113f783f
2018-04 2018-06-12 2011-12 123.0 117.3 uploads/documents/iip_PR_12jun18.pdf 3d55a6b838dcd8970c35b6dc0f0229bebdc36c8cd19265fe55f647a376690d4b
2018-05 2018-07-12 2011-12 128.8 124.8 uploads/documents/iip_PR_12july18r.pdf 0db180a06f67f4284f03cf63de343000d353106d0da38eee9627c8581b53801e
2018-06 2018-08-10 2011-12 127.7 119.3 uploads/documents/iip_PR_10aug18.pdf a9ac45cd391fb89ebf915d12253b1b592a692264c8c31fe052f67af74fe54baa
2018-07 2018-09-12 2011-12 125.8 118.0 uploads/documents/iip_PR_12sep18w.pdf 1df848d3d339d93633d646f3db0435872537bfcf526c9280a4b8003b476224f5
2018-08 2018-10-12 2011-12 127.4 122.1 uploads/documents/iip_PR_12oct18f.pdf c6758ffa12bc97f096f1287d4f55ea2493edf68aedae8201e724fc10d176640e
2018-09 2018-11-12 2011-12 128.6 123.1 uploads/documents/Press%20Note%20Sep%2718.pdf 82b9b94990c529cfab54bfdd9dd0218af791d58feece3fadb17175b5f9522c52
2018-10 2018-12-12 2011-12 132.4 122.5 uploads/documents/Press_Note_IIP%20Oct%2718.pdf 23e12b5ee3791b9b73391c7dfe8ef2999fbd1208033702c5ab77bbc64928f83c
2018-11 2019-01-11 2011-12 126.4 125.8 uploads/documents/IIP_nov18.pdf dedc765ee13d7d26ed036ffb46898cc6c1a2941c6f69687abea89e053ad8c585
2018-12 2019-02-12 2011-12 133.7 130.6 uploads/documents/Press%20Note%20Dec%2718.pdf 6fa0599b2b62ebcd7e589c87a81ab3f2a37dcb1f23e9171c449d7e3f275db907
2019-01 2019-03-12 2011-12 134.5 132.3 uploads/documents/IIP_jan19.pdf 90893a36ec70ea37998cb4eb47070b306766713ca7488079516434c642847bb8
2019-02 2019-04-12 2011-12 127.5 127.4 uploads/documents/Press%20Note%20Feb%2719.pdf 1a9ce4a04b9f7539ca901dba8f68975c19051aa2d570f1732dc7da721d95da0b
2019-03 2019-05-10 2011-12 140.2 140.3 uploads/documents/IIP_mar19.pdf f2aaa290ba6c7bf9765cde9f53583a1f39bfd9b11d6923afdd5db757015970d5
2019-04 2019-06-12 2011-12 126.8 122.6 uploads/documents/Press%20Note%20Apr%2719.pdf c1d2d91759b88364d2ba646f117a4db59bfff748e415e0e0f3ac740caae80977
2019-05 2019-07-12 2011-12 133.6 129.6 uploads/documents/Press%20Note%20May%2719.pdf 6da56df17162ea0fcb49984f0e84abe58ee40a367be757f1a9f6eeae9e1187c5
2019-06 2019-08-09 2011-12 130.2 127.7 uploads/documents/Press%20Note%20June%2719.pdf 79bee5799c7fecfcd7191a1f818514c9a116a72afb3d2cb7becb459c3ed9e53c
2019-07 2019-09-12 2011-12 131.1 125.7 uploads/documents/iipjuly19.pdf 57c629a0934869966bddb4f03a44c6274e5e86ae3518ec970f9f54cac7c99460
2019-08 2019-10-11 2011-12 126.6 128.0 uploads/documents/iipaug19.pdf 05bc2a8e97ab50618fe6d34ec0d489bc60701407588ef05578c6f57d41cd2336
2019-09 2019-11-11 2011-12 123.3 128.8 uploads/documents/iipsep19.pdf a85caa89386d63d24db5ac5e9bdeb74f88e5683c70b2027805b846c3769e0f37
2019-10 2019-12-12 2011-12 127.7 132.8 uploads/documents/IIP%20Oct%2719%20Press%20Release.pdf dd47d39223129ea03e5d492a4b6065cd40d79a3adde1c458988372defc8d9cda
2019-11 2020-01-10 2011-12 128.4 126.1 uploads/documents/iipnov19.pdf c0cbfcd9d068b07d89738a8261c46e6fc3ea181bdba42ab724af95909765b776
2019-12 2020-02-12 2011-12 133.5 133.9 uploads/documents/iipdec19.pdf 6afe0ecb0b8c9ee56aa0201443a657bc2865128caa1524fa25ea534cc44d8f07
2020-01 2020-03-12 2011-12 137.1 134.4 uploads/documents/iip_pr_12032020.pdf 1e1d49919f90d05540aae1a951823820ee0c62774f1776b9303977a9afc8b525
2020-02 2020-04-09 2011-12 133.3 127.6 uploads/documents/iip_pr_9042020.pdf e9ab94a5b19500083a5e75061cdb102e20eaa015a417e5d5320d0a8cd1a96665
2020-03 2020-05-12 2011-12 120.1 144.1 uploads/documents/IIP_PR_Mar_120502020.pdf 610319a0af19db06fd876cd6a58f9cb93bca12b499da96b55f48039c8b59ddc5
2020-04 2020-06-12 2011-12 56.3 126.5 PIB/1631154 -
2020-05 2020-07-10 2011-12 88.4 135.4 uploads/documents/iipMay20.pdf 2adc3598b51485048660ca6cb173962494194254f1ebae0951e3eedc3a868229
2020-06 2020-08-11 2011-12 107.8 129.3 uploads/documents/iipJune20.pdf 93ed0b74bc62d65a1024f3907a92f7e289b9d8f3fc3f9f33c3dd4cd95d502621
2020-07 2020-09-11 2011-12 118.1 131.8 uploads/documents/IIP%20Jul%2720%20Press%20Release.pdf d63f414b94e4632e0f4bf6897f03e7b889c6e7828f819f45f84429cd1b35cf64
2020-08 2020-10-12 2011-12 116.1 126.2 uploads/documents/IIP%20Aug%2720%20Press%20Release.pdf 31df33077301f6e95e74a92440fe759e599249ab0ed74781d83b8f146632df5c
2020-09 2020-11-12 2011-12 123.2 122.9 uploads/documents/IIP%20Sep%2720%20Press%20Release.pdf 6bab1c779fddd9d6023a7c24b1ef3e0ab5b6f2a92e47ff691f4bf60789cfae13
2020-10 2020-12-11 2011-12 128.5 124.0 uploads/documents/iipoct20.pdf 7bd0d25191389dd3fb84c67a0ee654f791cfd13a7990a3155b1e2e8325ab3042
2020-11 2021-01-12 2011-12 126.3 128.8 uploads/documents/IIP%20Nov%2720%20Press%20Release-Approved%20.pdf 2d83a9206973d6df14805442308f953dea28948bdad8e4e9705eedaf04722752
2020-12 2021-02-12 2011-12 135.9 134.5 uploads/documents/iipdec20.pdf 4877bd221643fd9615659ce09811cb2ad93fba911585779f464e0cb82ece9e73
2021-01 2021-03-12 2011-12 135.2 137.4 uploads/documents/iipjan21.pdf 18f26c81f63de13a58dd4f0814d85f8df58bc0c6f5864df6107902ddcbb2b8ff
2021-02 2021-04-12 2011-12 129.4 134.2 uploads/documents/iipfeb21.pdf 2bd6418d1ab47289d0847fc73cc8ba7b975ff18a48022529f735788681f18506
2021-03 2021-05-12 2011-12 143.4 117.2 uploads/documents/IIP%20Mar%2721%20Press%20Release.pdf 969cc711094c192c44d836d0f341a9ddfbdbf5965b27ef016c1de49571ed7c83
2021-04 2021-06-11 2011-12 126.6 54.0 uploads/documents/iipapr21.pdf 56085ea1c487c89c9f4b8ee48291456de7925b830aec7be406f28f4fa070f3fa
2021-05 2021-07-12 2011-12 116.6 90.2 uploads/documents/iipmay21.pdf 70908a881a0a750c2e21bf730db8746a48f3bf567b78ac025c35b5e33ec0e150
2021-06 2021-08-12 2011-12 122.6 107.9 PIB/1745171 -
2021-07 2021-09-10 2011-12 131.4 117.9 PIB/1753865 -
2021-08 2021-10-12 2011-12 131.1 117.2 PIB/1763250 -
2021-09 2021-11-12 2011-12 127.9 124.1 PIB/1771219 -
2021-10 2021-12-10 2011-12 133.7 129.6 PIB/1780176 -
2021-11 2022-01-12 2011-12 128.5 126.7 uploads/documents/IIP_PR_Nov2021.pdf e1c9ec230653134bc40b298d09ad73873ab71a414dcbfafef3422519c88dc0e7
2021-12 2022-02-11 2011-12 138.0 137.4 uploads/documents/IIP_PR_Dec2021.pdf 8abec46653d05c6e7df23dad06ef0c5504ef89a6884555c7ad76ff66963e8a30
2022-01 2022-03-11 2011-12 138.4 136.6 uploads/documents/IIP_PR_Jan2022.pdf 678aa94723832dabe82919eaba2b8c26d0f18f7aedee738d07df11ded0fc959b
2022-02 2022-04-12 2011-12 132.1 129.9 uploads/documents/IIP_PR_Feb2022.pdf d1b2f481399eaa138f7bff0e7f94cd45f5e5488163a38d513bdb298e65f922b1
2022-03 2022-05-12 2011-12 148.3 145.6 uploads/documents/IIP_PR_Mar2022.pdf a307507fa99120a2e526710a0fe1288e84db7acee7f26a9281c38001ce7935ef
2022-04 2022-06-10 2011-12 135.1 126.1 uploads/documents/IIP_PR_April2022.pdf 994d027b396ec082b5ef6ae540210bb22f7587543b1c88de818ff081b10c48ac
2022-05 2022-07-12 2011-12 137.7 115.1 uploads/documents/IIP_PR_May2022.pdf 058804a5db2d5c59280a64e37338ea72b64a2b9c0532b7b98cf18e51340d1762
2022-06 2022-08-12 2011-12 137.9 122.8 uploads/documents/IIP_PR_June2022.pdf 9269f3ad44808c6a450ee7a4f8b793193dd803899a19a245a2fa4811824fccc2
2022-07 2022-09-12 2011-12 134.6 131.5 uploads/documents/IIP_PR_July2022.pdf cb4b4d921fbdba0c84dd931a7621eeb2fc7a16756553f14668481f56bf287983
2022-08 2022-10-12 2011-12 131.3 132.4 uploads/documents/IIP_PR_August2022.pdf 8e6b9a91651e1192846ae77147dcdf566e03c0bbd94bf098aada56033cf67452
2022-09 2022-11-11 2011-12 133.5 129.5 uploads/documents/IIP_Press_Release_September_2022.pdf 8017a20d392f6a65b6b91af7c6ba72faaf0f8c0b505ac4d63c54ad0b5cede6f0
2022-10 2022-12-12 2011-12 129.6 135.0 uploads/documents/IIP_Press_Release_October_2022.pdf e1b97d2b7b72acf2a71c44a9823447a8967471dc29ee90c95ca6594c1787fb5c
2022-11 2023-01-12 2011-12 137.1 128.0 uploads/documents/IIP_Press_Release_November_2022.pdf f6c179c063755a356475de42c27611cc15fabe521c393c0f1407eb3a66a2347f
2022-12 2023-02-10 2011-12 144.7 138.8 uploads/documents/IIP_PR_10feb23.pdf 335a28a059df37f0eef33ec2af386ead8e5cf031990f5f82a45f5051e26dcb9a
2023-01 2023-03-10 2011-12 146.5 139.3 uploads/documents/IIP_PR_10mar23.pdf f372d9c97b78a5ee89c30cc1eb905ffd26b001d8957b97942d5fea54a233e51d
2023-02 2023-04-12 2011-12 138.7 131.4 uploads/documents/IIP_PR_12apr23.pdf ffcbd3ce770617fa02884bba0da8ce14d8f9804f20a4d06fa3f75af601071532
2023-03 2023-05-12 2011-12 150.5 148.8 uploads/documents/IIP_PR_12may23.pdf 5e7299551272ec6876bb5b37e3fa97f2f6eef5f4613b6797333950525259e9bf
2023-04 2023-06-12 2011-12 140.2 134.5 uploads/documents/IIP_PR_12jun23.pdf 56aae6d2e0804be066c1b5dc6c529acac9396ebe47e2bc1392702675965fbf5a
2023-05 2023-07-12 2011-12 145.0 137.8 uploads/documents/IIP_PR_12july23.pdf 2e58179bad5055ab26e590567fa8d3b413debbc36ee615a7ab3562c29b67370f
2023-06 2023-08-11 2011-12 143.4 138.3 uploads/documents/IIP_PR_11aug23.pdf 9b3598868a5462047e23a133e6fd4671d38ecdb4ad9fabd77a6ecdbc874f0ca4
2023-07 2023-09-12 2011-12 142.0 134.4 uploads/documents/IIP_PR_12sep23.pdf 31717da6329950f89dbcd1eef9335c39d500e64db7ee0815760d97b9c3ea9047
2023-08 2023-10-12 2011-12 145.1 131.5 uploads/documents/IIP_PR_12oct23.pdf e3952d351c192e3739b35e2370e4525d8a4ceb1f4842bcf3225c89481fc04f82
2023-09 2023-11-10 2011-12 141.6 133.8 uploads/documents/IIP_PR_10nov23.pdf a29f67065da480b69750cefcbbbdaa74df1dbb9ff19a9a319cd4e310f49f683c
2023-10 2023-12-12 2011-12 144.7 129.5 uploads/documents/IIP_PR_12dec23.pdf e7b5cbf943be9f0ae93b7b3faec4c5393a34d89dc8ac9269450642527c7e3a83
2023-11 2024-01-12 2011-12 141.0 137.7 uploads/documents/IIP_PR_12jan24.pdf 99ffcd52bc0220d5dc7abfa68966e9301dbcef12dc29bf3caef0d743c81c1d1b
2023-12 2024-02-12 2011-12 151.5 145.9 uploads/documents/IIP_PR_12feb24.pdf d15f95d53a6af8ecc590a14cc6f67fc545785c1d8bfe9df3c5e98ee1f8f3138c
2024-01 2024-03-12 2011-12 153.0 147.4 uploads/documents/IIP_PR_12mar24.pdf 64acb30d8d8b7bd1fa67eee75cff57d3c4ce8b96f48f1f77574886a36ff02912
2024-02 2024-04-12 2011-12 147.2 139.3 uploads/documents/IIP_PR_12apr24.pdf c2f86b966d2d745696b6f6840fe8b5e3b96abfb74e0d1afbcfb161924aa079b2
2024-03 2024-05-10 2011-12 159.2 151.7 uploads/documents/IIP_PR_10may24.pdf 664c5dc1d3950c6297d6ba125bb1755359bed2f9f03df4382041ed887b7990c3
2024-04 2024-06-12 2011-12 147.7 140.7 uploads/documents/IIP_PR_12jun24.pdf 5ce48ce7752a42b1fe1a6623c6eee6ab5afb9f186b16275943e810a4d6678e23
2024-05 2024-07-12 2011-12 154.2 145.6 uploads/documents/IIP_PR_12July24.pdf fe1f0017fa5d8d3a5c510faacc933bc2d6c5ed482c834b67bb1507863b49605b
2024-06 2024-08-12 2011-12 150.0 143.9 uploads/documents/IIP_PR_12Aug24.pdf 9b42d37422d3f0fbe545239f2e502451a911a44e151d018e3497efe73e132f11
2024-07 2024-09-12 2011-12 149.6 142.7 uploads/documents/IIP_PR_12Sep24.pdf ccfb0d762b23580ce88eac725de340505f6c696e8396001dd80638f4bb2ca9b0
2024-08 2024-10-11 2011-12 145.6 145.8 uploads/documents/IIP_PR_11Oct24.pdf be465b1877bcf104434ad337e7ad4cb4ea0de372d3855084b69556ab8824ee02
2024-09 2024-11-12 2011-12 146.7 142.3 uploads/documents/IIP_PR_12nov24.pdf 83d398305d3b94474c97b0fac052c64ebda965a3d1c4ad6f2c362a7e68c22b82
2024-10 2024-12-12 2011-12 149.9 144.9 PIB/2083705 -
2024-11 2025-01-10 2011-12 148.4 141.1 PIB/2091785 -
2024-12 2025-02-12 2011-12 157.2 152.3 PIB/2102261 -
2025-01 2025-03-12 2011-12 161.3 153.6 PIB/2110777 -
2025-02 2025-04-11 2011-12 151.3 147.1 PIB/2120934 -
2025-03 2025-04-28 2011-12 164.8 160.0 PIB/2124850 -
2025-04 2025-05-28 2011-12 152.0 148.0 PIB/2132055 -
2025-05 2025-06-30 2011-12 156.6 154.7 PIB/2140774 -
2025-06 2025-07-28 2011-12 153.3 151.0 PIB/2149266 -
2025-07 2025-08-28 2011-12 155.0 149.8 PIB/2161516 -
2025-08 2025-09-29 2011-12 151.7 145.8 PIB/2172702 -
2025-09 2025-10-28 2011-12 152.8 146.9 PIB/2183312 -
2025-10 2025-12-01 2011-12 150.9 150.3 PIB/2196938 -
2025-11 2025-12-29 2011-12 158.0 148.1 uploads/latestReleases/latest_release_1767003926013_edf3f26d-fca0-4851-997a-52b3c6d5f4ac_IIP_Press_release_November_2025.pdf f4ba68186d572057bd15438a6b4d56b4af67bb7923b0df5f7dbf4120b9606944
2025-12 2026-01-28 2011-12 170.3 158.0 uploads/latestReleases/latest_release_1769595591351_d76a957c-0311-4bc6-95d0-75540f4a0004_IIP_Press_release_December_2025.pdf 9eadc31a40b3269fd9ff58f6573065716cd1573bf2bfdc7dd7253c349be6006a
2026-01 2026-03-02 2011-12 169.4 161.6 uploads/latestReleases/latest_release_1772446993082_bafbeab1-d887-4088-ad79-34bca753b231_IIP_Press_release_January_2026.pdf 03a1f4c99b8635fd1d6ee32b8381ecc875709fe674a10e0670b27f59907e9a58
2026-02 2026-03-30 2011-12 159.0 151.1 uploads/latestReleases/latest_release_1774865320639_b310863d-ad4a-47cb-b3c0-7eb7b56a2a5b_Press_release_IIP_February_2026.pdf 1b061d3e2e3f48359c4c15226ef3b763e53a21eaaf92ca845075d76f05e45dd6
2026-03 2026-04-28 2011-12 173.2 166.3 uploads/latestReleases/latest_release_1777370981972_ac151bbf-29ab-4f2c-a10e-bd727a4d3564_IIP_Press_release_March_2026.pdf 6562577de9c7c4b993328415f7782b4ad93b64c27b09718921e323baa1dab357
2026-04 2026-06-01 2022-23 118.9 113.4 uploads/latestReleases/latest_release_1786014640160_3fd04bad-3d94-472f-93ff-3f80cf2c86ce_latest_release_1780371708887_52b83604-666c-443a-82c6-4411103e2ede_Press_Release_IIP_2022-23f.pdf 02a5794ac6dc4e60156295e3b8b31fb0eae8aaa5a1d1ac0e1fff474183fb1dbc
2026-05 2026-06-29 2022-23 122.7 116.7 uploads/latestReleases/latest_release_1782727994645_1af6a37e-b7fb-4ee8-bf52-96fcea2a47e2_IIP_Press_release_May_2026.pdf 3cdcef9751b9d04093dda7ae87fed45e3c10d46ef6739093ea958c87b285f8db
2026-06 2026-07-28 2022-23 123.1 114.7 uploads/latestReleases/latest_release_1785234090071_a0da1e19-8970-4e3c-8188-3fd540cfa461_IIP_Press_release_Jun_2026.pdf 35510bea753fceee2d106fb0d463d4945ca404a8fb5013a5b3f96c05e12bd31a
2026-07 2026-08-28 2022-23 124.8 117.0 uploads/latestReleases/latest_release_1787912132242_3d2fc197-d8a9-48a0-840f-d0cdc12c6835_IIP_Press_Release_July_2026.pdf e1f956b082a4b64a8d4274fa457c7a3a394f60abd7189e533ad327f24178affe
2026-08 2026-09-28 2022-23 123.3 114.2 uploads/latestReleases/latest_release_1790590696008_1b346687-0a5f-445a-83a2-28283c586094_IIP_Press_Release_August_2026.pdf d15c7e41990e135213789ec83e422dd6138260cbeba9864acb7b66625f9e630e
2026-09 2026-10-28 2022-23 124.3 116.5 PIB/2329475 -
2026-10 2026-11-30 2022-23 126.3 111.6 PIB/2343772 -
"""


    def _entry():
        main()

    return _entry


# ================================================================================================
# 18  India WPI
#     original script: dataset_18_india_wholesale_price_index/18_download_india_wpi_daily.py
# ================================================================================================
@indicator('18', 'India WPI', 'dataset_18_india_wholesale_price_index', 'dataset_18_india_wholesale_price_index_daily/india_wpi_daily.csv')
def dataset_18_india_wholesale_price_index(here):
    """Dataset 18 | India WPI, daily information sets, 1990-01-01 through 2026-11-30.

    Run with Python 3.9+ on Windows, macOS or Linux. No pip packages are required
    for normal use. Output is a single CSV beside this script, in the directory
    dataset_18_india_wholesale_price_index_daily. The script never writes network
    downloads or logs into the output folder.

        python 18_download_india_wpi_daily_fixed.py
        python 18_download_india_wpi_daily_fixed.py --offline
        python 18_download_india_wpi_daily_fixed.py --self-test
        python 18_download_india_wpi_daily_fixed.py --refresh
        python 18_download_india_wpi_daily_fixed.py --start 2016-07-01 --end 2026-06-30
        python 18_download_india_wpi_daily_fixed.py --offline --input-dir saved_files

    Normal mode reads recent PIB bulletins and MoSPI series. --refresh requests
    all dated bulletins and historical API months again (hundreds of requests).
    Both compare against the included dated edition and use matching live data.
    Discrepancies are reported and the archived vintage is retained. --offline
    skips HTTP. FRED is unnecessary. The edition includes government observations
    and their source IDs, readable as plain text at the end of the script. For the
    scanned Economic Survey tables, the figures in the script were transcribed.
    Source URLs in the CSV let you audit the data.

    For original binary .xls files only, use python -m pip install xlrd
    --check-oea also reads the original OEA workbooks. --input-dir accepts
    downloaded .xls, .xlsx and HTML sheets, including files in subdirectories.
    --prefer-oea uses the more precise original 1981-82 history through March
    2000 if both early workbooks pass the full overlap and continuity tests.
    Without this option, output is reproducible across network outages.

    Interpretation (Indian calendar, start of day)
    * A date identifies when to use a monthly observation. There are no simulated
      daily prices. Each row repeats the last complete four-index observation.
    * From 15 Nov 2009 the effective date is the day AFTER the actual PIB release.
      Archived initial figures are preserved. An April 2020 partial bulletin
      lacked both headline and manufactured WPI. Keep the March set from 15 May
      through 15 June 2020 inclusive, with incomplete_release_hold=1 for that gap.
    * Earlier rows reconstruct monthly history. Assume one full intervening
      calendar month, for example Nov 1989 becomes usable on 1 Jan 1990. Their
      exact publication dates and first vintages are unverified. Default history
      uses Economic Survey (1981-82, major groups rounded to whole points) through
      March 1995. The MoSPI 1993-94 back series starts April 1995 so every annual
      comparison has a same-base prior year. It includes retrospective revisions.
    * For a backtest requiring dated releases use release_verified=1. For all
      four inflation rates printed directly in the same bulletin also select
      rates_method=PIB_TABLE. PIB_PLUS_MOSPI uses reported headline inflation
      plus group rates calculated from released levels and the same-base MoSPI
      levels twelve months earlier. Those historical denominators may be revised.
    * wpi_all_commodities is an index on wpi_base_year=100. Never compute returns
      across raw base changes. Use wpi_all_commodities_yoy_pct and the three
      group YoY columns as features. They are percentages, e.g. 9.24 means 9.24%.
      The remaining fields describe provenance and timing. Join to NAV by date,
      and split train/test chronologically. Repeated dates within a release are
      not independent measurements.
    """
    import argparse
    import bisect
    import csv
    import hashlib
    import html
    import io
    import json
    import math
    import os
    import re
    import sys
    import tempfile
    import time
    import zipfile
    from concurrent.futures import ThreadPoolExecutor
    from dataclasses import dataclass
    from datetime import date, timedelta
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.request import Request, urlopen
    from xml.etree import ElementTree as ET

    OUT_FILE = here / "dataset_18_india_wholesale_price_index_daily" / "india_wpi_daily.csv"
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)
    DAY = timedelta(days=1)
    HEADER = ("date", "wpi_all_commodities", "wpi_all_commodities_yoy_pct",
              "wpi_primary_articles_yoy_pct", "wpi_fuel_power_yoy_pct",
              "wpi_manufactured_products_yoy_pct", "wpi_base_year", "reference_month",
              "effective_date", "release_verified", "is_update_day", "days_since_update",
              "incomplete_release_hold", "rates_method", "source_url")
    SERIES = ("all", "primary", "fuel", "manufactured")
    BASES = ("1981-82", "1993-94", "2004-05", "2011-12", "2022-23")
    FIRST_MONTH = {"1993-94": (2000, 4), "2004-05": (2010, 8),
                   "2011-12": (2017, 4), "2022-23": (2026, 5)}
    OEA = "https://eaindustry.nic.in/"
    OEA_PATHS = ("indx_download_8182/monindx82_91.xls", "indx_download_8182/monindx92_2000.xls",
                 "indx_download_9394/month1.xls", "indx_download_9394/month2.xls",
                 "indx_download_0405/month2till2012.xls", "indx_download_0405/month2.xls",
                 "indx_download_1112/monthly_index_202606.xls",
                 "indx_download_2223/wpi_monthly_index_202611.xlsx")
    API = "https://api.mospi.gov.in/api/wpi/getWpiRecords?"
    SURVEY = "https://www.indiabudget.gov.in/budget_archive/"
    SURVEYS = {
        "89": "es1989-90/9%20Problems%20and%20Prospects.pdf#page=66",
        "90": "es1990-91/10%20Problems%20and%20Prospects.pdf#page=71",
        "91": "es1991-92_B/9%20Social%20Sectors.pdf#page=80",
        "92": "es1992-93/9%20Social%20Sector.pdf#page=91",
        "93": "es1993-94/9%20Social%20Sectors.pdf#page=82",
        "94": "es1994-95/9%20Social%20Sectors.pdf#page=83",
        "95": "es1995-96/10%20Social%20sectors.pdf#page=83",
    }
    # OEA headline weights in percent, ordered primary, fuel, manufactured.
    WEIGHTS = {"1981-82": (32.295, 10.663, 57.042), "1993-94": (22.025, 14.226, 63.749),
               "2004-05": (20.118, 14.910, 64.972), "2011-12": (22.618, 13.152, 64.231),
               "2022-23": (22.75730, 14.11433, 63.12837)}
    CODES = dict(zip(SERIES, ("1000000000", "1100000000", "1200000000", "1300000000")))

    def mi(y, m):
        return y * 12 + m - 1


    def ym(i):
        return divmod(i, 12)[0], divmod(i, 12)[1] + 1


    def label(i):
        return "%04d-%02d" % ym(i)


    def from_label(s):
        return mi(int(s[:4]), int(s[5:7]))


    def base_of(i):
        base = BASES[0]
        for name, first in FIRST_MONTH.items():
            if i >= mi(*first):
                base = name
        return base


    def require(ok, problem):
        if not ok:
            raise ValueError(problem)


    def gap(base, levels):
        return abs(sum(x * w for x, w in zip(levels[1:], WEIGHTS[base])) / 100 - levels[0])


    def validate(base, i, levels, tolerance=0.23):
        require(len(levels) == 4 and all(math.isfinite(x) and 0 < x < 5000 for x in levels),
                f"Invalid WPI levels, {base} {label(i)}")
        require(gap(base, levels) <= tolerance, f"Major groups fail the headline check, {base} {label(i)}")


    def yoy(values, previous):
        return tuple(round(100 * (x / y - 1), 2) for x, y in zip(values, previous))


    def pib_url(code):
        prefix = "https://www.pib.gov.in/"
        if len(code) == 7:
            return prefix + "PressReleasePage.aspx?PRID=" + code + "&lang=1&reg=3"
        return prefix + "newsite/PrintRelease.aspx?lang=2&reg=48&relid=" + code


    def api_url(base, i, page=1):
        y, m = ym(i)
        amount = {"1993-94": 7, "2004-05": 4, "2011-12": 200}[base]
        return (API + f"base_year={base}&year={y}&month_code={m}&limit={amount}"
                + (f"&page={page}" if page > 1 else ""))


    @dataclass(frozen=True)
    class Record:
        month: int
        effective: date
        base: str
        levels: tuple
        rates: tuple
        method: str
        source: str
        pid: str = ""


    def read_edition():
        """Validate the source months separately from the daily calendar."""
        for data, digest in ((ES_DATA, ES_HASH), (API_DATA, API_HASH), (PIB_DATA, PIB_HASH)):
            require(hashlib.sha256(data.encode()).hexdigest() == digest,
                    "Embedded source data changed. Restore the original Python file.")
        history, surveys, bulletins = {}, {}, {}
        for data in (ES_DATA, API_DATA):
            for line in data.splitlines():
                a, b, *nums = line.split()
                if a in BASES:
                    base, i = a, from_label(b)
                else:
                    base, i = BASES[0], from_label(a)
                    surveys[i] = SURVEY + SURVEYS[b]
                levels = tuple(map(float, nums))
                validate(base, i, levels, 0.56 if base == BASES[0] else 0.13)
                require((base, i) not in history, "Duplicate archive month " + line)
                history[base, i] = levels
        for base, start, end in zip(BASES, ("1988-11", "1994-04", "2005-01", "2016-04"),
                                    ("1995-03", "2010-08", "2017-03", "2020-05")):
            require({i for b, i in history if b == base} == set(range(from_label(start), from_label(end)+1)),
                    "Archive is missing months for " + base)
        for line in PIB_DATA.splitlines():
            m, published, code, *raw, method = line.split()
            i = from_label(m)
            d = date.fromisoformat(published)
            base = base_of(i)
            levels, rates = tuple(map(float, raw[:4])), tuple(map(float, raw[4:]))
            validate(base, i, levels, 0.13)
            require(i not in bulletins and mi(d.year, d.month) == i + 1 and code.isdigit(),
                    "Wrong release date or duplicate in " + line)
            require(method in ("PIB", "MIXED") and len(rates) == 4 and
                    all(math.isfinite(x) and -100 < x < 200 for x in rates), "Invalid rates in " + line)
            if method == "MIXED":
                require(yoy(levels, history[base, i - 12]) == rates,
                        "Prior-year level disagrees with the release for " + m)
            bulletins[i] = Record(i, d + DAY, base, levels, rates,
                                  "PIB_TABLE" if method == "PIB" else "PIB_PLUS_MOSPI",
                                  pib_url(code), code)
        expected = set(range(mi(2009, 10), mi(2026, 11))) - {mi(2020, 4)}
        require(set(bulletins) == expected, "An expected monthly bulletin is missing.")
        return history, surveys, bulletins


    # Optional Office of the Economic Adviser workbooks. The legacy readers also
    # accept HTML disguised as .xls and zipped XML .xlsx files without pandas.
    class NeedXlrd(RuntimeError):
        pass


    class _Tables(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.tables, self.stack = [], []

        def handle_starttag(self, tag, attrs):
            if tag == "table":
                self.stack.append([[], None, None])
            elif self.stack and tag == "tr":
                self._end_row()
                self.stack[-1][1] = []
            elif self.stack and tag in ("td", "th"):
                self._end_cell()
                if self.stack[-1][1] is None:
                    self.stack[-1][1] = []
                self.stack[-1][2] = []

        def handle_endtag(self, tag):
            if self.stack and tag in ("td", "th"):
                self._end_cell()
            elif self.stack and tag == "tr":
                self._end_row()
            elif self.stack and tag == "table":
                self._end_row()
                self.tables.append(self.stack.pop()[0])

        def handle_data(self, data):
            if self.stack and self.stack[-1][2] is not None:
                self.stack[-1][2].append(data)

        def _end_cell(self):
            top = self.stack[-1]
            if top[2] is not None:
                top[1].append(" ".join("".join(top[2]).split()))
                top[2] = None

        def _end_row(self):
            top = self.stack[-1]
            self._end_cell()
            if top[1]:
                top[0].append(top[1])
            top[1] = None


    def read_xlsx(raw):
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        book = zipfile.ZipFile(io.BytesIO(raw))
        names = book.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(book.read("xl/sharedStrings.xml")).iter(ns + "si"):
                shared.append("".join(t.text or "" for t in si.iter(ns + "t")))
        sheets = []
        for name in sorted(n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)):
            rows = []
            for row in ET.fromstring(book.read(name)).iter(ns + "row"):
                cells = {}
                for c in row.iter(ns + "c"):
                    col = 0
                    for ch in re.match(r"[A-Z]+", c.get("r", "A"))[0]:
                        col = col * 26 + ord(ch) - 64
                    kind, v = c.get("t"), c.find(ns + "v")
                    text = v.text if v is not None and v.text is not None else ""
                    if kind == "s" and text:
                        value = shared[int(text)]
                    elif kind == "inlineStr":
                        value = "".join(t.text or "" for t in c.iter(ns + "t"))
                    elif kind in ("str", "e", "b"):
                        value = text
                    else:
                        value = float(text) if text not in ("",) else ""
                    cells[col - 1] = value
                if cells:
                    rows.append([cells.get(j, "") for j in range(max(cells) + 1)])
            sheets.append(rows)
        return sheets


    def read_xls(raw):
        try:
            import xlrd
        except ImportError:
            raise NeedXlrd("this file is old Excel (.xls); install the reader once with:  python -m pip install xlrd") from None
        book = xlrd.open_workbook(file_contents=raw)
        sheets = []
        for sheet in book.sheets():
            rows = []
            for r in range(sheet.nrows):
                row = []
                for cell in sheet.row(r):
                    if cell.ctype == xlrd.XL_CELL_NUMBER:
                        row.append(float(cell.value))
                    elif cell.ctype == xlrd.XL_CELL_DATE:
                        y, m, d = xlrd.xldate_as_tuple(cell.value, book.datemode)[:3]
                        row.append("%04d-%02d-%02d" % (y, m, max(d, 1)))
                    else:
                        row.append(str(cell.value))
                rows.append(row)
            sheets.append(rows)
        return sheets


    def read_any(raw):
        if raw[:2] == b"PK":
            return read_xlsx(raw)
        if raw[:4] == b"\xd0\xcf\x11\xe0":
            return read_xls(raw)
        text = raw.decode("utf-8-sig", "replace")
        if re.search(r"<table[\s>]", text, re.I):          # .xls that is really an HTML table, or a saved page
            parser = _Tables()
            parser.feed(text)
            return [[[html.unescape(c) for c in row] for row in t] for t in parser.tables]
        return [list(csv.reader(io.StringIO(text)))]


    MONTHS = {m: k for k, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}


    def month_cell(cell):
        """'INDEX0482', 'INDX011992', 'Apr-23', '2023-04-01' or an Excel date number -> month index."""
        if isinstance(cell, float):
            if 20000 < cell < 80000 and cell.is_integer():
                d = date(1899, 12, 30) + timedelta(int(cell))
                return mi(d.year, d.month)
            return None
        s = re.sub(r"\s+", "", str(cell).upper())
        m = re.fullmatch(r"INDE?X(\d{2})(\d{4}|\d{2})", s)
        if m:
            mon, yr = int(m[1]), int(m[2])
            yr = yr if yr > 999 else yr + (1900 if yr >= 50 else 2000)
            return mi(yr, mon) if 1 <= mon <= 12 else None
        m = re.fullmatch(r"([A-Z]{3})[A-Z]*[-/.']?(\d{4}|\d{2})", s)
        if m and m[1] in MONTHS:
            yr = int(m[2])
            return mi(yr if yr > 999 else yr + (1900 if yr >= 50 else 2000), MONTHS[m[1]])
        m = re.fullmatch(r"(\d{4})-(\d{2})(-\d{2})?(T.*)?", s)
        if m and 1 <= int(m[2]) <= 12:
            return mi(int(m[1]), int(m[2]))
        return None


    def norm(cell):
        return " ".join(re.sub(r"[^A-Z0-9]+", " ", str(cell).upper()).split())


    def num(cell):
        if isinstance(cell, float):
            return cell
        try:
            return float(str(cell).replace(",", "").strip())
        except ValueError:
            return None


    def code_of(cell):
        value = num(cell)
        return str(int(value)) if value is not None and value.is_integer() else re.sub(r"\D", "", str(cell))


    def parse_sheet(rows):
        """Find the four aggregates by code, weight, name and the accounting identity.

    A legacy 1993-94 sheet can have NO weight column. Do not prefilter
    manufacturing rows by the literal 'MANUFACTURED PRODUCT'. In the final
    fallback inspect every complete candidate row. Never construct a missing
    manufactured index by solving for it. Accept only one distinct series that
    explains the headline across the entire sheet with the 1993-94 weights.
    """
        headers = []
        for pos, row in enumerate(rows[:80]):
            cols = {j: month_cell(v) for j, v in enumerate(row) if month_cell(v) is not None}
            if len(cols) >= 6:
                headers.append((len(cols), pos, cols))
        require(headers, "No usable month headings")
        _, pos, cols = max(headers, key=lambda x: x[0])
        months = tuple(cols.values())
        require(len(set(months)) == len(months), "Duplicate month heading")
        first = min(cols)
        body = [r for r in rows[pos+1:] if r]
        all_names = r"^(?:ALL\s*COMMODIT|WHOLESALE PRICE INDEX|GENERAL INDEX)"
        rx = {"primary": r"^(?:I |1 )?PRIMARY\s*ARTIC",
              "fuel": r"^(?:II |2 )?FUEL\b",
              "manufactured": r"^(?:III |3 )?(?:MANUF|MANUFA|MFG|MANU FACT)"}
        all_row = next((r for r in body if any(re.match(all_names, norm(c)) for c in r[:first])), None)
        require(all_row is not None, "No All Commodities row")
        code_col = next((j for j, c in enumerate(all_row[:first]) if code_of(c) == CODES["all"]), None)
        weight_col = next((j for j, c in enumerate(all_row[:first]) if j != code_col
                           and num(c) is not None and abs(num(c)-100) < 0.001), None)

        def vector(row):
            return tuple(num(row[j]) if j < len(row) else None for j in cols)

        def good(v):
            return all(k is not None and math.isfinite(k) and 0 < k < 5000 for k in v)

        top = vector(all_row)
        require(good(top), "Blank or invalid headline value")
        data = []
        for row in body:
            if row is all_row:
                continue
            vec = vector(row)
            if not good(vec):
                continue
            names = [re.sub(r"^(?:MAJOR GROUP |GROUP |[0-9]{4,} )", "", norm(c)) for c in row[:first]]
            code = code_of(row[code_col]) if code_col is not None and len(row) > code_col else ""
            wt = num(row[weight_col]) if weight_col is not None and len(row) > weight_col else None
            data.append((names, code, wt, vec))

        def candidates(key, expected):
            coded, weighted, named = set(), set(), set()
            for names, code, wt, v in data:
                if weight_col is not None:
                    if wt is None or abs(wt - expected) > 0.026:
                        continue
                    weighted.add(v)
                if code == CODES[key]:
                    coded.add(v)
                if any(re.match(rx[key], n) for n in names):
                    named.add(v)
            return coded or named or weighted

        def fits(p, f, m, weights):
            a, b, c = weights
            errors = [abs(t - (a*x + b*y + c*z)/100)
                      for t, x, y, z in zip(top, p, f, m)]
            return max(errors) <= 0.235 and sum(errors)/len(errors) <= 0.095

        if weight_col is None:
            require(mi(1994, 4) <= min(months) <= max(months) <= mi(2010, 8),
                    "Unrecognized unweighted WPI workbook")
            bases = ("1993-94",)
        else:
            bases = BASES
        hits = set()
        for base in bases:
            weights = WEIGHTS[base]
            primary, fuel, manufactured = (candidates(k, wt) for k, wt in zip(SERIES[1:], weights))
            if not primary or not fuel:
                continue
            for p in primary:
                for f in fuel:
                    valid = {m for m in manufactured if fits(p, f, m, weights)}
                    if not valid and base == "1993-94":
                        valid = {m for _, _, _, m in data if m not in (p, f, top) and fits(p, f, m, weights)}
                    for m in valid:
                        hits.add((base, p, f, m))
        require(len(hits) == 1, "No unique set of WPI groups passed the weights check")
        base, p, f, m = hits.pop()
        found = {key: dict(zip(months, vals)) for key, vals in zip(SERIES, (top, p, f, m))}
        # Use observed weights for identification. A no-weight workbook was
        # independently identified by the date range and full-series test above.
        weights = {}
        if weight_col is not None:
            weights["all"] = num(all_row[weight_col])
            for key, vals, wt in zip(SERIES[1:], (p, f, m), WEIGHTS[base]):
                weights[key] = next(r[2] for r in data if r[3] == vals and r[2] is not None and abs(r[2]-wt)<0.026)
        return found, weights


    def identify_base(found, weights):
        if weights:
            for base, ws in WEIGHTS.items():
                if all(abs(weights[k]-wt) < 0.026 for k, wt in zip(SERIES[1:], ws)):
                    return base
            raise ValueError("Weights do not identify an official WPI base")
        require(mi(1994, 4) <= min(found["all"]) <= max(found["all"]) <= mi(2010, 8),
                "Unrecognized sheet without weights")
        return "1993-94"


    def parse_file(raw):
        errors = []
        for rows in read_any(raw):
            try:
                found, weights = parse_sheet(rows)
                return identify_base(found, weights), found
            except ValueError as exc:
                errors.append(str(exc))
        raise ValueError("; ".join(dict.fromkeys(errors)) or "no sheet")


    def fetch(url, timeout=10):
        req = Request(url, headers={"User-Agent": "Mozilla/5.0 (India WPI research)",
                                    "Accept-Encoding": "identity"})
        with urlopen(req, timeout=timeout) as res:
            raw = res.read(16_000_001)
        require(0 < len(raw) <= 16_000_000, "Unexpected download size")
        return raw


    def api_month(row, base):
        require(row["base_year"] == base, "MoSPI returned the wrong base year")
        return mi(int(row["year"]), MONTHS[row["month"].strip().upper()[:3]])


    def api_values(base, i, get):
        """Read a MoSPI month. 1993 data has four identically named fuel series."""
        records = []
        for page in ((1, 5) if base == "2011-12" else (1,)):
            payload = json.loads(get(api_url(base, i, page)))
            require(payload.get("statusCode") and payload["meta_data"]["page"] == page, "MoSPI paging error")
            records.extend(payload["data"])
        groups = [[], [], [], []]
        for row in records:
            require(api_month(row, base) == i, "MoSPI returned a different observation month")
            if any(row.get(k) for k in ("group", "sub_group", "subgroup", "sub_sub_group", "sub_subgroup", "item")):
                continue
            name = norm(row.get("major_group") or row.get("majorgroup"))
            for j, prefix in enumerate(("WHOLESALE PRICE INDEX", "PRIMARY ARTIC", "FUEL", "MANUF")):
                if name.startswith(prefix):
                    groups[j].append(float(row["index_value"]))
        require(all(groups) and all(len(groups[k]) == 1 for k in (0, 1, 3)), "MoSPI group labels changed")
        # The API lists the aggregate before its fuel components. Confirm it via
        # the accounting identity. Reject inconsistent responses without guessing.
        vector = tuple(g[0] for g in groups)
        validate(base, i, vector, 0.13)
        return vector


    def api_headlines(base, get):
        code = 1 if base in BASES[1:3] else 1000000000
        raw = get(API + f"base_year={base}&major_group_code={code}&limit=200")
        source = json.loads(raw)
        months = {}
        for row in source["data"]:
            i = api_month(row, base)
            require(i not in months and norm(row.get("major_group") or row.get("majorgroup")) == "WHOLESALE PRICE INDEX",
                    "Unexpected duplicate or non-headline row")
            months[i] = float(row["index_value"])
        require(months, "MoSPI returned no indices")
        return months


    def check_workbook(raw, history):
        base, data = parse_file(raw)
        rows = {}
        for i in sorted(data["all"]):
            v = tuple(data[k][i] for k in SERIES)
            validate(base, i, v, 0.235)
            if (base, i) in history:
                known = history[base, i]
                if base == "1981-82":     # survey groups are rounded to whole points
                    require(abs(v[0]-known[0]) < 0.16 and all(abs(x-y) <= 0.61 for x,y in zip(v[1:],known[1:])),
                            "Early OEA and Economic Survey levels differ at " + label(i))
                elif base == "1993-94":
                    require(max(abs(x-y) for x,y in zip(v,known)) < 0.11,
                            "OEA and MoSPI differ at " + label(i))
            rows[i] = v
        return base, rows


    def collect_workbooks(history, args, get):
        """Keep workbook identities separate even when both are called month2.xls."""
        work = []
        if args.input_dir:
            require(args.input_dir.is_dir(), f"Input directory does not exist: {args.input_dir}")
            for p in sorted(args.input_dir.rglob("*")):
                if p.is_file() and p.suffix.lower() in (".xls", ".xlsx", ".htm", ".html") and not p.name.startswith("~$"):
                    work.append((str(p), p))
        if not args.offline:
            if args.check_oea:
                work.extend((path, OEA+path) for path in OEA_PATHS)
            elif args.prefer_oea:
                work.extend((path, OEA+path) for path in OEA_PATHS[:2])
        precise = {}
        for name, location in work:
            try:
                raw = location.read_bytes() if isinstance(location, Path) else get(location)
                base, rows = check_workbook(raw, history)
                if base == BASES[0]:
                    require(all(i not in precise or v == precise[i] for i,v in rows.items()),
                            "Overlapping OEA workbooks disagree")
                    precise.update(rows)
                print(f"  {name}  |  {base}  |  {len(rows)} checked months")
            except Exception as exc:
                print(f"  Workbook skipped ({name}). {str(exc)[:120]}. Using checked source records.")
        if args.prefer_oea:
            span = range(mi(1988,11), mi(2000,4))
            if all(i in precise for i in span):
                require(all(0.88 <= precise[i][0]/precise[i-1][0] <= 1.12 for i in span[1:]),
                        "Unexpected month-to-month jump in original OEA history")
                print("Using checked full-precision OEA indices through March 2000.")
                return precise
            print("Incomplete 1981-82 workbooks. Retaining the full published archive edition.")
        return {}


    def live_checks(history, bulletins, args, get):
        """One failed server cannot erase a month or cause an open-ended fill."""
        jobs = [("headline", b) for b in BASES[1:]]
        if args.refresh:
            jobs += [("month", k) for k in sorted(history) if k[0] != BASES[0]]
            jobs += [("press", i) for i in sorted(bulletins)]
        else:
            jobs += [("month", ("1993-94", i)) for i in (mi(1994,4), mi(2000,3), mi(2009,9))]
            jobs += [("press", i) for i in (mi(2009,10), mi(2026,5), mi(2026,9), mi(2026,10))]
        jobs.append(("partial", mi(2020,4)))

        def task(job):
            kind, key = job
            try:
                if args.refresh:
                    time.sleep(0.25)
                if kind == "month":
                    item = api_values(*key, get)
                    require(item == history[key], "Changed archive values")
                elif kind == "headline":
                    item = api_headlines(key, get)
                    expected = {i:v[0] for (b,i),v in history.items() if b == key}
                    if key == BASES[-1]:
                        expected = {mi(2026,9):112.5, mi(2026,10):113.3}
                    require(all(item.get(i) == v for i,v in expected.items()), "Changed or incomplete MoSPI history")
                elif kind == "partial":
                    raw = get(pib_url("1623753"))
                    parser = PressText()
                    parser.feed(raw.decode("utf-8", "replace"))
                    parser.close()
                    msg = " ".join(" ".join(parser.parts).lower().split())
                    require("all commodities wpi could not be computed" in msg and "14 may 2020" in msg,
                            "Unexpected partial bulletin")
                    item = True
                else:
                    ref = bulletins[key]
                    item = press_extract(get(ref.source), ref, history)
                    require(item == ref, "Release has changed since collection")
                return item, ""
            except Exception as exc:
                return None, f"{type(exc).__name__} {str(exc)[:92]}"

        failures = []
        matched_months, matched_releases = {}, {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            for n, ((kind, key), (item, error)) in enumerate(zip(jobs, pool.map(task, jobs)), 1):
                if error:
                    failures.append(f"{kind} {label(key) if isinstance(key, int) else key}  {error}")
                elif kind == "month":
                    matched_months[key] = item
                elif kind == "press":
                    matched_releases[key] = item
                if args.refresh and n % 50 == 0:
                    print(f"  Checked {n}/{len(jobs)} source requests", flush=True)
        # Update only after all concurrent readers have finished.
        history.update(matched_months)
        bulletins.update(matched_releases)
        print(f"  Matched {len(jobs)-len(failures)}/{len(jobs)} live checks.")
        if failures:
            print("  Retained the checked edition for unavailable or changed responses.")
            for msg in failures[:4]:
                print("   ", msg)
            if len(failures)>4:
                print(f"    and {len(failures)-4} more.")
        return len(failures)


    # Dated PIB releases. Use the printed YoY rate wherever a full table exists.
    # Headline and group comparisons for 2010-08 to 2011-03 in newer MoSPI files
    # can differ from the contemporary release due to revisions.
    GROUPS = (r"all\s+commodit(?:ies|y)", r"primary\s+articles?",
              r"fuel\s*(?:(?:and|&)\s*power|[,]?\s*power[\s,]*light[\s,]+(?:and|&)\s*lubricants?)",
              r"manufactur(?:ed|ing)\s+products?")


    class PressText(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.visible = self.hidden = False
            self.parts = []

        def handle_starttag(self, tag, attrs):
            if tag == "body":
                self.visible = True
            if tag in ("style", "script"):
                self.hidden = True

        def handle_endtag(self, tag):
            if tag == "body":
                self.visible = False
            if tag in ("style", "script"):
                self.hidden = False

        def handle_data(self, data):
            if self.visible and not self.hidden:
                self.parts.append(data)


    def table_rows(pattern, text, weight):
        f = pattern + r"\s+" + str(int(weight)) + r"(?:\.\d+)?\s+((?:-?\d+(?:\.\d+)?\s+){1,16})"
        return [tuple(map(float, a[1].split())) for a in re.finditer(f, text)]


    def press_extract(raw, rec, history):
        """Parse the HTML into a new Record. Caller checks it against the dated archive."""
        page = PressText()
        page.feed(raw.decode("utf-8", "replace"))
        page.close()
        t = " ".join(" ".join(page.parts).lower().split())
        stamp = re.search(r"(\d{1,2})[ -]([a-z]{3,10})[ ,-]+(20\d\d)\s+\d{1,2}:\d{1,2}", t)
        require(stamp, "No official posting date")
        published = date(int(stamp[3]), MONTHS[stamp[2][:3].upper()], int(stamp[1]))
        require(published + DAY == rec.effective, "PIB posting date changed")
        if rec.month == mi(2020, 5):
            t = t.replace(" - - ",  " ")
        t = re.sub(r"\(\s*-\s*\)\s*|(?<![a-z0-9])[-−–]\s+(?=\d)", "-", t)
        i, base = rec.month, rec.base
        levels, rates = [], []
        weights = (100,) + WEIGHTS[base]
        tables = [table_rows(k, t, wt) for k, wt in zip(GROUPS, weights)]
        if i >= mi(2026, 5):
            # The WPI level and growth tables precede the separate PPI tables.
            for rows in tables:
                levels.append(rows[0][5])
                rates.append(rows[1][5])
        elif i >= mi(2020, 6):
            for rows in tables:
                row = next(a for a in rows if len(a) >= 6 and a[4] > 48)
                levels.append(row[4])
                rates.append(row[5])
        elif i == mi(2020, 5):
            # The preceding month's two missing entries are dashes. Take the
            # final two numeric fields of the row, preserving negative signs.
            for k, wt in zip(GROUPS, weights):
                a = re.search(k + r"\s+" + str(int(wt)) + r"(?:\.\d+)?\s+([0-9.\- ]+)", t)
                require(a, "Missing table in May 2020 release")
                vals = re.findall(r"-?\d+(?:\.\d+)?", a[1])
                levels.append(float(vals[-2]))
                rates.append(float(vals[-1]))
        elif rec.method == "PIB_TABLE":
            for rows in tables:
                levels.append(rows[0][0])
                rates.append(rows[0][6])
        else:
            for j, k in enumerate(GROUPS):
                pat = k + (r"\s*[\(\[:]?[\s]*weight" if j else "")
                start = re.search(pat, t)
                require(start, "Missing group narrative")
                section = t[start.end():start.end()+1000]
                if i == mi(2018, 10) and j == 3:
                    # A mineral oils sentence precedes the major group total.
                    section = section[section.index("the index for this major group"):]
                hit = re.search(r"(?:\bto |\blevel of |\bat )(\d{2,3}(?:\.\d+)?)\s*(?:\(\s*provi|\.)", section[:285])
                require(hit, "Missing index in group narrative")
                levels.append(float(hit[1]))
            headline = re.search(r"(?:stood at|remained unchanged at|declined to)\s*\(?\s*(-?\s*\d+(?:\.\d+)?)",
                                 t[t.index("annual rate of inflation"):])
            require(headline, "Missing annual rate in narrative")
            rates = [float(headline[1].replace(" ", ""))] + list(yoy(levels, history[base, i-12])[1:])
        validate(base, i, levels, 0.13)
        return Record(i, published + DAY, base, tuple(levels), tuple(rates), rec.method, rec.source, rec.pid)


    def calendar_records(history, surveys, bulletins, precise):
        records = []
        for i in range(mi(1989, 11), mi(2009, 10)):
            if precise and i < mi(2000, 4):
                base = BASES[0]
                levels, last_year = precise[i], precise[i-12]
                source = OEA + OEA_PATHS[int(i >= mi(1992,1))]
                method = "OEA_HISTORY"
            else:
                if i < mi(1995, 4):
                    base, method, source = BASES[0], "SURVEY_ROUNDED", surveys[i]
                else:
                    base, method = BASES[1], "MOSPI_HISTORY"
                    source = api_url(base, i)
                levels, last_year = history[base, i], history[base, i-12]
            effective = date(*ym(i+2), 1)
            records.append(Record(i, effective, base, levels, yoy(levels, last_year), method, source))
        records.extend(bulletins[i] for i in sorted(bulletins))
        expected = [i for i in range(mi(1989,11),mi(2026,11)) if i != mi(2020,4)]
        require([r.month for r in records] == expected, "Missing or duplicate observation month")
        for j, r in enumerate(records):
            require(r.effective > date(*ym(r.month+1),1)-DAY, "Index used before month-end")
            require(r.pid or r.effective == date(*ym(r.month+2),1), "Wrong historical effective date")
            if j:
                distance = (r.effective-records[j-1].effective).days
                limit = 65 if r.month == mi(2020,5) else 40
                require(1 <= distance <= limit, "Gap between updates at " + label(r.month))
            require(len(r.rates)==4 and all(math.isfinite(x) and -100 < x < 200 for x in r.rates),
                    "Invalid annual growth rates at " + label(r.month))
        require(records[0].effective == DEFAULT_START and records[-1].effective == date(2026,11,17)
                and records[-1].levels[0] == 113.3 and records[-1].rates == (12.29, 9.24, 32.84, 9.54),
                "The calendar endpoints differ from the checked edition")
        return records


    def output_rows(records, start, end):
        dates = [r.effective for r in records]
        for offset in range((end-start).days+1):
            dt = start + timedelta(days=offset)
            k = bisect.bisect_right(dates, dt)-1
            require(k >= 0, "No prior information. Cannot fill from the future.")
            r = records[k]
            age = (dt-r.effective).days
            partial = date(2020,5,15) <= dt <= date(2020,6,15)
            require(0 <= age <= (61 if partial else 40), f"Stale release at {dt}")
            require(not partial or r.month == mi(2020,3), "Unexpected COVID gap handling")
            yield (dt.isoformat(), f"{r.levels[0]:.1f}", *(f"{v:.2f}" for v in r.rates),
                   r.base, label(r.month), r.effective.isoformat(), str(int(bool(r.pid))),
                   str(int(age == 0)), str(age), str(int(partial)), r.method, r.source)


    def verify_written(path, records, start, end):
        """Reopen the temporary file, then check dates and field values before replacing."""
        count = dated = held = 0
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            require(tuple(next(reader, ())) == HEADER, "Invalid output columns")
            for expected in output_rows(records, start, end):
                row = next(reader, [])
                require(tuple(row)==expected and all(x.strip() for x in row), "Incomplete row " + expected[0])
                require(row[0] == (start + timedelta(days=count)).isoformat(), "Duplicate or missing calendar date")
                require(all(math.isfinite(float(x)) for x in row[1:6]) and float(row[1]) > 0,
                        "Non-finite data on " + row[0])
                require(row[8] <= row[0] and row[7] < row[0][:7], "Future month or effective date")
                count += 1
                dated += int(row[9])
                held += int(row[12])
            require(next(reader, None) is None, "Extra calendar rows")
        require(count == (end-start).days+1, "Unexpected row count")
        if (start, end)==(DEFAULT_START, DEFAULT_END):
            require(count == 13483 and held == 32, "Unexpected date range or partial-release hold")
        return count, dated, held


    def write_csv(path, records, start, end):
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                                             dir=path.parent, prefix=".wpi-", suffix=".tmp",
                                             delete=False) as stream:
                temporary = Path(stream.name)
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(HEADER)
                writer.writerows(output_rows(records, start, end))
            result = verify_written(temporary, records, start, end)
            os.replace(temporary, path)
            return result
        except PermissionError as exc:
            raise RuntimeError(f"Close {path.name} in Excel and check the folder is writable.") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)


    def run(args):
        require(DEFAULT_START <= args.start <= args.end <= DEFAULT_END,
                "Choose an inclusive date range within 1990-01-01 to 2026-11-30.")
        require(1 <= args.timeout <= 120, "Timeout must be between 1 and 120 seconds.")
        print("Step 1/3   Validating the dated WPI archive", flush=True)
        history, surveys, bulletins = read_edition()
        print("Step 2/3   Checking data sources", flush=True)

        def get(url):
            return fetch(url, timeout=args.timeout)

        if args.offline:
            print("  Offline mode. Using the checked edition and any supplied workbooks.")
        else:
            live_checks(history, bulletins, args, get)
        precise = collect_workbooks(history, args, get)
        records = calendar_records(history, surveys, bulletins, precise)
        print("Step 3/3   Building and verifying the daily CSV", flush=True)
        path = args.output_dir.resolve() / OUT_FILE.name
        count, dated, held = write_csv(path, records, args.start, args.end)
        print(f"  {count:,} consecutive daily rows  |  {args.start} to {args.end}")
        print(f"  {dated:,} days with dated releases  |  {count-dated:,} historical proxy days")
        print(f"  {held} days after a partial bulletin  |  0 blanks  |  0 duplicate dates")
        print(f"  Saved {path}")


    def main():
        cli = argparse.ArgumentParser(description="Daily India WPI features from published monthly data")
        cli.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        cli.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        cli.add_argument("--input-dir", type=Path, help="check OEA Excel files in this folder and its subfolders")
        cli.add_argument("--output-dir", type=Path, default=OUT_FILE.parent, help="target directory for the single CSV")
        cli.add_argument("--timeout", type=int, default=12, help="HTTP timeout in seconds per request")
        mode = cli.add_mutually_exclusive_group()
        mode.add_argument("--offline", action="store_true", help="do not access the internet")
        mode.add_argument("--refresh", action="store_true", help="re-fetch all available MoSPI months and PIB bulletins")
        cli.add_argument("--check-oea", action="store_true", help="also fetch and validate the eight OEA spreadsheets")
        cli.add_argument("--prefer-oea", action="store_true", help="prefer complete original 1981-82 history if verified")
        cli.add_argument("--self-test", action="store_true", help="test the parser, archive and calendar without writing output")
        args = cli.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args)


    def self_test():
        """Regression fixtures use published MoSPI observations, including decoys."""
        history, surveys, bulletins = read_edition()
        base = "1993-94"
        for y in (1994, 2003):
            span = range(mi(y,4), mi(y+1,4))
            header = ["COMM_NAME", "COMM_CODE"] + ["INDX%02d%04d" % (ym(i)[1], ym(i)[0]) for i in span]
            names = ("ALL COMMODITIES", "I. PRIMARY ARTICLE", "II. FUEL POWER LIGHT & LUBRICANTS",
                     "III. Manufacutred items")
            rows = [header]
            for j, name in enumerate(names):
                rows.append([name, CODES[SERIES[j]]] + [history[base,i][j] for i in span])
            rows.insert(4, ["III. MANUFACTURED PRODUCTS (subgroup)", "1301000001"] + [99.0]*12)
            expected = {i:history[base,i][3] for i in span}
            for unknown in (False, True):
                if unknown:
                    rows[-1][:2] = ["III. legacy total", ""]
                data, weights = parse_sheet(rows)
                require(identify_base(data, weights)==base and data["manufactured"] == expected,
                        "Regression in 1993-94 aggregate recognition")
            try:
                parse_sheet(rows[:-1])
            except ValueError:
                pass
            else:
                raise RuntimeError("Parser accepted a subgroup in place of missing manufacturing data.")
        records = calendar_records(history, surveys, bulletins, {})
        rows = {r[0]:r for r in output_rows(records, DEFAULT_START, DEFAULT_END)}
        require(len(rows)==13483 and all(all(r) for r in rows.values()), "Calendar failed")
        require(sum(int(r[12]) for r in rows.values()) == 32, "Partial-release duration failed")
        for day, month in (("1990-01-01","1989-11"),("2009-11-14","2009-09"),("2009-11-15","2009-10"),
                           ("2017-05-12","2017-03"),("2017-05-13","2017-04"),
                           ("2020-06-15","2020-03"),("2020-06-16","2020-05"),
                           ("2026-06-15","2026-04"),("2026-06-16","2026-05"),
                           ("2026-11-16","2026-09"),("2026-11-17","2026-10"),("2026-11-30","2026-10")):
            require(rows[day][7] == month, "Unexpected information at " + day)
        print("PASS | 1993-94 parser, source checks, release dates, base changes, COVID hold, 13,483 dates")



    # Fixed edition. SHA-256 protects against accidental edits or a truncated copy.

    # month survey edition, then all / primary / fuel / manufactured levels
    ES_DATA = """1988-11 89 155.7 165.0 150.0 152.0
1988-12 89 154.9 162.0 151.0 152.0
1989-01 89 155.8 160.0 154.0 154.0
1989-02 89 155.9 159.0 154.0 155.0
1989-03 89 156.6 157.0 155.0 157.0
1989-04 90 158.4 156.0 155.0 161.0
1989-05 90 160.3 159.0 155.0 162.0
1989-06 90 161.6 161.0 156.0 163.0
1989-07 90 163.6 163.0 156.0 165.0
1989-08 90 166.7 167.0 156.0 168.0
1989-09 90 168.3 168.0 156.0 171.0
1989-10 90 168.3 167.0 156.0 171.0
1989-11 90 167.3 165.0 157.0 171.0
1989-12 90 166.6 162.0 157.0 171.0
1990-01 90 168.0 165.0 157.0 172.0
1990-02 90 168.8 165.0 157.0 173.0
1990-03 90 170.1 166.0 161.0 174.0
1990-04 91 172.8 170.0 166.0 176.0
1990-05 91 174.3 174.0 166.0 176.0
1990-06 91 176.9 179.0 166.0 178.0
1990-07 91 179.3 183.0 166.0 180.0
1990-08 91 180.2 184.0 167.0 181.0
1990-09 91 180.9 184.0 167.0 182.0
1990-10 91 183.3 185.0 177.0 184.0
1990-11 91 185.1 187.0 186.0 184.0
1990-12 91 186.6 189.0 186.0 186.0
1991-01 91 189.6 193.0 187.0 188.0
1991-02 91 191.6 197.0 188.0 190.0
1991-03 91 191.7 196.0 189.0 190.0
1991-04 92 192.8 197.0 189.0 191.0
1991-05 92 194.8 200.0 190.0 193.0
1991-06 92 198.4 207.0 190.0 195.0
1991-07 92 202.8 213.0 191.0 199.0
1991-08 92 209.2 221.0 197.0 205.0
1991-09 92 210.4 222.0 198.0 206.0
1991-10 92 210.2 221.0 199.0 206.0
1991-11 92 212.4 227.0 200.0 207.0
1991-12 92 213.2 228.0 202.0 207.0
1992-01 92 215.3 229.0 210.0 209.0
1992-02 92 216.4 229.0 210.0 210.0
1992-03 92 217.7 227.0 214.0 213.0
1992-04 93 219.4 227.0 214.0 216.0
1992-05 93 221.6 229.0 214.0 219.0
1992-06 93 224.1 233.0 214.0 221.0
1992-07 93 226.6 238.0 214.0 223.0
1992-08 93 228.8 241.0 214.0 225.0
1992-09 93 230.7 238.0 225.0 228.0
1992-10 93 232.4 237.0 235.0 229.0
1992-11 93 231.7 236.0 235.0 229.0
1992-12 93 231.4 235.0 235.0 229.0
1993-01 93 231.6 235.0 237.0 229.0
1993-02 93 232.8 235.0 243.0 230.0
1993-03 93 233.1 233.0 246.0 231.0
1993-04 94 234.6 234.0 249.0 232.0
1993-05 94 237.0 237.0 252.0 234.0
1993-06 94 239.8 242.0 253.0 236.0
1993-07 94 243.1 248.0 254.0 239.0
1993-08 94 247.0 253.0 254.0 242.0
1993-09 94 250.9 256.0 263.0 246.0
1993-10 94 252.2 259.0 266.0 246.0
1993-11 94 251.6 257.0 266.0 246.0
1993-12 94 251.7 257.0 267.0 246.0
1994-01 94 252.7 255.0 269.0 248.0
1994-02 94 254.8 256.0 277.0 250.0
1994-03 94 257.6 258.0 278.0 254.0
1994-04 95 262.3 266.0 278.0 257.0
1994-05 95 265.4 272.0 277.0 259.0
1994-06 95 268.1 277.0 278.0 261.0
1994-07 95 271.3 282.0 279.0 264.0
1994-08 95 272.1 281.0 280.0 266.0
1994-09 95 273.2 281.0 280.0 267.0
1994-10 95 274.7 282.0 281.0 270.0
1994-11 95 276.2 285.0 281.0 270.0
1994-12 95 279.9 290.0 281.0 274.0
1995-01 95 283.3 295.0 281.0 277.0
1995-02 95 284.7 295.0 283.0 279.0
1995-03 95 284.9 292.0 285.0 281.0"""
    ES_HASH = "33c5c0c9871a0325d24598b4ebac46406378818737051eb2e0b2f99de084f2c4"

    # base month, then the four MoSPI index levels
    API_DATA = """1993-94 1994-04 107.5 107.9 108.4 107.1
1993-94 1994-05 108.3 109.4 108.3 107.9
1993-94 1994-06 110.0 113.1 108.6 109.3
1993-94 1994-07 111.1 114.5 109.0 110.5
1993-94 1994-08 111.8 116.6 109.0 110.8
1993-94 1994-09 111.9 115.3 109.0 111.3
1993-94 1994-10 112.7 115.8 109.1 112.4
1993-94 1994-11 113.2 116.8 109.1 112.9
1993-94 1994-12 114.5 117.8 109.1 114.6
1993-94 1995-01 116.2 120.3 109.1 116.3
1993-94 1995-02 116.9 121.8 109.1 116.9
1993-94 1995-03 116.9 120.7 109.1 117.3
1993-94 1995-04 119.3 123.5 114.5 119.0
1993-94 1995-05 120.2 123.6 114.5 120.2
1993-94 1995-06 120.7 124.7 114.5 120.7
1993-94 1995-07 121.8 127.0 114.5 121.7
1993-94 1995-08 121.8 127.3 114.5 121.6
1993-94 1995-09 121.9 127.2 114.5 121.6
1993-94 1995-10 122.2 127.2 114.5 122.2
1993-94 1995-11 122.5 127.4 114.5 122.6
1993-94 1995-12 122.1 125.2 114.5 122.7
1993-94 1996-01 122.0 123.2 114.5 123.3
1993-94 1996-02 122.1 123.2 114.7 123.4
1993-94 1996-03 122.2 123.6 114.7 123.4
1993-94 1996-04 123.7 128.0 116.9 123.7
1993-94 1996-05 124.5 131.5 117.0 123.8
1993-94 1996-06 125.1 134.7 117.0 123.6
1993-94 1996-07 127.0 135.8 128.1 123.7
1993-94 1996-08 127.8 137.7 129.1 124.1
1993-94 1996-09 128.1 137.5 129.1 124.6
1993-94 1996-10 127.8 136.8 129.3 124.3
1993-94 1996-11 128.0 137.2 129.9 124.4
1993-94 1996-12 128.5 138.2 130.0 124.9
1993-94 1997-01 128.3 137.3 130.0 124.8
1993-94 1997-02 128.8 138.5 130.0 125.2
1993-94 1997-03 128.8 136.3 130.0 126.0
1993-94 1997-04 130.9 138.9 138.8 126.5
1993-94 1997-05 130.8 136.3 138.8 127.1
1993-94 1997-06 131.4 136.9 138.8 127.9
1993-94 1997-07 131.6 137.7 138.8 127.9
1993-94 1997-08 132.0 139.7 138.8 127.8
1993-94 1997-09 132.9 138.6 147.4 127.8
1993-94 1997-10 133.4 140.1 147.5 127.8
1993-94 1997-11 133.1 137.9 147.3 128.2
1993-94 1997-12 133.7 139.3 147.3 128.6
1993-94 1998-01 134.8 144.4 147.3 128.7
1993-94 1998-02 134.2 141.8 147.5 128.6
1993-94 1998-03 134.4 141.7 147.9 128.8
1993-94 1998-04 136.9 146.6 149.3 130.8
1993-94 1998-05 138.2 149.7 149.0 131.8
1993-94 1998-06 139.8 154.5 148.9 132.8
1993-94 1998-07 140.9 158.5 147.4 133.4
1993-94 1998-08 140.6 156.9 147.5 133.4
1993-94 1998-09 140.8 157.9 147.5 133.4
1993-94 1998-10 142.0 162.8 147.5 133.6
1993-94 1998-11 142.6 165.2 147.5 133.7
1993-94 1998-12 142.1 160.9 147.5 134.4
1993-94 1999-01 140.9 155.3 145.3 135.0
1993-94 1999-02 141.4 153.5 151.8 135.0
1993-94 1999-03 141.6 152.8 152.4 135.4
1993-94 1999-04 142.4 156.7 152.6 135.2
1993-94 1999-05 142.8 155.3 152.7 136.3
1993-94 1999-06 143.3 156.5 153.3 136.6
1993-94 1999-07 143.7 157.9 153.5 136.6
1993-94 1999-08 144.6 160.6 154.3 136.8
1993-94 1999-09 145.3 160.7 157.5 137.3
1993-94 1999-10 146.9 161.1 164.9 137.9
1993-94 1999-11 147.0 160.2 167.2 137.9
1993-94 1999-12 146.1 156.2 167.2 137.9
1993-94 2000-01 145.9 155.3 167.7 137.8
1993-94 2000-02 146.4 155.9 170.5 137.8
1993-94 2000-03 149.5 159.5 182.8 138.6
1993-94 2000-04 151.7 161.6 193.8 139.0
1993-94 2000-05 151.8 162.5 193.6 138.9
1993-94 2000-06 152.7 164.6 194.3 139.2
1993-94 2000-07 153.1 163.9 194.5 140.1
1993-94 2000-08 153.4 162.8 195.6 140.7
1993-94 2000-09 154.7 161.9 202.8 141.6
1993-94 2000-10 157.9 164.1 219.0 142.2
1993-94 2000-11 158.2 163.1 220.0 142.7
1993-94 2000-12 158.5 162.3 217.9 143.9
1993-94 2001-01 158.6 161.4 219.6 144.0
1993-94 2001-02 158.6 160.7 223.0 143.6
1993-94 2001-03 159.1 161.4 222.8 144.2
1993-94 2001-04 159.9 165.1 222.7 144.2
1993-94 2001-05 160.3 167.1 222.6 144.1
1993-94 2001-06 160.8 169.7 222.5 144.0
1993-94 2001-07 161.1 168.6 222.3 144.9
1993-94 2001-08 161.7 169.4 226.1 144.6
1993-94 2001-09 161.7 170.2 226.3 144.3
1993-94 2001-10 162.5 170.8 230.4 144.4
1993-94 2001-11 162.3 170.0 230.6 144.4
1993-94 2001-12 161.8 169.3 229.0 144.2
1993-94 2002-01 161.0 166.4 228.1 144.2
1993-94 2002-02 160.8 166.7 227.3 143.9
1993-94 2002-03 161.9 167.3 233.0 144.1
1993-94 2002-04 162.3 169.0 230.4 144.9
1993-94 2002-05 162.8 168.9 230.4 145.5
1993-94 2002-06 164.7 171.9 233.8 146.8
1993-94 2002-07 165.6 172.3 238.4 147.1
1993-94 2002-08 167.1 175.4 237.8 148.5
1993-94 2002-09 167.4 176.1 238.8 148.6
1993-94 2002-10 167.5 175.2 240.9 148.4
1993-94 2002-11 167.8 176.5 240.8 148.5
1993-94 2002-12 167.2 174.7 238.8 148.6
1993-94 2003-01 167.8 173.8 241.8 149.2
1993-94 2003-02 169.4 176.5 244.3 150.3
1993-94 2003-03 171.6 177.9 254.1 151.0
1993-94 2003-04 173.1 179.9 254.2 152.6
1993-94 2003-05 173.4 180.8 247.6 154.3
1993-94 2003-06 173.5 183.8 246.1 153.8
1993-94 2003-07 173.4 180.5 249.3 154.1
1993-94 2003-08 173.7 178.6 249.5 155.1
1993-94 2003-09 175.6 181.2 254.6 156.1
1993-94 2003-10 176.1 183.2 253.9 156.3
1993-94 2003-11 176.9 183.3 255.2 157.2
1993-94 2003-12 176.8 180.8 257.1 157.6
1993-94 2004-01 178.7 182.2 261.7 159.0
1993-94 2004-02 179.8 182.4 262.2 160.6
1993-94 2004-03 179.8 180.8 262.6 161.0
1993-94 2004-04 180.9 183.8 263.3 161.6
1993-94 2004-05 182.1 187.2 264.3 162.0
1993-94 2004-06 185.2 190.5 269.9 164.5
1993-94 2004-07 186.6 189.7 274.9 165.9
1993-94 2004-08 188.4 192.1 279.6 166.8
1993-94 2004-09 189.4 192.8 281.9 167.7
1993-94 2004-10 188.9 191.3 281.9 167.4
1993-94 2004-11 190.2 191.4 290.7 167.3
1993-94 2004-12 188.8 186.3 288.5 167.3
1993-94 2005-01 188.6 184.6 288.1 167.7
1993-94 2005-02 188.8 184.1 289.6 168.0
1993-94 2005-03 189.4 183.9 289.8 169.0
1993-94 2005-04 191.6 187.7 292.9 170.4
1993-94 2005-05 192.1 188.8 293.1 170.8
1993-94 2005-06 193.2 190.9 298.2 170.6
1993-94 2005-07 194.6 193.1 304.3 170.7
1993-94 2005-08 195.3 193.8 304.1 171.5
1993-94 2005-09 197.2 196.0 312.9 171.7
1993-94 2005-10 197.8 197.9 312.8 172.2
1993-94 2005-11 198.2 199.9 312.3 172.1
1993-94 2005-12 197.2 195.4 310.9 172.5
1993-94 2006-01 196.3 194.8 310.8 171.3
1993-94 2006-02 196.4 192.9 314.1 171.4
1993-94 2006-03 196.8 191.9 315.5 171.9
1993-94 2006-04 199.0 195.8 317.0 173.8
1993-94 2006-05 201.3 200.6 320.1 175.1
1993-94 2006-06 203.1 205.0 324.7 175.3
1993-94 2006-07 204.0 202.8 326.9 177.0
1993-94 2006-08 205.3 204.9 328.8 177.8
1993-94 2006-09 207.8 211.7 330.3 179.1
1993-94 2006-10 208.7 213.3 328.9 180.2
1993-94 2006-11 209.1 214.0 326.7 181.1
1993-94 2006-12 208.4 213.0 322.3 181.5
1993-94 2007-01 208.8 214.2 322.1 181.7
1993-94 2007-02 208.9 215.0 319.8 182.0
1993-94 2007-03 209.8 214.6 319.8 183.5
1993-94 2007-04 211.5 219.2 320.4 184.6
1993-94 2007-05 212.3 220.9 322.1 184.8
1993-94 2007-06 212.3 220.6 322.0 184.9
1993-94 2007-07 213.6 224.5 321.9 185.7
1993-94 2007-08 213.8 223.8 322.4 186.1
1993-94 2007-09 215.1 226.0 321.9 187.5
1993-94 2007-10 215.2 223.8 323.7 188.0
1993-94 2007-11 215.9 223.9 327.1 188.3
1993-94 2007-12 216.4 222.5 331.7 188.6
1993-94 2008-01 218.1 224.6 334.5 189.9
1993-94 2008-02 219.9 230.6 335.3 190.4
1993-94 2008-03 225.5 235.9 341.5 196.1
1993-94 2008-04 228.5 238.6 342.9 199.5
1993-94 2008-05 231.1 241.9 347.0 201.5
1993-94 2008-06 237.4 243.9 374.4 204.5
1993-94 2008-07 240.0 248.7 377.2 206.3
1993-94 2008-08 241.2 249.3 377.9 207.9
1993-94 2008-09 241.5 252.2 375.3 208.0
1993-94 2008-10 239.0 251.5 369.2 205.7
1993-94 2008-11 234.2 250.9 348.0 203.0
1993-94 2008-12 229.7 247.3 331.0 201.1
1993-94 2009-01 228.9 248.6 328.8 199.9
1993-94 2009-02 227.6 246.4 323.9 199.5
1993-94 2009-03 228.2 248.2 321.0 200.6
1993-94 2009-04 231.5 254.4 323.4 203.0
1993-94 2009-05 234.3 257.2 325.7 205.9
1993-94 2009-06 235.0 259.8 327.5 205.8
1993-94 2009-07 238.7 267.7 338.1 206.5
1993-94 2009-08 240.8 269.2 342.9 208.1
1993-94 2009-09 242.6 273.4 344.6 209.1
1993-94 2009-10 242.5 273.3 344.6 209.0
1993-94 2009-11 247.2 285.9 345.4 211.8
1993-94 2009-12 248.3 287.1 350.6 212.0
1993-94 2010-01 250.5 287.0 355.5 214.5
1993-94 2010-02 250.5 285.8 357.0 214.5
1993-94 2010-03 253.4 293.5 361.8 215.4
1993-94 2010-04 257.5 297.8 365.1 219.6
1993-94 2010-05 260.4 304.7 372.5 220.1
1993-94 2010-06 261.0 306.9 373.5 219.9
1993-94 2010-07 263.3 309.3 386.4 219.9
1993-94 2010-08 264.2 312.0 386.3 220.4
2004-05 2005-01 101.0 97.7 105.9 100.8
2004-05 2005-02 101.1 97.5 106.4 100.9
2004-05 2005-03 101.4 98.1 106.4 101.3
2004-05 2005-04 102.7 99.1 107.1 102.8
2004-05 2005-05 102.5 98.9 107.2 102.4
2004-05 2005-06 102.9 101.1 108.9 102.1
2004-05 2005-07 104.0 104.6 112.2 102.0
2004-05 2005-08 104.1 105.2 112.1 102.0
2004-05 2005-09 104.9 105.8 115.7 102.1
2004-05 2005-10 105.4 107.5 116.6 102.1
2004-05 2005-11 105.5 108.2 116.5 102.2
2004-05 2005-12 104.9 105.3 116.3 102.1
2004-05 2006-01 105.4 106.1 116.1 102.6
2004-05 2006-02 105.6 105.5 116.9 103.1
2004-05 2006-03 105.7 104.3 117.3 103.5
2004-05 2006-04 107.8 106.7 117.6 105.9
2004-05 2006-05 108.7 108.4 118.5 106.5
2004-05 2006-06 109.9 111.3 121.5 106.8
2004-05 2006-07 110.8 112.5 122.5 107.5
2004-05 2006-08 111.5 114.5 122.9 108.1
2004-05 2006-09 112.2 115.6 123.6 108.4
2004-05 2006-10 112.7 117.5 123.4 108.6
2004-05 2006-11 112.6 117.6 122.6 108.7
2004-05 2006-12 112.2 117.0 120.3 108.9
2004-05 2007-01 112.4 116.2 120.3 109.5
2004-05 2007-02 112.6 117.0 119.2 109.7
2004-05 2007-03 112.8 117.6 118.6 110.0
2004-05 2007-04 114.5 120.8 118.8 111.6
2004-05 2007-05 114.7 121.2 118.9 111.7
2004-05 2007-06 114.8 121.1 118.9 111.9
2004-05 2007-07 115.7 124.2 119.1 112.2
2004-05 2007-08 116.0 125.2 119.5 112.3
2004-05 2007-09 116.0 125.3 119.4 112.4
2004-05 2007-10 116.3 124.7 119.8 113.0
2004-05 2007-11 116.8 125.6 120.8 113.2
2004-05 2007-12 116.7 123.2 122.1 113.5
2004-05 2008-01 117.5 121.2 122.8 115.1
2004-05 2008-02 119.0 124.8 124.0 116.0
2004-05 2008-03 121.5 128.9 127.4 117.8
2004-05 2008-04 123.5 132.1 130.2 119.2
2004-05 2008-05 124.1 134.2 131.4 119.2
2004-05 2008-06 127.3 138.3 141.7 120.7
2004-05 2008-07 128.6 141.1 143.2 121.4
2004-05 2008-08 128.9 139.2 145.6 121.8
2004-05 2008-09 128.5 138.3 144.6 121.8
2004-05 2008-10 128.7 140.8 143.1 121.6
2004-05 2008-11 126.9 141.4 136.2 120.2
2004-05 2008-12 124.5 137.5 129.1 119.3
2004-05 2009-01 124.4 137.2 127.2 119.8
2004-05 2009-02 123.3 134.4 124.0 119.7
2004-05 2009-03 123.5 135.8 123.1 119.8
2004-05 2009-04 125.0 140.8 124.2 120.2
2004-05 2009-05 125.9 143.3 124.8 120.8
2004-05 2009-06 126.8 146.5 125.7 121.0
2004-05 2009-07 128.2 149.3 130.5 121.1
2004-05 2009-08 129.6 152.9 131.5 122.0
2004-05 2009-09 130.3 153.0 132.9 122.6
2004-05 2009-10 131.0 155.3 133.4 122.9
2004-05 2009-11 132.9 161.6 134.7 123.6
2004-05 2009-12 133.4 162.2 135.0 124.2
2004-05 2010-01 135.2 164.9 135.8 125.9
2004-05 2010-02 135.2 163.6 136.6 126.1
2004-05 2010-03 136.3 165.9 140.1 126.2
2004-05 2010-04 138.6 171.0 141.1 127.9
2004-05 2010-05 139.1 172.6 142.8 127.9
2004-05 2010-06 139.8 176.0 143.2 127.8
2004-05 2010-07 141.0 177.8 147.8 128.1
2004-05 2010-08 141.1 177.3 148.0 128.3
2004-05 2010-09 142.0 180.8 147.6 128.7
2004-05 2010-10 142.9 183.4 148.1 129.2
2004-05 2010-11 143.8 185.3 148.6 129.8
2004-05 2010-12 146.0 192.0 150.2 130.9
2004-05 2011-01 148.0 195.3 151.3 132.6
2004-05 2011-02 148.1 189.6 153.5 134.0
2004-05 2011-03 149.5 188.2 157.6 135.6
2004-05 2011-04 152.1 196.8 159.5 136.6
2004-05 2011-05 152.4 194.9 160.4 137.4
2004-05 2011-06 153.1 195.9 161.6 137.9
2004-05 2011-07 154.2 198.2 165.6 138.0
2004-05 2011-08 154.9 199.4 167.1 138.4
2004-05 2011-09 156.2 202.9 168.3 139.0
2004-05 2011-10 157.0 203.5 170.0 139.6
2004-05 2011-11 157.4 201.8 171.6 140.4
2004-05 2011-12 157.3 198.9 172.7 140.9
2004-05 2012-01 158.7 200.7 177.0 141.5
2004-05 2012-02 159.3 203.0 176.7 141.8
2004-05 2012-03 161.0 207.8 177.8 142.6
2004-05 2012-04 163.5 215.6 178.8 143.8
2004-05 2012-05 163.9 215.0 178.9 144.6
2004-05 2012-06 164.7 215.0 181.1 145.3
2004-05 2012-07 165.8 219.1 179.5 146.1
2004-05 2012-08 167.3 221.8 181.7 147.2
2004-05 2012-09 168.8 221.6 188.5 148.0
2004-05 2012-10 168.5 219.4 189.8 147.9
2004-05 2012-11 168.8 221.1 188.7 148.0
2004-05 2012-12 168.8 219.9 190.4 148.0
2004-05 2013-01 170.3 223.6 193.4 148.5
2004-05 2013-02 170.9 224.4 195.5 148.6
2004-05 2013-03 170.1 223.1 191.6 148.7
2004-05 2013-04 171.3 226.5 193.7 149.1
2004-05 2013-05 171.4 227.3 191.9 149.3
2004-05 2013-06 173.2 233.9 194.7 149.5
2004-05 2013-07 175.5 240.3 199.9 149.9
2004-05 2013-08 179.0 251.9 204.7 150.6
2004-05 2013-09 180.7 252.7 210.6 151.5
2004-05 2013-10 180.7 251.4 209.8 152.1
2004-05 2013-11 181.5 254.9 209.6 152.3
2004-05 2013-12 179.6 243.7 211.1 152.5
2004-05 2014-01 179.0 238.8 212.4 152.9
2004-05 2014-02 179.5 238.5 212.6 153.6
2004-05 2014-03 180.3 239.4 214.2 154.2
2004-05 2014-04 180.8 242.4 211.8 154.6
2004-05 2014-05 182.0 246.8 212.1 155.1
2004-05 2014-06 183.0 250.3 212.3 155.4
2004-05 2014-07 185.0 256.6 214.6 156.0
2004-05 2014-08 185.9 261.2 214.0 156.1
2004-05 2014-09 185.0 257.8 213.4 156.0
2004-05 2014-10 183.7 253.3 210.8 155.9
2004-05 2014-11 181.2 250.8 200.1 155.2
2004-05 2014-12 178.7 244.4 194.6 154.7
2004-05 2015-01 177.3 242.1 189.0 154.5
2004-05 2015-02 175.6 240.9 181.2 154.0
2004-05 2015-03 176.1 239.0 188.0 153.9
2004-05 2015-04 176.4 243.6 184.3 153.9
2004-05 2015-05 178.0 244.2 192.1 154.3
2004-05 2015-06 179.1 249.1 193.5 154.2
2004-05 2015-07 177.6 246.4 189.8 153.6
2004-05 2015-08 176.5 250.2 179.3 153.0
2004-05 2015-09 176.5 251.9 175.6 153.3
2004-05 2015-10 176.9 253.4 176.4 153.3
2004-05 2015-11 177.5 256.2 178.1 153.0
2004-05 2015-12 176.8 255.6 176.8 152.4
2004-05 2016-01 175.4 252.5 170.3 152.7
2004-05 2016-02 174.1 245.8 168.4 153.2
2004-05 2016-03 175.3 246.1 172.4 154.1
2004-05 2016-04 177.8 251.9 175.4 155.5
2004-05 2016-05 180.2 257.6 180.9 156.1
2004-05 2016-06 182.9 265.5 188.0 156.2
2004-05 2016-07 184.2 270.4 187.9 156.6
2004-05 2016-08 183.3 269.6 182.2 156.8
2004-05 2016-09 183.2 265.4 185.5 157.2
2004-05 2016-10 183.6 264.0 187.4 157.8
2004-05 2016-11 183.5 261.2 190.7 157.8
2004-05 2016-12 183.3 257.9 192.1 158.2
2004-05 2017-01 185.1 258.2 201.2 158.8
2004-05 2017-02 185.5 258.9 203.8 158.7
2004-05 2017-03 185.8 259.2 203.7 158.9
2011-12 2016-04 109.0 126.1 78.3 109.2
2011-12 2016-05 110.4 128.8 81.3 109.8
2011-12 2016-06 111.7 132.0 85.2 110.0
2011-12 2016-07 111.8 131.8 84.7 110.3
2011-12 2016-08 111.2 131.4 81.1 110.2
2011-12 2016-09 111.4 130.6 83.2 110.4
2011-12 2016-10 111.5 129.1 84.6 110.8
2011-12 2016-11 111.9 128.8 87.3 111.0
2011-12 2016-12 111.7 126.8 88.4 111.1
2011-12 2017-01 112.6 126.7 93.1 111.6
2011-12 2017-02 113.0 127.0 94.5 111.8
2011-12 2017-03 113.2 127.1 93.6 112.3
2011-12 2017-04 113.2 127.4 91.7 112.6
2011-12 2017-05 112.9 126.6 90.9 112.6
2011-12 2017-06 112.7 126.5 89.6 112.6
2011-12 2017-07 113.9 132.6 88.4 112.6
2011-12 2017-08 114.8 135.3 89.1 112.8
2011-12 2017-09 114.9 131.5 91.9 113.7
2011-12 2017-10 115.6 133.9 93.8 113.7
2011-12 2017-11 116.4 136.0 94.6 114.0
2011-12 2017-12 115.7 131.7 95.5 114.2
2011-12 2018-01 116.0 129.9 97.5 114.9
2011-12 2018-02 116.1 128.0 98.8 115.5
2011-12 2018-03 116.3 128.2 98.0 115.8
2011-12 2018-04 117.3 130.7 99.0 116.3
2011-12 2018-05 118.3 131.4 102.4 116.9
2011-12 2018-06 119.1 132.5 104.4 117.3
2011-12 2018-07 119.9 135.3 104.4 117.7
2011-12 2018-08 120.1 135.2 104.9 117.8
2011-12 2018-09 120.9 135.5 107.8 118.4
2011-12 2018-10 122.0 137.2 111.3 118.9
2011-12 2018-11 121.6 136.8 109.3 118.8
2011-12 2018-12 119.7 133.5 102.8 118.3
2011-12 2019-01 119.2 133.8 99.3 118.1
2011-12 2019-02 119.5 134.1 100.5 118.2
2011-12 2019-03 119.9 134.5 102.5 118.3
2011-12 2019-04 121.1 139.3 102.8 118.5
2011-12 2019-05 121.6 140.3 104.4 118.6
2011-12 2019-06 121.5 141.0 102.2 118.5
2011-12 2019-07 121.3 142.8 100.6 118.0
2011-12 2019-08 121.5 144.0 101.2 117.8
2011-12 2019-09 121.3 143.0 100.6 117.9
2011-12 2019-10 122.0 145.5 102.3 117.8
2011-12 2019-11 122.3 147.2 101.3 117.8
2011-12 2019-12 123.0 148.9 103.2 118.0
2011-12 2020-01 123.4 147.2 104.7 118.8
2011-12 2020-02 122.2 142.8 103.6 118.8
2011-12 2020-03 120.4 137.4 99.5 118.6
2011-12 2020-04 119.2 137.8 89.8 118.7
2011-12 2020-05 117.5 137.3 80.3 118.2"""
    API_HASH = "c90ae2cb2aa8783ad0fe37fcf0b707de367224c7df31db8427e179aa4045c60d"

    # month release_date PIB_ID, four levels, four YoY percentages, method
    PIB_DATA = """2009-10 2009-11-14 54098 242.2 273.4 345.0 208.5 1.34 8.71 -6.55 1.36 MIXED
2009-11 2009-12-14 55751 245.4 280.6 344.9 211.1 4.78 11.84 -0.89 3.99 PIB
2009-12 2010-01-14 56915 246.5 284.1 345.2 211.5 7.31 14.88 4.29 5.17 MIXED
2010-01 2010-02-15 57849 248.5 284.7 351.5 213.0 8.56 14.52 6.90 6.55 PIB
2010-02 2010-03-15 59559 250.1 284.7 356.9 214.3 9.89 15.54 10.19 7.42 PIB
2010-03 2010-04-15 60323 250.8 283.2 361.8 214.9 9.90 14.10 12.71 7.13 PIB
2010-04 2010-05-14 61830 253.7 289.7 364.0 216.6 9.59 13.88 12.55 6.70 PIB
2010-05 2010-06-14 62520 258.1 299.9 368.2 219.1 10.16 16.60 13.05 6.41 PIB
2010-06 2010-07-14 63230 259.8 302.1 374.4 219.5 10.55 16.28 14.32 6.66 PIB
2010-07 2010-08-16 64794 262.5 307.7 386.4 219.2 9.97 14.94 14.29 6.15 PIB
2010-08 2010-09-13 65725 140.3 177.0 148.0 127.2 8.51 15.76 12.55 4.78 PIB
2010-09 2010-10-15 66351 141.1 179.7 147.6 127.6 8.62 17.45 11.06 4.59 PIB
2010-10 2010-11-15 67032 141.7 181.2 148.1 128.0 8.58 16.68 11.02 4.75 PIB
2010-11 2010-12-14 68486 142.3 182.6 148.6 128.4 7.48 13.00 10.32 4.56 PIB
2010-12 2011-01-14 69058 144.1 188.9 150.1 128.9 8.43 16.46 11.19 4.46 PIB
2011-01 2011-02-14 69793 145.9 193.4 151.3 129.9 8.23 17.28 11.41 3.75 PIB
2011-02 2011-03-14 70910 146.0 187.8 152.3 131.6 8.31 14.79 11.49 4.94 PIB
2011-03 2011-04-15 71633 148.0 187.4 158.2 133.4 8.98 12.96 12.92 6.21 PIB
2011-04 2011-05-16 72133 150.6 191.6 159.9 135.8 8.66 12.05 13.32 6.18 PIB
2011-05 2011-06-14 72670 151.7 192.1 160.4 137.2 9.06 11.30 12.32 7.27 PIB
2011-06 2011-07-14 73233 153.0 197.5 161.6 137.3 9.44 12.22 12.85 7.43 PIB
2011-07 2011-08-16 74552 154.0 197.9 165.6 137.7 9.22 11.30 12.04 7.49 PIB
2011-08 2011-09-14 75947 154.9 199.6 167.0 138.3 9.78 12.58 12.84 7.79 PIB
2011-09 2011-10-14 76650 155.8 202.2 168.4 138.6 9.72 11.84 14.09 7.69 PIB
2011-10 2011-11-14 77141 156.8 204.3 170.0 139.1 9.73 11.40 14.79 7.66 PIB
2011-11 2011-12-14 78631 156.9 201.1 171.6 139.8 9.11 8.53 15.48 7.70 PIB
2011-12 2012-01-16 79587 156.9 197.9 172.6 140.6 7.47 3.07 14.91 7.41 PIB
2012-01 2012-02-14 80296 157.7 199.7 172.8 141.2 6.55 2.25 14.21 6.49 PIB
2012-02 2012-03-14 80860 158.4 201.5 173.2 141.7 6.95 6.28 12.83 5.75 PIB
2012-03 2012-04-16 82277 159.8 206.3 174.0 142.2 6.89 9.62 10.41 4.87 PIB
2012-04 2012-05-14 83693 163.1 215.9 177.1 143.6 7.23 9.71 11.03 5.12 PIB
2012-05 2012-06-14 84869 163.9 216.1 178.9 144.3 7.55 10.88 11.53 5.02 PIB
2012-06 2012-07-16 85348 164.2 216.4 178.2 144.8 7.25 10.46 10.27 5.00 PIB
2012-07 2012-08-14 86092 164.8 218.8 175.5 145.7 6.87 10.39 5.98 5.58 PIB
2012-08 2012-09-14 87744 166.6 219.5 181.0 146.9 7.55 10.08 8.32 6.14 PIB
2012-09 2012-10-15 88391 168.4 220.7 188.3 147.7 7.81 8.77 11.88 6.26 PIB
2012-10 2012-11-14 89029 168.7 220.2 189.9 147.9 7.45 8.21 11.71 5.95 PIB
2012-11 2012-12-14 90657 168.8 220.8 188.8 148.0 7.24 9.42 10.02 5.41 PIB
2012-12 2013-01-14 91548 168.6 220.0 188.9 148.0 7.18 10.61 9.38 5.04 PIB
2013-01 2013-02-14 92218 169.2 221.4 189.5 148.3 6.62 10.31 7.06 4.81 PIB
2013-02 2013-03-14 93638 170.2 222.7 195.2 148.2 6.84 9.70 10.47 4.51 PIB
2013-03 2013-04-15 94679 170.6 223.6 195.9 148.4 5.96 7.60 10.18 4.07 PIB
2013-04 2013-05-14 95962 171.5 228.0 194.6 148.7 4.89 5.75 8.84 3.41 PIB
2013-05 2013-06-14 96570 171.6 229.3 192.0 149.1 4.70 6.65 7.32 3.11 PIB
2013-06 2013-07-15 97205 172.7 232.5 194.0 149.3 4.86 8.14 7.12 2.75 PIB
2013-07 2013-08-14 98203 175.4 238.8 199.8 150.2 5.79 8.99 11.31 2.81 PIB
2013-08 2013-09-16 99383 177.5 247.8 202.3 150.0 6.10 11.72 11.34 1.90 PIB
2013-09 2013-10-14 100027 179.7 251.6 207.5 151.0 6.46 13.54 10.08 2.03 MIXED
2013-10 2013-11-14 100585 180.3 251.6 209.4 151.6 7.00 14.68 10.33 2.50 PIB
2013-11 2013-12-16 101764 181.5 256.3 209.6 151.9 7.52 15.92 11.08 2.64 PIB
2013-12 2014-01-15 102496 179.2 243.6 211.3 151.9 6.16 10.78 10.98 2.64 PIB
2014-01 2014-02-14 103679 178.9 238.9 212.8 152.6 5.05 6.84 10.03 2.76 PIB
2014-02 2014-03-14 104601 178.9 238.6 212.6 152.7 4.68 6.33 8.75 2.76 MIXED
2014-03 2014-04-15 104844 179.8 240.2 213.1 153.5 5.70 7.66 11.22 3.23 MIXED
2014-04 2014-05-15 105074 180.2 242.5 211.0 153.8 5.20 7.06 8.93 3.15 PIB
2014-05 2014-06-16 105660 181.7 246.8 212.1 154.6 6.01 8.58 10.53 3.55 MIXED
2014-06 2014-07-14 106531 182.6 249.9 212.3 154.9 5.43 6.84 9.04 3.61 MIXED
2014-07 2014-08-14 108698 184.6 256.6 214.7 155.4 5.19 6.78 7.40 3.67 MIXED
2014-08 2014-09-15 109672 185.7 261.7 214.0 155.8 3.74 3.89 4.54 3.45 PIB
2014-09 2014-10-14 110502 185.0 258.2 213.4 155.8 2.38 2.18 1.33 2.84 MIXED
2014-10 2014-11-14 111388 183.9 255.0 210.7 155.8 1.77 1.43 0.43 2.43 MIXED
2014-11 2014-12-15 113323 181.5 252.4 199.3 155.4 0.00 -0.98 -4.91 2.04 PIB
2014-12 2015-01-14 114613 179.8 249.0 194.6 154.9 0.11 2.17 -7.82 1.57 PIB
2015-01 2015-02-16 115490 178.3 246.6 189.7 154.5 -0.39 3.27 -10.69 1.05 PIB
2015-02 2015-03-16 117077 175.8 241.9 181.3 154.1 -2.06 1.43 -14.72 0.33 PIB
2015-03 2015-04-15 118252 176.1 239.6 187.3 153.9 -2.33 0.08 -12.56 -0.19 PIB
2015-04 2015-05-14 121724 176.0 241.8 184.2 153.8 -2.65 -0.25 -13.03 -0.52 PIB
2015-05 2015-06-15 122502 177.7 244.9 189.8 154.1 -2.36 -0.77 -10.51 -0.64 PIB
2015-06 2015-07-14 123237 178.6 248.4 191.0 154.2 -2.40 -0.76 -10.03 -0.77 PIB
2015-07 2015-08-14 125033 177.5 247.2 187.1 153.7 -4.05 -3.66 -12.81 -1.47 PIB
2015-08 2015-09-14 126869 176.7 251.5 178.7 153.1 -4.95 -3.71 -16.50 -1.92 PIB
2015-09 2015-10-14 128693 176.6 252.4 175.6 153.3 -4.54 -2.09 -17.71 -1.73 MIXED
2015-10 2015-11-16 130506 176.7 252.4 176.4 153.3 -3.81 -0.36 -16.32 -1.67 PIB
2015-11 2015-12-14 133148 177.6 256.5 177.9 153.0 -1.99 2.27 -11.09 -1.42 PIB
2015-12 2016-01-14 134458 177.4 257.8 176.8 152.6 -0.73 5.48 -9.15 -1.36 PIB
2016-01 2016-02-15 136406 175.7 253.3 171.6 152.7 -0.90 4.63 -9.21 -1.17 PIB
2016-02 2016-03-14 137868 174.0 244.7 169.6 153.1 -0.91 1.58 -6.40 -0.58 PIB
2016-03 2016-04-18 138939 174.6 244.1 172.4 153.7 -0.85 2.13 -8.30 -0.13 PIB
2016-04 2016-05-16 145370 177.0 249.3 175.4 155.0 0.34 2.34 -4.83 0.71 PIB
2016-05 2016-06-14 146163 179.4 255.3 180.3 155.7 0.79 4.55 -6.14 0.91 PIB
2016-06 2016-07-14 147067 182.0 262.8 186.5 156.0 1.62 5.50 -3.62 1.17 PIB
2016-07 2016-08-16 148939 183.9 269.5 187.9 156.4 3.55 9.38 -1.00 1.82 PIB
2016-08 2016-09-14 149753 183.1 268.9 182.2 156.7 3.74 7.47 1.62 2.42 PIB
2016-09 2016-10-14 151650 182.8 263.9 185.4 157.1 3.57 4.76 5.58 2.48 PIB
2016-10 2016-11-15 153610 182.9 261.8 187.3 157.4 3.39 3.31 6.18 2.67 PIB
2016-11 2016-12-14 155317 183.1 259.4 190.7 157.9 3.15 1.25 7.07 3.20 PIB
2016-12 2017-01-16 1480551 182.8 256.3 192.1 158.0 3.39 0.27 8.65 3.67 PIB
2017-01 2017-02-14 1482657 184.6 255.7 201.2 158.8 5.25 1.27 18.14 3.99 PIB
2017-02 2017-03-14 1484262 185.5 258.1 203.8 158.8 6.55 5.00 21.02 3.66 PIB
2017-03 2017-04-17 1488001 185.3 257.5 203.7 158.7 5.70 4.63 18.16 2.99 PIB
2017-04 2017-05-12 1489733 113.2 128.4 92.8 112.1 3.85 1.82 18.52 2.66 PIB
2017-05 2017-06-14 1492722 112.8 126.5 90.8 112.6 2.17 -1.79 11.69 2.55 PIB
2017-06 2017-07-14 1495584 112.7 126.9 89.7 112.5 0.90 -3.86 5.28 2.27 PIB
2017-07 2017-08-14 1499510 113.9 132.4 88.4 112.7 1.88 0.46 4.37 2.18 PIB
2017-08 2017-09-14 1502807 114.8 134.9 89.2 112.9 3.24 2.66 9.99 2.45 PIB
2017-09 2017-10-16 1506198 114.3 130.8 90.7 113.4 2.60 0.15 9.01 2.72 PIB
2017-10 2017-11-14 1509388 115.5 133.4 93.5 113.7 3.59 3.33 10.52 2.62 PIB
2017-11 2017-12-14 1512564 116.3 135.6 95.0 113.9 3.93 5.28 8.82 2.61 PIB
2017-12 2018-01-15 1516690 115.7 131.7 96.5 114.0 3.58 3.86 9.16 2.61 PIB
2018-01 2018-02-15 1520628 115.8 129.7 96.9 114.7 2.84 2.37 4.08 2.78 PIB
2018-02 2018-03-14 1524258 115.8 128.0 98.1 115.2 2.48 0.79 3.81 3.04 PIB
2018-03 2018-04-16 1529178 116.0 127.4 98.0 115.7 2.47 0.24 4.70 3.03 PIB
2018-04 2018-05-14 1532007 116.8 129.2 98.9 116.1 3.18 1.41 7.85 3.11 PIB
2018-05 2018-06-14 1535439 117.9 130.6 101.1 116.8 4.43 3.16 11.22 3.73 PIB
2018-06 2018-07-16 1538718 119.2 133.2 104.1 117.3 5.77 5.30 16.18 4.17 PIB
2018-07 2018-08-14 1542941 119.7 134.9 104.4 117.4 5.09 1.73 18.10 4.26 PIB
2018-08 2018-09-14 1546110 120.0 135.1 104.9 117.8 4.53 -0.15 17.73 4.43 PIB
2018-09 2018-10-15 1549686 120.8 135.4 107.2 118.5 5.13 2.97 16.65 4.22 PIB
2018-10 2018-11-14 1552685 121.7 136.3 111.1 118.8 5.28 1.79 18.44 4.49 MIXED
2018-11 2018-12-14 1555904 121.8 137.2 110.0 118.8 4.64 0.88 16.28 4.21 PIB
2018-12 2019-01-14 1559805 120.1 134.7 103.5 118.3 3.80 2.28 8.38 3.59 PIB
2019-01 2019-02-14 1564435 119.2 134.5 99.3 117.9 2.76 3.54 1.85 2.61 PIB
2019-02 2019-03-14 1568802 119.5 134.2 101.0 118.1 2.93 4.84 2.23 2.25 PIB
2019-03 2019-04-15 1570588 120.0 134.7 103.3 118.3 3.18 5.07 5.41 2.16 PIB
2019-04 2019-05-14 1571959 120.9 139.2 102.8 118.3 3.07 6.50 3.84 1.72 MIXED
2019-05 2019-06-14 1574562 121.2 139.5 103.4 118.4 2.45 6.16 0.98 1.28 MIXED
2019-06 2019-07-15 1578696 121.5 141.4 102.1 118.4 2.02 6.72 -2.20 0.94 MIXED
2019-07 2019-08-14 1581917 121.2 142.1 100.6 118.1 1.08 5.03 -3.64 0.34 MIXED
2019-08 2019-09-16 1585140 121.4 143.9 100.7 117.8 1.08 6.43 -4.00 0.00 MIXED
2019-09 2019-10-14 1587992 121.3 143.0 100.2 117.9 0.33 5.54 -7.05 -0.42 MIXED
2019-10 2019-11-14 1591541 122.2 146.0 102.1 117.9 0.16 6.41 -8.27 -0.84 MIXED
2019-11 2019-12-16 1596551 122.3 147.3 101.3 117.8 0.58 7.68 -7.32 -0.84 MIXED
2019-12 2020-01-14 1599332 122.8 148.8 101.3 118.0 2.59 11.46 -1.46 -0.25 MIXED
2020-01 2020-02-14 1603162 122.9 147.2 102.7 118.5 3.10 10.01 3.42 0.34 MIXED
2020-02 2020-03-16 1606507 122.2 143.1 103.9 118.7 2.26 6.71 3.38 0.42 MIXED
2020-03 2020-04-15 1614627 121.1 139.5 100.7 118.7 1.00 3.72 -1.76 0.34 MIXED
2020-05 2020-06-15 1631626 117.7 136.2 83.7 118.1 -3.21 -2.92 -19.83 -0.42 PIB
2020-06 2020-07-14 1638494 119.3 139.3 88.3 118.6 -1.81 -1.21 -13.60 0.08 PIB
2020-07 2020-08-14 1645696 120.6 143.7 90.7 118.6 -0.58 0.63 -9.84 0.51 PIB
2020-08 2020-09-14 1653939 121.7 146.3 91.4 119.3 0.16 1.60 -9.68 1.27 PIB
2020-09 2020-10-14 1664248 122.9 150.3 91.0 119.8 1.32 5.10 -9.54 1.61 PIB
2020-10 2020-11-16 1673119 123.8 152.4 91.1 120.3 1.48 4.74 -10.95 2.12 PIB
2020-11 2020-12-14 1680499 124.2 151.2 91.3 121.3 1.55 2.72 -9.87 2.97 PIB
2020-12 2021-01-14 1688471 124.5 146.5 94.2 123.0 1.22 -1.61 -8.72 4.24 PIB
2021-01 2021-02-15 1698049 125.9 143.9 99.7 124.9 2.03 -2.24 -4.78 5.13 PIB
2021-02 2021-03-15 1704797 127.3 145.4 104.2 125.7 4.17 1.82 0.58 5.81 PIB
2021-03 2021-04-15 1711946 129.3 146.2 109.7 127.3 7.39 6.40 10.25 7.34 PIB
2021-04 2021-05-17 1719264 131.7 151.8 108.6 129.4 10.49 10.16 20.94 9.01 PIB
2021-05 2021-06-14 1726879 132.7 150.5 110.5 131.0 12.94 9.61 37.61 10.83 PIB
2021-06 2021-07-14 1735298 133.7 151.8 113.7 131.5 12.07 7.74 32.83 10.88 PIB
2021-07 2021-08-16 1746305 134.5 153.4 114.3 132.0 11.16 5.72 26.02 11.20 PIB
2021-08 2021-09-14 1754709 135.9 155.8 116.0 133.0 11.39 6.20 26.09 11.39 PIB
2021-09 2021-10-14 1763814 136.0 154.9 114.7 133.8 10.66 4.10 24.81 11.41 PIB
2021-10 2021-11-15 1771854 139.1 159.7 124.7 134.9 12.54 5.20 37.18 12.04 PIB
2021-11 2021-12-14 1781242 142.9 168.6 131.7 136.1 14.23 10.34 39.81 11.92 PIB
2021-12 2022-01-14 1789918 142.4 167.8 128.2 136.4 13.56 13.38 32.30 10.62 PIB
2022-01 2022-02-14 1798220 142.9 165.0 133.2 137.1 12.96 13.87 32.27 9.42 PIB
2022-02 2022-03-14 1805701 144.9 166.8 139.0 138.4 13.11 13.39 31.50 9.84 PIB
2022-03 2022-04-18 1817696 148.8 170.3 146.9 141.6 14.55 15.54 34.52 10.71 PIB
2022-04 2022-05-17 1825972 151.9 174.9 151.0 144.0 15.08 15.45 38.66 10.85 PIB
2022-05 2022-06-14 1833734 154.0 179.8 154.4 144.8 15.88 19.71 40.62 10.11 PIB
2022-06 2022-07-14 1841416 154.0 182.4 155.4 143.7 15.18 19.22 40.38 9.19 PIB
2022-07 2022-08-16 1852203 153.8 177.5 165.6 143.1 13.93 15.04 43.75 8.16 PIB
2022-08 2022-09-14 1859134 153.1 178.6 157.6 143.2 12.41 14.93 33.67 7.51 PIB
2022-09 2022-10-14 1867636 152.1 176.2 157.8 142.5 10.70 11.73 32.61 6.34 PIB
2022-10 2022-11-14 1875757 152.5 181.0 155.2 141.9 8.39 11.04 23.17 4.42 PIB
2022-11 2022-12-14 1883350 152.1 177.7 159.6 141.5 5.85 5.52 17.35 3.59 PIB
2022-12 2023-01-16 1891514 150.4 172.4 158.0 141.1 4.95 2.38 18.09 3.37 PIB
2023-01 2023-02-14 1899048 150.6 174.0 155.8 141.3 4.73 3.88 15.15 2.99 PIB
2023-02 2023-03-14 1906661 150.9 173.0 158.8 141.6 3.85 3.28 14.82 1.94 PIB
2023-03 2023-04-17 1917224 150.9 175.0 156.8 141.2 1.34 2.40 8.96 -0.77 PIB
2023-04 2023-05-15 1924129 150.9 177.3 152.6 141.2 -0.92 1.60 0.93 -2.42 PIB
2023-05 2023-06-14 1932217 149.6 175.3 148.6 140.7 -3.48 -1.79 -9.17 -2.97 PIB
2023-06 2023-07-14 1939393 149.0 176.3 146.0 140.0 -4.12 -2.87 -12.63 -2.71 PIB
2023-07 2023-08-14 1948434 151.9 190.5 145.3 139.6 -1.36 7.57 -12.79 -2.51 PIB
2023-08 2023-09-14 1957263 152.4 189.6 149.6 139.8 -0.52 6.34 -6.03 -2.37 PIB
2023-09 2023-10-16 1968013 151.5 182.4 153.1 140.3 -0.26 3.70 -3.35 -1.34 PIB
2023-10 2023-11-14 1976810 152.1 184.5 154.1 140.3 -0.52 1.82 -2.47 -1.13 PIB
2023-11 2023-12-14 1986133 152.9 186.9 155.3 140.4 0.26 4.76 -4.61 -0.64 PIB
2023-12 2024-01-15 1996177 151.6 182.9 154.2 140.1 0.73 5.78 -2.41 -0.71 PIB
2024-01 2024-02-14 2005794 151.1 181.0 154.8 139.8 0.27 3.84 -0.51 -1.13 PIB
2024-02 2024-03-14 2014483 151.2 181.4 155.1 139.8 0.20 4.49 -1.59 -1.27 PIB
2024-03 2024-04-15 2017908 151.8 183.1 155.2 140.1 0.53 4.51 -0.77 -0.85 PIB
2024-04 2024-05-14 2020521 153.0 186.7 154.8 140.8 1.26 5.01 1.38 -0.42 PIB
2024-05 2024-06-14 2025234 153.3 187.7 150.6 141.7 2.61 7.20 1.35 0.78 PIB
2024-06 2024-07-15 2033207 153.9 191.6 147.7 141.9 3.36 8.80 1.03 1.43 PIB
2024-07 2024-08-14 2045085 155.2 197.6 147.9 141.7 2.04 3.08 1.72 1.58 PIB
2024-08 2024-09-17 2055528 154.5 194.9 148.1 141.6 1.31 2.42 -0.67 1.22 PIB
2024-09 2024-10-14 2064586 154.6 195.7 146.9 141.8 1.84 6.59 -4.05 1.00 PIB
2024-10 2024-11-14 2073225 156.1 200.3 146.5 142.5 2.36 8.09 -5.79 1.50 PIB
2024-11 2024-12-16 2084713 156.0 197.9 147.1 143.0 1.89 5.49 -5.83 2.00 PIB
2024-12 2025-01-14 2092706 155.4 193.8 149.9 143.0 2.37 6.02 -3.79 2.14 PIB
2025-01 2025-02-14 2103131 154.7 189.9 150.6 143.2 2.31 4.69 -2.78 2.51 PIB
2025-02 2025-03-17 2111710 154.8 186.6 153.8 143.8 2.38 2.81 -0.71 2.86 PIB
2025-03 2025-04-15 2121751 154.5 184.6 152.4 144.4 2.05 0.76 0.20 3.07 PIB
2025-04 2025-05-14 2128568 154.2 184.4 148.1 144.9 0.85 -1.44 -2.18 2.62 PIB
2025-05 2025-06-16 2136562 154.1 184.3 146.7 144.9 0.39 -2.02 -2.27 2.04 PIB
2025-06 2025-07-14 2144453 153.8 185.8 143.0 144.8 -0.13 -3.38 -2.65 1.97 PIB
2025-07 2025-08-14 2156270 154.4 188.0 144.6 144.6 -0.58 -4.95 -2.43 2.05 PIB
2025-08 2025-09-15 2166676 155.2 191.0 143.6 144.9 0.52 -2.10 -3.17 2.55 PIB
2025-09 2025-10-14 2178775 154.9 189.0 143.4 145.2 0.13 -3.32 -2.58 2.33 PIB
2025-10 2025-11-14 2189914 154.8 188.2 145.0 145.1 -1.21 -6.18 -2.55 1.54 PIB
2025-11 2025-12-15 2203914 155.9 192.1 146.5 145.0 -0.32 -2.93 -2.27 1.33 PIB
2025-12 2026-01-14 2214426 157.0 194.2 148.3 145.6 0.83 0.21 -2.31 1.82 PIB
2026-01 2026-02-16 2228577 157.8 193.9 145.9 147.5 1.81 2.21 -4.01 2.86 PIB
2026-02 2026-03-16 2240515 158.2 192.9 147.6 148.2 2.13 3.27 -3.78 2.92 PIB
2026-03 2026-04-15 2252109 160.8 197.3 153.7 149.5 3.88 6.36 1.05 3.39 PIB
2026-04 2026-05-14 2260905 167.0 202.4 181.7 151.6 8.30 9.17 24.71 4.62 PIB
2026-05 2026-06-15 2272872 109.9 113.7 113.0 107.8 9.68 4.99 30.33 7.48 PIB
2026-06 2026-07-14 2284374 110.2 116.1 111.1 107.8 9.87 7.00 27.41 7.48 PIB
2026-07 2026-08-14 2299305 110.0 117.2 105.4 108.4 9.78 8.52 20.05 8.29 PIB
2026-08 2026-09-14 2309977 110.8 118.1 108.3 108.8 9.92 7.76 22.93 8.37 PIB
2026-09 2026-10-14 2323098 112.5 120.3 110.5 110.2 11.39 8.67 25.85 9.76 PIB
2026-10 2026-11-16 2336762 113.3 120.6 115.7 110.2 12.29 9.24 32.84 9.54 PIB"""
    PIB_HASH = "90c616ca6ab7a98d8d02b1a10138bc2d005935b9471615bb623f18e29846be4c"


    def _entry():
        try:
            main()
        except (ValueError, RuntimeError, OSError) as exc:
            print(f"\nNo CSV replaced. {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 19  India M3 money supply
#     original script: dataset_19_india_m3_money_supply/19_download_india_m3_money_supply_daily.py
# ================================================================================================
@indicator('19', 'India M3 money supply', 'dataset_19_india_m3_money_supply', 'dataset_19_india_m3_money_supply_daily/india_m3_money_supply_daily.csv')
def dataset_19_india_m3_money_supply(here):
    """Dataset 19 - India broad money (M3), daily, no blank days.

    Output (one file in one folder, beside this script):
      dataset_19_india_m3_money_supply_daily/india_m3_money_supply_daily.csv
      13,483 rows: every calendar day from 1990-01-01 to 2026-11-30.

    What each row holds: the latest RBI money-supply figures that had been published by that day.
      m3_crore, m3_inr                       broad money M3 (Rs crore, and the same in rupees)
      m3_yoy_pct                             M3 growth over the same date a year earlier
      currency_with_public_crore / _yoy_pct  cash held by people - liquidity, consumption, festive demand
      time_deposits_crore / _yoy_pct         bank fixed deposits - the main competitor of mutual funds
                                             for household savings
      bank_credit_commercial_sector_crore / _yoy_pct
                                             bank credit to businesses and households - the credit cycle
                                             that drives corporate earnings and equity/debt fund returns
      as_of_date        the reporting date of the figures (RBI "fortnight")
      released_on       the day RBI published them in its Weekly Statistical Supplement (WSS)
      is_release_day, release_date_basis, data_frequency, yoy_basis, bank_credit_as_of_date, confirmed_by

    Sources (all official RBI numbers)
      RBI DBIE database, read through the RBI Innovation Hub mirror (data-api.dbie.rbihub.in):
        r22 "Money Stock Measures" (RBI Bulletin)         M3, currency, time deposits, 1951-today
        r13 "Money Stock: Components and Sources" (WSS)   the same items + bank credit, 2001-today
        r23 "Sources of Money Stock (M3)" (RBI Bulletin)  bank credit to commercial sector, 1951-today
      RBI website, National Summary Data page (BS_NSDPDisplay.aspx?param=7): the latest WSS money table
        with its exact publication date - fills the newest fortnight if the mirror is behind
      FRED MABMM301INM189N (OECD copy of RBI M3, 1960-2023): independent check of the levels

    How the numbers are kept honest
      * No look-ahead: a figure appears only from the day RBI published it. Release days were read from
        RBI's own WSS pages (VERIFIED_RELEASES, every fortnight of 2025-12 to 2026-11 and samples back
        to 2001). Other days follow RBI's practice: 15 days after the reporting Friday until 2005
        (Saturday WSS), 14 days from 2006 (Friday WSS), and from Dec 2025 (new 15th/month-end fortnights)
        the first Friday at least 12 days later - never earlier than RBI actually published.
      * Values are RBI's latest revised figures. Before 1994 RBI's database holds one reporting Friday
        per month, so those years are monthly (data_frequency says so); bank credit is monthly from
        April 1991 and annual (March) before; its 11 monthly readings of Apr 1991 - Feb 1992 have no
        reading a year earlier, so they are left out and the March 1991 figure carries until March 1992.
      * Growth rates compare with the nearest reporting date one year earlier, as RBI does. From
        14 Jul 2023 to 13 Jul 2024 the current figure excludes the HDFC-HDFC Bank merger when the year-ago
        figure is pre-merger (RBI's own method). The Oct 2004 IDBI conversion is flagged in yoy_basis.
      * Checks that must pass or nothing is written: the two RBI tables agree; currency + deposits add
        up to M3; FRED/OECD matches RBI in 1990-2009; hand-checked RBI WSS levels and growth rates; every
        day filled.

    Python 3.9+, standard library only.
      python 19_download_india_m3_money_supply_daily.py
      python 19_download_india_m3_money_supply_daily.py --self-test
      python 19_download_india_m3_money_supply_daily.py --input-dir saved_files   (files saved in a browser)
    """

    import argparse
    import bisect
    import csv
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    from datetime import date, timedelta
    from decimal import Decimal
    from html.parser import HTMLParser
    from pathlib import Path
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen

    OUT_FILE = (here / "dataset_19_india_m3_money_supply_daily"
                / "india_m3_money_supply_daily.csv")
    HEADER = ["date", "m3_crore", "m3_inr", "m3_yoy_pct", "currency_with_public_crore", "currency_with_public_yoy_pct",
              "time_deposits_crore", "time_deposits_yoy_pct", "bank_credit_commercial_sector_crore",
              "bank_credit_commercial_sector_yoy_pct", "as_of_date", "released_on", "is_release_day",
              "release_date_basis", "data_frequency", "yoy_basis", "bank_credit_as_of_date", "confirmed_by"]
    DEFAULT_START, DEFAULT_END = date(1990, 1, 1), date(2026, 11, 30)

    MIRROR = "https://data-api.dbie.rbihub.in/api/tables/financial_sector/"
    TABLES = {"r22": "r22_money_stock_measures", "r13": "r13_money_stock_components_and_sources",
              "r23": "r23_sources_of_money_stock_m3"}
    SRC_PREFIX = {"22--": "r22", "13--": "r13", "23--": "r23"}
    NSDP_URL = "https://www.rbi.org.in/Scripts/BS_NSDPDisplay.aspx?param=7"
    FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=MABMM301INM189N"
    NEW_FORTNIGHT = date(2025, 12, 1)          # 15th / month-end reporting dates from 15 Dec 2025
    MERGER = date(2023, 7, 14)                 # HDFC with HDFC Bank
    IDBI = date(2004, 10, 11)                  # IDBI converted into a bank

    # Reporting date -> first WSS that carried it (read on rbi.org.in WSSView pages).
    VERIFIED_RELEASES = {
        "2000-12-29": "2001-01-20", "2001-07-27": "2001-08-11", "2002-07-26": "2002-08-10",
        "2003-09-05": "2003-09-20", "2004-03-05": "2004-03-20", "2004-07-23": "2004-08-07",
        "2005-04-01": "2005-04-16", "2005-07-22": "2005-08-06", "2006-08-18": "2006-09-01",
        "2006-12-22": "2007-01-05", "2007-08-03": "2007-08-17", "2012-02-24": "2012-03-09",
        "2012-08-10": "2012-08-24", "2012-11-16": "2012-11-30", "2014-07-25": "2014-08-08",
        "2018-09-14": "2018-09-28", "2021-05-21": "2021-06-04", "2023-05-19": "2023-06-02",
        "2023-06-30": "2023-07-14", "2023-07-14": "2023-07-28", "2023-07-28": "2023-08-11",
        "2023-08-25": "2023-09-08", "2023-12-01": "2023-12-15", "2024-05-31": "2024-06-14",
        "2025-03-21": "2025-04-04", "2025-10-03": "2025-10-17", "2025-11-28": "2025-12-12",
        "2025-12-15": "2026-01-02", "2025-12-31": "2026-01-09", "2026-01-15": "2026-01-30",
        "2026-01-31": "2026-02-13", "2026-02-15": "2026-02-27", "2026-02-28": "2026-03-13",
        "2026-03-15": "2026-03-27", "2026-03-31": "2026-04-17", "2026-04-15": "2026-04-24",
        "2026-04-30": "2026-05-08", "2026-05-15": "2026-05-29", "2026-05-31": "2026-06-12",
        "2026-06-15": "2026-06-26", "2026-06-30": "2026-07-10", "2026-07-15": "2026-07-24",
        "2026-07-31": "2026-08-14", "2026-08-15": "2026-08-28", "2026-08-31": "2026-09-11",
        "2026-09-15": "2026-09-25", "2026-09-30": "2026-10-09", "2026-10-15": "2026-10-23",
        "2026-10-31": "2026-11-13", "2026-11-15": "2026-11-27"}
    # Levels printed in RBI WSS tables (Oct 23 and Nov 27, 2026) and the OECD copy; small revisions allowed.
    ANCHORS = [("1990-03-31", "m3", 230950), ("2020-09-25", "m3", 17739765), ("2026-03-31", "m3", 31453126),
               ("2026-03-31", "cur", 4065488), ("2026-03-31", "time", 23410625), ("2026-03-31", "bccs", 22226641),
               ("2026-10-15", "m3", 33300300), ("2026-10-15", "cur", 4255656), ("2026-10-15", "time", 25463077),
               ("2026-11-15", "m3", 33644451)]
    YOY_ANCHORS = [("2025-10-03", "m3", 9.6), ("2026-09-30", "m3", 16.9), ("2026-10-15", "m3", 16.0),
                   ("2026-10-15", "cur", 14.1), ("2026-10-15", "time", 17.1), ("2026-11-15", "m3", 16.2)]
    SERIES = ("m3", "cur", "time", "bccs")
    LABELS = {"m3": r"(\d+ )?m3( \(1\+2\+3\+4-5\))?", "cur": r"[\d. ]*currency with the public",
              "time": r"[\d. ]*time deposits with banks", "bccs": r"[\d. ]*bank credit to commercial sector",
              "demand": r"[\d. ]*demand deposits with banks", "other": r"[\d. ]*.other. deposits with reserve bank"}
    BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

    MANUAL_HELP = ("If the downloads fail, open these links in a browser and save each page into one folder\n"
                   "(any file name), then run with --input-dir <that folder>:\n  "
                   + "\n  ".join([MIRROR + t + "/csv" for t in TABLES.values()] + [NSDP_URL, FRED_URL + "  (optional check)"]))


    # ---------------------------------------------------------------- small helpers
    def fetch(url, timeout=45):
        errors = []
        for attempt in range(2):
            if attempt:
                time.sleep(3)
            try:
                with urlopen(Request(url, headers={"User-Agent": BROWSER, "Accept": "*/*"}), timeout=timeout) as resp:
                    raw = resp.read()
                if len(raw) < 100:
                    raise ValueError("empty reply")
                return raw
            except HTTPError as exc:
                errors.append(f"HTTP {exc.code}")
                if exc.code in (401, 403, 404):
                    break
            except (URLError, OSError, ValueError) as exc:
                errors.append(f"{type(exc).__name__}: {exc}")
        raise RuntimeError("; ".join(dict.fromkeys(errors)))


    def num(text):
        s = str(text or "").replace(",", "").replace("–", "-").replace("−", "-").replace(" ", "").strip()
        if not re.fullmatch(r"-?\d+(\.\d+)?", s):
            return None
        return float(s)


    MON = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


    def day(text):
        s = str(text or "").strip()
        m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})", s)
        if not m or m[2].lower() not in MON:
            return None
        y = int(m[3])
        y = y if y > 999 else (2000 + y if y <= 40 else 1900 + y)
        try:
            return date(y, MON[m[2].lower()], int(m[1]))
        except ValueError:
            return None


    def norm(text):
        return " ".join(str(text or "").replace("‘", "'").replace("’", "'").lower().split())


    def fmt(v, digits=0):
        if v is None:
            return ""
        return f"{v:.{digits}f}"


    # ---------------------------------------------------------------- RBI DBIE mirror tables
    def mirror_rows(raw):
        """CSV or JSON (/rows) export of the mirror -> list of rows [src_file, tab, period, row_no, c1, ...]."""
        text = raw.decode("utf-8-sig", "replace")
        if text.lstrip().startswith("{"):
            obj = json.loads(text)
            rows = obj.get("rows") or []
            return [["" if c is None else str(c) for c in r] for r in rows]
        if "<html" in text[:600].lower():
            raise ValueError("web page, not a data export")
        rows = list(csv.reader(io.StringIO(text)))
        if rows and rows[0][:4] == ["src_file", "tab", "period", "row_no"]:
            rows = rows[1:]
        return rows


    def which_table(rows):
        for r in rows[:5]:
            for prefix, name in SRC_PREFIX.items():
                if r and r[0].startswith(prefix):
                    return name
        return None


    def parse_table(rows, name):
        """-> {date: {field: value}}; columns found by their RBI labels (two header rows are merged)."""
        if name == "r22":
            rows = [r for r in rows if len(r) > 4 and (r[1] == "Fortnightly" or "fortnightly" in r[0])]
        head = sub = None
        data = {}
        for r in rows:
            cells = r[4:]
            if not cells:
                continue
            first = cells[0].strip()
            if first == "Date":
                head = [c.strip() for c in cells]
                continue
            if head is not None and sub is None and first == "" and any(c.strip() for c in cells[1:]) and not data:
                sub = [c.strip() for c in cells]
                continue
            d = day(first)
            if d and head:
                data[d] = cells
        if not head or not data:
            raise ValueError(f"{name}: no 'Date' header or no dated rows")
        labels = []
        for j in range(max(len(head), len(sub or []))):
            upper = head[j] if j < len(head) else ""
            lower = sub[j] if sub and j < len(sub) else ""
            labels.append(lower or upper)
        cols = {}
        for j, lab in enumerate(labels):
            n = norm(lab)
            excl = "excluding merger" in n
            base = n.replace("(excluding merger)", "").strip()
            for key, pat in LABELS.items():
                if re.fullmatch(pat, base):
                    cols.setdefault(key + ("_ex" if excl else ""), j)
        need = {"r22": ("m3", "cur", "time"), "r13": ("m3", "cur", "time", "bccs"), "r23": ("bccs",)}[name]
        missing = [k for k in need if k not in cols]
        if missing:
            raise ValueError(f"{name}: columns not found: {missing}")
        out = {}
        for d, cells in data.items():
            rec = {k: num(cells[j]) if j < len(cells) else None for k, j in cols.items()}
            if any(rec.get(k) is not None for k in need):
                out[d] = rec
        return out


    # ---------------------------------------------------------------- RBI website: latest WSS money table
    class _Tables(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.rows, self.row, self.cell, self.text = [], None, None, []

        def handle_starttag(self, tag, attrs):
            if tag == "tr":
                self._end_row()
                self.row = []
            elif tag in ("td", "th"):
                self._end_cell()
                if self.row is None:
                    self.row = []
                self.cell = []

        def handle_endtag(self, tag):
            if tag in ("td", "th"):
                self._end_cell()
            elif tag in ("tr", "table"):
                self._end_row()

        def handle_data(self, data):
            self.text.append(data)
            if self.cell is not None:
                self.cell.append(data)

        def _end_cell(self):
            if self.cell is not None and self.row is not None:
                self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None

        def _end_row(self):
            self._end_cell()
            if self.row:
                self.rows.append(self.row)
            self.row = None


    def parse_wss_page(raw):
        """RBI WSS / NSDP money-stock page -> (reference date, release date, {field: value}, {field: yoy%})."""
        text = raw.decode("utf-8", "replace")
        if "Money Stock" not in text or "Outstanding as on" not in text:
            raise ValueError("not an RBI money-stock page")
        p = _Tables()
        p.feed(text)
        flat = " ".join(" ".join(p.text).split())
        m = re.search(r"Date\s*:\s*([A-Z][a-z]{2})\w*\.?\s+(\d{1,2}),\s*(\d{4})", flat)
        if not m:
            raise ValueError("no publication date")
        released = date(int(m[3]), MON[m[1].lower()], int(m[2]))
        tail = flat[flat.find("Outstanding as on"):]
        dates = re.findall(r"\b([A-Z][a-z]{2})\.?\s+(\d{1,2})\*?\b", tail[:400])
        dates = [(MON[a.lower()], int(b)) for a, b in dates if a.lower() in MON]
        if len(dates) < 2:
            raise ValueError("no reference date")
        mon, dd = dates[1]
        ref = date(released.year, mon, dd)
        if ref > released:
            ref = date(released.year - 1, mon, dd)
        values, yoy = {}, {}
        for row in p.rows:
            if not row:
                continue
            lab = norm(row[0])
            for key in SERIES:
                if key not in values and re.fullmatch(LABELS[key], lab):
                    nums = [num(c) for c in row[1:]]
                    nums = [x for x in nums if x is not None]
                    if len(nums) >= 2:
                        values[key] = nums[1]
                        if len(nums) >= 12:
                            yoy[key] = nums[11]
        if "m3" not in values:
            raise ValueError("no M3 row")
        return ref, released, values, yoy


    def parse_fred(raw):
        text = raw.decode("utf-8-sig", "replace")
        lines = text.splitlines()
        if not lines or [c.strip() for c in lines[0].split(",")][1:] != ["MABMM301INM189N"]:
            raise ValueError("not FRED MABMM301INM189N")
        out = {}
        for row in csv.reader(lines[1:]):
            if len(row) == 2 and re.match(r"\d{4}-\d{2}", row[0]) and num(row[1]) is not None:
                out[row[0][:7]] = num(row[1]) / 1e7          # rupees -> crore
        return out


    # ---------------------------------------------------------------- collecting
    def collect(input_dir, offline):
        copies = {k: [] for k in TABLES}
        fred, wss = None, []
        blobs = []
        if input_dir:
            for path in sorted(Path(input_dir).iterdir()):
                if path.is_file() and path.suffix.lower() in (".csv", ".json", ".htm", ".html", ".txt", ".aspx", ""):
                    blobs.append((f"file {path.name}", path.read_bytes()))
            print(f"  {input_dir}: {len(blobs)} file(s) to read")
        if not offline:
            unreachable = 0
            for key, table in TABLES.items():
                if unreachable >= 2:
                    print(f"  not tried: {table} (site not answering)")
                    continue
                url = MIRROR + table + "/csv"
                try:
                    blobs.append((f"online {key}", fetch(url)))
                    print(f"  downloaded {table} ({len(blobs[-1][1]) // 1024} KB)")
                except RuntimeError as exc:
                    print(f"  {table} csv not read ({exc}); trying the JSON rows")
                    try:
                        rows, offset = [], 0
                        while True:
                            page = json.loads(fetch(f"{MIRROR}{table}/rows?limit=1000&offset={offset}").decode("utf-8"))
                            rows += page.get("rows") or []
                            if len(page.get("rows") or []) < 1000:
                                break
                            offset += 1000
                        blobs.append((f"online {key}", json.dumps({"rows": rows}).encode()))
                        print(f"  downloaded {table} as JSON ({len(rows)} rows)")
                    except (RuntimeError, ValueError) as exc2:
                        print(f"  not read: {table} ({exc2})")
                        unreachable += "HTTP" not in f"{exc} {exc2}"
            for label, url in (("NSDP", NSDP_URL), ("FRED", FRED_URL)):
                try:
                    blobs.append((f"online {label}", fetch(url)))
                except RuntimeError as exc:
                    print(f"  {label} not read ({exc}){' - optional check skipped' if label == 'FRED' else ''}")
        for origin, raw in blobs:
            try:
                fred = parse_fred(raw)
                continue
            except ValueError:
                pass
            try:
                wss.append((origin,) + parse_wss_page(raw))
                continue
            except (ValueError, KeyError):
                pass
            try:
                rows = mirror_rows(raw)
                name = which_table(rows)
                if name:
                    table = parse_table(rows, name)
                    copies[name].append((max(table), origin.startswith("online"), origin, table))
                    continue
            except (ValueError, json.JSONDecodeError, csv.Error) as exc:
                print(f"  skipped {origin}: {exc}")
                continue
            print(f"  skipped {origin}: not an RBI money table")
        chosen = {}
        for key, found in copies.items():
            if found:
                latest, _, origin, table = max(found, key=lambda x: (x[0], x[1]))
                chosen[key] = table
                print(f"  {key}: {origin}, {min(table)} to {latest} ({len(table)} dates)")
        return chosen, fred, wss


    # ---------------------------------------------------------------- release calendar
    def next_weekday(d, weekday):
        return d + timedelta((weekday - d.weekday()) % 7)


    def release_of(ref):
        key = ref.isoformat()
        if key in VERIFIED_RELEASES:
            return date.fromisoformat(VERIFIED_RELEASES[key]), "VERIFIED_WSS"
        return rule_release(ref)


    def rule_release(ref):
        if ref >= NEW_FORTNIGHT:
            return next_weekday(ref + timedelta(12), 4), "RULE_NEW_FORTNIGHT_12D"
        if ref >= date(2006, 1, 1):
            return next_weekday(ref + timedelta(14), 4), "RULE_FRIDAY_WSS_14D"
        return next_weekday(ref + timedelta(15), 5), ("RULE_SATURDAY_WSS_15D" if ref >= date(2001, 1, 1)
                                                       else "RULE_15D_ASSUMED_PRE_2001")


    def frequency(ref):
        if ref < date(1994, 4, 1):
            return "MONTHLY"
        return "FORTNIGHTLY_FRIDAY" if ref < NEW_FORTNIGHT else "FORTNIGHTLY_15TH_MONTH_END"


    # ---------------------------------------------------------------- building
    def yoy_table(obs, lenient_before=date(1995, 5, 1)):
        """obs {date: (value, excl_value)} -> {date: (yoy%, basis)} using the nearest date a year earlier."""
        dates = sorted(obs)
        out = {}
        for d in dates:
            target = d - timedelta(365)
            i = bisect.bisect_left(dates, target)
            cands = [dates[j] for j in (i - 1, i) if 0 <= j < len(dates) and dates[j] < d]
            if not cands:
                continue
            p = min(cands, key=lambda x: (abs((x - target).days), x))
            v, ex = obs[d]
            if abs((p - target).days) > (21 if d < lenient_before else 10):
                continue
            pv, pex = obs[p]
            basis = "SAME_DATE_PRIOR_YEAR"
            if ex is not None and pex is None and p < MERGER <= d:
                v, basis = ex, "EXCL_HDFC_MERGER"
            elif p < IDBI <= d:
                basis = "INCL_IDBI_CONVERSION_2004"
            out[d] = (v / pv * 100 - 100, basis)
        return out


    def check_sources(t):
        r22, r13, r23 = t.get("r22"), t.get("r13"), t.get("r23")
        notes = {}
        if r22 is None:
            raise RuntimeError("RBI table r22 (Money Stock Measures) was not read.\n" + MANUAL_HELP)
        bad = sum(1 for d, r in r22.items() if d.year >= 1990 and None not in (r.get(k) for k in ("cur", "demand", "time", "other", "m3"))
                  and abs(r["cur"] + r["demand"] + r["time"] + r["other"] - r["m3"]) > 0.005 * r["m3"])
        total = sum(1 for d, r in r22.items() if d.year >= 1990 and r.get("demand") is not None)
        if total and bad > 0.03 * total:
            raise RuntimeError(f"r22: on {bad} of {total} dates currency + deposits do not add up to M3 - wrong columns")
        notes["identity"] = f"{total - bad}/{total}"
        if r13:
            common = [d for d in r13 if d in r22]
            diff = [d for d in common for k in ("m3", "cur", "time")
                    if r13[d].get(k) is not None and r22[d].get(k) is not None and abs(r13[d][k] - r22[d][k]) > 1]
            if len(set(diff)) > 0.02 * max(len(common), 1):
                raise RuntimeError(f"RBI tables r13 and r22 disagree on {len(set(diff))} of {len(common)} dates")
            notes["r13"] = (len(common), len(set(diff)))
        if r23 and r13:
            common = [d for d in r13 if d in r23 and r13[d].get("bccs") is not None and r23[d].get("bccs") is not None]
            diff = [d for d in common if abs(r13[d]["bccs"] - r23[d]["bccs"]) > 1]
            if len(diff) > 0.02 * max(len(common), 1):
                raise RuntimeError(f"RBI tables r13 and r23 disagree on bank credit on {len(diff)} of {len(common)} dates")
            notes["r23"] = (len(common), len(diff))
        return notes


    def build_series(t, wss):
        """-> obs: {series: {date: (value, excl)}}, tags: {date: set}, released: {date: (day, basis)}."""
        r22, r13, r23 = t["r22"], t.get("r13") or {}, t.get("r23") or {}
        calendar = set(d for d in r22 if d.year >= 1987)
        obs = {k: {} for k in SERIES}
        tags = {}
        for d in calendar:
            row, alt = r22[d], r13.get(d, {})
            for k, ex in (("m3", "m3_ex"), ("cur", None), ("time", "time_ex")):
                v = row.get(k) if row.get(k) is not None else alt.get(k)
                if v is not None:
                    obs[k][d] = (v, row.get(ex) if ex else None)
            tags[d] = {"RBI_DBIE_R22"}
            if alt.get("m3") is not None and row.get("m3") is not None and abs(alt["m3"] - row["m3"]) <= 1:
                tags[d].add("R13_WSS")
            if d in r23 and r23[d].get("m3") is not None and row.get("m3") is not None and abs(r23[d]["m3"] - row["m3"]) <= 1:
                tags[d].add("R23")
        for d, rec in list(r13.items()) + list(r23.items()):
            if d.year < 1984 or rec.get("bccs") is None or d in obs["bccs"]:
                continue
            if d >= date(2001, 1, 1) and d not in calendar:
                continue                         # special 31 March closing figures: release day unknown
            obs["bccs"][d] = (rec["bccs"], rec.get("bccs_ex"))
        released, pages = {}, {}
        for origin, ref, rel, values, yoy in wss:
            if ref not in obs["m3"] and all(k in values for k in SERIES):
                for k in SERIES:
                    if k in values:
                        obs[k][ref] = (values[k], None)
                tags[ref] = {"RBI_WSS_PAGE"}
            elif ref in obs["m3"]:
                if abs(values["m3"] / obs["m3"][ref][0] - 1) > 0.005:
                    print(f"  NOTE: WSS page {ref} M3 {values['m3']:.0f} vs database {obs['m3'][ref][0]:.0f}")
                tags[ref].add("RBI_WSS_PAGE")
            else:
                continue
            released[ref] = (rel, "VERIFIED_WSS_PAGE")
            pages[ref] = yoy
        return obs, tags, released, pages


    def check_fred(obs, tags, fred):
        if not fred:
            return None
        by_month = {}
        for d in obs["m3"]:
            k = d.strftime("%Y-%m")
            if k not in by_month or d > by_month[k]:
                by_month[k] = d
        hits = tot = 0
        for month, d in by_month.items():
            if month in fred:
                ok = abs(obs["m3"][d][0] / fred[month] - 1) < 0.001
                if ok:
                    tags[d].add("FRED_OECD")
                if "1990-01" <= month <= "2009-12":
                    tot += 1
                    hits += ok
        if tot and hits < 0.85 * tot:
            raise RuntimeError(f"FRED/OECD matches RBI M3 in only {hits} of {tot} months of 1990-2009 - wrong rows or units")
        return hits, tot


    def check_anchors(obs, yoys):
        for when, key, value in ANCHORS:
            d = date.fromisoformat(when)
            if d in obs[key] and abs(obs[key][d][0] / value - 1) > 0.003:
                raise RuntimeError(f"{key} on {when} is {obs[key][d][0]:.0f}; RBI published {value}. Nothing written.")
        for when, key, value in YOY_ANCHORS:
            d = date.fromisoformat(when)
            if d in yoys[key] and abs(yoys[key][d][0] - value) > (0.15 if key == "m3" else 0.2):
                raise RuntimeError(f"{key} growth on {when} is {yoys[key][d][0]:.2f}%; RBI published {value}%. "
                                   "Nothing written.")


    def timeline(series_obs, released):
        refs = sorted(series_obs)
        rels = [released.get(r, release_of(r))[0] for r in refs]
        for i in range(1, len(rels)):
            if rels[i] < rels[i - 1]:
                raise RuntimeError(f"release calendar out of order at {refs[i]}")
        return refs, rels


    def write_csv(rows, out_file):
        out_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=out_file.parent, suffix=".tmp")
        with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(HEADER)
            writer.writerows(rows)
        os.replace(tmp, out_file)


    def run(start, end, input_dir=None, out_file=OUT_FILE, offline=False):
        if not date(1990, 1, 1) <= start <= end:
            raise RuntimeError("--start must be on or after 1990-01-01 and not after --end")
        print("Step 1/3  Reading RBI money-supply tables")
        tables, fred, wss = collect(input_dir, offline)
        for need in ("r22", "r23"):
            if need not in tables:
                raise RuntimeError(f"RBI table {need} ({TABLES[need]}) could not be read.\n" + MANUAL_HELP)
        if "r13" not in tables:
            print("  NOTE: r13 not read - bank credit from r23 only, one cross-check fewer")

        print("Step 2/3  Checking")
        notes = check_sources(tables)
        print(f"  r22 currency + demand + time + other = M3 on {notes['identity']} dates")
        if "r13" in notes:
            print(f"  r13 (WSS) and r22 (Bulletin) agree on {notes['r13'][0] - notes['r13'][1]} of {notes['r13'][0]} dates")
        if "r23" in notes:
            print(f"  bank credit: r13 and r23 agree on {notes['r23'][0] - notes['r23'][1]} of {notes['r23'][0]} dates")
        obs, tags, released, pages = build_series(tables, wss)
        yoys = {k: yoy_table(obs[k], date(1995, 5, 1) if k != "bccs" else date(2002, 1, 1)) for k in SERIES}
        # Bank credit is annual (March) before April 1991, so its monthly readings of Apr 1991 - Feb 1992 have no
        # reading a year earlier; those 11 readings are left out and the March 1991 figure carries until March 1992.
        early = sorted(d for d in obs["bccs"] if d not in yoys["bccs"] and d < date(1993, 1, 1))
        for d in early:
            del obs["bccs"][d]
        if early:
            print(f"  bank credit: {len(early)} readings of {early[0].year}-{early[-1].year} kept out (no reading a year "
                  "earlier to compare with)")
        fred_stat = check_fred(obs, tags, fred)
        if fred_stat:
            print(f"  FRED/OECD copy equals RBI M3 in {fred_stat[0]} of {fred_stat[1]} months of 1990-2009")
        check_anchors(obs, yoys)
        for when, _, _ in ANCHORS + YOY_ANCHORS:
            if date.fromisoformat(when) in tags:
                tags[date.fromisoformat(when)].add("WSS_ANCHOR")
        for ref, page_yoy in pages.items():
            if "m3" in page_yoy and ref in yoys["m3"] and abs(page_yoy["m3"] - yoys["m3"][ref][0]) > 0.15:
                print(f"  NOTE: RBI page shows M3 growth {page_yoy['m3']}% for {ref}, computed {yoys['m3'][ref][0]:.2f}%")
        print("  hand-checked RBI levels and growth rates: OK")

        expected = None
        if end >= NEW_FORTNIGHT:
            cands = [date(y, m, 15) for y in (end.year - 1, end.year) for m in range(1, 13)]
            cands += [date(y, m, 1) + timedelta(-1) for y in (end.year - 1, end.year, end.year + 1) for m in range(1, 13)]
            cands = [c for c in cands if NEW_FORTNIGHT < c <= end and released.get(c, release_of(c))[0] <= end]
            expected = max(cands) if cands else None
        if expected and expected not in obs["m3"]:
            raise RuntimeError(f"RBI published M3 for {expected} on or before {end}, but it is not in the files read "
                               "(the mirror may be a fortnight behind). Run again later, use an earlier --end, or save "
                               "the RBI NSDP page into --input-dir.\n" + MANUAL_HELP)

        print("Step 3/3  Building the daily calendar")
        m_refs, m_rels = timeline(obs["m3"], released)
        b_refs, b_rels = timeline(obs["bccs"], released)
        rows, d = [], start
        while d <= end:
            i = bisect.bisect_right(m_rels, d) - 1
            j = bisect.bisect_right(b_rels, d) - 1
            if i < 0 or j < 0:
                raise RuntimeError(f"no published figure on or before {d}")
            ref, bref = m_refs[i], b_refs[j]
            vals = {k: obs[k].get(ref) for k in ("m3", "cur", "time")}
            growth = {k: yoys[k].get(ref) for k in ("m3", "cur", "time")}
            bval, bgrowth = obs["bccs"][bref], yoys["bccs"].get(bref)
            if None in vals.values() or None in growth.values() or bgrowth is None:
                raise RuntimeError(f"{d}: a value or growth rate is missing for {ref} / {bref}")
            rel, basis = released.get(ref, release_of(ref))
            m3 = vals["m3"][0]
            bases = sorted(({growth[k][1] for k in growth} | {bgrowth[1]}) - {"SAME_DATE_PRIOR_YEAR"})
            bases = bases or ["SAME_DATE_PRIOR_YEAR"]
            rows.append([d.isoformat(), fmt(m3), str(int(Decimal(str(m3)) * 10 ** 7)), fmt(growth["m3"][0], 2),
                         fmt(vals["cur"][0]), fmt(growth["cur"][0], 2), fmt(vals["time"][0]), fmt(growth["time"][0], 2),
                         fmt(bval[0]), fmt(bgrowth[0], 2), ref.isoformat(), rel.isoformat(), "1" if d == rel else "0",
                         basis, frequency(ref), "+".join(bases), bref.isoformat(),
                         "+".join(sorted(tags.get(ref, {"RBI_DBIE_R22"}), key=lambda s: (s != "RBI_DBIE_R22", s)))])
            d += timedelta(1)
        assert len(rows) == (end - start).days + 1 and all(all(r) for r in rows)
        write_csv(rows, out_file)
        last = rows[-1]
        print(f"\nSaved {out_file}")
        print(f"  {len(rows)} days, {rows[0][0]} to {last[0]}, no blank values")
        print(f"  {last[0]}: M3 Rs {int(float(last[1])):,} crore (as on {last[10]}, published {last[11]}), "
              f"growth {last[3]}%; currency {last[5]}%, time deposits {last[7]}%, bank credit {last[9]}%")
        return rows


    # ---------------------------------------------------------------- self-test
    def _fixture():
        """Synthetic RBI exports with the real layouts (labels, two-row header, Indian digit grouping)."""
        def ind(x):
            s = str(int(round(x)))
            neg, s = s.startswith("-"), s.lstrip("-")
            head, tail = s[:-3], s[-3:]
            parts = []
            while len(head) > 2:
                parts.insert(0, head[-2:])
                head = head[:-2]
            return ("-" if neg else "") + ",".join(([head] if head else []) + parts + [tail])

        dates = []
        for y in range(1987, 1994):                         # monthly: last Friday, 31 March in March
            for m in range(1, 13):
                if m == 3:
                    dates.append(date(y, 3, 31))
                    continue
                d = date(y + (m == 12), m % 12 + 1, 1) - timedelta(1)
                dates.append(d - timedelta((d.weekday() - 4) % 7))
        d = date(2025, 11, 28)
        while d >= date(1994, 1, 7):                        # reporting Fridays
            dates.append(d)
            d -= timedelta(14)
        for y, m in [(2025, 12)] + [(2026, k) for k in range(1, 12)]:
            dates.append(date(y, m, 15))
            dates.append(date(y + (m == 12), m % 12 + 1, 1) - timedelta(1))
        dates = sorted(x for x in set(dates) if x <= date(2026, 11, 15))
        vals = {}
        for d in dates:
            t = (d - date(1987, 1, 1)).days / 365.25
            v = {"cur": 30000 * 1.125 ** t, "dem": 25000 * 1.12 ** t, "oth": 500 * 1.1 ** t,
                 "time": 110000 * 1.135 ** t, "bccs": 100000 * 1.14 ** t}
            if d >= MERGER:
                v["time"] += 150000
                v["bccs"] += 120000
            if d == date(1990, 3, 31):                     # anchor value of RBI M3 on 31 Mar 1990
                k = 230950 / (v["cur"] + v["dem"] + v["oth"] + v["time"])
                v = {a: b * k if a != "bccs" else b for a, b in v.items()}
            v = {a: round(b) for a, b in v.items()}
            v["m3"] = v["cur"] + v["dem"] + v["oth"] + v["time"]
            vals[d] = v
        newest = sorted(dates, reverse=True)

        def excl(d):
            return MERGER <= d < date(2025, 7, 1)

        def row(src, tab, cells):
            return [src, tab, "full-history", "1"] + cells

        s22, s13, s23 = ("22--money-stock-measures--fortnightly.csv", "13--money-stock-components-and-sources.csv",
                         "23--sources-of-money-stock-m3.csv")
        r22 = [row(s22, "Fortnightly", c) for c in (
            [""], ["Money Stock : Components and Sources"], [""], ["(Rupees Crores)"], [""],
            ["Date", "1 Currency with the public ", "2.1 Demand Deposits with Banks ",
             "2.2 'Other' Deposits with Reserve Bank ", "3 M1 ", "6 Time Deposits with Banks",
             "6 Time Deposits with Banks (Excluding Merger)", "7 M3", "7 M3 (Excluding Merger)"])]
        for d in newest:
            v = vals[d]
            r22.append(row(s22, "Fortnightly", [d.strftime("%d-%b-%y"), ind(v["cur"]), ind(v["dem"]), ind(v["oth"]), "",
                                                ind(v["time"]), ind(v["time"] - 150000) if excl(d) else "", ind(v["m3"]),
                                                ind(v["m3"] - 150000) if excl(d) else ""]))
        r22.append(["22--money-stock-measures--yearly.csv", "Yearly", "full-history", "1", "Year", "x"])
        r13 = [row(s13, "Report 1", c) for c in (
            [""], ["Money Stock : Components and Sources"], ["Amount in Rupees Crores"],
            ["Date", "M3", "M3 (Excluding Merger)", "1 Components", "", "", "", "2 Sources", "", ""],
            ["", "", "", "1.1 Currency with the Public", "1.2 Demand Deposits with Banks", "1.3 Time Deposits with Banks",
             "1.4 \u2018Other\u2019 Deposits with Reserve Bank", "2.2 Bank Credit to Commercial Sector",
             "2.2 Bank Credit to Commercial Sector (Excluding Merger)", "2.2.2 Other Banks"])]
        for d in newest + [date(2024, 3, 31)]:
            if d.year < 2001:
                continue
            v = vals.get(d, {k: x * 1.02 for k, x in vals[date(2024, 3, 22)].items()})
            r13.append(row(s13, "Report 1", [d.strftime("%d-%b-%y"), ind(v["m3"]), " -", ind(v["cur"]), ind(v["dem"]),
                                             ind(v["time"]), ind(v["oth"]), ind(v["bccs"]),
                                             ind(v["bccs"] - 120000) if excl(d) else " -", ind(v["bccs"] * 0.99)]))
        r23 = [row(s23, "Report 1", c) for c in (
            [""], ["Sources of Money Stock (M3)"], ["(Rupees Crores)"],
            ["Date", "1 Net Bank Credit to Government", "2 Bank Credit to Commercial Sector",
             "2 Bank Credit to Commercial Sector (Excluding Merger)", "2.1 RBIs credit to commercial sector",
             "M3 (1+2+3+4-5)", "M3 (1+2+3+4-5) (Excluding Merger)"])]
        month_last = {}
        for d in dates:
            month_last[(d.year, d.month)] = d
        for d in newest:
            if (d < date(1991, 4, 1) and d.month != 3) or (d < date(2001, 1, 1) and month_last[(d.year, d.month)] != d):
                continue
            v = vals[d]
            r23.append(row(s23, "Report 1", [d.strftime("%d-%b-%y"), "1", ind(v["bccs"]), "", "5",
                                             ind(v["m3"]) if d.year >= 2001 else "", ""]))
        by_month = {d.strftime("%Y-%m"): d for d in dates if d.year < 2023}
        fred = "observation_date,MABMM301INM189N\n" + "".join(
            f"{m}-01,{vals[d]['m3'] * 1e7:.5f}\n" for m, d in sorted(by_month.items()))
        last = vals[newest[0]]
        nov30 = {k: round(x * 1.01) for k, x in last.items()}
        cells = "".join(f"<td>{x}</td>" for x in [1] * 9 + [16.4])
        nsdp = ("<html><body><h2>Date : Dec 11, 2026</h2><p>Money Stock : Components and Sources</p><table>"
                "<tr><td>Item</td><td>Outstanding as on</td><td>Variation over</td></tr><tr><td>2026</td></tr>"
                "<tr><td>Mar. 31</td><td>Nov. 30</td><td>Amount</td></tr>"
                f"<tr><td>M3</td><td>31453126</td><td>{nov30['m3']}</td>{cells}</tr>"
                f"<tr><td>1.1 Currency with the Public</td><td>4065488</td><td>{nov30['cur']}</td></tr>"
                f"<tr><td>1.3 Time Deposits with Banks</td><td>1</td><td>{nov30['time']}</td></tr>"
                f"<tr><td>2.2 Bank Credit to Commercial Sector</td><td>1</td><td>{nov30['bccs']}</td></tr>"
                "</table></body></html>")
        return vals, {"r22.csv": r22, "r13.csv": r13, "r23.csv": r23}, fred, nsdp


    def _write_tables(folder, tables, drop=None):
        for name, rows in tables.items():
            kept = [r for r in rows if drop is None or day(r[4]) != drop]
            with open(folder / name, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerows([["src_file", "tab", "period", "row_no"] + [f"c{i}" for i in range(1, 10)]] + kept)


    def self_test():
        nonlocal ANCHORS, YOY_ANCHORS
        saved = ANCHORS, YOY_ANCHORS
        vals, tables, fred, nsdp = _fixture()
        try:
            ANCHORS = [("1990-03-31", "m3", 230950)]
            YOY_ANCHORS = []
            with tempfile.TemporaryDirectory() as tmp:
                folder, out = Path(tmp), Path(tmp) / "o" / "m3.csv"
                _write_tables(folder, tables)
                (folder / "fred.csv").write_text(fred)
                (folder / "verification.json").write_text("{}")
                (folder / "india_m3_research_2000_to_2026_09.csv").write_text("month,x\n2000-01,1\n")
                rows = {r[0]: dict(zip(HEADER, r)) for r in run(DEFAULT_START, DEFAULT_END, folder, out, offline=True)}
                assert len(rows) == 13483 and all(all(r.values()) for r in rows.values())
                assert list(csv.reader(out.open()))[0] == HEADER
                r = rows["1990-01-01"]
                assert (r["as_of_date"], r["released_on"]) == ("1989-11-24", "1989-12-09"), r
                assert r["data_frequency"] == "MONTHLY" and r["release_date_basis"] == "RULE_15D_ASSUMED_PRE_2001"
                assert r["m3_inr"] == str(int(r["m3_crore"]) * 10 ** 7) and r["m3_crore"] == str(vals[date(1989, 11, 24)]["m3"])
                m0, p0 = vals[date(1989, 11, 24)]["m3"], vals[date(1988, 11, 25)]["m3"]
                assert r["m3_yoy_pct"] == f"{m0 / p0 * 100 - 100:.2f}"
                assert r["bank_credit_as_of_date"] == "1989-03-31" and "FRED_OECD" in r["confirmed_by"], r
                assert rows["1991-07-01"]["bank_credit_as_of_date"] == "1991-03-31"
                assert rows["1992-06-01"]["bank_credit_as_of_date"] == "1992-04-24"
                assert rows["1995-07-01"]["data_frequency"] == "FORTNIGHTLY_FRIDAY"
                assert rows["2010-06-30"]["release_date_basis"] == "RULE_FRIDAY_WSS_14D"
                assert {"R13_WSS", "R23"} <= set(rows["2010-06-30"]["confirmed_by"].split("+"))
                assert "IDBI" in rows["2005-02-01"]["yoy_basis"]
                s = rows["2023-08-20"]
                assert s["as_of_date"] == "2023-07-28" and "EXCL_HDFC_MERGER" in s["yoy_basis"], s
                t1, t0 = vals[date(2023, 7, 28)]["time"] - 150000, vals[date(2022, 7, 29)]["time"]
                assert s["time_deposits_yoy_pct"] == f"{t1 / t0 * 100 - 100:.2f}"
                assert rows["2024-08-20"]["yoy_basis"] == "SAME_DATE_PRIOR_YEAR"
                assert rows["2024-04-30"]["bank_credit_as_of_date"] != "2024-03-31"     # 31 March closing row skipped
                assert rows["2025-12-31"]["as_of_date"] == "2025-11-28" and rows["2026-01-02"]["as_of_date"] == "2025-12-15"
                assert rows["2026-11-26"]["as_of_date"] == "2026-10-31" and rows["2026-11-27"]["as_of_date"] == "2026-11-15"
                n = rows["2026-11-27"]
                assert n["is_release_day"] == "1" and n["release_date_basis"] == "VERIFIED_WSS"
                assert n["data_frequency"] == "FORTNIGHTLY_15TH_MONTH_END" and rows["2026-11-30"]["is_release_day"] == "0"
                # a mirror one fortnight behind is reported, never filled with older figures
                _write_tables(folder, tables, drop=date(2026, 11, 15))
                try:
                    run(DEFAULT_START, DEFAULT_END, folder, out, offline=True)
                    raise AssertionError("missing fortnight accepted")
                except RuntimeError as exc:
                    assert "2026-11-15" in str(exc), exc
                assert run(DEFAULT_START, date(2026, 11, 26), folder, out, offline=True)[-1][10] == "2026-10-31"
                # the RBI NSDP page adds the newest fortnight with its exact publication day
                _write_tables(folder, tables)
                (folder / "nsdp.html").write_text(nsdp)
                later = {r[0]: r for r in run(DEFAULT_START, date(2026, 12, 12), folder, out, offline=True)}
                assert later["2026-12-10"][10] == "2026-11-15" and later["2026-12-11"][10] == "2026-11-30"
                assert later["2026-12-11"][13] == "VERIFIED_WSS_PAGE" and "RBI_WSS_PAGE" in later["2026-12-11"][17]
                # swapped column labels (currency read as M3) are caught
                bad = [list(x) for x in tables["r22.csv"]]
                bad[5][5], bad[5][11] = bad[5][11], bad[5][5]
                _write_tables(folder, dict(tables, **{"r22.csv": bad}))
                try:
                    run(DEFAULT_START, DEFAULT_END, folder, out, offline=True)
                    raise AssertionError("swapped columns accepted")
                except RuntimeError as exc:
                    assert "add up" in str(exc) or "disagree" in str(exc), exc
        finally:
            ANCHORS, YOY_ANCHORS = saved
        for ref, rel in VERIFIED_RELEASES.items():         # the rules never publish before RBI did
            r, v = date.fromisoformat(ref), date.fromisoformat(rel)
            if r >= NEW_FORTNIGHT:
                assert rule_release(r)[0] >= v, ref
            elif ref != "2000-12-29":
                assert rule_release(r)[0] == v, (ref, rule_release(r), rel)
        assert parse_wss_page(nsdp.encode())[:2] == (date(2026, 11, 30), date(2026, 12, 11))
        assert day("15-Sep-26") == date(2026, 9, 15) and day("31-Mar-51") == date(1951, 3, 31) and num(" -") is None
        print("\nSELF-TEST PASS: RBI layouts (two-row headers, Indian digit grouping, two-digit years), table choice,")
        print("identity and cross-table checks, monthly 1990-93 / Friday / 15th-month-end calendars, verified release")
        print("days, merger-adjusted growth, IDBI flag, 31-March rows skipped, FRED check, NSDP page for the newest")
        print("fortnight, missing fortnight and swapped columns rejected, v1 files ignored.")


    def main():
        ap = argparse.ArgumentParser(description="Dataset 19: daily India M3 money supply and three related factors")
        ap.add_argument("--start", type=date.fromisoformat, default=DEFAULT_START)
        ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END)
        ap.add_argument("--input-dir", help="folder with RBI files saved in a browser")
        ap.add_argument("--offline", action="store_true", help="use only the --input-dir files")
        ap.add_argument("--self-test", action="store_true")
        args = ap.parse_args()
        if args.self_test:
            self_test()
        else:
            run(args.start, args.end, args.input_dir, offline=args.offline)


    def _entry():
        try:
            main()
        except (RuntimeError, ValueError, OSError) as exc:
            print(f"\nFAILED: {exc}", file=sys.stderr)
            sys.exit(1)

    return _entry


# ================================================================================================
# 20  India merchandise trade
#     original script: dataset_20_india_merchandise_trade/20_india_merchandise_trade_daily.py
# ================================================================================================
@indicator('20', 'India merchandise trade', 'dataset_20_india_merchandise_trade', 'dataset_20_india_merchandise_trade_daily/india_merchandise_trade_daily.csv')
def dataset_20_india_merchandise_trade(here):
    """Dataset 20 | Indian merchandise trade and daily market data
    Daily research calendar from 1990-01-01 through 2026-11-30 inclusive.

    Run with Python 3.9+ on Windows, macOS or Linux. No installs or API keys.
        python 20_india_merchandise_trade_daily.py
        python 20_india_merchandise_trade_daily.py --offline
        python 20_india_merchandise_trade_daily.py --self-test

    The only output is dataset_20_india_merchandise_trade_daily/india_merchandise_trade_daily.csv
    next to the script. Use --output-dir PATH to change its folder. Each successful
    run replaces that one CSV. Close it in Excel before running again.

    How to join to mutual fund NAVs
    -------------------------------
    Join on ISO date using a many-to-one merge. Keep only the dates with fund NAVs.
    For continuous history with documented trade dates, use 2007-05-02 onward or
    run with --dated-only. For a custom sample, trade_release_verified == 1 keeps
    all dated observations, including some earlier isolated periods. This flag
    concerns trade data only. Source, dates and timing flags are audit metadata.
    Use chronological splits with a gap for overlapping future return windows.

    The three trade columns are nominal monthly merchandise totals, in USD billions.
    They exclude services and are held on the daily calendar. A repeated value
    is not another shipment. Never sum daily rows to get monthly or yearly trade.
    Use one record per trade_month for monthly summaries. The balance is exports
    minus imports at the displayed source precision. Deficits are negative. If an
    agency rounds components separately, its printed balance can differ slightly.

    The only three additional factors are:
      export_import_coverage_pct   100 * exports / imports, six decimal places
      usd_inr                      Indian rupees per USD, Federal Reserve H.10
      brent_usd_per_barrel         Europe Brent spot, EIA, dollars per barrel
    Coverage and the balance are derived from the two totals. They add no
    independent measurements. Avoid using all four together in an unregularized
    linear model with collinear inputs. These are candidate features, with no
    claim about predictive accuracy.

    Time and revision policy
    ------------------------
    * An Indian calendar row is intended for use at the start of that day.
      trade_month is the economic period. trade_effective_date is the first
      calendar date this program uses it. On 271 dated months it is the day
      AFTER publication, including when a release is after market close. This
      uses the regular paired monthly estimate and skips earlier partial previews.
      The date on a verified report is trade_effective_date minus one day.
      Historical releases retain their reported numbers, even where new statistics
      differ. Publication dates do not guarantee a complete real-time vintage archive.
    * The last dated report as of the cutoff was for October 2026, dated Nov 13.
      No November trade figure enters the file. The first daily row uses the
      October 1989 observation as historical carry-in. There is no interpolation,
      division by days, zero filling or backfilling with future observations.
    * trade_release_verified == 0 means later historical data and ASSUMED timing.
      These months are October 1989 through September 2003, October 2004, March,
      September and November 2006, January and February 2007. Their effective
      date is set to the eighth day of the second month following the period,
      allowing an extra week after one full calendar month. This is a convention.
      Revisions may leak future information. Exclude these rows from backtests
      that require contemporaneous releases. Keep the full calendar for research.
    * Each market field uses the last original quote on or before the row date
      minus market_lag_days. The two observation_date fields give the exact dates.
      Fourteen calendar days is a conservative assumption for publication delays
      on the two US series. These are historical snapshots, without a complete
      record of first posting times or corrections. No real-time guarantee.
      Use --market-lag-days 0 for an observation-date descriptive file. Same-day
      US observations can arrive after an Indian investment decision. Weekends
      and gaps retain earlier quotes. The audit checks source dates and gap limits.
    * Full calendar validation covers 13,483 rows and 445 monthly pairs including
      the lead-in. Of those, 8,278 days have dated trade inputs and 5,205 use the
      retrospective flag. The 2016-07-01 through 2026-06-30 NAV study lies entirely
      inside continuous dated trade coverage.

    Sources and verification
    ------------------------
    The RELEASES register records each link ID, trade month, actual publication
    date, exports, imports and parsing method. pib_url() builds the original URL.
    The 268 direct PIB tables or narratives are from the Ministry of Commerce &
    Industry. The three exceptions below are labelled separately in trade_source.

      2012-04  PIB relid 84637 establishes 1 June. The Ministry of Finance,
               May 2012 Table 10 reproduces the provisional Commerce press note
               at whole USD millions. Printed balance differs by USD 1 million.
               https://dea.gov.in/files/monthly_economic_report_documents/indmay12.pdf
      2014-03  Capital Market via Business Standard, 11 April 2014. Both totals
               also appear in Foreign Trade, 16-22 April, World Trade Scanner.
               https://www.worldtradescanner.com/win04-2014.pdf
               https://www.business-standard.com/article/news-cm/sensex-hovers-in-negative-zone-as-merchandise-exports-fall-again-in-march-114041100636_1.html
      2016-01  PIB relid 136439 establishes 15 February. Its original PDF is
               unavailable here. The 1(12)/2015-EPL report is reproduced by the
               Bombay Chamber Review, April 2016 p.9, and a separate document copy.
               https://bombaychamber.com/wp-content/uploads/2022/03/Bombay-Chamber-Review-April-2016.pdf
               https://studylib.net/doc/8706804/f.-no.-1-12--2015-epl-government-of-india-ministry-of-com...
      2004-11  The merchandise table takes precedence over a USD 0.01 million
               difference in the narrative. The report is dated 13 December.
      2015-03  The US dollar total import line omits its unit. Other dollar
               amounts and the oil plus non-oil totals confirm USD millions.

    RBI DBIE 433 (DGCI&S), via Measure of India, 2026-10-09 edition, CC BY 4.0.
    https://measure.thisindianlife.today/data/trade-dbie-monthly/
    https://creativecommons.org/licenses/by/4.0/  Amounts converted to USD billions.
    OECD International Merchandise Trade via FRED, nominal USD, monthly NSA,
    XTEXVA01INM667N and XTIMVA01INM667N, supplies Jan-Mar 1990 and cross-checks.
    IMF IFS VALEXPINM052N / VALIMPINM052N via FRED, USD millions, cross-check.
    IMF DOTS via DBnomics, M.IN.TXG_FOB_USD.W00 and M.IN.TMG_CIF_USD.W00,
    USD millions, FOB exports and CIF imports, used only for the 1989 lead-in.
    FRED DEXINUS and DCOILBRENTEU were matched against original Fed and EIA
    tables including dates with no quote. Public endpoints are given below.

    This is a fixed study, assembled 2026-12-12. It downloads the structured
    sources and four latest PIB releases by default. It compares dates, units
    and values with the embedded numeric edition. If an endpoint is unavailable
    or a selected observation changes, a warning identifies it and the pinned
    edition keeps the output reproducible. Revisions do not silently replace
    observations. The earlier release register is local by default.
      --require-live    stop on any requested download or source check failure
      --audit-releases  additionally fetch historical documents and original
                        quote tables. This takes several minutes. The April 2012
                        and January 2016 PIB stubs verify dates only, so the
                        corresponding amounts remain the documented extracts.
      --self-test       validate all rows and lag options offline, writing nothing
      --offline         reproduce the CSV without any network access
    """

    import argparse
    import bisect
    import csv
    import hashlib
    import io
    import json
    import os
    import re
    import sys
    import tempfile
    import time
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from dataclasses import dataclass
    from datetime import date, timedelta
    from decimal import Decimal as D, ROUND_HALF_UP
    from html.parser import HTMLParser
    from pathlib import Path

    START, END = date(1990, 1, 1), date(2026, 11, 30)
    FIRST_QUOTE = date(1989, 11, 1)
    ONE = timedelta(days=1)
    DAYS = (END - START).days + 1
    OUT = here / 'dataset_20_india_merchandise_trade_daily'
    NAME = 'india_merchandise_trade_daily.csv'
    MONTHS = 'January February March April May June July August September October November December'.split()
    ABBR = {m[:3].upper(): i for i, m in enumerate(MONTHS, 1)}
    FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id='
    DOT = 'https://api.db.nomics.world/v22/series/IMF/DOT/M.IN.{}.W00?observations=1'
    DBIE = 'https://measure.thisindianlife.today/data/trade-dbie-monthly.csv'
    FED = 'https://www.federalreserve.gov/releases/h10/hist/dat{}_in.htm'
    EIA = 'https://www.eia.gov/dnav/pet/hist/RBRTEd.htm'
    PIB = 'https://www.pib.gov.in/'
    PIDS = ('XTEXVA01INM667N', 'XTIMVA01INM667N')
    IMF_IDS = ('VALEXPINM052N', 'VALIMPINM052N')
    MARKETS = ('DEXINUS', 'DCOILBRENTEU')
    MONEY = D('0.000000001')  # USD 1 in billions
    ZERO = D(0)


    def check(test, message):
        if not test:
            raise ValueError(message)


    def amount(value):
        value = D(value)
        check(value.is_finite() and value > 0, 'Bad source value ' + str(value))
        return value


    def fmt(value):
        return format(value, 'f').rstrip('0').rstrip('.') if value.as_tuple().exponent < 0 else str(value)


    def source_value(value, divisor=1):
        return (amount(value) / D(divisor)).quantize(MONEY, rounding=ROUND_HALF_UP)


    def add(dest, key, value):
        check(key not in dest, f'Duplicate source record {key}')
        dest[key] = value


    def month_offset(month, steps):
        y, m = map(int, month.split('-'))
        q, r = divmod(12*y + m-1 + steps, 12)
        return f'{q:04}-{r+1:02}'


    def end_of(month):
        return date.fromisoformat(month_offset(month, 1) + '-01') - ONE


    def month_list(start, end):
        while start <= end:
            yield start
            start = month_offset(start, 1)


    @dataclass(frozen=True)
    class Trade:
        month: str
        effective: date
        exports: D
        imports: D
        source: str
        dated: int

        @property
        def balance(self):
            return self.exports - self.imports

        @property
        def coverage(self):
            return (100 * self.exports / self.imports).quantize(D('.000001'), rounding=ROUND_HALF_UP)


    def pib_url(number):
        if number == 'BS2014':
            return ('https://www.business-standard.com/amp/article/news-cm/'
                    'trade-deficit-widens-to-a-five-month-high-in-march-2014-114041101225_1.html')
        if len(number) == 7:
            return PIB + 'PressReleasePage.aspx?PRID=' + number + '&lang=1&reg=3'
        return PIB + 'newsite/PrintRelease.aspx?lang=2&reg=48&relid=' + number


    def get(url):
        """Public GET. TLS verification stays on. No data or logs are written here."""
        for attempt in range(2):
            try:
                req = urllib.request.Request(url, headers={
                    'User-Agent': 'Mozilla/5.0 (India merchandise trade research)',
                    'Accept': '*/*', 'Accept-Encoding': 'identity'})
                with urllib.request.urlopen(req, timeout=25) as resp:
                    body = resp.read(5_000_001)
                    check(resp.geturl().startswith('https://') and 0 < len(body) <= 5_000_000,
                          'Unexpected response')
                return body.decode('utf-8-sig', errors='replace')
            except (OSError, TimeoutError):
                if attempt:
                    raise
                time.sleep(1)


    def fred_csv(text, code):
        rows = csv.reader(io.StringIO(text))
        head = next(rows)
        check(head[0].lower() in ('observation_date', 'date') and head[1:] == [code],
              'Unexpected FRED series, expected ' + code)
        result = {}
        for raw_date, value in rows:
            day = date.fromisoformat(raw_date)
            if day > END or value.strip() in ('', '.', 'NA'):
                continue
            if code in MARKETS:
                if day >= FIRST_QUOTE:
                    add(result, day, amount(value))
            else:
                check(day.day == 1, 'Irregular monthly timestamp')
                add(result, raw_date[:7], source_value(value, 10**9 if code in PIDS else 1000))
        return result


    def fetch_fred(code):
        return fred_csv(get(FRED + code), code)


    def parse_dbie(text):
        rows = csv.reader(io.StringIO(text))
        check(next(rows)[:3] == ['date', 'Exports, US$ million', 'Imports, US$ million'],
              'DBIE total or unit changed')
        out = {}
        for stamp, x, m, *_ in rows:
            if '1990-04' <= stamp[:7] <= '2026-07':
                check(date.fromisoformat(stamp).day == 1, 'Invalid DBIE date')
                add(out, stamp[:7], (source_value(x, 1000), source_value(m, 1000)))
        return out


    def parse_dot(text, code):
        doc, = json.loads(text, parse_float=D)['series']['docs']
        check(doc['series_code'] == f'M.IN.{code}.W00' and doc['provider_code'] == 'IMF'
              and 'Millions' in doc['series_name'] and len(doc['period']) == len(doc['value']),
              'Wrong IMF country, series or units')
        out = {}
        for k, v in zip(doc['period'], doc['value']):
            if '1989-10' <= k <= '1989-12':
                add(out, k, source_value(v, 1000))
        return out


    def pair(a, b):
        check(set(a) == set(b), 'Unmatched export and import months')
        return {k: (v, b[k]) for k, v in a.items()}


    class Visible(HTMLParser):
        """PIB table and paragraph text, excluding code, style and navigation scripts."""
        def __init__(self):
            super().__init__()
            self.hidden = False
            self.parts = []

        def handle_starttag(self, tag, attrs):
            if tag in ('style', 'script', 'head'):
                self.hidden = True

        def handle_endtag(self, tag):
            if tag in ('style', 'script', 'head'):
                self.hidden = False

        def handle_data(self, data):
            if not self.hidden:
                self.parts.append(data)


    def visible(text):
        p = Visible()
        p.feed(text)
        p.close()
        return ' '.join(' '.join(p.parts).split()).lower().replace('–', '-').replace('—', '-')


    def posted(t):
        x = re.search(r'(\d{1,2})[\s-]([a-z]{3,9})[\s,\-]+((?:19|20)\d\d)\s+\d{1,2}:\d{1,2}', t)
        check(x, 'No publication date in release')
        return date(int(x[3]), ABBR[x[2][:3].upper()], int(x[1]))


    def table_values(t, month):
        """Use the first column in the merchandise table for the specified month."""
        y, n = map(int, month.split('-'))
        name = MONTHS[n-1].lower()
        if month == '2025-01':
            # PIB's Hindi edition, checked against English Ministry Table 1.
            x = re.search(r'माल निर्यात (\d+\.\d+) [\d.]+ आयात (\d+\.\d+)', t)
            check(x and 'जनवरी 2025' in t, 'Missing January 2025 table')
            return tuple(map(amount, x.groups()))
        if month >= '2021-06':
            # Prior-year, growth and cumulative columns vary by release.
            # The March 2022 page also has a full-year table.
            for m in re.finditer(r'merchandise\s+exports\s+([\d.]+)\s+.{0,90}?imports\s+([\d.]+)', t):
                heading = t[max(0, m.start()-520):m.start()]
                if not re.search(name + r'\s*' + str(y), heading):
                    continue
                x, imp = map(amount, m.groups())
                if 6 < x < 90 and 7 < imp < 125:
                    return x, imp
            raise ValueError('No monthly merchandise table for ' + month)
        # Earlier PIB annexes print the previous fiscal year first.
        fy = y - int(n < 4)
        row = rf'\b{fy}\s*-\s*(?:{fy+1}|{(fy+1)%100:02})\s+([\d,.]+)'
        heading = r'(?:exports\s*(?:&|and)\s*imports|imports\s*(?:&|and)\s*exports)[^.]{0,70}?\b([mb]illion)'
        for h in re.finditer(heading, t):
            table = t[h.end():h.end()+680]
            if name[:3] not in table[:155]:
                continue
            blocks = re.search(r'\bexports\b(.{1,265}?)\bimports\b(.{1,235}?)trade\s*balance', table)
            if blocks:
                cells = [re.search(row, block) for block in blocks.groups()]
                if all(cells):
                    divisor = 1000 if h[1] == 'million' else 1
                    return tuple(source_value(c[1].replace(',', ''), divisor) for c in cells)
        raise ValueError('Missing fiscal-year table for ' + month)


    def narrative_values(t, month):
        """Older press notes with no regular table. Match the period and unit by name."""
        year, number = map(int, month.split('-'))
        stamp = MONTHS[number-1].lower() + r'[\s,\-]*' + str(year)
        result = []
        for side in ('exports', 'imports'):
            match = re.search(
                rf'(?<!oil )\b{side}\s*(?:during|for|in)\s*(?:the month of\s*)?{stamp}'
                rf'(?:[^.;]|\.(?=\d)){{0,100}}?us\s*[$d]\s*([\d,.]+)\s*(?:\(.{{1,35}}?\)\s*)?([bm]illion)', t)
            if month == '2015-03' and side == 'imports':
                # This particular report omits "million" on total imports.
                m = re.search(r'imports imports during march, 2015 were valued at us\s*[$]\s*([\d.]+) \(rs', t)
                check(m, 'Missing total imports in March 2015')
                result.append(source_value(m[1], 1000))
            else:
                check(match, 'Missing ' + side + ' for ' + month)
                result.append(source_value(match[1].replace(',', ''), 1000 if match[2] == 'million' else 1))
        return tuple(result)


    def verify_release(text, entry):
        month, release, number, ex, im, kind = entry
        t = visible(text)
        if kind == 'press':
            check('apr 11 2014' in t and 'march 2014' in t and 'merchandise' in t and
                  '29578.43' in t and '40085.76' in t, 'Check dated March 2014 reprint')
            return ex, im
        check(posted(t) == release, f'PIB date changed for {month}')
        if kind == 'dea':
            check('april, 2012' in t and 'foreign trade' in t, 'Check April 2012 PIB title')
            # Ministry of Finance, May 2012 report Table 10. PIB HTML is a date stub.
            return ex, im
        if kind == 'mirror':
            check('january, 2016' in t and 'foreign trade' in t, 'PIB title changed')
            # The original page links a retired PDF. The 2016 copy is documented above.
            return (ex, im)
        values = narrative_values(t, month) if kind == 'text' else table_values(t, month)
        check(values == (ex, im), f'{month} expected {ex}/{im}, got {values}')
        return values


    class HTMLRows(HTMLParser):
        """Read the Federal Reserve and EIA date/value cells without extra packages."""
        def __init__(self):
            super().__init__()
            self.rows, self.row, self.cell = [], [], None

        def handle_starttag(self, tag, attrs):
            if tag == 'tr':
                self.row = []
            if tag in ('td', 'th'):
                self.cell = []

        def handle_endtag(self, tag):
            if tag in ('td', 'th') and self.cell is not None:
                self.row.append(''.join(''.join(self.cell).split()))
                self.cell = None
            if tag == 'tr':
                self.rows.append(self.row)
                self.row = []

        def handle_data(self, data):
            if self.cell is not None:
                self.cell.append(data)


    def agency_data(text, agency):
        parser = HTMLRows()
        parser.feed(text)
        parser.close()
        result = {}
        for row in parser.rows:
            if agency == 'Fed' and len(row) == 2:
                r = re.fullmatch(r'(\d{1,2})-(\w{3})-(\d\d)', row[0])
                if not r:
                    continue
                year = int(r[3])
                base = date((1900 if year > 65 else 2000) + year, ABBR[r[2].upper()], int(r[1]))
            elif agency == 'EIA' and len(row) == 6:
                r = re.match(r'(\d{4})(\w{3})-(\d{1,2})to', row[0])
                if not r:
                    continue
                base = date(int(r[1]), ABBR[r[2].upper()], int(r[3]))
                check(base.weekday() == 0, 'Invalid EIA week')
            else:
                continue
            for delta, value in enumerate(row[1:]):
                day = base + timedelta(days=delta)
                if FIRST_QUOTE <= day <= END and re.fullmatch(r'\d+\.?\d*', value):
                    add(result, day, amount(value))
        return result


    def unpack():
        raw = (RELEASES + EARLY + FX_DATA + BRENT_DATA).encode('ascii')
        check(hashlib.sha256(raw).hexdigest() == FINGERPRINT, 'Embedded observations damaged')
        archive = {}
        for line in EARLY.splitlines():
            month, x, m, origin = line.split()
            add(archive, month, (amount(x), amount(m), origin))
        releases = {}
        for line in RELEASES.splitlines():
            k, day, rid, x, m, kind = line.split()
            add(releases, k, (k, date.fromisoformat(day), rid, amount(x), amount(m), kind))
        markets = []
        for block in (FX_DATA, BRENT_DATA):
            data = {}
            for line in block.splitlines():
                month, *observations = line.split()
                for obs in observations:
                    day, value = obs.split('=')
                    add(data, date.fromisoformat(month + '-' + day), amount(value))
            markets.append(data)
        return archive, releases, markets


    def select_exact(data, expected, label):
        """Allow a longer live series, but no retroactive change in this fixed window."""
        missing = sorted(expected.keys() - data.keys())
        changed = [k for k in expected if k in data and expected[k] != data[k]]
        check(not missing and not changed,
              f'{label} has {len(missing)} missing and {len(changed)} changed records, '
              f'first examples {(missing + changed)[:3]}')
        return {k: data[k] for k in expected}


    def verify_market(data, expected, label):
        check(set(data) == set(expected), f'{label} observation dates differ')
        return select_exact(data, expected, label)


    def get_dated(entry):
        return verify_release(get(pib_url(entry[2])), entry)


    def initial_sources(archive, releases, markets, full):
        """The two sides of trade always come from the same source and vintage."""
        jobs = {
            'IMF DOTS': lambda: pair(*(parse_dot(get(DOT.format(code)), code)
                                        for code in ('TXG_FOB_USD', 'TMG_CIF_USD'))),
            'OECD': lambda: pair(*(fetch_fred(c) for c in PIDS)),
            'RBI DBIE': lambda: parse_dbie(get(DBIE)),
            'IMF IFS': lambda: pair(*(fetch_fred(c) for c in IMF_IDS)),
            'DEXINUS': lambda: fetch_fred(MARKETS[0]),
            'DCOILBRENTEU': lambda: fetch_fred(MARKETS[1]),
        }
        # Verify the 2026 attachment months plus October on ordinary runs.
        for k, entry in releases.items():
            if k >= '2026-07':
                jobs[k] = lambda item=entry: get_dated(item)
        if full:
            for tag in ('89', '96', '00'):
                jobs['Fed' + tag] = lambda code=tag: agency_data(get(FED.format(code)), 'Fed')
            jobs['EIA'] = lambda: agency_data(get(EIA), 'EIA')
        results, errors = {}, []
        with ThreadPoolExecutor(max_workers=5) as pool:
            pending = {pool.submit(call): key for key, call in jobs.items()}
            for task in as_completed(pending):
                label = pending[task]
                try:
                    results[label] = task.result()
                except Exception as err:
                    errors.append(f'{label} download or format: {err}')
        tags = {'IMF_DOTS': 'IMF DOTS', 'OECD': 'OECD', 'RBI_DBIE': 'RBI DBIE'}
        for origin, key in tags.items():
            expected = {m: v[:2] for m, v in archive.items() if v[2] == origin}
            if key in results:
                try:
                    values = select_exact(results[key], expected, key)
                    for k, v in values.items():
                        archive[k] = v + (origin,)
                    print(f'{key}: {len(values)} selected historical pairs validated live.')
                except Exception as err:
                    errors.append(str(err))
        for idx, name in enumerate(MARKETS):
            if name in results:
                try:
                    markets[idx] = verify_market(results[name], markets[idx], name)
                    print(f'{name}: {len(markets[idx]):,} dated prices validated live.')
                except Exception as err:
                    errors.append(str(err))
        for k in releases:
            if k in results:
                r = releases[k]
                releases[k] = r[:3] + results[k] + r[5:]
                print(f'{k}: PIB merchandise table and release date validated live.')
        if 'OECD' in results:
            for label, count, tolerance in [('RBI DBIE', 436, D('0.00001')), ('IMF IFS', 249, D('0.001'))]:
                if label not in results:
                    continue
                a, b = results['OECD'], results[label]
                overlap = sorted(k for k in set(a) & set(b) if k <= '2026-09')
                changed = [k for k in overlap if max(abs(x-y) for x, y in zip(a[k], b[k])) > tolerance]
                print(f'OECD and {label}: {len(overlap)} common months, {len(changed)} differ by '
                      f'more than {tolerance} USD billion. No averaging.')
                if len(overlap) < count:
                    errors.append(f'{label} overlap fell below {count} months')
        if full and all(k in results for k in ('Fed89', 'Fed96', 'Fed00', 'EIA')):
            try:
                fed = {**results['Fed89'], **results['Fed96'], **results['Fed00']}
                verify_market(fed, markets[0], 'Fed')
                verify_market(results['EIA'], markets[1], 'EIA')
                print('Direct Fed and EIA tables agree with every saved quote and observation date.')
            except Exception as err:
                errors.append(str(err))
        if full:
            # Respect the publisher by limiting parallel document requests.
            older = [r for k, r in releases.items() if k < '2026-07']
            passed = 0
            with ThreadPoolExecutor(max_workers=3) as pool:
                pending = {pool.submit(get_dated, r): r for r in older}
                for task in as_completed(pending):
                    entry = pending[task]
                    try:
                        values = task.result()
                        releases[entry[0]] = entry[:3] + values + entry[5:]
                        passed += 1
                        if passed % 30 == 0:
                            print(f'Checked {passed} older releases...', flush=True)
                    except Exception as err:
                        errors.append(f'{entry[0]} {pib_url(entry[2])}: {err}')
            print(f'Older documents checked: {passed}/{len(older)}. The two linked PIB stubs '
                  'for April 2012 and January 2016 establish dates only.')
        return errors


    def build_timeline(archive, releases):
        months = list(month_list('1989-10', '2026-10'))
        check(len(months) == 445 and len(releases) == 271 and len(archive) == 174,
              'Unexpected number of source months')
        check(not set(archive) & set(releases) and set(months) == set(archive) | set(releases),
              'Missing or duplicated trade month')
        events = []
        for k in months:
            if k in releases:
                _, published, rid, x, m, kind = releases[k]
                label = {'mirror': 'PIB_REPRINT_', 'dea': 'PIB_DATE_FINMIN_',
                         'press': 'CAPITAL_MARKET_'}.get(kind, 'PIB_')
                event = Trade(k, published + ONE, x, m, label + rid, 1)
            else:
                x, m, origin = archive[k]
                # Model assumption only. Neither publication nor vintage is verified.
                assumed = date.fromisoformat(month_offset(k, 2) + '-08')
                event = Trade(k, assumed, x, m, origin + '_RETROSPECTIVE', 0)
            check(0 < event.exports < 115 and 0 < event.imports < 160,
                  'Check nominal dollar scale for ' + k)
            check(1 < (event.effective - end_of(k)).days <= 48 and event.effective <= END,
                  'Invalid month-to-publication lag for ' + k)
            check(not events or events[-1].effective < event.effective,
                  'Non-increasing effective dates near ' + k)
            events.append(event)
        check(events[0].effective <= START < events[1].effective, 'Invalid opening history')
        return events


    def validate_quotes(markets):
        for i, (quotes, count, maxgap) in enumerate(zip(markets, (9295, 8521), (5, 13))):
            keys = sorted(quotes)
            check(len(keys) == count and keys[0] <= START - timedelta(days=31)
                  and keys[-1] == END, 'Incomplete market snapshot ' + MARKETS[i])
            check(max((s-d).days for d, s in zip(keys, keys[1:])) <= maxgap, 'Missing price block')
            check(all(v.is_finite() and 0 < v < 500 for v in quotes.values()), 'Price out of range')
        check(markets[0][END] == D('92.30') and markets[1][END] == D('99.13'),
              'Unexpected 30 November observation prices')


    FIELDS = (
        'date', 'exports_usd_billion', 'imports_usd_billion', 'trade_balance_usd_billion',
        'export_import_coverage_pct', 'usd_inr', 'brent_usd_per_barrel',
        'trade_month', 'trade_effective_date', 'trade_release_verified', 'trade_source',
        'usd_inr_observation_date', 'brent_observation_date', 'market_lag_days'
    )


    def at_or_before(keys, day):
        index = bisect.bisect_right(keys, day) - 1
        check(index >= 0, f'No observation at or before {day}. Backfill prohibited.')
        return index


    def daily_rows(events, markets, lag):
        check(0 <= lag <= 31, 'Choose a market lag between 0 and 31 calendar days')
        effective = [r.effective for r in events]
        quotes = [sorted(m) for m in markets]
        rows = []
        for offset in range(DAYS):
            day = START + timedelta(days=offset)
            position = at_or_before(effective, day)
            trade = events[position]
            cutoff = day - timedelta(days=lag)
            fx, oil = [q[at_or_before(q, cutoff)] for q in quotes]
            check(0 <= (cutoff - fx).days <= 4 and 0 <= (cutoff - oil).days <= 12,
                  f'Quote too old or ahead of cutoff on {day}')
            check(trade.effective <= day and (day - trade.effective).days <= 60,
                  f'Unexpected trade carry on {day}')
            rows.append((
                day.isoformat(), fmt(trade.exports), fmt(trade.imports), fmt(trade.balance),
                fmt(trade.coverage), fmt(markets[0][fx]), fmt(markets[1][oil]),
                trade.month, trade.effective.isoformat(), str(trade.dated), trade.source,
                fx.isoformat(), oil.isoformat(), str(lag)
            ))
        return rows


    def validate_rows(rows, events, markets, lag):
        check(len(rows) == 13483 == DAYS, 'Calendar size changed')
        index, dated_count, last_undated = -1, 0, -1
        for j, line in enumerate(rows):
            check(len(line) == len(FIELDS) and all(s.strip().lower() not in
                  {'', 'nan', 'none', 'null', 'na', 'n/a', 'inf', '-inf'} for s in line),
                  f'Blank or invalid cell at line {j + 2}')
            day = START + timedelta(days=j)
            check(line[0] == day.isoformat(), f'Gap or duplicate at {day}')
            if index+1 < len(events) and day >= events[index+1].effective:
                index += 1
            e = events[index]
            check(line[7:11] == (e.month, str(e.effective), str(e.dated), e.source),
                  f'Wrong release at {day}')
            x, m, balance, ratio = map(D, line[1:5])
            check((x, m) == (e.exports, e.imports) and x - m == balance
                  and abs(100*x/m - ratio) <= D('0.0000005'),
                  f'Wrong amount, sign or coverage at {day}')
            if e.dated:
                dated_count += 1
            else:
                last_undated = j
            check(int(line[13]) == lag, 'Invalid market lag')
            for ix, source in enumerate(markets):
                quote_day = date.fromisoformat(line[11+ix])
                check(quote_day <= day - timedelta(days=lag)
                      and source[quote_day] == D(line[5+ix]), f'Wrong market date or value for {day}')
        check(index == len(events)-1, 'Last month never used')
        check(rows[last_undated+1][0] == '2007-05-02', 'Contiguous release coverage changed')
        return dated_count, last_undated+1


    def regression_tests(rows):
        def on(stamp):
            return rows[(date.fromisoformat(stamp) - START).days]

        for day, month in [('1990-01-01', '1989-10'), ('1990-03-07', '1989-12'),
                           ('1990-03-08', '1990-01'), ('2007-05-01', '2007-02'),
                           ('2007-05-02', '2007-03'), ('2026-08-13', '2026-06'),
                           ('2026-08-14', '2026-07'), ('2026-09-15', '2026-07'),
                           ('2026-09-16', '2026-08'), ('2026-10-15', '2026-08'),
                           ('2026-10-16', '2026-09'), ('2026-11-13', '2026-09'),
                           ('2026-11-14', '2026-10'), ('2026-11-30', '2026-10')]:
            check(on(day)[7] == month, f'Unexpected month on {day}')
        for day, ex, im in [('2006-01-17', '8.28370', '10.98594'),
                            ('2015-04-18', '23.95116', '35.74468'),
                            ('2020-07-16', '21.91', '21.11'),
                            ('2022-04-14', '42.22', '60.74'),
                            ('2025-02-18', '36.43', '59.42'),
                            ('2026-08-14', '44.24', '76.22'),
                            ('2026-09-16', '43.81', '70.67'),
                            ('2026-10-16', '44.40', '74.61'),
                            ('2026-11-30', '49.47', '89.35')]:
            check(tuple(map(D, on(day)[1:3])) == (D(ex), D(im)), f'Anchor failed on {day}')
        check(D(rows[-1][3]) == D('-39.88'), 'Incorrect final balance')
        check(on('2000-02-29')[0] == '2000-02-29', 'Leap day missing')


    def save(rows, folder):
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / NAME
        temporary = None
        try:
            with tempfile.NamedTemporaryFile('w', newline='', encoding='utf-8', dir=folder,
                                             delete=False, suffix='.tmp') as file:
                temporary = Path(file.name)
                writer = csv.writer(file, lineterminator='\n')
                writer.writerow(FIELDS)
                writer.writerows(rows)
                file.flush()
                os.fsync(file.fileno())
            with temporary.open(encoding='utf-8', newline='') as file:
                reader = csv.reader(file)
                check(tuple(next(reader)) == FIELDS, 'Output header mismatch')
                check([tuple(line) for line in reader] == rows, 'CSV round-trip failed')
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        return path


    def main():
        cli = argparse.ArgumentParser(description='India merchandise trade, fixed daily research panel.')
        cli.add_argument('--output-dir', type=Path, default=OUT, help='The only output directory')
        cli.add_argument('--market-lag-days', type=int, default=14, metavar='0..31',
                         help='Use the last quote at least this many calendar days old (default 14)')
        cli.add_argument('--offline', action='store_true', help='Use the saved source edition only')
        cli.add_argument('--self-test', action='store_true', help='Test all rows offline without writing')
        cli.add_argument('--require-live', action='store_true',
                         help='Fail if any requested online check fails. Historical vintages stay pinned.')
        cli.add_argument('--audit-releases', action='store_true',
                         help='Also request older releases and original Fed and EIA tables. Slow.')
        cli.add_argument('--dated-only', action='store_true',
                         help='Keep only the uninterrupted run of dated trade data, starting 2007-05-02')
        args = cli.parse_args()
        if not 0 <= args.market_lag_days <= 31:
            cli.error('--market-lag-days must be in 0..31')
        if (args.offline or args.self_test) and (args.require_live or args.audit_releases):
            cli.error('Online checks cannot be requested in offline or self-test mode')
        try:
            early, dated, markets = unpack()
            if not (args.offline or args.self_test):
                print('Checking the fixed 2026-12-12 source edition...', flush=True)
                errors = initial_sources(early, dated, markets, args.audit_releases)
                for error in errors:
                    print('WARNING:', error, file=sys.stderr)
                if errors:
                    check(not args.require_live, 'Online checks failed. Existing output unchanged.')
                    print('Using the embedded, checked edition for any unavailable or changed inputs.')
            else:
                print('Offline run using the embedded source edition.')
            events = build_timeline(early, dated)
            validate_quotes(markets)
            lag = args.market_lag_days
            rows = daily_rows(events, markets, lag)
            count, first = validate_rows(rows, events, markets, lag)
            regression_tests(rows)
            if args.self_test:
                for extra in (0, 14, 31):
                    if lag == extra:
                        continue
                    test = daily_rows(events, markets, extra)
                    validate_rows(test, events, markets, extra)
                    regression_tests(test)
                try:
                    at_or_before([START], START - ONE)
                except ValueError:
                    pass
                else:
                    raise ValueError('Test failed: backward fill was possible')
                print('PASS. Tested all calendar days, release boundaries, quote lags, monthly '
                      'amounts, coverage and balances. No files written.')
                return 0
            if args.dated_only:
                rows = rows[first:]
                count = len(rows)
            path = save(rows, args.output_dir.expanduser().resolve())
            print(f'{rows[0][0]} through {rows[-1][0]} | {len(rows):,} unique days | '
                  f'{len(set(r[7] for r in rows))} trade months | 0 missing cells')
            print(f'Dated trade rows: {count:,}. Retrospective rows: {len(rows)-count:,}.')
            print('Monthly trade values repeat. Do not sum the daily rows.')
            print(f'Assumed quote lag: {lag} days. Observation dates are included.')
            if lag < 14:
                print('CAUTION: short lags can put unreleased US prices into an Indian backtest.')
            print('Final month, exports, imports, balance (USD bn):', rows[-1][7], *rows[-1][1:4])
            print(path)
            return 0
        except Exception as err:
            print(f'ERROR: {err}', file=sys.stderr)
            return 1

    # Snapshot of numeric source observations. No executable data.
    FINGERPRINT = 'f7ad2860f1ceab768d257b722cdc9de3e67447e0db5cd98fc1ebf192d8cf61a7'

    # Trade month, published date, release ID, USD bn exports and imports, parser
    RELEASES = """\
2003-10 2003-12-02 297 4.88466 6.9057 FY
2003-11 2004-01-01 561 4.49428 6.4128 FY
2003-12 2004-01-28 842 5.48917 7.20698 FY
2004-01 2004-03-01 1233 5.11786 6.57972 FY
2004-02 2004-03-25 1408 5.59728 6.69316 FY
2004-03 2004-04-17 1565 7.30855 6.92758 FY
2004-04 2004-05-25 1788 5.0102 6.74749 FY
2004-05 2004-06-21 2077 5.81299 7.7273 FY
2004-06 2004-07-21 2707 5.67487 7.94268 FY
2004-07 2004-08-17 3207 5.43304 7.43727 text
2004-08 2004-09-17 3893 5.62053 7.10204 text
2004-09 2004-10-15 4397 6.19838 8.58522 FY
2004-11 2004-12-13 5617 6.09728 9.04291 FY
2004-12 2005-01-12 6467 6.80626 9.42459 FY
2005-01 2005-02-14 7092 6.71615 9.58453 FY
2005-02 2005-03-14 7717 6.71105 9.34108 text
2005-03 2005-04-29 8896 8.51353 10.0839 FY
2005-04 2005-05-17 9331 6.56799 10.42254 FY
2005-05 2005-06-14 9699 7.22136 10.84318 FY
2005-06 2005-07-18 10227 7.11096 11.10123 text
2005-07 2005-08-17 11301 7.23441 9.90422 text
2005-08 2005-09-13 11938 7.35498 10.49486 text
2005-09 2005-10-17 12731 7.29654 10.48653 text
2005-10 2005-11-16 13317 8.0827 11.36719 text
2005-11 2005-12-22 14513 6.16392 9.90634 FY
2005-12 2006-01-16 14979 8.2837 10.98594 text
2006-01 2006-02-14 15481 8.45772 11.36768 text
2006-02 2006-03-14 16584 7.83449 11.04009 text
2006-04 2006-05-26 18062 8.34679 12.56093 FY
2006-05 2006-06-19 18457 9.35806 13.19335 text
2006-06 2006-07-14 18868 9.96708 13.76386 text
2006-07 2006-08-18 19949 10.1768 14.14306 text
2006-08 2006-09-22 20897 10.38116 13.86988 FY
2006-10 2006-11-28 22463 9.62109 15.82902 FY
2006-12 2007-01-27 24388 9.90203 15.58112 FY
2007-03 2007-05-01 27348 12.58358 16.38294 text
2007-04 2007-06-01 28387 10.57511 17.63533 text
2007-05 2007-07-02 28923 11.86128 18.07781 FY
2007-06 2007-08-01 29544 11.86711 19.19569 FY
2007-07 2007-09-03 30820 12.49411 17.50863 FY
2007-08 2007-10-01 31586 12.68638 19.56931 FY
2007-09 2007-11-01 32329 12.79661 17.21765 FY
2007-10 2007-12-03 33619 13.30271 20.78529 FY
2007-11 2008-01-01 34331 12.42511 19.83179 FY
2007-12 2008-02-01 35072 12.31497 17.68064 FY
2008-01 2008-03-03 35875 13.14071 22.50441 FY
2008-02 2008-04-01 37037 14.23743 18.46645 FY
2008-03 2008-05-01 38358 16.28279 23.17494 text
2008-04 2008-06-02 39315 14.4 24.274 FY
2008-05 2008-07-01 39933 13.782 24.548 FY
2008-06 2008-08-01 40901 14.664 24.452 FY
2008-07 2008-09-01 42149 16.345 27.143 FY
2008-08 2008-10-01 43283 16.005 29.946 FY
2008-09 2008-11-03 44418 13.748 24.38 FY
2008-10 2008-12-01 45162 12.822 23.36 FY
2008-11 2009-01-01 46283 11.505 21.571 FY
2008-12 2009-02-02 47164 12.69 20.256 FY
2009-01 2009-03-02 48180 12.381 18.455 FY
2009-02 2009-04-01 48421 11.913 16.823 FY
2009-03 2009-05-01 48586 11.516 15.561 FY
2009-04 2009-06-01 48976 10.743 15.747 FY
2009-05 2009-07-01 49513 11.01 16.212 FY
2009-06 2009-08-03 51377 12.815 18.977 FY
2009-07 2009-09-01 52275 13.623 19.621 FY
2009-08 2009-10-01 52923 14.289 22.661 FY
2009-09 2009-11-03 53790 13.608 21.377 FY
2009-10 2009-12-01 54847 13.193 21.994 FY
2009-11 2010-01-01 56550 13.199 22.888 FY
2009-12 2010-02-01 57484 14.606 24.753 FY
2010-01 2010-03-02 58634 14.343 24.705 FY
2010-02 2010-04-01 60014 16.091 25.057 FY
2010-03 2010-05-10 61731 19.908 27.733 FY
2010-04 2010-06-01 62211 16.887 27.307 FY
2010-05 2010-07-01 62944 16.145 27.437 FY
2010-06 2010-08-02 63971 17.745 28.299 FY
2010-07 2010-09-01 65471 16.24 29.17 FY
2010-08 2010-10-01 66111 16.644 29.679 FY
2010-09 2010-11-01 66691 18.023 27.141 FY
2010-10 2010-12-01 67891 17.96 27.689 text
2010-11 2011-01-03 68847 18.895 27.796 FY
2010-12 2011-02-01 69471 22.5 25.13 FY
2011-01 2011-03-01 70376 20.605 28.587 FY
2011-02 2011-04-01 71415 23.597 31.701 FY
2011-03 2011-05-02 71889 29.13489 34.74308 FY
2011-04 2011-06-01 72424 23.84932 32.83436 FY
2011-05 2011-07-01 72961 25.94128 40.90695 FY
2011-06 2011-08-01 73593 29.21314 36.87249 FY
2011-07 2011-09-01 75400 29.34403 40.42582 FY
2011-08 2011-10-03 76414 24.31253 38.35415 FY
2011-09 2011-11-01 76916 24.82159 34.58889 FY
2011-10 2011-12-01 77988 19.86997 39.51373 FY
2011-11 2012-01-02 79308 22.32164 35.92243 FY
2011-12 2012-02-01 80008 25.01589 37.75336 FY
2012-01 2012-03-01 80616 25.3469 40.10795 FY
2012-02 2012-04-02 82038 24.61808 39.78168 FY
2012-03 2012-05-01 82875 28.68195 42.58799 FY
2012-04 2012-06-01 84637 24.455 37.942 dea
2012-05 2012-07-02 85102 25.68138 41.94714 FY
2012-06 2012-08-01 85627 25.0672 35.37057 FY
2012-07 2012-09-03 87174 22.44296 37.93618 FY
2012-08 2012-10-01 88063 22.33044 37.95286 FY
2012-09 2012-10-11 88326 23.6983 41.77868 FY
2012-10 2012-11-12 88994 23.24691 44.20835 FY
2012-11 2012-12-11 90352 22.29963 41.5869 FY
2012-12 2013-01-11 91514 24.87757 42.5495 FY
2013-01 2013-02-13 92192 25.58724 45.58325 FY
2013-02 2013-03-11 93420 26.25936 41.18165 FY
2013-03 2013-04-18 94759 30.84965 41.16471 FY
2013-04 2013-05-13 95933 24.16437 41.95173 FY
2013-05 2013-06-17 96585 24.50566 44.64926 FY
2013-06 2013-07-12 97172 23.78564 36.03474 FY
2013-07 2013-08-12 97969 25.83446 38.10256 FY
2013-08 2013-09-10 99236 26.13594 37.05385 FY
2013-09 2013-10-09 99931 27.67933 34.4395 FY
2013-10 2013-11-11 100502 27.27097 37.82702 FY
2013-11 2013-12-11 101403 24.61329 33.83323 FY
2013-12 2014-01-10 102414 26.34606 36.48632 FY
2014-01 2014-02-11 103451 26.75236 36.66593 FY
2014-02 2014-03-11 104559 25.68894 33.81914 FY
2014-03 2014-04-11 BS2014 29.57843 40.08576 press
2014-04 2014-05-09 105031 25.63408 35.72003 FY
2014-05 2014-06-11 105555 27.9985 39.23324 FY
2014-06 2014-07-16 106717 26.47972 38.24296 FY
2014-07 2014-08-14 108785 27.7276 39.95623 FY
2014-08 2014-09-15 109684 26.95822 37.79682 FY
2014-09 2014-10-14 110523 28.90328 43.1507 FY
2014-10 2014-11-17 111470 26.09407 39.45153 FY
2014-11 2014-12-15 113373 25.96057 42.82163 FY
2014-12 2015-01-15 114670 25.39774 34.83256 FY
2015-01 2015-02-13 115441 23.8836 32.20563 FY
2015-02 2015-03-13 117041 21.54533 28.39232 FY
2015-03 2015-04-17 118310 23.95116 35.74468 text
2015-04 2015-05-15 121778 22.05472 33.04702 FY
2015-05 2015-06-16 122530 22.34675 32.75299 FY
2015-06 2015-07-15 123290 22.28943 33.11655 FY
2015-07 2015-08-14 126071 23.13726 35.94972 FY
2015-08 2015-09-15 126912 21.26631 33.74428 FY
2015-09 2015-10-15 128776 21.84498 32.32368 FY
2015-10 2015-11-16 130529 21.35279 31.12006 FY
2015-11 2015-12-15 133295 20.01422 29.79591 FY
2015-12 2016-01-18 134552 22.29748 33.96148 FY
2016-01 2016-02-15 136439 21.07557 28.7145 mirror
2016-02 2016-03-15 137998 20.7386 27.28042 FY
2016-03 2016-04-18 138961 22.71869 27.78956 FY
2016-04 2016-05-13 145349 20.56885 25.41372 FY
2016-05 2016-06-15 146246 22.17062 28.44352 FY
2016-06 2016-07-15 147128 22.5723 30.68854 FY
2016-07 2016-08-12 148875 21.68957 29.45097 FY
2016-08 2016-09-15 149821 21.5186 29.19274 FY
2016-09 2016-10-14 151677 22.88056 31.22013 FY
2016-10 2016-11-15 153626 23.5127 33.67353 FY
2016-11 2016-12-15 155452 20.00958 33.01845 FY
2016-12 2017-01-13 157333 23.88497 34.25432 FY
2017-01 2017-02-15 158483 22.11503 31.95594 FY
2017-02 2017-03-15 1484460 24.49027 33.38657 FY
2017-03 2017-04-13 161020 29.23205 39.66922 FY
2017-04 2017-05-15 1489892 24.63509 37.88428 FY
2017-05 2017-06-15 1492941 24.01462 37.85634 FY
2017-06 2017-07-14 1495666 23.56262 36.52248 FY
2017-07 2017-08-14 1499591 22.5438 33.99361 FY
2017-08 2017-09-15 1503039 23.81883 35.46279 FY
2017-09 2017-10-13 1506037 28.61341 37.5977 FY
2017-10 2017-11-14 1509482 23.09818 37.11701 FY
2017-11 2017-12-15 1512809 26.19576 40.02496 FY
2017-12 2018-01-15 175639 27.03027 41.91046 FY
2018-01 2018-02-15 1520678 24.38397 40.68244 FY
2018-02 2018-03-15 1524689 25.83436 37.81357 FY
2018-03 2018-04-13 178671 29.11 42.8 FY
2018-04 2018-05-15 1532173 25.91 39.63 FY
2018-05 2018-06-15 179994 28.86 43.48 FY
2018-06 2018-07-13 180568 27.7 44.3 FY
2018-07 2018-08-14 1543012 25.77 43.79 FY
2018-08 2018-09-14 183469 27.84 45.24 FY
2018-09 2018-10-15 1549811 27.95 41.93 FY
2018-10 2018-11-15 184774 26.98 44.11 FY
2018-11 2018-12-14 1556023 26.5 43.17 FY
2018-12 2019-01-15 1560013 27.93 41.01 FY
2019-01 2019-02-15 1564775 26.36 41.09 FY
2019-02 2019-03-15 1568914 26.67 36.26 FY
2019-03 2019-04-15 189768 32.55 43.44 FY
2019-04 2019-05-15 1572061 26.07 41.4 FY
2019-05 2019-06-14 1574644 29.99 45.35 FY
2019-06 2019-07-15 1578840 25.01 40.29 FY
2019-07 2019-08-14 1581999 26.33 39.76 FY
2019-08 2019-09-13 1585030 26.13 39.58 FY
2019-09 2019-10-15 1588199 26.03 36.89 FY
2019-10 2019-11-15 1591770 26.38 37.39 FY
2019-11 2019-12-13 1596394 25.98 38.11 FY
2019-12 2020-01-15 1599490 27.36 38.61 FY
2020-01 2020-02-14 1603251 25.97 41.14 FY
2020-02 2020-03-13 200234 27.65 37.5 FY
2020-03 2020-04-15 202278 21.41 31.16 FY
2020-04 2020-05-15 1624102 10.36 17.12 FY
2020-05 2020-06-15 1631701 19.05 22.2 FY
2020-06 2020-07-15 1638804 21.91 21.11 FY
2020-07 2020-08-14 1645841 23.64 28.47 FY
2020-08 2020-09-15 1654586 22.7 29.47 FY
2020-09 2020-10-15 1664831 27.58 30.31 FY
2020-10 2020-11-13 1672676 24.89 33.61 FY
2020-11 2020-12-15 1680830 23.52 33.39 FY
2020-12 2021-01-15 1688833 27.15 42.59 FY
2021-01 2021-02-15 1698184 27.45 41.99 FY
2021-02 2021-03-15 1704910 27.93 40.54 FY
2021-03 2021-04-15 1712051 34.45 48.38 FY
2021-04 2021-05-14 1718644 30.63 45.72 FY
2021-05 2021-06-15 1727266 32.27 38.55 FY
2021-06 2021-07-15 1735926 32.5 41.87 recent
2021-07 2021-08-13 1745500 35.43 46.4 recent
2021-08 2021-09-14 1754836 33.28 47.09 recent
2021-09 2021-10-14 1763956 33.79 56.39 recent
2021-10 2021-11-15 1772019 35.65 55.37 recent
2021-11 2021-12-14 1781427 30.04 52.94 recent
2021-12 2022-01-14 1789882 37.81 59.48 recent
2022-01 2022-02-15 232053 34.5 51.93 recent
2022-02 2022-03-14 1805697 34.57 55.45 recent
2022-03 2022-04-13 1816577 42.22 60.74 recent
2022-04 2022-05-13 1825071 40.19 60.3 recent
2022-05 2022-06-15 1834153 38.94 63.22 recent
2022-06 2022-07-14 1841477 40.13 66.31 recent
2022-07 2022-08-12 1851309 36.27 66.27 recent
2022-08 2022-09-14 1859234 33.92 61.9 recent
2022-09 2022-10-14 1867868 35.45 61.16 recent
2022-10 2022-11-15 1876131 29.78 56.69 recent
2022-11 2022-12-15 1883953 31.99 55.88 recent
2022-12 2023-01-16 1891626 34.48 58.24 recent
2023-01 2023-02-15 1899511 32.91 50.66 recent
2023-02 2023-03-15 1907162 33.88 51.31 recent
2023-03 2023-04-13 1916220 38.38 58.11 recent
2023-04 2023-05-15 1924221 34.66 49.9 recent
2023-05 2023-06-15 1932621 34.98 57.1 recent
2023-06 2023-07-14 1939443 32.97 53.1 recent
2023-07 2023-08-14 1948550 32.25 52.92 recent
2023-08 2023-09-15 1957756 34.48 58.64 recent
2023-09 2023-10-13 1967357 34.47 53.84 recent
2023-10 2023-11-15 1977061 33.57 65.03 recent
2023-11 2023-12-15 1986679 33.9 54.48 recent
2023-12 2024-01-15 1996342 38.45 58.25 recent
2024-01 2024-02-15 2006282 36.92 54.41 recent
2024-02 2024-03-15 2014929 41.4 60.11 recent
2024-03 2024-04-15 2017942 41.68 57.28 recent
2024-04 2024-05-15 2020659 34.99 54.09 recent
2024-05 2024-06-14 2025292 38.13 61.91 recent
2024-06 2024-07-15 2033324 35.2 56.18 recent
2024-07 2024-08-14 2045238 33.98 57.48 recent
2024-08 2024-09-17 2055667 34.71 64.36 recent
2024-09 2024-10-16 2065486 34.58 55.36 recent
2024-10 2024-11-14 2073286 39.2 66.34 recent
2024-11 2024-12-16 2084866 32.11 69.95 recent
2024-12 2025-01-15 2093104 38.01 59.95 recent
2025-01 2025-02-17 2104264 36.43 59.42 hindi
2025-02 2025-03-17 2111954 36.91 50.96 recent
2025-03 2025-04-16 2122016 41.97 63.51 recent
2025-04 2025-05-15 2128909 38.49 64.91 recent
2025-05 2025-06-16 2136680 38.73 60.61 recent
2025-06 2025-07-15 2144870 35.14 53.92 recent
2025-07 2025-08-14 2156504 37.24 64.59 recent
2025-08 2025-09-15 275987 35.1 61.59 recent
2025-09 2025-10-15 2179604 36.38 68.53 recent
2025-10 2025-11-17 2190829 34.38 76.06 recent
2025-11 2025-12-15 2204071 38.13 62.66 recent
2025-12 2026-01-15 2214961 38.51 63.55 recent
2026-01 2026-02-16 2228785 36.56 71.24 recent
2026-02 2026-03-16 2240674 36.61 63.71 recent
2026-03 2026-04-15 2252272 38.92 59.59 recent
2026-04 2026-05-15 2261383 43.56 71.94 recent
2026-05 2026-06-15 2273044 45.2 73.41 recent
2026-06 2026-07-13 2284139 40.41 70.84 recent
2026-07 2026-08-13 2298878 44.24 76.22 recent
2026-08 2026-09-15 2310636 43.81 70.67 recent
2026-09 2026-10-15 2323944 44.4 74.61 recent
2026-10 2026-11-13 2335914 49.47 89.35 recent"""

    # Trade month, USD bn exports and imports, retrospective source
    EARLY = """\
1989-10 1.238148196 1.789133246 IMF_DOTS
1989-11 1.230498612 1.637462297 IMF_DOTS
1989-12 1.371128261 1.929837473 IMF_DOTS
1990-01 1.564515 1.886166 OECD
1990-02 1.414034 1.83679 OECD
1990-03 1.853487 1.949673 OECD
1990-04 1.435 1.872 RBI_DBIE
1990-05 1.496 1.802 RBI_DBIE
1990-06 1.322 1.652 RBI_DBIE
1990-07 1.471 1.76 RBI_DBIE
1990-08 1.484 1.852 RBI_DBIE
1990-09 1.447 2.144 RBI_DBIE
1990-10 1.414 2.066 RBI_DBIE
1990-11 1.456 2.474 RBI_DBIE
1990-12 1.613 2.289 RBI_DBIE
1991-01 1.66 2.254 RBI_DBIE
1991-02 1.519 1.938 RBI_DBIE
1991-03 1.791 1.934 RBI_DBIE
1991-04 1.501 1.548 RBI_DBIE
1991-05 1.33 1.57 RBI_DBIE
1991-06 1.269 1.721 RBI_DBIE
1991-07 1.326 1.332 RBI_DBIE
1991-08 1.422 1.532 RBI_DBIE
1991-09 1.518 1.577 RBI_DBIE
1991-10 1.421 1.681 RBI_DBIE
1991-11 1.42 1.546 RBI_DBIE
1991-12 1.591 1.855 RBI_DBIE
1992-01 1.732 1.669 RBI_DBIE
1992-02 1.52 1.691 RBI_DBIE
1992-03 1.72 1.673 RBI_DBIE
1992-04 1.387 1.789 RBI_DBIE
1992-05 1.327 1.829 RBI_DBIE
1992-06 1.364 2.006 RBI_DBIE
1992-07 1.421 1.981 RBI_DBIE
1992-08 1.591 1.736 RBI_DBIE
1992-09 1.523 1.904 RBI_DBIE
1992-10 1.567 1.682 RBI_DBIE
1992-11 1.517 1.864 RBI_DBIE
1992-12 1.48 1.919 RBI_DBIE
1993-01 1.566 1.606 RBI_DBIE
1993-02 1.766 1.834 RBI_DBIE
1993-03 1.974 1.743 RBI_DBIE
1993-04 1.794 1.746 RBI_DBIE
1993-05 1.691 1.745 RBI_DBIE
1993-06 1.697 1.978 RBI_DBIE
1993-07 1.839 1.973 RBI_DBIE
1993-08 1.74 1.849 RBI_DBIE
1993-09 1.659 1.905 RBI_DBIE
1993-10 1.796 1.85 RBI_DBIE
1993-11 1.682 1.846 RBI_DBIE
1993-12 1.921 2.255 RBI_DBIE
1994-01 2.087 1.878 RBI_DBIE
1994-02 2.045 1.874 RBI_DBIE
1994-03 2.288 2.407 RBI_DBIE
1994-04 2.03 2.025 RBI_DBIE
1994-05 1.836 1.946 RBI_DBIE
1994-06 1.848 2.043 RBI_DBIE
1994-07 1.903 2.199 RBI_DBIE
1994-08 2.171 2.323 RBI_DBIE
1994-09 2.118 2.44 RBI_DBIE
1994-10 2.267 2.622 RBI_DBIE
1994-11 2.076 2.404 RBI_DBIE
1994-12 2.352 2.681 RBI_DBIE
1995-01 2.347 2.372 RBI_DBIE
1995-02 2.355 2.581 RBI_DBIE
1995-03 3.02 3.012 RBI_DBIE
1995-04 2.494 2.467 RBI_DBIE
1995-05 2.391 3.016 RBI_DBIE
1995-06 2.418 2.883 RBI_DBIE
1995-07 2.514 3.086 RBI_DBIE
1995-08 2.576 3.035 RBI_DBIE
1995-09 2.396 3.027 RBI_DBIE
1995-10 2.512 2.811 RBI_DBIE
1995-11 2.67 3.278 RBI_DBIE
1995-12 2.939 3.141 RBI_DBIE
1996-01 2.665 3.41 RBI_DBIE
1996-02 2.668 2.962 RBI_DBIE
1996-03 3.463 3.48 RBI_DBIE
1996-04 2.908 3.045 RBI_DBIE
1996-05 2.746 3.348 RBI_DBIE
1996-06 2.636 2.868 RBI_DBIE
1996-07 2.689 2.937 RBI_DBIE
1996-08 2.698 3.023 RBI_DBIE
1996-09 2.648 2.959 RBI_DBIE
1996-10 2.665 3.228 RBI_DBIE
1996-11 2.52 3.424 RBI_DBIE
1996-12 2.804 3.262 RBI_DBIE
1997-01 2.941 3.882 RBI_DBIE
1997-02 2.745 3.57 RBI_DBIE
1997-03 3.466 3.564 RBI_DBIE
1997-04 2.635 3.18 RBI_DBIE
1997-05 3.045 3.503 RBI_DBIE
1997-06 2.825 3.347 RBI_DBIE
1997-07 2.988 3.553 RBI_DBIE
1997-08 2.819 3.06 RBI_DBIE
1997-09 3.007 3.175 RBI_DBIE
1997-10 3.014 3.586 RBI_DBIE
1997-11 2.6 3.299 RBI_DBIE
1997-12 2.913 3.717 RBI_DBIE
1998-01 2.949 3.575 RBI_DBIE
1998-02 2.944 3.703 RBI_DBIE
1998-03 3.241 3.716 RBI_DBIE
1998-04 2.714 3.585 RBI_DBIE
1998-05 2.518 3.748 RBI_DBIE
1998-06 2.485 3.162 RBI_DBIE
1998-07 2.781 3.922 RBI_DBIE
1998-08 2.985 3.41 RBI_DBIE
1998-09 2.673 3.692 RBI_DBIE
1998-10 2.609 3.445 RBI_DBIE
1998-11 2.775 3.484 RBI_DBIE
1998-12 2.786 3.533 RBI_DBIE
1999-01 2.743 3.445 RBI_DBIE
1999-02 2.854 3.282 RBI_DBIE
1999-03 3.278 3.693 RBI_DBIE
1999-04 2.735 3.328 RBI_DBIE
1999-05 2.672 3.657 RBI_DBIE
1999-06 2.764 3.673 RBI_DBIE
1999-07 3.143 4.207 RBI_DBIE
1999-08 3.169 4.175 RBI_DBIE
1999-09 3.17 4.629 RBI_DBIE
1999-10 3.138 4.147 RBI_DBIE
1999-11 2.937 4.117 RBI_DBIE
1999-12 3.068 4.615 RBI_DBIE
2000-01 2.748 3.879 RBI_DBIE
2000-02 3.404 4.344 RBI_DBIE
2000-03 3.86 4.871 RBI_DBIE
2000-04 3.31 4.401 RBI_DBIE
2000-05 3.577 4.371 RBI_DBIE
2000-06 3.455 4.028 RBI_DBIE
2000-07 3.526 4.487 RBI_DBIE
2000-08 3.67 3.993 RBI_DBIE
2000-09 3.848 4.249 RBI_DBIE
2000-10 3.719 4.264 RBI_DBIE
2000-11 3.604 4.698 RBI_DBIE
2000-12 3.657 3.976 RBI_DBIE
2001-01 3.666 4.007 RBI_DBIE
2001-02 3.695 3.457 RBI_DBIE
2001-03 4.309 4.625 RBI_DBIE
2001-04 3.115 4.094 RBI_DBIE
2001-05 3.629 4.674 RBI_DBIE
2001-06 3.612 4.017 RBI_DBIE
2001-07 3.433 4.923 RBI_DBIE
2001-08 3.647 4.372 RBI_DBIE
2001-09 3.702 3.902 RBI_DBIE
2001-10 3.718 4.093 RBI_DBIE
2001-11 3.576 4.158 RBI_DBIE
2001-12 3.25 4.079 RBI_DBIE
2002-01 4.253 4.243 RBI_DBIE
2002-02 3.535 3.759 RBI_DBIE
2002-03 4.141 4.433 RBI_DBIE
2002-04 4.035 4.207 RBI_DBIE
2002-05 4.08 5.181 RBI_DBIE
2002-06 3.963 4.251 RBI_DBIE
2002-07 4.583 4.874 RBI_DBIE
2002-08 4.522 4.861 RBI_DBIE
2002-09 4.484 5.086 RBI_DBIE
2002-10 4.752 5.593 RBI_DBIE
2002-11 4.049 5.072 RBI_DBIE
2002-12 3.985 4.972 RBI_DBIE
2003-01 4.85 5.571 RBI_DBIE
2003-02 4.286 4.631 RBI_DBIE
2003-03 5.151 5.891 RBI_DBIE
2003-04 4.314 5.764 RBI_DBIE
2003-05 4.696 6.175 RBI_DBIE
2003-06 4.398 5.727 RBI_DBIE
2003-07 4.637 5.784 RBI_DBIE
2003-08 4.516 5.785 RBI_DBIE
2003-09 5.481 6.305 RBI_DBIE
2004-10 6.519 8.989 RBI_DBIE
2006-03 11.561 14.314 RBI_DBIE
2006-09 10.7569 17.3511 RBI_DBIE
2006-11 9.9794 16.3812 RBI_DBIE
2007-01 10.967 14.4469 RBI_DBIE
2007-02 10.5612 14.4847 RBI_DBIE"""

    # USD/INR by observation month, DD=INR per USD
    FX_DATA = """\
1989-11 01=16.89 02=16.91 03=16.91 06=16.91 07=16.88 08=16.88 09=16.9 10=16.93 13=16.93 14=16.89 15=16.92 16=16.9 17=16.92 20=16.95 21=16.92 22=16.91 24=16.92 27=17.03 28=16.98 29=16.98 30=16.96
1989-12 01=16.97 04=16.98 05=16.96 06=16.95 07=16.94 08=16.94 11=16.93 12=16.93 13=16.92 14=16.93 15=16.92 18=16.94 19=16.93 20=16.94 21=16.93 22=16.9 26=16.9 27=16.88 28=16.89 29=16.96
1990-01 02=16.96 03=16.99 04=16.94 05=16.93 08=16.93 09=16.93 10=16.92 11=16.93 12=16.94 16=16.97 17=16.97 18=16.98 19=16.97 22=17.03 23=17 24=16.98 25=16.99 26=16.97 29=16.97 30=16.96 31=16.97
1990-02 01=16.96 02=16.96 05=16.95 06=16.95 07=16.95 08=16.96 09=16.96 12=16.99 13=16.98 14=16.97 15=16.97 16=16.96 20=17 21=17.03 22=17 23=17.02 26=17.05 27=17.07 28=17.07
1990-03 01=17.07 02=17.08 05=17.05 06=17.07 07=17.05 08=17.06 09=17.1 12=17.09 13=17.1 14=17.09 15=17.07 16=17.08 19=17.11 20=17.09 21=17.13 22=17.16 23=17.16 26=17.22 27=17.21 28=17.18 29=17.17 30=17.22
1990-04 02=17.23 03=17.24 04=17.23 05=17.24 06=17.24 09=17.24 10=17.28 11=17.25 12=17.25 13=17.25 16=17.25 17=17.33 18=17.3 19=17.29 20=17.34 23=17.36 24=17.35 25=17.34 26=17.39 27=17.39 30=17.39
1990-05 01=17.38 02=17.39 03=17.37 04=17.33 07=17.33 08=17.35 09=17.32 10=17.3 11=17.29 14=17.31 15=17.31 16=17.31 17=17.33 18=17.25 21=17.29 22=17.3 23=17.29 24=17.31 25=17.3 29=17.37 30=17.35 31=17.36
1990-06 01=17.38 04=17.44 05=17.42 06=17.4 07=17.38 08=17.44 11=17.46 12=17.42 13=17.38 14=17.42 15=17.43 18=17.42 19=17.42 20=17.42 21=17.42 22=17.45 25=17.44 26=17.4 27=17.42 28=17.45 29=17.43
1990-07 02=17.45 03=17.45 05=17.42 06=17.42 09=17.38 10=17.36 11=17.39 12=17.47 13=17.42 16=17.45 17=17.44 18=17.39 19=17.42 20=17.4 23=17.42 24=17.42 25=17.42 26=17.43 27=17.4 30=17.35 31=17.35
1990-08 01=17.37 02=17.38 03=17.35 06=17.28 07=17.29 08=17.34 09=17.35 10=17.39 13=17.35 14=17.34 15=17.28 16=17.37 17=17.26 20=17.28 21=17.32 22=17.32 23=17.27 24=17.3 27=17.39 28=17.36 29=17.38 30=17.48 31=17.52
1990-09 04=17.64 05=17.54 06=17.56 07=17.68 10=17.76 11=17.77 12=17.76 13=17.8 14=17.85 17=17.86 18=17.83 19=17.85 20=18 21=18.12 24=18.06 25=18.08 26=18.09 27=18.08 28=18
1990-10 01=18.06 02=18.08 03=18.01 04=18.07 05=18.07 09=18.04 10=18.05 11=18 12=17.99 15=18 16=18.05 17=18.07 18=18.08 19=18.1 22=18.08 23=18.1 24=18.12 25=18.1 26=18.1 29=18.15 30=18.14 31=18.16
1990-11 01=18.1 02=18.08 05=18.1 06=18.1 07=18.09 08=18.13 09=18.13 13=18.14 14=18.1 15=18.08 16=18.09 19=18.07 20=18.07 21=18.02 23=18.05 26=18.08 27=18.1 28=18.13 29=18.12 30=18.17
1990-12 03=18.16 04=18.11 05=18.09 06=18.12 07=18.1 10=18.09 11=18.08 12=18.06 13=18.09 14=18.11 17=18.14 18=18.15 19=18.16 20=18.18 21=18.2 24=18.2 28=18.12 31=18.13
1991-01 02=18.1 03=18.12 04=18.13 07=18.17 08=18.22 09=18.2 10=18.24 11=18.29 14=18.34 15=18.39 16=18.38 17=18.37 18=18.37 22=18.41 23=18.42 24=18.42 25=18.4 28=18.45 29=18.49 30=18.6 31=18.61
1991-02 01=18.6 04=18.59 05=18.6 06=18.58 07=18.69 08=18.76 11=18.71 12=18.72 13=18.75 14=18.83 15=18.9 19=19.1 20=19.1 21=19.08 22=19.05 25=19.08 26=19.06 27=19.08 28=19.06
1991-03 01=19.08 04=19.06 05=19.04 06=19.03 07=19.04 08=19.09 11=19.11 12=19.1 13=19.12 14=19.14 15=19.16 18=19.23 19=19.3 20=19.35 21=19.3 22=19.21 25=19.38 26=19.59 27=19.59 28=19.57 29=19.61
1991-04 01=19.61 02=19.66 03=19.62 04=19.68 05=19.7 08=19.82 09=19.73 10=19.75 11=19.8 12=19.8 15=19.77 16=19.73 17=19.72 18=19.9 19=20.07 22=20.25 23=20.23 24=20.2 25=20.25 26=20.23 29=20.24 30=20.18
1991-05 01=20.2 02=20.21 03=20.21 06=20.35 07=20.38 08=20.35 09=20.46 10=20.46 13=20.48 14=20.48 15=20.44 16=20.48 17=20.49 20=20.7 21=20.65 22=20.66 23=20.67 24=20.7 28=20.69 29=20.69 30=20.77 31=20.89
1991-06 03=21 04=21 05=21.01 06=21 07=21.06 10=21.01 11=21.03 12=20.94 13=21 14=20.99 17=21.16 18=21.16 19=21.14 20=21.09 21=21.08 24=21.15 25=21.12 26=21.09 27=21.08 28=21.13
1991-07 01=23.09 02=23.12 03=26.28 05=26.07 08=25.86 09=25.86 10=25.92 11=25.89 12=25.88 15=25.9 16=25.96 17=25.96 18=25.87 19=25.87 22=25.77 23=25.78 24=25.75 25=25.69 26=25.72 29=25.76 30=25.72 31=25.76
1991-08 01=25.74 02=25.9 05=25.72 06=25.57 07=25.64 08=25.57 09=25.74 12=25.89 13=25.82 14=26.02 15=25.99 16=25.96 19=26 20=26 21=25.94 22=25.95 23=25.94 27=25.94 28=25.87 29=25.74 30=25.82
1991-09 03=25.83 04=25.76 05=25.79 06=25.82 09=25.79 10=25.77 11=25.79 12=25.78 13=25.8 16=25.85 17=25.96 18=25.89 19=25.89 20=25.92 23=25.89 24=25.87 25=25.83 26=25.8 27=25.87 30=25.77
1991-10 01=25.77 02=25.74 03=25.76 04=25.72 07=25.75 08=25.83 09=25.8 10=25.8 11=25.78 15=25.82 16=25.82 17=25.8 18=25.8 21=25.8 22=25.84 23=25.8 24=25.79 25=25.79 28=25.8 29=25.79 30=25.9 31=25.84
1991-11 01=25.85 04=25.8 05=25.79 06=25.79 07=25.82 08=25.84 12=25.8 13=25.8 14=25.8 15=25.8 18=25.79 19=25.8 20=25.79 21=25.78 22=25.8 25=25.77 26=25.8 27=25.82 29=25.8
1991-12 02=25.78 03=25.8 04=25.79 05=25.81 06=25.86 09=25.83 10=25.86 11=25.86 12=25.86 13=25.83 16=25.84 17=25.83 18=25.81 19=25.79 20=25.79 23=25.82 24=25.85 27=25.8 30=25.79 31=25.76
1992-01 02=25.79 03=25.81 06=25.79 07=25.79 08=25.79 09=25.82 10=25.81 13=25.8 14=25.81 15=25.86 16=25.84 17=25.94 21=25.88 22=25.86 23=25.88 24=25.98 27=25.95 28=25.94 29=25.92 30=25.91 31=25.95
1992-02 03=25.84 04=25.81 05=25.8 06=25.8 07=25.8 10=25.82 11=25.91 12=25.94 13=25.92 14=25.9 18=25.91 19=27 20=26.55 21=26.4 24=25.9 25=25.85 26=25.75 27=25.75 28=26.2
1992-03 02=26.3 03=27.9 04=27.9 05=28.05 06=27.9 09=27.95 10=27.8 11=27.85 12=28.1 13=28.2 16=28.58 17=28.48 18=28.6 19=28.6 20=28.75 23=29.25 24=29.25 25=29 26=29 27=29.05 30=28.7 31=29.1
1992-04 01=29 02=28.95 03=29 06=29 07=28.9 08=29.05 09=29 10=29 13=29.05 14=28.95 15=28.97 16=28.98 17=28.99 21=28.7 22=28.85 23=28.78 24=28.75 27=28.8 28=28.7 29=28.7 30=28.7
1992-05 01=28.4 04=28.6 05=28.7 06=28.7 07=28.7 08=28.7 11=28.35 12=28.45 13=28.35 14=28.3 15=28.4 18=28.45 19=28.2 20=28.25 21=28.53 22=28.65 26=28.78 27=28.82 28=28.75 29=28.75
1992-06 01=28.7 02=28.65 03=28.7 04=28.7 05=28.68 08=28.7 09=28.45 10=28.45 11=28.45 12=28.45 15=28.45 16=28.45 17=28.45 18=28.45 19=28.38 22=28.3 23=28.35 24=28.3 25=28.4 26=28.45 29=28.8 30=28.7
1992-07 01=28.65 02=28.55 03=28.5 06=28.58 07=28.6 08=28.65 09=28.65 10=28.65 13=28.65 14=28.65 15=28.65 16=28.65 17=28.55 20=28.55 21=28.55 22=28.5 23=28.45 24=28.52 27=28.5 28=28.48 29=28.48 30=28.48 31=28.48
1992-08 03=28.45 04=28.45 05=28.45 06=28.42 07=28.42 10=28.42 11=28.45 12=28.4 13=28.45 14=28.45 17=28.45 18=28.45 19=28.48 20=28.48 21=28.48 24=28.48 25=28.48 26=28.48 27=28.5 28=28.63
1992-09 01=28.48 02=28.48 03=28.48 04=28.48 08=28.48 09=28.48 10=28.45 11=28.45 14=28.48 15=28.48 16=28.48 17=28.48 18=28.48 21=28.48 22=28.48 23=28.48 24=28.48 25=28.48 28=28.48 29=28.45 30=28.48
1992-10 01=28.48 02=28.48 05=28.48 06=28.45 07=28.45 08=28.45 09=28.45 13=28.45 14=28.45 15=28.45 16=28.48 19=28.5 20=28.5 21=28.48 22=28.48 23=28.58 26=28.48 27=28.48 28=28.48 29=28.48 30=28.48
1992-11 02=28.48 03=28.45 04=28.45 05=28.45 06=28.45 09=28.48 10=28.47 12=28.45 13=28.45 16=28.45 17=28.48 18=28.48 19=28.48 20=28.48 23=28.48 24=28.45 25=28.5 27=28.53 30=28.54
1992-12 01=28.6 02=28.75 03=28.75 04=28.95 07=29.05 08=29.05 09=29.08 10=29.1 11=29.16 14=29.06 15=29 16=29 17=28.98 18=29 21=29 22=29 23=29 24=29 28=29 29=29 30=29 31=29
1993-01 04=29 05=29 06=29 07=29 08=29 11=29.02 12=29 13=29 14=29 15=29 19=29 20=29 21=29 22=29 25=29.05 26=29.05 27=29.2 28=29.3 29=29.2
1993-02 01=29.35 02=29.35 03=29.55 04=29.6 05=29.9 08=29.9 09=30.05 10=30.2 11=30.5 12=30.4 16=30.2 17=30.05 18=30.18 19=30.18 22=30.28 23=30.28 24=30.18 25=30.38 26=30.27
1993-03 01=33.5 02=32.8 03=32.3 04=32.3 05=32.1 08=32 09=31.8 10=31.8 11=31.9 12=31.8 15=31.8 16=31.9 17=31.8 18=31.8 19=31.75 22=31.75 23=31.75 24=31.75 25=31.75 26=31.75 29=31.5 30=31.5 31=31.5
1993-04 01=31.5 02=31.6 05=31.6 06=31.6 07=31.6 08=31.6 09=31.6 13=31.6 14=31.7 15=31.6 16=31.6 19=31.6 20=31.6 21=31.6 22=31.6 23=31.6 26=31.6 27=31.65 28=31.65 29=31.65 30=31.65
1993-05 03=31.65 04=31.6 05=31.6 06=31.6 07=31.6 10=31.6 11=31.6 12=31.6 13=31.6 14=31.6 17=31.6 18=31.6 19=31.6 20=31.6 21=31.6 24=31.6 25=31.6 26=31.6 27=31.7 28=31.7
1993-06 01=31.7 02=31.7 03=31.7 04=31.7 07=31.7 08=31.7 09=31.7 10=31.7 11=31.7 14=31.7 15=31.7 16=31.7 17=31.7 18=31.7 21=31.7 22=31.6 23=31.6 24=31.6 25=31.6 28=31.6 29=31.6 30=31.6
1993-07 01=31.6 02=31.6 06=31.6 07=31.6 08=31.6 09=31.6 12=31.6 13=31.6 14=31.6 15=31.6 16=31.6 19=31.6 20=31.6 21=31.6 22=31.6 23=31.6 26=31.6 27=31.6 28=31.6 29=31.6 30=31.6
1993-08 02=31.6 03=31.6 04=31.6 05=31.6 06=31.6 09=31.6 10=31.6 11=31.6 12=31.63 13=31.63 16=31.63 17=31.63 18=31.63 19=31.63 20=31.63 23=31.48 24=31.63 25=31.63 26=31.63 27=31.63 30=31.63 31=31.63
1993-09 01=31.63 02=31.63 03=31.63 07=31.63 08=31.63 09=31.63 10=31.63 13=31.63 14=31.63 15=31.63 16=31.53 17=31.53 20=31.53 21=31.53 22=31.53 23=31.53 24=31.53 27=31.53 28=31.53 29=31.53 30=31.53
1993-10 01=31.53 04=31.53 05=31.53 06=31.53 07=31.53 08=31.53 12=31.53 13=31.53 14=31.53 15=31.53 18=31.53 19=31.53 20=31.53 21=31.53 22=31.53 25=31.43 26=31.43 27=31.43 28=31.43 29=31.43
1993-11 01=31.43 02=31.43 03=31.43 04=31.43 05=31.43 08=31.43 09=31.43 10=31.43 12=31.43 15=31.43 16=31.43 17=31.43 18=31.43 19=31.44 22=31.44 23=31.44 24=31.44 26=31.44 29=31.44 30=31.44
1993-12 01=31.44 02=31.44 03=31.44 06=31.44 07=31.44 08=31.44 09=31.44 10=31.44 13=31.44 14=31.44 15=31.44 16=31.44 17=31.44 20=31.44 21=31.44 22=31.44 23=31.44 24=31.44 27=31.44 28=31.44 29=31.44 30=31.44 31=31.44
1994-01 03=31.44 04=31.44 05=31.44 06=31.44 07=31.44 10=31.44 11=31.44 12=31.44 13=31.44 14=31.44 18=31.44 19=31.44 20=31.44 21=31.44 24=31.44 25=31.44 26=31.44 27=31.44 28=31.44 31=31.44
1994-02 01=31.44 02=31.44 03=31.44 04=31.44 07=31.44 08=31.44 09=31.44 10=31.44 11=31.44 14=31.44 15=31.44 16=31.44 17=31.44 18=31.37 22=31.44 23=31.44 24=31.75 25=31.44 28=31.37
1994-03 01=31.72 02=31.4 03=31.44 04=31.4 07=31.38 08=31.44 09=31.44 10=31.3725 11=31.44 14=31.44 15=31.37 16=31.375 17=31.37 18=31.43 21=31.38 22=31.4 23=31.42 24=31.42 25=31.37 28=31.37 29=31.37 30=31.42 31=31.37
1994-04 01=31.42 04=31.42 05=31.37 06=31.37 07=31.37 08=31.37 11=31.42 12=31.42 13=31.42 14=31.42 15=31.37 18=31.37 19=31.37 20=31.42 21=31.37 22=31.37 25=31.42 26=31.37 27=31.42 28=31.37 29=31.37
1994-05 02=31.38 03=31.37 04=31.37 05=31.37 06=31.38 09=31.37 10=31.37 11=31.37 12=31.3725 13=31.37 16=31.38 17=31.3725 18=31.375 19=31.42 20=31.3725 23=31.3725 24=31.375 25=31.3725 26=31.3725 27=31.375 31=31.3725
1994-06 01=31.38 02=31.3725 03=31.66 06=31.37 07=31.3725 08=31.37 09=31.3725 10=31.37 13=31.3725 14=31.3725 15=31.37 16=31.37 17=31.37 20=31.37 21=31.3725 22=31.37 23=31.3725 24=31.37 27=31.37 28=31.37 29=31.3725 30=31.37
1994-07 01=31.3725 05=31.3725 06=31.3825 07=31.3775 08=31.375 11=31.375 12=31.37 13=31.37 14=31.3725 15=31.3675 18=31.37 19=31.3725 20=31.3725 21=31.3775 22=31.45 25=31.37 26=31.37 27=31.3675 28=31.37 29=31.3725
1994-08 01=31.3725 02=31.3725 03=31.375 04=31.375 05=31.375 08=31.37 09=31.3725 10=31.3725 11=31.37 12=31.3725 15=31.375 16=31.3725 17=31.37 18=31.3725 19=31.375 22=31.3675 23=31.3675 24=31.3775 25=31.3725 26=31.3725 29=31.3775 30=31.3725 31=31.3725
1994-09 01=31.375 02=31.3725 06=31.3725 07=31.375 08=31.3725 09=31.375 12=31.3725 13=31.3725 14=31.3725 15=31.375 16=31.37 19=31.3725 20=31.37 21=31.375 22=31.375 23=31.3725 26=31.37 27=31.3725 28=31.37 29=31.3675 30=31.3675
1994-10 03=31.37 04=31.375 05=31.37 06=31.375 07=31.3725 11=31.37 12=31.37 13=31.37 14=31.3725 17=31.37 18=31.3725 19=31.3725 20=31.3725 21=31.3725 24=31.37 25=31.37 26=31.3725 27=31.385 28=31.37 31=31.38
1994-11 01=31.39 02=31.43 03=31.405 04=31.41 07=31.435 08=31.42 09=31.425 10=31.435 14=31.385 15=31.375 16=31.3725 17=31.3725 18=31.3725 21=31.37 22=31.3675 23=31.3725 25=31.3775 28=31.375 29=31.39 30=31.4
1994-12 01=31.4225 02=31.39 05=31.395 06=31.385 07=31.375 08=31.3725 09=31.3725 12=31.3725 13=31.3725 14=31.37 15=31.3725 16=31.375 19=31.405 20=31.41 21=31.4025 22=31.405 23=31.3925 27=31.4125 28=31.41 29=31.3925 30=31.3725
1995-01 03=31.3725 04=31.37 05=31.3675 06=31.37 09=31.3725 10=31.37 11=31.3675 12=31.37 13=31.3675 17=31.375 18=31.37 19=31.3725 20=31.3725 23=31.375 24=31.3775 25=31.39 26=31.375 27=31.38 30=31.38 31=31.3775
1995-02 01=31.3725 02=31.375 03=31.3825 06=31.37 07=31.3725 08=31.3675 09=31.375 10=31.375 13=31.3725 14=31.37 15=31.375 16=31.365 17=31.37 21=31.3875 22=31.3775 23=31.3825 24=31.4 27=31.395 28=31.425
1995-03 01=31.415 02=31.485 03=31.365 06=31.83 07=31.9 08=31.81 09=31.685 10=31.78 13=31.8005 14=31.835 15=31.385 16=31.455 17=31.405 20=31.5 21=31.505 22=31.565 23=31.6 24=31.62 27=31.615 28=31.55 29=31.5 30=31.455 31=31.43
1995-04 03=31.47 04=31.41 05=31.445 06=31.43 07=31.41 10=31.4 11=31.4 12=31.39 13=31.36 14=31.36 17=31.41 18=31.395 19=31.4 20=31.44 21=31.425 24=31.4 25=31.38 26=31.38 27=31.39 28=31.45
1995-05 01=31.44 02=31.432 03=31.43 04=31.42 05=31.42 08=31.4 09=31.39 10=31.435 11=31.38 12=31.44 15=31.45 16=31.45 17=31.44 18=31.44 19=31.42 22=31.407 23=31.387 24=31.4 25=31.41 26=31.4 30=31.3725 31=31.43
1995-06 01=31.42 02=31.44 05=31.4 06=31.4 07=31.412 08=31.41 09=31.42 12=31.42 13=31.4 14=31.4 15=31.4 16=31.4 19=31.4 20=31.4 21=31.39 22=31.38 23=31.39 26=31.377 27=31.375 28=31.407 29=31.43 30=31.41
1995-07 03=31.41 05=31.38 06=31.38 07=31.39 10=31.372 11=31.402 12=31.37 13=31.372 14=31.37 17=31.38 18=31.38 19=31.39 20=31.38 21=31.37 24=31.38 25=31.377 26=31.39 27=31.387 28=31.395 31=31.43
1995-08 01=31.42 02=31.42 03=31.417 04=31.42 07=31.44 08=31.45 09=31.47 10=31.45 11=31.457 14=31.495 15=31.49 16=31.62 17=31.595 18=31.59 21=31.62 22=31.63 23=31.7 24=31.82 25=31.72 28=31.85 29=31.85 30=31.83 31=31.87
1995-09 01=31.925 05=32.4 06=32.29 07=32.21 08=32.26 11=32.47 12=32.71 13=32.89 14=34.05 15=33.9 18=33.78 19=33.89 20=33.84 21=34 22=33.82 25=34 26=33.92 27=33.91 28=33.99 29=33.94
1995-10 02=33.92 03=33.9 04=33.82 05=33.91 06=33.91 10=33.89 11=33.87 12=33.965 13=34.35 16=34.6 17=34.85 18=34.91 19=35.09 20=35.65 23=35.65 24=35.6 25=35.6 26=35.6 27=35.5 30=34.9 31=34.3
1995-11 01=34.6 02=34.5 03=34.7 06=34.77 07=34.61 08=34.35 09=34.53 10=34.56 13=34.57 14=34.59 15=34.58 16=34.81 17=34.71 20=34.82 21=34.82 22=34.83 24=34.88 27=34.93 28=34.93 29=34.91 30=34.91
1995-12 01=34.93 04=34.92 05=34.87 06=34.84 07=34.84 08=34.93 11=34.84 12=34.88 13=34.96 14=34.975 15=34.97 18=34.99 19=34.98 20=34.98 21=35.03 22=34.99 26=35.01 27=35.07 28=35.14 29=35.18
1996-01 02=35.21 03=35.22 04=35.32 05=35.44 08=35.85 09=35.87 10=35.8 11=35.81 12=35.78 16=35.91 17=35.86 18=35.895 19=35.91 22=35.85 23=35.76 24=35.84 25=36.06 26=36.07 29=35.99 30=36.14 31=36.46
1996-02 01=36.61 02=36.8 05=38.05 06=37.75 07=37.3 08=37.2 09=36.95 12=36.97 13=36.76 14=36.52 15=36.53 16=36.55 20=36.56 21=36.63 22=36.8 23=36.28 26=35.92 27=35.57 28=35.29 29=34.85
1996-03 01=34.6 04=34.55 05=34.3 06=34.12 07=34.25 08=34.2 11=34.25 12=34.13 13=34.21 14=34.15 15=34.48 18=35.2 19=35.35 20=35.5 21=35 22=34.6 25=34.1 26=34.1 27=34.55 28=34.2 29=34.35
1996-04 01=34.25 02=34.35 03=34.2 04=34.5 05=34.2 08=34.15 09=34.15 10=34.25 11=34.3 12=34.25 15=34.5 16=34.4 17=34.25 18=34.3 19=34.25 22=34.2 23=34.3 24=34.25 25=34.35 26=34.35 29=34.28 30=35
1996-05 01=34.8 02=34.75 03=34.65 06=34.65 07=34.45 08=34.7 09=35.2 10=35.35 13=35.4 14=35 15=34.9 16=35 17=35.1 20=35.1 21=35.2 22=35.05 23=35.1 24=35.25 28=35.18 29=35.25 30=35.24 31=35.23
1996-06 03=35.1 04=35.1 05=35.06 06=35 07=35 10=35 11=35.05 12=35.05 13=35.1 14=35.1 17=35.1 18=35.15 19=35.1 20=35.1 21=35.05 24=35.1 25=35.1 26=35.1 27=35.2 28=35.43
1996-07 01=35.1 02=35.15 03=35.15 05=35.2 08=35.45 09=35.4 10=35.45 11=35.6 12=35.6 15=35.7 16=35.95 17=36 18=35.83 19=35.8 22=35.75 23=35.8 24=35.75 25=35.85 26=35.8 29=35.8 30=36.85 31=35.7
1996-08 01=35.65 02=35.55 05=35.8 06=35.8 07=35.8 08=35.95 09=35.9 12=35.8 13=35.8 14=35.8 15=35.8 16=35.8 19=35.8 20=35.8 21=35.7 22=35.8 23=35.8 26=35.85 27=35.85 28=35.85 29=35.85 30=35.85
1996-09 03=35.75 04=35.95 05=35.95 06=35.85 09=35.85 10=35.85 11=35.85 12=35.95 13=35.85 16=35.9 17=35.9 18=35.9 19=35.85 20=35.9 23=35.85 24=35.85 25=35.85 26=35.85 27=35.85 30=35.85
1996-10 01=35.85 02=35.85 03=35.8 04=35.8 07=35.85 08=35.85 09=35.85 10=35.85 11=35.7 15=35.75 16=35.75 17=35.8 18=35.73 21=35.85 22=35.85 23=35.65 24=35.75 25=35.75 28=35.8 29=35.85 30=35.85 31=35.9
1996-11 01=35.84 04=35.75 05=35.74 06=35.85 07=35.85 08=36.12 12=35.9 13=35.9 14=36 15=35.95 18=35.85 19=35.757 20=35.7 21=35.75 22=35.75 25=35.85 26=35.9 27=35.74 29=35.747
1996-12 02=35.8 03=35.75 04=35.83 05=35.87 06=35.9 09=35.922 10=35.91 11=35.9 12=35.9 13=35.9 16=35.89 17=35.85 18=35.95 19=35.92 20=35.89 23=35.88 24=35.85 26=35.85 27=35.85 30=35.95 31=35.95
1997-01 02=36 03=35.95 06=35.93 07=35.97 08=35.95 09=35.897 10=35.9 13=35.9 14=35.9 15=35.88 16=35.88 17=35.89 21=35.9 22=35.9 23=35.88 24=35.82 27=35.9 28=35.9 29=35.9 30=35.83 31=35.9
1997-02 03=35.88 04=35.87 05=35.88 06=35.9 07=35.88 10=35.89 11=35.89 12=35.84 13=35.95 14=35.89 18=35.9 19=35.9 20=35.88 21=35.9 24=35.9 25=35.9 26=35.86 27=35.9 28=35.91
1997-03 03=35.86 04=35.895 05=35.88 06=35.88 07=35.87 10=35.9 11=35.86 12=35.85 13=35.87 14=35.85 17=35.89 18=35.89 19=35.9 20=35.91 21=35.9 24=35.885 25=35.9 26=35.9 27=35.9 28=35.91 31=35.88
1997-04 01=35.89 02=35.9 03=35.87 04=35.88 07=35.88 08=35.89 09=35.86 10=35.85 11=35.88 14=35.85 15=35.837 16=35.8 17=35.83 18=35.8 21=35.78 22=35.79 23=35.76 24=35.77 25=35.782 28=35.77 29=35.77 30=35.78
1997-05 01=35.77 02=35.76 05=35.8 06=35.86 07=35.889 08=35.872 09=35.86 12=35.86 13=35.86 14=35.855 15=35.84 16=35.84 19=35.82 20=35.795 21=35.81 22=35.79 23=35.76 27=35.84 28=35.82 29=35.82 30=35.8
1997-06 02=35.83 03=35.82 04=35.797 05=35.755 06=35.8 09=35.8 10=35.8 11=35.827 12=35.85 13=35.83 16=35.83 17=35.82 18=35.79 19=35.845 20=35.83 23=35.83 24=35.84 25=35.82 26=35.83 27=35.83 30=35.85
1997-07 01=35.83 02=35.8 03=35.79 07=35.82 08=35.8 09=35.78 10=35.77 11=35.73 14=35.75 15=35.73 16=35.73 17=35.72 18=35.71 21=35.72 22=35.71 23=35.71 24=35.71 25=35.705 28=35.75 29=35.737 30=35.72 31=35.72
1997-08 01=35.8 04=35.8 05=35.737 06=35.735 07=35.727 08=35.74 11=35.727 12=35.73 13=35.732 14=35.74 15=35.81 18=35.74 19=35.73 20=36.2 21=36.3 22=36.4 25=36.6 26=36.5 27=36.5 28=36.45 29=36.48
1997-09 02=36.57 03=36.48 04=36.51 05=37 08=36.56 09=36.66 10=36.47 11=36.65 12=36.6 15=36.46 16=36.65 17=36.46 18=36.4 19=36.5 22=36.4 23=36.4 24=36.3 25=36.25 26=36.25 29=36.227 30=36.19
1997-10 01=36.2 02=37 03=36.25 06=36.2 07=36.25 08=36.25 09=36.22 10=36.25 14=36.3 15=36.257 16=36.235 17=36.237 20=36.25 21=36.25 22=36.2 23=36.3 24=36.3 27=36.34 28=36.3 29=36.345 30=36.32 31=36.39
1997-11 03=36.405 04=36.4 05=36.4 06=36.5 07=36.55 10=36.64 12=36.76 13=36.8 14=36.8 17=36.94 18=37.6 19=37.6 20=37.54 21=37.83 24=38.32 25=38.265 26=38.75 28=39.1
1997-12 01=39.45 02=39.5 03=39.45 04=39.15 05=39 08=38.995 09=39.15 10=39.15 11=39.6 12=39.6 15=39.575 16=40 17=40 18=40 19=40 22=39.06 23=39.01 24=39 26=39.3 29=39.16 30=39.35 31=39.3
1998-01 02=39.4 05=39.48 06=39.55 07=39.76 08=39.8 09=39.95 12=39.97 13=40 14=40.3 15=40.4 16=40 20=39.2 21=38.9 22=38.9 23=38.85 26=38.41 27=38.45 28=38.9 29=38.8 30=38.8
1998-02 02=38.95 03=38.9 04=38.85 05=38.85 06=38.85 09=38.56 10=38.9 11=38.79 12=38.85 13=38.85 17=38.95 18=38.9 19=38.9 20=39.39 23=39.3 24=39.35 25=39.26 26=39.3 27=39.45
1998-03 02=39.6 03=39.53 04=39.54 05=39.54 06=39.55 09=39.455 10=39.55 11=39.53 12=39.55 13=39.8 16=39.575 17=39.55 18=39.65 19=39.68 20=39.55 23=39.54 24=39.58 25=39.6 26=39.55 27=39.51 30=39.55 31=39.53
1998-04 01=39.55 02=39.55 03=39.56 06=39.58 07=39.74 08=39.409 09=39.8 10=39.9 13=39.7 14=39.65 15=39.72 16=39.74 17=39.73 20=39.71 21=39.8 22=39.75 23=39.78 24=39.72 27=39.75 28=39.805 29=39.78 30=39.74
1998-05 01=39.82 04=39.75 05=39.8 06=39.84 07=39.8 08=39.805 11=39.79 12=39.85 13=39.85 14=40.65 15=40.65 18=40.57 19=40.572 20=40.53 21=40.546 22=40.7 26=41.3 27=41.45 28=42.35 29=41.75
1998-06 01=41.85 02=41.87 03=41.8 04=41.95 05=41.85 08=41.86 09=42.45 10=42.45 11=42.45 12=42.2 15=42.4 16=42.35 17=42.25 18=42.3 19=42.6 22=42.8 23=42.95 24=42.85 25=42.85 26=42.9 29=42.59 30=42.5
1998-07 01=42.35 02=42.75 03=42.6 06=42.56 07=42.6 08=42.75 09=42.75 10=42.6 13=42.7 14=42.65 15=42.75 16=42.75 17=42.55 20=42.55 21=42.49 22=42.47 23=42.55 24=42.632 27=42.6 28=42.65 29=42.55 30=42.62 31=42.6
1998-08 03=42.6 04=42.57 05=42.6 06=42.56 07=42.7 10=42.75 11=43 12=43.05 13=43.05 14=43.23 17=43.28 18=43.4 19=43.6 20=42.9 21=42.7 24=42.6 25=42.56 26=42.55 27=42.65 28=42.7 31=42.65
1998-09 01=42.65 02=42.58 03=42.6 04=42.655 08=42.6 09=42.6 10=42.6 11=42.57 14=42.6 15=42.55 16=42.55 17=42.55 18=42.585 21=42.55 22=42.6 23=42.63 24=42.55 25=42.55 28=42.56 29=42.55 30=42.48
1998-10 01=42.5 02=42.45 05=42.5 06=42.45 07=42.4 08=42.4 09=42.4 13=42.4 14=42.35 15=42.33 16=42.35 19=42.35 20=42.34 21=42.34 22=42.32 23=42.35 26=42.4 27=42.4 28=42.35 29=42.45 30=42.45
1998-11 02=42.35 03=42.4 04=42.33 05=42.39 06=42.3 09=42.32 10=42.33 12=42.37 13=42.39 16=42.41 17=42.5 18=42.5 19=42.5 20=42.45 23=42.44 24=42.48 25=42.43 27=42.6 30=42.65
1998-12 01=42.61 02=42.61 03=42.56 04=42.58 07=42.59 08=42.62 09=42.6 10=42.61 11=42.61 14=42.6 15=42.6 16=42.6 17=42.62 18=42.6 21=42.58 22=42.58 23=42.55 24=42.6 28=42.58 29=42.6 30=42.58 31=42.52
1999-01 04=42.6 05=42.56 06=42.55 07=42.55 08=42.55 11=42.55 12=42.55 13=42.53 14=42.55 15=42.5 19=42.55 20=42.55 21=42.54 22=42.55 25=42.55 26=42.52 27=42.52 28=42.55 29=42.54
1999-02 01=42.55 02=42.54 03=42.5 04=42.52 05=42.5 08=42.5 09=42.5 10=42.45 11=42.51 12=42.6 16=42.51 17=42.5 18=42.51 19=42.47 22=42.43 23=42.48 24=42.6 25=42.6 26=42.83
1999-03 01=42.54 02=42.58 03=42.58 04=42.55 05=42.55 08=42.56 09=42.53 10=42.5 11=42.48 12=42.52 15=42.5 16=42.5 17=42.5 18=42.5 19=42.5 22=42.5 23=42.5 24=42.5 25=42.5 26=42.5 29=42.48 30=42.5 31=42.5
1999-04 01=42.5 02=42.5 05=42.5 06=42.75 07=42.75 08=42.76 09=42.78 12=42.77 13=42.9 14=42.85 15=42.9 16=42.75 19=42.95 20=42.9 21=42.9 22=42.81 23=42.85 26=42.9 27=42.91 28=42.9 29=42.86 30=42.84
1999-05 03=42.85 04=42.8 05=42.8 06=42.8 07=42.8 10=42.8 11=42.8 12=42.8 13=42.8 14=42.83 17=42.76 18=42.77 19=42.8 20=42.8 21=42.8 24=42.8 25=42.8 26=42.95 27=43.45 28=43.17
1999-06 01=43 02=43 03=43 04=43 07=43.05 08=43.05 09=43.07 10=43.15 11=43.06 14=43.25 15=43.45 16=43.2 17=43.2 18=43.16 21=43.17 22=43.3 23=43.27 24=43.45 25=43.45 28=43.45 29=43.5 30=43.45
1999-07 01=43.35 02=43.45 06=43.4 07=43.45 08=43.5 09=43.35 12=43.3 13=43.35 14=43.35 15=43.26 16=43.35 19=43.25 20=43.26 21=43.35 22=43.35 23=43.28 26=43.28 27=43.4 28=43.33 29=43.43 30=43.45
1999-08 02=43.38 03=43.38 04=43.4 05=43.45 06=43.48 09=43.35 10=43.45 11=43.47 12=43.5 13=43.52 16=43.5 17=43.54 18=43.55 19=43.59 20=43.59 23=43.53 24=43.65 25=43.55 26=43.55 27=43.53 30=43.56 31=43.55
1999-09 01=43.55 02=43.6 03=43.57 07=43.58 08=43.57 09=43.58 10=43.55 13=43.58 14=43.6 15=43.6 16=43.61 17=43.61 20=43.61 21=43.63 22=43.58 23=43.59 24=43.59 27=43.59 28=43.68 29=43.7 30=43.59
1999-10 01=43.73 04=43.73 05=43.73 06=43.7 07=43.65 08=43.55 12=43.55 13=43.56 14=43.55 15=43.56 18=43.52 19=43.4 20=43.5 21=43.5 22=43.5 25=43.385 26=43.4 27=43.52 28=43.51 29=43.51
1999-11 01=43.51 02=43.45 03=43.46 04=43.45 05=43.45 08=43.46 09=43.46 10=43.45 12=43.45 15=43.45 16=43.47 17=43.45 18=43.45 19=43.46 22=43.45 23=43.45 24=43.45 26=43.48 29=43.43 30=43.48
1999-12 01=43.45 02=43.45 03=43.45 06=43.43 07=43.5 08=43.5 09=43.5 10=43.5 13=43.57 14=43.6 15=43.54 16=43.55 17=43.55 20=43.55 21=43.55 22=43.55 23=43.55 24=43.55 27=43.55 28=43.55 29=43.55 30=43.55 31=43.51
2000-01 03=43.55 04=43.55 05=43.55 06=43.55 07=43.55 10=43.55 11=43.6 12=43.6 13=43.55 14=43.55 18=43.6 19=43.6 20=43.6 21=43.6 24=43.62 25=43.59 26=43.65 27=43.63 28=43.65 31=43.65
2000-02 01=43.62 02=43.65 03=43.65 04=43.65 07=43.64 08=43.63 09=43.65 10=43.58 11=43.65 14=43.65 15=43.64 16=43.75 17=43.68 18=43.68 22=43.65 23=43.68 24=43.65 25=43.65 28=43.68 29=43.65
2000-03 01=43.63 02=43.65 03=43.65 06=43.63 07=43.63 08=43.65 09=43.63 10=43.65 13=43.65 14=43.64 15=43.65 16=43.58 17=43.65 20=43.63 21=43.59 22=43.65 23=43.65 24=43.65 27=43.62 28=43.65 29=43.65 30=43.65 31=43.65
2000-04 03=43.632 04=43.65 05=43.68 06=43.65 07=43.67 10=43.66 11=43.68 12=43.7 13=43.7 14=43.75 17=43.68 18=43.7 19=43.7 20=43.687 21=43.7 24=43.655 25=43.7 26=43.7 27=43.7 28=43.7
2000-05 01=43.67 02=43.75 03=43.73 04=43.67 05=43.7 08=43.7 09=43.7 10=44.3 11=44.44 12=44.15 15=44.44 16=44.05 17=44.02 18=44.03 19=44 22=44.02 23=44.15 24=44.25 25=44.2 26=44.4 30=44.65 31=44.65
2000-06 01=44.65 02=44.7 05=44.75 06=44.75 07=44.83 08=44.85 09=44.85 12=44.85 13=44.8 14=44.72 15=44.8 16=44.83 19=44.85 20=44.75 21=44.7 22=44.7 23=44.75 26=44.75 27=44.7 28=44.72 29=44.73 30=44.7
2000-07 03=44.72 05=44.69 06=44.81 07=44.78 10=44.75 11=44.75 12=44.75 13=44.78 14=44.78 17=44.74 18=44.83 19=44.85 20=45.02 21=44.8 24=44.77 25=44.95 26=44.98 27=44.95 28=44.96 31=45.15
2000-08 01=45.15 02=45.4 03=45.4 04=45.4 07=45.62 08=45.8 09=45.7 10=45.9 11=45.9 14=45.85 15=45.8 16=45.8 17=45.95 18=45.9 21=45.73 22=45.75 23=45.9 24=46.05 25=46.05 28=45.83 29=46 30=45.9 31=45.9
2000-09 01=45.8 05=45.74 06=45.65 07=46.05 08=45.73 11=45.65 12=45.7 13=45.7 14=45.8 15=45.85 18=46.15 19=46.45 20=46.3 21=46.09 22=46.18 25=46.16 26=46.1 27=46.15 28=46.05 29=46.06
2000-10 02=46.1 03=46.18 04=46.17 05=46.17 06=46.17 10=46.25 11=46.35 12=46.3 13=46.45 16=46.4 17=46.35 18=46.45 19=46.4 20=46.4 23=46.45 24=46.48 25=46.7 26=46.7 27=46.78 30=46.78 31=46.9
2000-11 01=46.82 02=46.85 03=46.7 06=46.64 07=46.7 08=46.72 09=46.75 10=46.78 13=46.77 14=46.85 15=46.83 16=46.85 17=46.82 20=46.9 21=46.85 22=46.86 24=46.91 27=46.9 28=46.93 29=46.95 30=46.87
2000-12 01=46.89 04=46.88 05=46.8 06=46.78 07=46.8 08=46.8 11=46.78 12=46.78 13=46.8 14=46.8 15=46.8 18=46.79 19=46.75 20=46.75 21=46.74 22=46.77 26=46.75 27=46.73 28=46.75 29=46.75
2001-01 02=46.74 03=46.75 04=46.78 05=46.76 08=46.73 09=46.68 10=46.68 11=46.68 12=47.47 16=46.55 17=46.48 18=46.45 19=46.43 22=46.43 23=46.39 24=46.42 25=46.54 26=46.53 29=46.5 30=46.46 31=46.44
2001-02 01=46.41 02=46.44 05=46.43 06=46.42 07=46.46 08=46.46 09=46.54 12=46.56 13=46.6 14=46.65 15=46.63 16=46.55 20=46.66 21=46.65 22=46.63 23=46.65 26=46.66 27=46.68 28=46.59
2001-03 01=46.59 02=46.59 05=46.57 06=46.53 07=46.57 08=46.56 09=46.55 12=46.57 13=46.7 14=46.69 15=46.66 16=46.69 19=46.72 20=46.71 21=46.71 22=46.74 23=46.72 26=46.69 27=46.65 28=46.65 29=46.66 30=46.85
2001-04 02=46.65 03=46.67 04=46.6 05=46.64 06=46.58 09=46.58 10=46.6 11=46.75 12=46.75 13=46.89 16=47.07 17=46.95 18=46.95 19=46.88 20=46.88 23=46.82 24=46.88 25=46.88 26=46.78 27=46.88 30=46.88
2001-05 01=46.87 02=46.87 03=46.87 04=46.87 07=46.84 08=46.83 09=46.85 10=46.88 11=46.85 14=47 15=47.03 16=46.97 17=46.99 18=46.98 21=47 22=47.06 23=47.02 24=47.02 25=47.02 29=47.02 30=47 31=47
2001-06 01=47.05 04=47.06 05=47 06=47.03 07=47 08=47.03 11=47.04 12=47.08 13=47.09 14=47 15=47.05 18=47.02 19=47.02 20=47.01 21=47.05 22=47.04 25=47.06 26=47.07 27=47.04 28=47.06 29=47.09
2001-07 02=47.18 03=47.17 05=47.18 06=47.17 09=47.19 10=47.19 11=47.21 12=47.2 13=47.21 16=47.2 17=47.16 18=47.12 19=47.16 20=47.17 23=47.17 24=47.11 25=47.19 26=47.2 27=47.19 30=47.19 31=47.18
2001-08 01=47.16 02=47.11 03=47.17 06=47.16 07=47.11 08=47.19 09=47.18 10=47.17 13=47.17 14=47.15 15=47.16 16=47.16 17=47.17 20=47.18 21=47.18 22=47.18 23=47.17 24=47.17 27=47.19 28=47.19 29=47.16 30=47.18 31=47.17
2001-09 04=47.22 05=47.2 06=47.22 07=47.27 10=47.38 12=47.39 13=47.49 14=47.75 17=47.77 18=48.05 19=47.96 20=48.03 21=48.08 24=48.08 25=48.91 26=47.91 27=47.91 28=47.9
2001-10 01=48.03 02=48.03 03=47.96 04=48.04 05=48.05 09=48.17 10=48.09 11=48.09 12=48.07 15=48.07 16=48.05 17=48.05 18=48.08 19=48.08 22=48.05 23=48.03 24=48.08 25=48 26=48.02 29=48.02 30=48.03 31=48.04
2001-11 01=48.05 02=48.04 05=48.02 06=48.04 07=48.04 08=48.07 09=48.05 13=48.11 14=48.11 15=48.03 16=48.03 19=48 20=48.03 21=48.03 23=48.1 26=48.05 27=48.08 28=47.99 29=48.01 30=47.98
2001-12 03=47.93 04=47.93 05=47.94 06=47.9 07=47.86 10=47.87 11=47.85 12=47.84 13=47.84 14=47.86 17=47.86 18=47.86 19=47.8 20=47.83 21=47.85 24=47.95 26=47.95 27=48.21 28=48.29 31=48.27
2002-01 02=48.27 03=48.28 04=48.3 07=48.28 08=48.3 09=48.32 10=48.41 11=48.44 14=48.36 15=48.31 16=48.3 17=48.31 18=48.27 22=48.3 23=48.35 24=48.35 25=48.38 28=48.37 29=48.43 30=48.53 31=48.56
2002-02 01=48.55 04=48.61 05=48.69 06=48.71 07=48.72 08=48.7 11=48.75 12=48.69 13=48.9 14=48.71 15=48.71 19=48.67 20=48.64 21=48.69 22=48.79 25=48.82 26=48.75 27=48.76 28=48.76
2002-03 01=48.76 04=48.72 05=48.72 06=48.71 07=48.76 08=48.76 11=48.76 12=48.76 13=48.74 14=48.77 15=48.73 18=48.74 19=48.76 20=48.76 21=48.78 22=48.8 25=48.8 26=48.78 27=48.83 28=48.83 29=48.83
2002-04 01=48.83 02=48.85 03=48.91 04=48.92 05=48.86 08=48.91 09=48.92 10=48.91 11=48.93 12=48.94 15=48.96 16=48.96 17=48.96 18=48.93 19=48.92 22=48.95 23=49.01 24=49 25=49 26=48.99 29=49.01 30=48.98
2002-05 01=48.98 02=48.98 03=49 06=48.97 07=48.99 08=48.97 09=48.99 10=49.02 13=49.03 14=49.02 15=49.04 16=49.05 17=49.04 20=49.06 21=49.01 22=49.01 23=49.07 24=49.02 28=49.02 29=49.01 30=49.03 31=49.06
2002-06 03=49.07 04=49.07 05=49.05 06=49.03 07=49.05 10=49.02 11=49 12=49 13=49.04 14=49.03 17=49.02 18=48.99 19=48.94 20=48.94 21=48.95 24=48.91 25=48.93 26=48.87 27=48.86 28=48.91
2002-07 01=48.86 02=48.87 03=48.83 05=48.86 08=48.84 09=48.82 10=48.82 11=48.81 12=48.8 15=48.85 16=48.83 17=48.81 18=48.82 19=48.75 22=48.73 23=48.72 24=48.7 25=48.71 26=48.71 29=48.76 30=48.74 31=48.69
2002-08 01=48.68 02=48.68 05=48.67 06=48.73 07=48.7 08=48.68 09=48.67 12=48.64 13=48.62 14=48.63 15=48.63 16=48.6 19=48.61 20=48.59 21=48.56 22=48.55 23=48.55 26=48.55 27=48.53 28=48.6 29=48.54 30=48.52
2002-09 03=48.5 04=48.48 05=48.5 06=48.57 09=48.52 10=48.52 11=48.48 12=48.48 13=48.47 16=48.43 17=48.45 18=48.43 19=48.44 20=48.46 23=48.44 24=48.42 25=48.43 26=48.43 27=48.4 30=48.4
2002-10 01=48.39 02=48.39 03=48.38 04=48.38 07=48.35 08=48.39 09=48.34 10=48.38 11=48.36 15=48.36 16=48.41 17=48.42 18=48.44 21=48.38 22=48.39 23=48.35 24=48.42 25=48.41 28=48.45 29=48.41 30=48.35 31=48.39
2002-11 01=48.36 04=48.36 05=48.35 06=48.36 07=48.34 08=48.29 12=48.3 13=48.3 14=48.29 15=48.23 18=48.23 19=48.23 20=48.25 21=48.21 22=48.22 25=48.23 26=48.24 27=48.27 29=48.36
2002-12 02=48.32 03=48.28 04=48.23 05=48.27 06=48.24 09=48.24 10=48.24 11=48.18 12=48.22 13=48.2 16=48.18 17=48.16 18=48.15 19=48.11 20=48.03 23=48.03 24=48.04 26=48.05 27=48.01 30=47.96 31=48
2003-01 02=48.05 03=48.03 06=48.01 07=48 08=48 09=47.96 10=48 13=47.96 14=47.95 15=47.97 16=47.96 17=47.96 21=47.97 22=47.93 23=47.92 24=47.9 27=48.1 28=47.92 29=47.83 30=47.85 31=47.83
2003-02 03=47.8 04=47.82 05=47.77 06=47.8 07=47.72 10=47.69 11=47.7 12=47.89 13=47.87 14=47.92 18=47.75 19=47.7 20=47.65 21=47.65 24=47.74 25=47.74 26=47.67 27=47.66 28=47.66
2003-03 03=47.7 04=47.85 05=47.8 06=47.63 07=47.8 10=47.7 11=47.64 12=47.65 13=47.66 14=47.66 17=47.68 18=47.68 19=47.72 20=47.75 21=47.66 24=47.68 25=47.64 26=47.64 27=47.59 28=47.55 31=47.53
2003-04 01=47.45 02=47.4 03=47.43 04=47.44 07=47.44 08=47.46 09=47.45 10=47.4 11=47.38 14=47.44 15=47.36 16=47.38 17=47.34 18=47.34 21=47.38 22=47.34 23=47.35 24=47.36 25=47.37 28=47.35 29=47.37 30=47.37
2003-05 01=47.35 02=47.35 05=47.3 06=47.28 07=47.28 08=47.25 09=47.2 12=47.18 13=47.15 14=47.15 15=47.13 16=47.12 19=46.99 20=46.95 21=46.9 22=46.91 23=46.87 27=46.85 28=46.98 29=47.05 30=47.07
2003-06 02=47.15 03=46.95 04=46.85 05=46.84 06=46.88 09=46.87 10=46.79 11=46.7 12=46.73 13=46.7 16=46.66 17=46.59 18=46.62 19=46.61 20=46.57 23=46.66 24=46.57 25=46.58 26=46.57 27=46.4 30=46.4
2003-07 01=46.49 02=46.36 03=46.4 07=46.34 08=46.3 09=46.24 10=46.21 11=46.1 14=46.06 15=46.13 16=46.23 17=46.23 18=46.29 21=46.27 22=46.15 23=46.16 24=46.15 25=46.15 28=46.15 29=46.13 30=46.15 31=46.15
2003-08 01=46.18 04=46.15 05=46.14 06=46.05 07=45.98 08=46.01 11=45.99 12=45.89 13=45.95 14=46 15=46 18=45.9 19=45.85 20=45.88 21=45.8 22=45.88 25=45.9 26=45.88 27=45.88 28=45.88 29=45.88
2003-09 02=45.88 03=45.9 04=45.8 05=45.88 08=45.85 09=45.8 10=45.82 11=45.72 12=45.8 15=45.8 16=45.9 17=45.95 18=46 19=45.98 22=45.77 23=45.77 24=45.88 25=45.88 26=45.77 29=45.85 30=45.78
2003-10 01=45.7 02=45.43 03=45.33 06=45.49 07=45.33 08=45.43 09=45.29 10=45.42 14=45.66 15=45.7 16=45.33 17=45.33 20=45.36 21=45.33 22=45.35 23=45.33 24=45.32 27=45.4 28=45.31 29=45.36 30=45.35 31=45.33
2003-11 03=45.32 04=45.31 05=45.34 06=45.3 07=45.33 10=45.33 12=45.36 13=45.39 14=45.44 17=45.55 18=45.62 19=45.63 20=45.78 21=45.75 24=45.88 25=45.95 26=45.88 28=45.82
2003-12 01=45.77 02=45.7 03=45.63 04=45.66 05=45.66 08=45.55 09=45.55 10=45.55 11=45.55 12=45.55 15=45.55 16=45.5 17=45.55 18=45.5 19=45.54 22=45.52 23=45.52 24=45.5 26=45.5 29=45.66 30=45.57 31=45.55
2004-01 02=45.68 05=45.6 06=45.66 07=45.53 08=45.55 09=45.48 12=45.44 13=45.44 14=45.42 15=45.44 16=45.45 20=45.43 21=45.43 22=45.43 23=45.43 26=45.36 27=45.38 28=45.36 29=45.29 30=45.32
2004-02 02=45.3 03=45.3 04=45.3 05=45.29 06=45.3 09=45.25 10=45.22 11=45.24 12=45.23 13=45.24 17=45.28 18=45.24 19=45.28 20=45.23 23=45.32 24=45.32 25=45.25 26=45.27 27=45.32
2004-03 01=45.32 02=45.25 03=45.22 04=45.32 05=45.32 08=45.26 09=45.23 10=45.25 11=45.28 12=45.22 15=45.25 16=45.22 17=45.27 18=45.25 19=45.2 22=45.145 23=44.85 24=44.8 25=44.73 26=44.44 29=44 30=44.07 31=43.4
2004-04 01=43.4 02=43.75 05=43.67 06=43.7 07=43.55 08=43.6 09=43.45 12=43.66 13=43.75 14=43.69 15=44 16=43.85 19=43.88 20=43.97 21=44.1 22=44.14 23=44 26=44.1 27=44.23 28=44.21 29=44.4 30=44.52
2004-05 03=44.88 04=44.7 05=44.55 06=44.65 07=44.66 10=44.95 11=45.35 12=45.35 13=45.25 14=45.57 17=45.5 18=45.47 19=45.18 20=45.28 21=45.28 24=45.31 25=45.36 26=45.4 27=45.4 28=45.42
2004-06 01=45.43 02=45.37 03=45.22 04=45.07 07=45.1 08=45.05 09=44.94 10=45.05 11=45.09 14=45.35 15=45.38 16=45.34 17=45.49 18=45.66 21=45.88 22=46.21 23=45.7 24=45.85 25=45.85 28=45.99 29=46.05 30=45.99
2004-07 01=45.88 02=45.75 06=46.05 07=45.84 08=45.75 09=45.66 12=45.72 13=45.86 14=45.95 15=46.08 16=45.96 19=46.11 20=46.1 21=46.13 22=46.3 23=46.35 26=46.28 27=46.25 28=46.3 29=46.45 30=46.4
2004-08 02=46.35 03=46.35 04=46.36 05=46.35 06=46.33 09=46.4 10=46.34 11=46.32 12=46.21 13=46.27 16=46.36 17=46.34 18=46.34 19=46.27 20=46.25 23=46.26 24=46.295 25=46.36 26=46.35 27=46.28 30=46.35 31=46.35
2004-09 01=46.34 02=46.32 03=46.33 07=46.35 08=46.35 09=46.3 10=46.26 13=46.18 14=45.85 15=45.81 16=45.82 17=45.84 20=45.93 21=45.86 22=45.86 23=45.87 24=45.9 27=45.97 28=46.1 29=46 30=45.91
2004-10 01=45.85 04=45.85 05=45.86 06=45.86 07=45.86 08=45.8 12=45.87 13=45.83 14=45.81 15=45.85 18=45.83 19=45.85 20=45.7 21=45.65 22=45.62 25=45.58 26=45.66 27=45.57 28=45.51 29=45.3
2004-11 01=45.33 02=45.4 03=45.33 04=45.1 05=45.1 08=45.08 09=45.12 10=45.14 12=45.04 15=45.03 16=45.01 17=44.96 18=45 19=45 22=44.97 23=45.02 24=44.94 26=44.94 29=44.67 30=44.47
2004-12 01=44.3 02=44.1 03=44 06=43.51 07=43.6 08=44.15 09=44.12 10=44.52 13=44.15 14=44.05 15=43.86 16=43.75 17=43.88 20=43.85 21=43.66 22=43.8 23=43.61 24=43.63 27=43.75 28=43.63 29=43.67 30=43.62 31=43.27
2005-01 03=43.35 04=43.47 05=43.6 06=43.75 07=43.63 10=43.82 11=43.68 12=43.53 13=43.52 14=43.55 18=43.59 19=43.61 20=43.7 21=43.64 24=43.65 25=43.65 26=43.65 27=43.65 28=43.66 31=43.6
2005-02 01=43.66 02=43.28 03=43.3 04=43.34 07=43.38 08=43.58 09=43.62 10=43.68 11=43.7 14=43.64 15=43.71 16=43.65 17=43.68 18=43.73 22=43.63 23=43.61 24=43.57 25=43.61 28=43.57
2005-03 01=43.58 02=43.59 03=43.58 04=43.64 07=43.58 08=43.58 09=43.55 10=43.48 11=43.45 14=43.44 15=43.46 16=43.5 17=43.55 18=43.67 21=43.61 22=43.61 23=43.66 24=43.65 25=43.62 28=43.67 29=43.7 30=43.69 31=43.62
2005-04 01=43.62 04=43.68 05=43.69 06=43.72 07=43.69 08=43.66 11=43.6 12=43.62 13=43.65 14=43.64 15=43.7 18=43.62 19=43.7 20=43.58 21=43.68 22=43.66 25=43.61 26=43.6 27=43.6 28=43.68 29=43.48
2005-05 02=43.46 03=43.56 04=43.4 05=43.33 06=43.35 09=43.45 10=43.36 11=43.21 12=43.3 13=43.35 16=43.38 17=43.41 18=43.43 19=43.45 20=43.34 23=43.45 24=43.45 25=43.43 26=43.46 27=43.41 31=43.62
2005-06 01=43.71 02=43.64 03=43.5 06=43.58 07=43.53 08=43.46 09=43.46 10=43.48 13=43.6 14=43.57 15=43.56 16=43.55 17=43.5 20=43.53 21=43.5 22=43.45 23=43.51 24=43.5 27=43.44 28=43.46 29=43.5 30=43.51
2005-07 01=43.45 05=43.55 06=43.45 07=43.59 08=43.51 11=43.51 12=43.45 13=43.46 14=43.48 15=43.45 18=43.47 19=43.48 20=43.46 21=43.05 22=43.4 25=43.45 26=43.41 27=43.34 28=43.32 29=43.4
2005-08 01=43.37 02=43.41 03=43.36 04=43.43 05=43.42 08=43.44 09=43.46 10=43.54 11=43.5 12=43.48 15=43.45 16=43.45 17=43.46 18=43.5 19=43.51 22=43.58 23=43.57 24=43.69 25=43.6 26=43.6 29=43.86 30=43.97 31=44
2005-09 01=43.94 02=43.87 06=43.82 07=43.79 08=43.78 09=43.76 12=43.75 13=43.82 14=43.83 15=43.82 16=43.81 19=43.82 20=43.82 21=43.85 22=43.8 23=43.8 26=43.86 27=43.96 28=43.98 29=43.95 30=43.94
2005-10 03=44 04=44.1 05=44.21 06=44.18 07=44.3 11=44.78 12=44.74 13=44.88 14=44.76 17=44.81 18=45.05 19=45.1 20=45.11 21=45.01 24=45.11 25=44.96 26=45.01 27=44.94 28=45.01 31=45.09
2005-11 01=45.02 02=45.18 03=45.23 04=45.43 07=45.78 08=45.72 09=45.73 10=45.69 14=45.62 15=45.61 16=45.73 17=45.67 18=45.7 21=45.7 22=45.78 23=45.71 25=45.77 28=45.85 29=45.84 30=45.87
2005-12 01=45.97 02=46.11 05=46.26 06=46.13 07=46.17 08=46.18 09=46.11 12=46 13=46.01 14=45.63 15=45.28 16=45.19 19=44.94 20=45.14 21=45.17 22=45.14 23=45.11 27=45.17 28=45.06 29=45.11 30=44.95
2006-01 03=44.92 04=44.73 05=44.6 06=44.32 09=44.2 10=44.14 11=43.89 12=43.99 13=44.1 17=44.23 18=44.29 19=44.14 20=44.1 23=44.1 24=44.19 25=44.08 26=44 27=44 30=44.04 31=43.96
2006-02 01=44.13 02=44.16 03=44.14 06=44.14 07=44.15 08=44.17 09=44.1 10=44.1 13=44.17 14=44.15 15=44.15 16=44.25 17=44.33 21=44.36 22=44.54 23=44.36 24=44.35 27=44.41 28=44.21
2006-03 01=44.35 02=44.18 03=44.09 06=44.18 07=44.24 08=44.36 09=44.3 10=44.31 13=44.38 14=44.37 15=44.11 16=44.29 17=44.26 20=44.25 21=44.29 22=44.36 23=44.43 24=44.49 27=44.58 28=44.49 29=44.53 30=44.45 31=44.48
2006-04 03=44.39 04=44.58 05=44.42 06=44.49 07=44.46 10=44.66 11=44.68 12=45.09 13=45.05 14=45.02 17=44.97 18=45.08 19=45.01 20=45.06 21=45.05 24=44.86 25=44.88 26=45.04 27=44.84 28=44.86
2006-05 01=44.77 02=44.82 03=44.81 04=44.81 05=44.85 08=44.82 09=44.84 10=44.84 11=44.88 12=44.89 15=45.37 16=45.05 17=44.69 18=45.26 19=45.35 22=45.42 23=45.38 24=45.56 25=45.74 26=45.81 30=46.13 31=46.22
2006-06 01=46.19 02=45.67 05=45.7 06=45.8 07=45.89 08=45.91 09=45.81 12=45.71 13=45.81 14=45.5 15=45.83 16=45.69 19=45.76 20=45.8 21=45.8 22=45.99 23=46.01 26=46.22 27=46.21 28=46.25 29=46.13 30=45.87
2006-07 03=45.92 05=45.92 06=45.99 07=45.84 10=45.97 11=46.01 12=46.09 13=46.16 14=46.19 17=46.64 18=46.61 19=46.81 20=46.75 21=46.64 24=46.83 25=46.76 26=46.68 27=46.52 28=46.53 31=46.49
2006-08 01=46.51 02=46.61 03=46.48 04=46.42 07=46.51 08=46.47 09=46.4 10=46.32 11=46.5 14=46.52 15=46.47 16=46.47 17=46.36 18=46.38 21=46.4 22=46.44 23=46.45 24=46.42 25=46.41 28=46.47 29=46.45 30=46.37 31=46.43
2006-09 01=46.38 05=46.19 06=46.13 07=46.14 08=46.06 11=46.19 12=46.27 13=46.18 14=46.12 15=45.95 18=46.09 19=46.08 20=45.83 21=45.74 22=45.77 25=45.83 26=45.77 27=45.76 28=45.78 29=45.95
2006-10 02=45.97 03=45.68 04=45.65 05=45.57 06=45.42 10=45.67 11=45.55 12=45.52 13=45.31 16=45.35 17=45.19 18=45.28 19=45.22 20=45.18 23=45.3 24=45.18 25=45.36 26=45.19 27=45.07 30=44.9 31=44.9
2006-11 01=44.79 02=44.82 03=44.76 06=44.8 07=44.62 08=44.59 09=44.46 10=44.55 13=44.83 14=45.05 15=45.26 16=44.82 17=44.75 20=44.89 21=44.77 22=44.62 24=44.59 27=44.56 28=44.58 29=44.54 30=44.59
2006-12 01=44.5 04=44.49 05=44.42 06=44.6 07=44.52 08=44.53 11=44.69 12=44.7 13=44.68 14=44.56 15=44.54 18=44.63 19=44.61 20=44.55 21=44.51 22=44.37 26=44.32 27=44.2 28=44.14 29=44.11
2007-01 02=44.13 03=44.24 04=44.16 05=44.2 08=44.32 09=44.27 10=44.44 11=44.49 12=44.43 16=44.2 17=44.09 18=44.15 19=44.15 22=44.11 23=44.14 24=44.15 25=44.15 26=44.08 29=44.13 30=44.23 31=44.07
2007-02 01=44.01 02=44 05=44.03 06=44.03 07=44.01 08=43.98 09=43.93 12=44 13=44.02 14=44 15=43.91 16=43.87 20=44.12 21=44 22=44.05 23=44.08 26=44.04 27=44.21 28=44.08
2007-03 01=44.11 02=44.1 05=44.43 06=44.18 07=44.18 08=44.19 09=44.07 12=44.11 13=44.08 14=44.25 15=44.19 16=44.08 19=44.04 20=43.53 21=43.28 22=43.52 23=43.56 26=43.2 27=43.03 28=42.78 29=43.45 30=43.1
2007-04 02=43.05 03=43.04 04=42.84 05=42.76 06=42.74 09=42.65 10=42.65 11=42.69 12=42.65 13=42.42 16=41.75 17=41.98 18=42 19=42.08 20=41.7 23=41.65 24=40.75 25=40.58 26=40.56 27=40.79 30=41.04
2007-05 01=41 02=41.04 03=40.82 04=40.58 07=40.53 08=40.64 09=40.67 10=41.04 11=40.74 14=40.59 15=40.64 16=40.58 17=40.59 18=40.36 21=40.48 22=40.14 23=40.28 24=40.43 25=40.28 29=40.19 30=40.53 31=40.36
2007-06 01=40.27 04=40.5 05=40.28 06=40.41 07=40.51 08=40.82 11=40.55 12=40.48 13=40.7 14=40.66 15=40.52 18=40.5 19=40.58 20=40.59 21=40.59 22=40.55 25=40.73 26=40.9 27=40.88 28=40.8 29=40.58
2007-07 02=40.42 03=40.41 05=40.34 06=40.36 09=40.37 10=40.3 11=40.31 12=40.28 13=40.26 16=40.22 17=40.23 18=40.23 19=40.26 20=40.18 23=40.12 24=40.15 25=40.24 26=40.24 27=40.38 30=40.27 31=40.18
2007-08 01=40.25 02=40.36 03=40.25 06=40.25 07=40.26 08=40.29 09=40.4 10=40.45 13=40.4 14=40.8 15=40.55 16=41.15 17=41.04 20=40.91 21=41.01 22=40.77 23=41 24=40.9 27=40.88 28=41.1 29=40.95 30=41.02 31=40.63
2007-09 03=40.63 04=40.76 05=40.81 06=40.6 07=40.4 10=40.48 11=40.36 12=40.34 13=40.25 14=40.4 17=40.52 18=40.45 19=39.81 20=39.87 21=39.84 24=39.5 25=39.55 26=39.5 27=39.65 28=39.75
2007-10 01=39.7 02=39.65 03=39.38 04=39.37 05=39.47 08=39.47 09=38.48 10=39.13 11=39.2 12=39.16 15=39.29 16=39.23 17=39.35 18=39.72 19=39.6 22=39.72 23=39.48 24=39.49 25=39.35 26=39.3 29=39.32 30=39.3 31=39.26
2007-11 01=39.22 02=39.25 05=39.18 06=39.23 07=39.15 08=39.13 09=39.11 13=39.22 14=39.18 15=39.18 16=39.24 19=39.23 20=39.32 21=39.29 22=39.29 23=39.65 26=39.58 27=39.68 28=39.56 29=39.65 30=39.52
2007-12 03=39.39 04=39.33 05=39.31 06=39.39 07=39.36 10=39.3 11=39.31 12=39.29 13=39.29 14=39.3 17=39.49 18=39.48 19=39.55 20=39.41 21=39.3 24=39.38 26=39.38 27=39.4 28=39.43 31=39.41
2008-01 02=39.41 03=39.26 04=39.15 07=39.15 08=39.13 09=39.13 10=39.27 11=39.15 14=39.14 15=39.26 16=39.29 17=39.16 18=39.2 22=39.38 23=39.55 24=39.37 25=39.33 28=39.35 29=39.28 30=39.35 31=39.31
2008-02 01=39.12 04=39.13 05=39.4 06=39.49 07=39.43 08=39.61 11=39.6 12=39.56 13=39.75 14=39.57 15=39.65 19=39.91 20=40.11 21=39.83 22=40.04 25=39.9 26=39.89 27=39.68 28=39.84 29=39.96
2008-03 03=40.33 04=40.27 05=40.19 06=40.13 07=40.42 10=40.39 11=40.23 12=40.02 13=40.18 14=40.4 17=40.46 18=40.2 19=40 20=40.32 21=39.86 24=40.03 25=39.93 26=39.96 27=39.95 28=39.76 31=40.02
2008-04 01=39.88 02=39.88 03=39.94 04=39.93 07=39.96 08=39.9 09=39.91 10=39.89 11=39.84 14=39.86 15=39.83 16=39.89 17=39.79 18=39.73 21=39.92 22=39.93 23=40 24=40.14 25=40.13 28=40.1 29=40.37 30=40.45
2008-05 01=40.58 02=40.55 05=40.45 06=40.8 07=41.3 08=41.66 09=41.55 12=42 13=42.08 14=42.34 15=42.6 16=42.5 19=42.46 20=42.5 21=42.77 22=42.93 23=42.68 27=42.86 28=42.75 29=42.53 30=42.15
2008-06 02=42.38 03=42.5 04=42.6 05=42.82 06=42.63 09=42.85 10=42.92 11=42.65 12=42.7 13=42.86 16=42.93 17=42.86 18=42.8 19=42.91 20=42.86 23=42.97 24=42.75 25=42.73 26=42.6 27=42.78 30=42.93
2008-07 01=43.23 02=43.15 03=43.17 07=43.29 08=43.23 09=43.02 10=42.94 11=42.8 14=42.8 15=43.12 16=43.05 17=42.7 18=42.66 21=42.57 22=42.65 23=42.05 24=42.1 25=41.1 28=42.52 29=42.56 30=42.28 31=42.47
2008-08 01=42.26 04=42.45 05=42.15 06=42.01 07=42.05 08=42.05 11=42.06 12=42.34 13=42.55 14=43 15=42.8 18=43.49 19=43.51 20=43.61 21=43.43 22=43.32 25=43.68 26=43.74 27=43.62 28=43.65 29=43.25
2008-09 02=44.4 03=43.95 04=44.26 05=44.63 08=44.5 09=44.83 10=45.14 11=45.46 12=45.62 15=45.93 16=46.81 17=46.16 18=46.36 19=45.71 22=45.3 23=45.65 24=45.92 25=46.08 26=46.48 29=46.49 30=46.45
2008-10 01=46.47 02=46.63 03=47.01 06=47.77 07=47.78 08=48 09=48 10=48.41 14=47.93 15=48.53 16=48.88 17=48.88 20=48.96 21=49.1 22=49.25 23=49.82 24=49.96 27=49.8 28=49.57 29=49.71 30=49.68 31=49.4
2008-11 03=48.61 04=47.25 05=47.28 06=47.64 07=47.54 10=47.3 12=49.2 13=49 14=48.78 17=49.19 18=49.51 19=49.84 20=50.12 21=49.53 24=49.94 25=49.87 26=49.18 28=49.55
2008-12 01=49.94 02=50.05 03=49.92 04=49.82 05=49.6 08=49.44 09=49.28 10=48.7 11=48.19 12=48.2 15=47.62 16=47.81 17=47.5 18=46.74 19=47.05 22=47.71 23=48.66 24=47.76 26=48.42 29=48.25 30=48.05 31=48.58
2009-01 02=48.25 05=48.5 06=48.5 07=48.56 08=48.45 09=48.26 12=48.78 13=48.89 14=48.75 15=48.87 16=48.62 20=49.01 21=49 22=49.07 23=49 26=48.5 27=48.85 28=48.81 29=48.49 30=48.83
2009-02 02=48.84 03=48.37 04=48.68 05=48.72 06=48.61 09=48.52 10=48.68 11=48.78 12=48.7 13=48.58 17=49.6 18=49.84 19=49.73 20=49.71 23=49.46 24=49.75 25=49.95 26=50.32 27=50.88
2009-03 02=51.8 03=51.96 04=51.53 05=51.6 06=51.68 09=51.91 10=51.35 11=50.98 12=51.69 13=51.54 16=51.31 17=51.42 18=51.22 19=50.21 20=50.51 23=50.38 24=50.4 25=50.5 26=50.4 27=50.46 30=51.12 31=50.87
2009-04 01=50.48 02=50.22 03=49.91 06=50.01 07=50 08=50.28 09=49.82 10=49.78 13=49.77 14=49.62 15=49.55 16=49.63 17=49.8 20=49.78 21=50.45 22=50.2 23=49.88 24=49.69 27=50.15 28=50.47 29=50.05 30=49.7
2009-05 01=49.65 04=49.75 05=49.22 06=49.4 07=49.09 08=49.13 11=49.44 12=49.21 13=49.58 14=49.65 15=49.38 18=47.58 19=47.65 20=47.3 21=47.3 22=46.95 26=47.7 27=47.61 28=47.5 29=47.11
2009-06 01=46.78 02=46.84 03=46.88 04=47.19 05=47.05 08=47.5 09=47.3 10=47.18 11=47.49 12=47.6 15=47.67 16=47.61 17=47.96 18=48.18 19=48 22=48.5 23=48.45 24=48.4 25=48.5 26=48 29=48 30=47.74
2009-07 01=47.75 02=47.9 03=47.8 06=48.5 07=48.44 08=48.8 09=48.57 10=48.76 13=49.16 14=48.955 15=48.55 16=48.61 17=48.56 20=48.1 21=48.2 22=48.45 23=48.25 24=48.16 27=48.11 28=48.2 29=48.25 30=48.35 31=47.91
2009-08 03=47.4 04=47.46 05=47.27 06=47.52 07=47.72 10=47.7 11=47.88 12=48.22 13=48.11 14=48.18 17=48.82 18=48.79 19=48.7 20=48.58 21=48.43 24=48.5 25=48.755 26=48.9 27=48.81 28=48.52 31=48.83
2009-09 01=49.05 02=48.88 03=48.87 04=48.86 08=48.4 09=48.33 10=48.45 11=48.39 14=48.67 15=48.5 16=48.2 17=48.1 18=48.02 21=47.95 22=47.86 23=47.9 24=47.89 25=47.93 28=47.75 29=48.05 30=48.09
2009-10 01=47.72 02=47.61 05=47.39 06=46.79 07=46.58 08=46.2 09=46.44 13=46.28 14=46 15=46.04 16=46.2 19=46.02 20=46.24 21=46.34 22=46.59 23=46.41 26=46.68 27=46.93 28=47.16 29=47.18 30=46.9
2009-11 02=46.81 03=47.37 04=46.94 05=46.93 06=46.83 09=46.36 10=46.3 12=46.6 13=46.24 16=46.06 17=46.2 18=46.2 19=46.73 20=46.63 23=46.4 24=46.31 25=46.18 27=46.55 30=46.44
2009-12 01=46.21 02=46.24 03=46 04=46.1 07=46.45 08=46.6 09=46.51 10=46.5 11=46.47 14=46.65 15=46.7 16=46.57 17=46.85 18=46.69 21=46.8 22=46.78 23=46.8 24=46.72 28=46.44 29=46.56 30=46.56 31=46.4
2010-01 04=46.27 05=46.13 06=45.72 07=45.67 08=45.5 11=45.35 12=45.6 13=45.47 14=45.55 15=45.8 19=45.84 20=46.1 21=46.1 22=46.21 25=46.06 27=46.3 28=46.35 29=46.08
2010-02 01=46.27 02=46.11 03=45.97 04=46.21 05=46.72 08=46.79 09=46.49 10=46.36 11=46.39 12=46.44 16=45.99 17=46 18=46.2 19=46.24 22=46.15 23=46.25 24=46.27 25=46.29 26=46.05
2010-03 01=46.01 02=46.01 03=45.55 04=45.82 05=45.49 08=45.5 09=45.6 10=45.35 11=45.49 12=45.48 15=45.55 16=45.45 17=45.28 18=45.45 19=45.31 22=45.52 23=45.5 24=45.4 25=45.5 26=45.16 29=44.94 30=45.06 31=44.95
2010-04 01=44.79 02=44.74 05=44.39 06=44.41 07=44.44 08=44.41 09=44.1 12=44.41 13=44.4675 14=44.2 15=44.32 16=44.3 19=44.72 20=44.5 21=44.54 22=44.52 23=44.42 26=44.33 27=44.41 28=44.54 29=44.61 30=44.2
2010-05 03=44.46 04=44.62 05=44.82 06=45.29 07=45.4 10=44.84 11=45.1 12=45.08 13=45 14=45.2 17=45.51 18=45.51 19=46.27 20=46.8 21=46.9 24=46.97 25=47.49 26=47.1 27=46.71 28=46.31
2010-06 01=47.08 02=46.89 03=46.55 04=46.85 07=47.08 08=46.82 09=46.95 10=46.89 11=46.76 14=46.4 15=46.41 16=46.43 17=46.22 18=45.96 21=45.64 22=46 23=46.185 24=46.4775 25=46.36 28=46.2 29=46.4 30=46.41
2010-07 01=46.59 02=46.55 06=46.76 07=46.96 08=46.865 09=46.66 12=46.66 13=46.74 14=46.71 15=46.5 16=46.7 19=47.1 20=47.23 21=47.08 22=47.12 23=46.9 26=47.04 27=46.25 28=46.7 29=46.53 30=46.35
2010-08 02=46.09 03=46.11 04=46.02 05=46.06 06=45.94 09=46.07 10=46.3 11=46.66 12=46.7 13=46.61 16=46.68 17=46.6 18=46.54 19=46.35 20=45.7 23=46.5 24=46.86 25=46.87 26=46.78 27=46.8 30=46.87 31=47.02
2010-09 01=46.74 02=46.65 03=46.58 07=46.82 08=46.5 09=46.3 10=46.28 13=46.26 14=46.15 15=46.23 16=46.14 17=45.88 20=45.65 21=45.59 22=45.56 23=45.56 24=45.1 27=44.94 28=45.04 29=44.8 30=44.56
2010-10 01=44.41 04=44.55 05=44.46 06=44.25 07=44.21 08=44.39 12=44.55 13=44.35 14=44.05 15=44.15 18=44.26 19=44.3 20=44.25 21=44.25 22=44.52 25=44.39 26=44.54 27=44.4 28=44.36 29=44.44
2010-11 01=44.36 02=44 03=44.38 04=44.08 05=43.9 08=44.29 09=44.25 10=44.28 12=44.78 15=45.11 16=45.51 17=45.09 18=45.14 19=45.25 22=45.48 23=45.56 24=45.72 26=45.82 29=45.8 30=45.83
2010-12 01=45.29 02=45.09 03=44.9 06=44.89 07=44.7 08=45 09=45.13 10=45.1 13=45.18 14=45.01 15=45.38 16=45.54 17=45.16 20=45.4 21=45.19 22=45.05 23=45.06 27=45.26 28=45 29=44.97 30=44.8
2011-01 03=44.59 04=44.9 05=45.35 06=45.15 07=45.35 10=45.36 11=45.08 12=45.02 13=45.02 14=45.41 18=45.32 19=45.5 20=45.77 21=45.58 24=45.51 25=45.7 26=45.46 27=45.68 28=45.83 31=45.92
2011-02 01=45.65 02=45.55 03=45.66 04=45.6 07=45.35 08=45.15 09=45.36 10=45.64 11=45.6 14=45.44 15=45.41 16=45.4 17=45.25 18=45.1 22=45.15 23=45.06 24=45.4 25=45.26 28=45.18
2011-03 01=44.82 02=44.81 03=45.04 04=44.89 07=44.95 08=45.03 09=44.88 10=45.17 11=45.24 14=44.99 15=45.22 16=45 17=45.12 18=45.06 21=44.98 22=44.95 23=44.8 24=44.69 25=44.6 28=44.8 29=44.7 30=44.75 31=44.54
2011-04 01=44.44 04=44.3 05=44.3 06=44.06 07=44.18 08=44.05 11=44.33 12=44.17 13=44.46 14=44.39 15=44.26 18=44.36 19=44.49 20=44.33 21=44.26 22=44.36 25=44.41 26=44.51 27=44 28=44.42 29=44.24
2011-05 02=44.27 03=44.47 04=44.35 05=44.76 06=44.72 09=44.68 10=44.75 11=44.59 12=44.98 13=44.86 16=45.15 17=45.13 18=45.06 19=44.9 20=44.99 23=45.22 24=45.21 25=45.32 26=45.33 27=45.17 31=45.04
2011-06 01=44.84 02=44.86 03=44.82 06=44.78 07=44.67 08=44.72 09=44.64 10=44.72 13=44.85 14=44.74 15=44.79 16=44.88 17=44.76 20=44.92 21=44.84 22=44.82 23=44.89 24=44.99 27=44.94 28=45 29=44.78 30=44.59
2011-07 01=44.62 05=44.35 06=44.48 07=44.32 08=44.41 11=44.48 12=44.6 13=44.52 14=44.5 15=44.51 18=44.6 19=44.48 20=44.44 21=44.4 22=44.34 25=44.39 26=44.1 27=44.15 28=44.03 29=44.2
2011-08 01=44.06 02=44.26 03=44.31 04=44.56 05=44.73 08=45 09=45.2 10=45.25 11=45.29 12=45.39 15=45.23 16=45.25 17=45.3 18=45.71 19=45.66 22=45.56 23=45.62 24=45.89 25=46.04 26=46.15 29=45.95 30=46.01 31=45.79
2011-09 01=45.66 02=45.74 06=46 07=46.07 08=46.2 09=46.64 12=47.22 13=47.49 14=47.58 15=47.54 16=47.27 19=47.72 20=47.93 21=48.32 22=49.47 23=49.34 26=49.47 27=48.92 28=48.94 29=48.93 30=49.05
2011-10 03=49.09 04=49.3 05=49.24 06=49.18 07=48.89 11=49.24 12=48.95 13=49.22 14=48.89 17=49.03 18=49.33 19=49.17 20=49.86 21=49.82 24=49.72 25=49.41 26=49.4 27=49 28=48.63 31=48.67
2011-11 01=49.26 02=49.1 03=49.04 04=48.99 07=48.94 08=49.39 09=50.05 10=49.98 14=50.37 15=50.62 16=50.66 17=50.95 18=51.23 21=52.06 22=52.48 23=52.26 25=52.23 28=51.94 29=51.9 30=52.12
2011-12 01=51.36 02=50.5 05=51.31 06=51.23 07=51.62 08=51.7 09=51.87 12=52.6 13=53.09 14=53.71 15=53.55 16=52.49 19=52.69 20=52.76 21=52.39 22=52.56 23=52.78 27=52.93 28=52.88 29=53 30=53.01
2012-01 03=53.11 04=52.85 05=52.89 06=52.67 09=52.39 10=51.59 11=51.78 12=51.51 13=51.43 17=50.69 18=50.4 19=50.3 20=50.22 23=49.99 24=50.02 25=50.18 26=49.42 27=49.39 30=49.66 31=49.54
2012-02 01=49.2738 02=49.03 03=48.65 06=49.05 07=49.2 08=49.22 09=49.35 10=49.48 13=49.14 14=49.4 15=49.35 16=49.43 17=49.31 21=49.21 22=49.24 23=49.19 24=48.98 27=49.12 28=49.01 29=48.99
2012-03 01=49.14 02=49.55 05=49.82 06=50.3763 07=50.27 08=50.17 09=49.75 12=49.98 13=49.92 14=50 15=50.28 16=50.11 19=50.16 20=50.48 21=50.6 22=51.28 23=51.18 26=51.03 27=50.66 28=50.97 29=51.38 30=50.89
2012-04 02=50.79 03=50.64 04=51.18 05=51.11 06=51.14 09=51.1 10=51.47 11=51.5 12=51.22 13=51.45 16=51.6 17=51.41 18=51.79 19=52.07 20=52.02 23=52.38 24=52.63 25=52.45 26=52.44 27=52.45 30=52.65
2012-05 01=52.5 02=52.97 03=53.33 04=53.41 07=52.91 08=53.14 09=53.75 10=53.25 11=53.63 14=53.92 15=53.91 16=54.34 17=54.37 18=54.48 21=54.97 22=55.34 23=55.95 24=55.55 25=55.35 29=55.71 30=56.13 31=56.38
2012-06 01=55.44 04=55.65 05=55.54 06=55.26 07=54.91 08=55.39 11=55.69 12=55.6 13=55.56 14=55.7 15=55.34 18=55.85 19=55.87 20=56.24 21=56.25 22=57.11 25=57.13 26=56.95 27=56.93 28=56.81 29=55.57
2012-07 02=55.45 03=54.31 05=54.95 06=55.47 09=55.87 10=55.39 11=55.52 12=55.83 13=55.1 16=55.05 17=55.03 18=55.33 19=55.16 20=55.27 23=55.92 24=56.22 25=56.1 26=55.59 27=55.39 30=55.42 31=55.55
2012-08 01=55.47 02=55.84 03=55.75 06=55.52 07=55.06 08=55.28 09=55.17 10=55.18 13=55.34 14=55.66 15=55.66 16=55.62 17=55.62 20=55.5 21=55.46 22=55.5 23=55.14 24=55.41 27=55.68 28=55.65 29=55.69 30=55.63 31=55.52
2012-09 04=55.61 05=55.88 06=55.64 07=55.27 10=55.44 11=55.25 12=55.21 13=55.34 14=53.3 17=53.88 18=53.9 19=53.99 20=54.26 21=53.46 24=53.43 25=53.36 26=53.52 27=52.99 28=52.92
2012-10 01=52.46 02=52.42 03=52.25 04=51.74 05=51.77 09=52.73 10=53.05 11=52.66 12=52.81 15=53.09 16=52.89 17=52.86 18=53.46 19=54.08 22=53.51 23=53.72 24=53.73 25=53.55 26=53.55 29=54.1 30=53.96 31=53.8
2012-11 01=53.76 02=53.75 05=54.6 06=54.42 07=54.37 08=54.3 09=54.61 13=54.82 14=54.87 15=54.65 16=55.16 19=55.05 20=55.1 21=55.14 23=55.44 26=55.63 27=55.35 28=55.7 29=54.71 30=54.26
2012-12 03=54.66 04=54.73 05=54.46 06=54.31 07=54.35 10=54.42 11=54.31 12=54.23 13=54.36 14=54.49 17=54.68 18=54.91 19=54.67 20=54.92 21=55.06 24=54.95 26=54.86 27=54.94 28=54.77 31=54.86
2013-01 02=54.23 03=54.46 04=54.93 07=55.2 08=55.02 09=54.79 10=54.49 11=54.81 14=54.5 15=54.58 16=54.66 17=54.35 18=53.82 22=53.72 23=53.66 24=53.67 25=53.78 28=53.97 29=53.64 30=53.21 31=53.32
2013-02 01=53.16 04=53.24 05=52.99 06=53.07 07=53.22 08=53.58 11=53.95 12=53.75 13=53.79 14=53.94 15=54.28 19=54.26 20=54.18 21=54.47 22=54.28 25=53.96 26=54.14 27=53.72 28=54.37
2013-03 01=54.9 04=54.92 05=54.87 06=54.83 07=54.45 08=54.32 11=54.38 12=54.19 13=54.3 14=54.22 15=54.06 18=54.1 19=54.4 20=54.32 21=54.27 22=54.3 25=54.22 26=54.42 27=54.45 28=54.44 29=54.52
2013-04 01=54.28 02=54.43 03=54.46 04=54.91 05=54.75 08=54.58 09=54.47 10=54.41 11=54.36 12=54.62 15=54.48 16=54.08 17=54.16 18=53.95 19=53.98 22=54.19 23=54.39 24=54.22 25=54.11 26=54.41 29=54.2 30=53.68
2013-05 01=53.65 02=53.79 03=53.8 06=54.13 07=54.06 08=54.08 09=54.34 10=54.94 13=54.85 14=54.5 15=54.78 16=54.68 17=55.17 20=55.02 21=55.42 22=55.62 23=55.7 24=55.78 28=56.07 29=56.28 30=56.5 31=56.5
2013-06 03=56.66 04=56.43 05=56.84 06=56.92 07=56.57 10=58.13 11=58.34 12=57.82 13=58.07 14=57.56 17=57.97 18=58.79 19=58.7 20=59.57 21=59.43 24=59.8 25=59.66 26=60.7 27=60.19 28=59.52
2013-07 01=59.38 02=59.54 03=60.21 05=60.23 08=60.75 09=60.09 10=59.88 11=59.82 12=59.88 15=59.89 16=59.29 17=59.34 18=59.59 19=59.37 22=59.71 23=59.64 24=59.14 25=59.01 26=59.08 29=59.33 30=60.8 31=60.77
2013-08 01=60.45 02=60.88 05=60.88 06=60.78 07=61.2 08=60.72 09=60.34 12=61.15 13=61.33 14=61.27 15=61.41 16=61.65 19=63.13 20=63.21 21=64.11 22=64.55 23=63.22 26=64.26 27=66.24 28=68.8 29=66.55 30=65.71
2013-09 03=67.71 04=67.08 05=66.01 06=65.23 09=65.24 10=63.83 11=63.26 12=63.42 13=63.36 16=62.83 17=63.36 18=63.37 19=61.76 20=62.27 23=62.57 24=62.72 25=62.2 26=61.68 27=62.48 30=62.58
2013-10 01=62.46 02=62.46 03=61.97 04=61.42 07=61.79 08=61.79 09=61.92 10=61.3 11=61.07 15=61.84 16=61.72 17=61.13 18=61.26 21=61.56 22=61.64 23=61.54 24=61.48 25=61.4 28=61.54 29=61.34 30=61.09 31=61.61
2013-11 01=61.84 04=61.74 05=61.76 06=62.48 07=62.41 08=62.48 12=63.73 13=63.28 14=63.12 15=62.97 18=62.07 19=62.26 20=62.34 21=62.94 22=62.72 25=62.37 26=62.47 27=62.47 29=62.39
2013-12 02=62.3 03=62.38 04=61.9 05=61.6 06=61.43 09=60.87 10=61.04 11=61.38 12=61.85 13=62.16 16=61.68 17=61.92 18=62.06 19=62.14 20=61.98 23=61.83 24=61.75 26=62.15 27=61.92 30=61.77 31=61.92
2014-01 02=62.31 03=62.17 06=62.31 07=62.3 08=62.07 09=62.07 10=61.45 13=61.52 14=61.51 15=61.54 16=61.54 17=61.54 21=61.94 22=61.86 23=62.11 24=62.68 27=63.09 28=62.56 29=62.46 30=62.56 31=62.63
2014-02 03=62.63 04=62.27 05=62.57 06=62.14 07=62.09 10=62.44 11=62.15 12=61.84 13=62.23 14=61.87 18=62.2 19=62.32 20=62.21 21=62.13 24=62.07 25=61.96 26=62.11 27=62.11 28=61.78
2014-03 03=62.17 04=61.91 05=61.75 06=60.89 07=61.24 10=60.84 11=61.01 12=61.01 13=61.2 14=61.19 17=61.08 18=61.1 19=60.95 20=61.33 21=60.9 24=60.78 25=60.27 26=60.13 27=60.26 28=59.89 31=60
2014-04 01=59.86 02=59.9 03=60.35 04=60.08 07=60.11 08=60.08 09=60.09 10=60.07 11=60.18 14=60.32 15=60.34 16=60.22 17=60.29 18=60.29 21=60.59 22=60.8 23=61.17 24=61.11 25=60.64 28=60.69 29=60.23 30=60.21
2014-05 01=60.11 02=60.02 05=60.21 06=59.97 07=60.01 08=60.06 09=60 12=59.48 13=59.44 14=59.49 15=59.38 16=58.62 19=58.38 20=58.58 21=58.66 22=58.3 23=58.36 27=58.9 28=58.94 29=58.9 30=59.16
2014-06 02=59.15 03=59.32 04=59.34 05=59.24 06=59.17 09=59.18 10=59.18 11=59.32 12=59.19 13=59.64 16=60.16 17=60.32 18=60.28 19=60.09 20=60.23 23=60.14 24=60.14 25=60.11 26=60.17 27=60.04 30=60.06
2014-07 01=60.05 02=59.69 03=59.74 07=60.013 08=59.78 09=59.75 10=60.19 11=60.08 14=60.11 15=60.15 16=60.12 17=60.35 18=60.33 21=60.24 22=60.16 23=60 24=60.11 25=60.04 28=60.13 29=60.12 30=60.4 31=60.55
2014-08 01=61.2 04=60.94 05=61.05 06=61.25 07=61.2 08=61.18 11=61.17 12=61.09 13=61.22 14=60.77 15=60.77 18=60.77 19=60.67 20=60.58 21=60.56 22=60.47 25=60.56 26=60.43 27=60.45 28=60.51 29=61.51
2014-09 02=60.69 03=60.41 04=60.38 05=60.26 08=60.29 09=60.6 10=60.95 11=60.93 12=60.95 15=61.03 16=61.06 17=60.9 18=60.78 19=60.8 22=60.93 23=61.04 24=60.93 25=61.33 26=61.14 29=61.53 30=61.92
2014-10 01=61.71 02=61.61 03=61.81 06=61.68 07=61.28 08=61.38 09=60.92 10=61.27 14=61.38 15=61.42 16=61.8 17=61.46 20=61.2 21=61.14 22=61.18 23=61.16 24=61.16 27=61.28 28=61.17 29=61.2 30=61.42 31=61.44
2014-11 03=61.38 04=61.38 05=61.49 06=61.45 07=61.5 10=61.52 12=61.4 13=61.55 14=61.7 17=61.82 18=61.72 19=61.98 20=61.92 21=61.76 24=61.85 25=61.89 26=61.78 28=62.2
2014-12 01=61.94 02=61.8 03=61.85 04=61.78 05=61.9 08=61.82 09=61.87 10=62.1 11=62.46 12=62.52 15=63.16 16=63.65 17=63.52 18=62.98 19=63.24 22=63.22 23=63.4 24=63.55 29=63.67 30=63.38 31=63.04
2015-01 02=63.27 05=63.34 06=63.57 07=63.27 08=62.67 09=62.34 12=62.09 13=61.97 14=62.09 15=62.06 16=61.87 20=61.64 21=61.55 22=61.32 23=61.46 26=61.46 27=61.34 28=61.34 29=61.94 30=62.01
2015-02 02=61.68 03=61.67 04=61.73 05=61.73 06=61.7 09=62.1 10=62.33 11=62.41 12=62.3 13=62.04 17=62.14 18=62.25 19=62.08 20=62.19 23=62.15 24=62.07 25=61.84 26=61.74 27=61.67
2015-03 02=61.87 03=61.76 04=62.3 05=62.26 06=62.45 09=62.67 10=62.71 11=62.76 12=62.44 13=63.06 16=62.8 17=62.64 18=62.69 19=62.56 20=62.47 23=62.22 24=62.4 25=62.35 26=62.83 27=62.5 30=62.52 31=62.31
2015-04 01=62.14 02=62.13 03=61.99 06=62.16 07=62.23 08=62.22 09=62.18 10=62.21 13=62.38 14=62.25 15=62.34 16=62.28 17=62.48 20=63.07 21=62.92 22=62.96 23=63.27 24=63.55 27=63.34 28=63.05 29=63.38 30=63.58
2015-05 01=63.63 04=63.64 05=63.31 06=63.57 07=64.08 08=63.73 11=63.96 12=64.19 13=63.88 14=63.47 15=63.36 18=63.66 19=63.8 20=63.75 21=63.51 22=63.43 26=63.87 27=63.92 28=63.83 29=63.71
2015-06 01=63.59 02=63.72 03=63.99 04=63.96 05=63.76 08=64.03 09=63.96 10=63.81 11=63.93 12=64.02 15=64.03 16=64.21 17=64.14 18=63.62 19=63.43 22=63.51 23=63.57 24=63.54 25=63.5 26=63.54 29=63.73 30=63.59
2015-07 01=63.55 02=63.36 06=63.24 07=63.51 08=63.47 09=63.31 10=63.33 13=63.43 14=63.27 15=63.48 16=63.43 17=63.45 20=63.61 21=63.57 22=63.6 23=63.86 24=64.04 27=64.24 28=63.76 29=63.83 30=64.09 31=63.87
2015-08 03=63.99 04=63.71 05=63.73 06=63.67 07=63.74 10=63.77 11=64.33 12=64.8 13=65.27 14=65.02 17=65.39 18=65.44 19=65.17 20=65.49 21=66.02 24=66.8 25=66.07 26=66.11 27=65.99 28=66.14 31=66.39
2015-09 01=66.34 02=66.16 03=66.07 04=66.7 08=66.36 09=66.47 10=66.46 11=66.39 14=66.32 15=66.36 16=66.45 17=66.12 18=65.7 21=65.66 22=65.85 23=66.05 24=66.32 25=66.12 28=66.2 29=65.9 30=65.5
2015-10 01=65.57 02=65.35 05=65.12 06=65.18 07=64.86 08=64.97 09=64.76 13=65.06 14=64.87 15=64.77 16=64.7 19=64.9 20=64.97 21=65.19 22=64.91 23=64.87 26=64.83 27=65.03 28=64.89 29=65.35 30=65.4
2015-11 02=65.58 03=65.57 04=65.46 05=65.85 06=66.13 09=66.38 10=66.19 12=66.04 13=66.12 16=66.01 17=65.96 18=66.16 19=66.05 20=66.06 23=66.37 24=66.32 25=66.36 27=66.86 30=66.43
2015-12 01=66.46 02=66.53 03=66.82 04=66.65 07=66.74 08=66.77 09=66.83 10=66.7 11=67.1 14=67.09 15=66.79 16=66.6 17=66.32 18=66.23 21=66.19 22=66.19 23=66.04 24=66 28=66.09 29=66.28 30=66.44 31=66.19
2016-01 04=66.56 05=66.49 06=66.71 07=66.73 08=66.82 11=66.78 12=66.85 13=66.74 14=67.37 15=67.74 19=67.68 20=68.05 21=67.87 22=67.55 25=67.71 26=67.75 27=67.98 28=68.08 29=67.87
2016-02 01=67.92 02=67.92 03=67.92 04=67.57 05=67.78 08=67.98 09=67.92 10=67.85 11=68.44 12=68.12 16=68.48 17=68.33 18=68.54 19=68.54 22=68.53 23=68.55 24=68.53 25=68.84 26=68.82 29=68.21
2016-03 01=67.75 02=67.4 03=67.15 04=66.9 07=66.97 08=67.3 09=67.07 10=67.2 11=66.93 14=67.15 15=67.33 16=67.24 17=66.61 18=66.34 21=66.45 22=66.58 23=66.82 24=66.82 25=66.82 28=66.58 29=66.46 30=66.37 31=66.25
2016-04 01=66.34 04=66.05 05=66.4 06=66.49 07=66.7 08=66.49 11=66.33 12=66.35 13=66.62 14=66.56 15=66.49 18=66.42 19=66.12 20=66.12 21=66.43 22=66.6 25=66.65 26=66.4 27=66.52 28=66.39 29=66.39
2016-05 02=66.36 03=66.51 04=66.63 05=66.53 06=66.52 09=66.7 10=66.58 11=66.53 12=66.7 13=66.84 16=66.78 17=66.74 18=66.95 19=67.57 20=67.42 23=67.47 24=67.59 25=67.28 26=66.9 27=66.96 31=67.12
2016-06 01=67.44 02=67.22 03=66.99 06=66.81 07=66.64 08=66.51 09=66.68 10=66.84 13=67.17 14=67.34 15=67.08 16=67.43 17=67.11 20=67.54 21=67.73 22=67.49 23=67.29 24=67.82 27=67.92 28=67.86 29=67.42 30=67.51
2016-07 01=67.24 05=67.4 06=67.45 07=67.49 08=67.13 11=67.11 12=67.05 13=66.99 14=66.81 15=67.07 18=67.14 19=67.14 20=67.18 21=67.15 22=67.19 25=67.41 26=67.34 27=67.14 28=66.96 29=66.77
2016-08 01=66.63 02=66.65 03=66.8 04=66.76 05=66.84 08=66.82 09=66.76 10=66.72 11=66.75 12=66.82 15=66.85 16=66.83 17=66.96 18=66.83 19=67.13 22=67.18 23=67.09 24=67.14 25=67.01 26=66.98 29=67.15 30=67.14 31=66.94
2016-09 01=66.85 02=66.6 06=66.28 07=66.42 08=66.52 09=66.76 12=66.79 13=67.03 14=66.78 15=66.84 16=67.1 19=66.94 20=66.97 21=66.99 22=66.6 23=66.66 26=66.56 27=66.5 28=66.5 29=66.72 30=66.58
2016-10 03=66.52 04=66.49 05=66.53 06=66.7 07=66.61 11=66.81 12=66.85 13=66.84 14=66.69 17=66.8 18=66.71 19=66.64 20=66.83 21=66.94 24=66.89 25=66.8 26=66.83 27=66.85 28=66.78 31=66.72
2016-11 01=66.7 02=66.66 03=66.68 04=66.75 07=66.73 08=66.39 09=66.48 10=66.86 14=67.78 15=67.8 16=68.07 17=67.93 18=68.12 21=68.23 22=68.4 23=68.86 25=68.59 28=68.56 29=68.64 30=68.56
2016-12 01=68.29 02=68.04 05=68.06 06=67.72 07=67.5 08=67.42 09=67.51 12=67.38 13=67.47 14=67.43 15=67.91 16=67.82 19=67.83 20=67.97 21=67.82 22=67.86 23=67.84 27=68.01 28=68.2 29=67.91 30=67.92
2017-01 03=68.37 04=67.9 05=67.74 06=68.12 09=68.08 10=68.25 11=68.39 12=67.99 13=68.16 17=67.9 18=68.12 19=68.1 23=68.11 24=68.12 25=68.04 26=68.17 27=68.06 30=67.8 31=67.48
2017-02 01=67.4 02=67.2 03=67.18 06=67.2 07=67.35 08=67.04 09=66.71 10=66.8 13=66.99 14=66.88 15=66.85 16=67.12 17=67.09 21=67 22=66.95 23=66.68 24=66.68 27=66.69 28=66.67
2017-03 01=66.83 02=66.75 03=66.76 06=66.64 07=66.62 08=66.76 09=66.64 10=66.6 13=66.15 14=65.76 15=65.62 16=65.4 17=65.38 20=65.3 21=65.31 22=65.45 23=65.41 24=65.4 27=65.05 28=65.02 29=64.87 30=64.85 31=64.85
2017-04 03=65.03 04=65.1 05=64.87 06=64.58 07=64.26 10=64.55 11=64.55 12=64.68 13=64.42 14=64.42 17=64.53 18=64.56 19=64.62 20=64.61 21=64.65 24=64.48 25=64.32 26=64.08 27=64.14 28=64.27
2017-05 01=64.25 02=64.16 03=64.17 04=64.22 05=64.31 08=64.32 09=64.66 10=64.53 11=64.43 12=64.24 15=64.04 16=64.03 17=64.11 18=64.87 19=64.56 22=64.53 23=64.85 24=64.74 25=64.55 26=64.5 30=64.66 31=64.5
2017-06 01=64.39 02=64.41 05=64.34 06=64.42 07=64.39 08=64.24 09=64.24 12=64.48 13=64.33 14=64.23 15=64.58 16=64.5 19=64.45 20=64.54 21=64.52 22=64.6 23=64.47 26=64.43 27=64.47 28=64.55 29=64.66 30=64.62
2017-07 03=64.84 05=64.8 06=64.72 07=64.62 10=64.45 11=64.54 12=64.53 13=64.46 14=64.38 17=64.34 18=64.32 19=64.24 20=64.37 21=64.38 24=64.39 25=64.38 26=64.32 27=64.11 28=64.11 31=64.18
2017-08 01=64.06 02=63.64 03=63.67 04=63.64 07=63.83 08=63.69 09=63.86 10=64.05 11=64.14 14=64.08 15=64.12 16=64.16 17=64.15 18=64.1 21=64.1 22=64.07 23=64.04 24=64.04 25=64 28=63.9 29=64.02 30=63.98 31=63.93
2017-09 01=64.02 05=64.12 06=64.06 07=64.01 08=63.78 11=63.93 12=64.03 13=64 14=64.12 15=64.1 18=64.15 19=64.3 20=64.29 21=64.8 22=64.79 25=65.12 26=65.46 27=65.71 28=65.46 29=65.3
2017-10 02=65.28 03=65.48 04=65.02 05=65.14 06=65.39 10=65.24 11=65.15 12=65.05 13=64.7 16=64.7 17=65.02 18=65.06 19=64.99 20=65.03 23=65.02 24=65.1 25=64.92 26=64.84 27=65.04 30=64.83 31=64.75
2017-11 01=64.56 02=64.57 03=64.56 06=64.62 07=65.03 08=64.94 09=64.96 13=65.46 14=65.41 15=65.26 16=65.32 17=65.01 20=65.1 21=64.91 22=64.87 24=64.67 27=64.47 28=64.4 29=64.29 30=64.46
2017-12 01=64.5 04=64.36 05=64.38 06=64.53 07=64.57 08=64.43 11=64.35 12=64.39 13=64.45 14=64.36 15=64.04 18=64.23 19=64.02 20=64.11 21=64.02 22=64.02 26=64.08 27=64.15 28=64.07 29=63.83
2018-01 02=63.46 03=63.5 04=63.4 05=63.38 08=63.48 09=63.66 10=63.58 11=63.65 12=63.61 16=64.01 17=63.88 18=63.87 19=63.84 22=63.88 23=63.76 24=63.69 25=63.52 26=63.58 29=63.57 30=63.65 31=63.58
2018-02 01=63.97 02=64.11 05=64.06 06=64.23 07=64.23 08=64.27 09=64.37 12=64.29 13=64.27 14=64.1 15=63.93 16=64.21 20=64.83 21=64.76 22=65.01 23=64.71 26=64.78 27=64.84 28=65.2
2018-03 01=65.2 02=65.24 05=65.06 06=64.9 07=64.86 08=65.15 09=65.12 12=65 13=64.85 14=64.84 15=64.94 16=64.97 19=65.21 20=65.19 21=65.2 22=65.1 23=64.98 26=64.83 27=64.98 28=65.15 29=65.12 30=65.11
2018-04 02=65.11 03=65 04=65.08 05=64.92 06=64.95 09=64.95 10=64.95 11=65.26 12=65.28 13=65.27 16=65.46 17=65.66 18=65.62 19=65.79 20=66.15 23=66.42 24=66.36 25=66.92 26=66.8 27=66.68 30=66.5
2018-05 01=66.52 02=66.71 03=66.68 04=66.83 07=67.13 08=67.12 09=67.25 10=67.24 11=67.28 14=67.55 15=68.07 16=67.77 17=67.76 18=68.04 21=68.11 22=68.04 23=68.38 24=68.32 25=67.78 29=67.78 30=67.46 31=67.4
2018-06 01=66.99 04=67.05 05=67.12 06=66.87 07=67.2 08=67.56 11=67.46 12=67.48 13=67.6 14=67.62 15=68.06 18=68.1 19=68.3 20=68.06 21=67.94 22=67.88 25=68.09 26=68.31 27=68.63 28=68.81 29=68.46
2018-07 02=68.78 03=68.58 05=68.89 06=68.8 09=68.66 10=68.76 11=68.7 12=68.52 13=68.44 16=68.6 17=68.42 18=68.62 19=69.01 20=68.74 23=68.84 24=68.94 25=68.72 26=68.66 27=68.6 30=68.6 31=68.54
2018-08 01=68.37 02=68.63 03=68.54 06=68.82 07=68.62 08=68.65 09=68.74 10=68.88 13=70.02 14=69.95 15=69.92 16=70.19 17=70.09 20=69.84 21=69.85 22=69.85 23=70.09 24=69.96 27=70.16 28=70.09 29=70.53 30=70.74 31=71
2018-09 04=71.58 05=71.75 06=71.94 07=71.78 10=72.45 11=72.69 12=72.15 13=72.02 14=71.87 17=72.51 18=72.98 19=72.35 20=72.01 21=72.18 24=72.66 25=72.68 26=72.59 27=72.55 28=72.54
2018-10 01=72.92 02=72.91 03=73.34 04=73.62 05=73.76 09=74.33 10=74.25 11=74.04 12=73.6 15=73.76 16=73.46 17=73.52 18=73.52 19=73.37 22=73.56 23=73.54 24=73.18 25=73.21 26=73.46 29=73.42 30=73.62 31=73.95
2018-11 01=73.45 02=72.44 05=73.08 06=72.95 07=72.44 08=72.37 09=72.48 13=72.61 14=72.3 15=71.97 16=71.98 19=71.6 20=71.49 21=71.3 23=70.65 26=70.81 27=70.8 28=70.63 29=69.79 30=69.62
2018-12 03=70.4 04=70.52 06=70.84 07=70.85 10=72.436 11=72.27 12=71.79 13=71.52 14=71.94 17=71.6 18=70.61 19=70.26 20=69.96 21=70.09 26=70.07 27=70.34 28=69.92 31=69.58
2019-01 02=70.02 03=70.12 04=69.63 07=69.78 08=70.11 09=70.42 10=70.43 11=70.38 15=71 16=70.97 17=71.09 18=71.21 22=71.23 23=71.21 24=71.02 25=70.94 28=71.06 29=71.4 30=71.24 31=70.94
2019-02 01=71.41 04=71.66 05=71.52 06=71.55 07=71.3 08=71.23 11=71.15 12=70.56 13=70.86 14=71.18 15=71.36 19=71.31 21=71.15 22=71.07 25=70.82 26=71.02 27=71.15 28=70.83
2019-03 01=70.9 04=70.91 05=70.55 06=70.02 07=70.09 08=70 11=69.82 12=69.62 13=69.52 14=69.33 15=68.94 18=68.6 19=69.02 20=68.85 21=68.72 22=69.01 25=68.88 26=68.98 27=69.13 28=69.23 29=69.16
2019-04 01=69.18 02=68.91 03=68.58 04=69.03 05=69.11 08=69.56 09=69.28 10=69.12 11=68.97 12=69.21 15=69.38 16=69.51 17=69.43 18=69.42 19=69.37 22=69.64 23=69.78 24=69.91 25=70.19 26=69.93 29=69.8 30=69.64
2019-05 01=69.52 02=69.4 03=69.08 06=69.4 07=69.62 08=69.73 09=70.21 10=70.02 13=70.62 14=70.3 15=70.22 16=70.08 17=70.28 20=69.59 21=69.61 22=69.71 23=69.66 24=69.37 28=69.56 29=69.8 30=69.81 31=69.63
2019-06 03=69.15 04=69.28 05=69.41 06=69.21 07=69.32 10=69.49 11=69.42 12=69.35 13=69.53 14=69.81 17=69.83 18=69.6 19=69.64 20=69.44 21=69.59 24=69.32 25=69.26 26=69.18 27=69.01 28=68.92
2019-07 01=68.87 02=68.87 03=68.79 05=68.48 08=68.55 09=68.54 10=68.4 11=68.4 12=68.57 15=68.52 16=68.66 17=68.84 18=68.85 19=68.82 22=68.89 23=68.99 24=68.94 25=69.03 26=68.89 29=68.73 30=68.82 31=68.81
2019-08 01=69 02=69.65 05=70.8 06=70.9 07=71.18 08=70.62 09=70.91 12=71.27 13=71.41 14=71.27 15=71.79 16=71.15 19=71.44 20=71.54 21=71.43 22=71.9 23=71.49 26=72.02 27=71.52 28=71.75 29=71.67 30=71.45
2019-09 03=72.2 04=72.11 05=71.84 06=71.68 09=71.66 10=71.89 11=71.62 12=70.91 13=71 16=71.53 17=71.47 18=71.16 19=71.31 20=71.05 23=70.79 24=70.94 25=71 26=70.93 27=70.49 30=70.64
2019-10 01=71.11 02=71.17 03=71.03 04=70.86 07=70.97 08=71.21 09=71.09 10=70.98 11=70.91 15=71.48 16=71.37 17=71.09 18=71.07 21=70.9 22=70.81 23=70.81 24=71.01 25=70.78 28=70.71 29=70.86 30=70.96 31=71.01
2019-11 01=70.76 04=70.79 05=70.81 06=70.96 07=71.04 08=71.35 12=71.75 13=72.12 14=71.99 15=71.6 18=71.9 19=71.86 20=71.74 21=71.75 22=71.76 25=71.69 26=71.51 27=71.26 29=71.75
2019-12 02=71.65 03=71.7 04=71.47 05=71.26 06=71.26 09=71.02 10=70.84 11=70.73 12=70.62 13=70.8 16=70.89 17=71.04 18=70.97 19=71.11 20=71.07 23=71.24 24=71.23 26=71.28 27=71.45 30=71.3 31=71.36
2020-01 02=71.34 03=71.76 06=71.86 07=71.84 08=71.51 09=71.16 10=70.94 13=70.74 14=70.85 15=70.69 16=70.95 17=71.08 21=71.17 22=71.07 23=71.45 24=71.31 27=71.45 28=71.24 29=71.35 30=71.57 31=71.53
2020-02 03=71.32 04=71.11 05=71.19 06=71.19 07=71.47 10=71.28 11=71.25 12=71.29 13=71.27 14=71.52 18=71.56 19=71.55 20=71.67 21=71.9 24=71.92 25=71.81 26=71.58 27=71.65 28=72.53
2020-03 02=72.88 03=73.03 04=73.49 05=73.5 06=74 09=74.21 10=74.15 11=73.68 12=74.25 13=73.86 16=74.01 17=74.26 18=74.55 19=74.78 20=75.31 23=76.29 24=76.37 25=76.36 26=74.89 27=75.47 30=75.33 31=75.39
2020-04 01=76.4 02=76.34 03=76.24 06=75.95 07=75.64 08=75.96 09=76.3 10=75.87 13=76.25 14=76.11 15=76.56 16=76.75 17=76.56 20=76.56 21=76.95 22=76.44 23=75.84 24=76.26 27=76.23 28=75.96 29=75.45 30=75.08
2020-05 01=75.75 04=75.64 05=75.72 06=76.08 07=75.78 08=75.58 11=75.87 12=75.03 13=75.33 14=75.48 15=75.82 18=75.74 19=75.67 20=75.47 21=75.63 22=75.99 26=75.43 27=75.88 28=75.67 29=75.59
2020-06 01=75.56 02=75.03 03=75.32 04=75.43 05=75.61 08=75.44 09=75.44 10=75.65 11=75.97 12=76.03 15=75.97 16=76.19 17=76.25 18=76.32 19=76.21 22=75.76 23=75.48 24=75.65 25=75.58 26=75.63 29=75.52 30=75.53
2020-07 01=75.5 02=74.78 06=74.62 07=74.81 08=74.94 09=75.12 10=75.14 13=75.16 14=75.38 15=75.11 16=75.11 17=74.93 20=74.77 21=74.54 22=74.56 23=74.81 24=74.77 27=74.77 28=74.91 29=74.92 30=74.88 31=74.9
2020-08 03=75.2 04=75.06 05=74.8 06=74.87 07=75.04 10=74.91 11=74.61 12=74.73 13=74.81 14=74.87 17=74.74 18=74.62 19=74.85 20=75.01 21=74.92 24=74.17 25=74.2 26=74.22 27=73.89 28=73.11 31=73.25
2020-09 01=73 02=73.27 03=73.39 04=73.29 08=73.78 09=73.38 10=73.43 11=73.45 14=73.42 15=73.57 16=73.54 17=73.6 18=73.54 21=73.58 22=73.5 23=73.53 24=73.9 25=73.71 28=73.79 29=73.78 30=73.54
2020-10 01=73.18 02=73.35 05=73.09 06=73.4 07=73.28 08=73.33 09=72.98 13=73.45 14=73.24 15=73.48 16=73.42 19=73.31 20=73.47 21=73.62 22=73.65 23=73.86 26=73.93 27=73.62 28=74.19 29=74.42 30=74.59
2020-11 02=74.51 03=74.61 04=74.36 05=73.93 06=73.96 09=74.03 10=74.31 12=74.63 13=74.56 16=74.41 17=74.42 18=74.1 19=74.16 20=74.12 23=74.21 24=74.08 25=73.75 30=74.01
2020-12 01=73.51 02=73.72 03=73.8 04=73.78 07=73.83 08=73.68 09=73.71 10=73.72 11=73.73 14=73.64 15=73.56 16=73.65 17=73.53 18=73.53 21=74.03 22=73.85 23=73.77 28=73.5 29=73.33 30=73.13 31=73.01
2021-01 04=73.08 05=73.15 06=73.15 07=73.43 08=73.31 11=73.5 12=73.26 13=73.07 14=73.11 15=73.08 19=73.2 21=72.96 22=72.98 25=73.01 26=72.9 27=73.05 28=72.91 29=72.84
2021-02 01=73.11 02=72.95 03=72.84 04=72.93 05=72.85 08=72.9 09=72.83 10=72.82 11=72.69 12=72.6 16=72.86 17=72.81 18=72.65 19=72.5 22=72.48 23=72.44 24=72.38 25=72.74 26=73.92
2021-03 01=73.4 02=73.29 03=72.85 04=72.73 05=73.21 08=73.32 09=72.89 10=72.86 11=72.69 12=72.71 15=72.58 16=72.52 17=72.56 18=72.63 19=72.45 22=72.37 23=72.52 24=72.59 25=72.69 26=72.65 29=72.75 30=73.45 31=73.14
2021-04 01=73.32 02=73.37 05=73.29 06=73.49 07=74.35 08=74.57 09=74.72 12=75.03 13=75.27 14=75.07 15=74.81 16=74.48 19=74.87 20=75.38 21=75.42 22=75.11 23=74.97 26=74.75 27=74.58 28=74.49 29=74.07 30=74
2021-05 03=73.82 04=73.8 05=73.81 06=73.64 07=73.27 10=73.41 11=73.39 12=73.53 13=73.48 14=73.23 17=73.3 18=73.04 19=73.2 20=73.03 21=72.82 24=72.86 25=72.78 26=72.71 27=72.59 28=72.42
2021-06 01=72.83 02=72.97 03=73.01 04=72.87 07=72.8 08=72.93 09=72.98 10=73.1 11=73.24 14=73.16 15=73.35 16=73.31 17=74.16 18=74.14 21=74.18 22=74.37 23=74.13 24=74.14 25=74.14 28=74.29 29=74.29 30=74.33
2021-07 01=74.56 02=74.51 06=74.58 07=74.81 08=74.76 09=74.53 12=74.56 13=74.51 14=74.54 15=74.55 16=74.61 19=74.85 20=74.6 21=74.49 22=74.46 23=74.44 26=74.35 27=74.5 28=74.52 29=74.25 30=74.34
2021-08 02=74.35 03=74.25 04=74.15 05=74.1 06=74.19 09=74.31 10=74.5 11=74.25 12=74.31 13=74.24 16=74.19 17=74.38 18=74.27 19=74.38 20=74.35 23=74.12 24=74.13 25=74.23 26=74.13 27=73.47 30=73.29 31=72.95
2021-09 01=72.99 02=72.99 03=72.98 07=73.44 08=73.84 09=73.52 10=73.52 13=73.58 14=73.64 15=73.47 16=73.56 17=73.64 20=73.65 21=73.71 22=73.8 23=73.7 24=73.81 27=73.86 28=74.21 29=74.28 30=74.16
2021-10 01=74.15 04=74.46 05=74.51 06=74.82 07=74.85 08=75.05 12=75.46 13=75.33 14=75.18 15=74.98 18=75.32 19=75.06 20=74.83 21=74.8 22=74.87 25=75.05 26=74.9 27=75.01 28=74.77 29=75
2021-11 01=74.83 02=74.63 03=74.51 04=74.53 05=74.22 08=73.91 09=74.1 10=74.26 12=74.4 15=74.35 16=74.48 17=74.28 18=74.25 19=74.25 22=74.37 23=74.49 24=74.57 26=74.89 29=75.12 30=75.1
2021-12 01=74.83 02=74.89 03=75.24 06=75.39 07=75.43 08=75.4 09=75.58 10=75.66 13=75.78 14=75.98 15=76.38 16=76.18 17=75.98 20=75.82 21=75.67 22=75.45 23=75.02 27=74.97 28=74.67 29=74.58 30=74.39
2022-01 03=74.32 04=74.52 05=74.31 06=74.4 07=74.27 10=74.06 11=73.81 12=73.77 13=73.96 14=74.08 18=74.56 19=74.39 20=74.32 21=74.28 24=74.72 25=74.73 26=74.87 27=75.18 28=75 31=74.6
2022-02 01=74.78 02=74.77 03=74.71 04=74.61 07=74.68 08=74.71 09=74.8 10=75.07 11=75.34 14=75.63 15=75.2 16=75.03 17=75.02 18=74.63 22=74.65 23=74.6 24=75.61 25=75.09 28=75.49
2022-03 01=75.79 02=75.61 03=75.94 04=76.42 07=76.91 08=77.07 09=76.36 10=76.37 11=76.48 14=76.45 15=76.41 16=76.17 17=75.94 18=76.03 21=76.19 22=76.06 23=76.46 24=76.18 25=76.25 28=76.06 29=75.58 30=75.76 31=75.87
2022-04 01=75.96 04=75.42 05=75.31 06=75.92 07=75.9 08=75.93 11=75.85 12=76.02 13=76.14 14=76.19 15=76.32 18=76.22 19=76.39 20=76.24 21=76.23 22=76.49 25=76.72 26=76.61 27=76.61 28=76.66 29=76.48
2022-05 02=76.49 03=76.49 04=76.24 05=76.54 06=76.9 09=77.45 10=77.31 11=77.28 12=77.39 13=77.42 16=77.82 17=77.46 18=77.71 19=77.45 20=77.79 23=77.51 24=77.5 25=77.58 26=77.66 27=77.58 31=77.59
2022-06 01=77.59 02=77.41 03=77.59 06=77.83 07=77.66 08=77.65 09=77.84 10=78.08 13=78.08 14=78.01 15=78.12 16=78 17=78 21=78.08 22=78.21 23=78.14 24=78.25 27=78.45 28=78.97 29=78.91 30=79.02
2022-07 01=78.89 05=79.27 06=79.02 07=79.12 08=79.25 11=79.46 12=79.45 13=79.68 14=79.94 15=79.74 18=79.99 19=79.88 20=79.96 21=79.85 22=79.83 25=79.79 26=79.82 27=79.92 28=79.64 29=79.33
2022-08 01=78.93 02=78.49 03=79.13 04=79.23 05=79.36 08=79.58 09=79.65 10=79.07 11=79.54 12=79.65 15=79.48 16=79.31 17=79.41 18=79.66 19=79.89 22=79.86 23=79.81 24=79.82 25=79.9 26=79.87 29=79.96 30=79.6 31=79.45
2022-09 01=79.65 02=79.7 06=79.86 07=79.82 08=79.71 09=79.61 12=79.35 13=79.49 14=79.41 15=79.82 16=79.66 19=79.71 20=79.72 21=79.96 22=81 23=81.11 26=81.6 27=81.63 28=81.61 29=81.54 30=81.37
2022-10 03=81.56 04=81.45 05=81.5 06=82.06 07=82.32 11=82.22 12=82.25 13=82.28 14=82.28 17=82.16 18=82.29 19=82.95 20=82.66 21=82.58 24=82.68 25=82.44 26=82.73 27=82.36 28=82.33 31=82.73
2022-11 01=82.62 02=82.72 03=82.76 04=82.03 07=81.95 08=81.27 09=81.25 10=80.72 14=80.98 15=80.94 16=81.46 17=81.69 18=81.76 21=81.68 22=81.69 23=81.71 25=81.73 28=81.61 29=81.61 30=81.43
2022-12 01=81.17 02=81.41 05=81.77 06=82.42 07=82.31 08=82.29 09=82.46 12=82.67 13=82.49 14=82.5 15=82.75 16=82.71 19=82.65 20=82.58 21=82.81 22=82.93 23=82.86 27=82.88 28=82.74 29=82.83 30=82.72
2023-01 03=82.86 04=82.72 05=82.57 06=82.72 09=82.36 10=81.6 11=81.6 12=81.19 13=81.31 17=81.57 18=81.33 19=81.28 20=80.99 23=81.41 24=81.53 25=81.49 26=81.59 27=81.54 30=81.47 31=81.69
2023-02 01=81.73 02=82.03 03=82.21 06=82.77 07=82.81 08=82.65 09=82.44 10=82.47 13=82.72 14=82.86 15=82.78 16=82.74 17=82.73 21=82.85 22=82.78 23=82.59 24=82.97 27=82.69 28=82.57
2023-03 01=82.43 02=82.41 03=81.98 06=81.77 07=81.93 08=81.86 09=82.02 10=81.93 13=82.19 14=82.25 15=82.84 16=82.63 17=82.56 20=82.55 21=82.59 22=82.66 23=82.07 24=82.34 27=82.24 28=82.17 29=82.18 30=82.34 31=82.19
2023-04 03=82.24 04=82.33 05=81.89 06=81.86 07=81.85 10=82.01 11=82.04 12=81.98 13=81.65 14=81.88 17=81.98 18=82.08 19=82.18 20=82.1 21=82.06 24=81.9 25=81.92 26=81.74 27=81.84 28=81.84
2023-05 01=81.84 02=81.89 03=81.83 04=81.73 05=81.81 08=81.78 09=82.04 10=81.94 11=82.13 12=82.17 15=82.3 16=82.26 17=82.39 18=82.77 19=82.65 22=82.83 23=82.84 24=82.66 25=82.76 26=82.58 30=82.67 31=82.68
2023-06 01=82.41 02=82.35 05=82.67 06=82.61 07=82.5 08=82.57 09=82.46 12=82.43 13=82.38 14=82.1 15=82.18 16=81.89 20=82.11 21=82.04 22=81.93 23=82.01 26=82 27=81.98 28=82 29=82.05 30=82.06
2023-07 03=81.96 05=82.34 06=82.49 07=82.74 10=82.57 11=82.39 12=82.03 13=82.04 14=82.16 17=82.03 18=82.03 19=82.09 20=81.99 21=81.99 24=81.81 25=81.87 26=81.99 27=82.15 28=82.22 31=82.24
2023-08 01=82.25 02=82.58 03=82.74 04=82.83 07=82.75 08=82.85 09=82.84 10=82.69 11=82.87 14=83.17 15=82.94 16=83.19 17=83.09 18=83.14 21=83.1 22=82.94 23=82.69 24=82.57 25=82.64 28=82.6 29=82.7 30=82.73 31=82.78
2023-09 01=82.69 05=83.03 06=83.14 07=83.21 08=82.93 11=83.03 12=82.86 13=82.93 14=83.02 15=83.15 18=83.27 19=83.27 20=83.07 21=83.11 22=82.95 25=83.11 26=83.24 27=83.18 28=83.13 29=83.08
2023-10 02=83.04 03=83.22 04=83.25 05=83.24 06=83.25 10=83.25 11=83.18 12=83.28 13=83.26 16=83.28 17=83.22 18=83.25 19=83.1 20=83.14 23=83.19 24=83.19 25=83.18 26=83.24 27=83.27 30=83.25 31=83.26
2023-11 01=83.24 02=83.22 03=83.14 06=83.19 07=83.22 08=83.28 09=83.25 13=83.32 14=83.32 15=83.11 16=83.22 17=83.25 20=83.33 21=83.26 22=83.29 24=83.34 27=83.34 28=83.33 29=83.31 30=83.36
2023-12 01=83.27 04=83.4 05=83.33 06=83.32 07=83.32 08=83.38 11=83.38 12=83.37 13=83.4 14=83.28 15=83.02 18=83.04 19=83.18 20=83.14 21=83.27 22=83.12 26=83.17 27=83.35 28=83.15 29=83.19
2024-01 02=83.31 03=83.3 04=83.21 05=83.16 08=83.13 09=83.09 10=83.01 11=83.03 12=82.92 16=83.05 17=83.14 18=83.15 19=83.09 22=83.08 23=83.15 24=83.09 25=83.08 26=83.11 29=83.12 30=83.11 31=83.02
2024-02 01=82.95 02=82.92 05=83.04 06=83.03 07=82.97 08=82.97 09=83 12=82.95 13=83.06 14=83.02 15=83 16=83.02 20=82.88 21=82.96 22=82.86 23=82.86 26=82.85 27=82.88 28=82.88 29=82.87
2024-03 01=82.91 04=82.88 05=82.86 06=82.78 07=82.78 08=82.73 11=82.72 12=82.77 13=82.81 14=82.82 15=82.86 18=82.89 19=83.01 20=83.18 21=83.15 22=83.53 25=83.42 26=83.32 27=83.34 28=83.35 29=83.34
2024-04 01=83.36 02=83.32 03=83.43 04=83.44 05=83.29 08=83.25 09=83.18 10=83.37 11=83.19 12=83.59 15=83.48 16=83.54 17=83.54 18=83.53 19=83.46 22=83.47 23=83.36 24=83.34 25=83.31 26=83.38 29=83.46 30=83.44
2024-05 01=83.45 02=83.44 03=83.43 06=83.48 07=83.51 08=83.45 09=83.51 10=83.54 13=83.48 14=83.5 15=83.46 16=83.46 17=83.34 20=83.34 21=83.31 22=83.26 23=83.27 24=83.09 28=83.16 29=83.33 30=83.28 31=83.43
2024-06 03=83.14 04=83.52 05=83.37 06=83.47 07=83.38 10=83.5 11=83.5 12=83.57 13=83.52 14=83.54 17=83.52 18=83.42 20=83.62 21=83.53 24=83.42 25=83.4 26=83.55 27=83.44 28=83.33
2024-07 01=83.44 02=83.5 03=83.48 05=83.47 08=83.45 09=83.47 10=83.5 11=83.57 12=83.48 15=83.55 16=83.6 17=83.55 18=83.58 19=83.7 22=83.65 23=83.68 24=83.72 25=83.7 26=83.7 29=83.75 30=83.7 31=83.73
2024-08 01=83.7 02=83.79 05=83.83 06=83.91 07=83.96 08=83.95 09=83.92 12=83.92 13=83.97 14=83.91 15=83.94 16=83.95 19=83.82 20=83.79 21=83.93 22=83.93 23=83.91 26=83.87 27=83.91 28=83.9 29=83.84 30=83.83
2024-09 03=83.94 04=83.95 05=83.96 06=83.91 09=83.93 10=83.95 11=83.95 12=83.92 13=83.88 16=83.89 17=83.75 18=83.75 19=83.68 20=83.57 23=83.53 24=83.66 25=83.56 26=83.6 27=83.68 30=83.76
2024-10 01=83.81 02=83.81 03=84 04=83.99 07=83.96 08=83.95 09=83.93 10=83.94 11=84.08 15=84.04 16=84.01 17=84.04 18=84.03 21=84.07 22=84.06 23=84.06 24=84.05 25=84.06 28=84.05 29=84.04 30=84.07 31=84.06
2024-11 01=84.03 04=84.11 05=84.1 06=84.31 07=84.37 08=84.34 12=84.38 13=84.39 14=84.42 15=84.41 18=84.37 19=84.36 20=84.41 21=84.48 22=84.44 25=84.24 26=84.27 27=84.41 29=84.48
2024-12 02=84.74 03=84.68 04=84.69 05=84.68 06=84.67 09=84.72 10=84.84 11=84.8 12=84.84 13=84.78 16=84.89 17=84.91 18=84.95 19=85.09 20=85.02 23=85.1 24=85.14 26=85.25 27=85.53 30=85.47 31=85.55
2025-01 02=85.75 03=85.75 06=85.7 07=85.74 08=85.89 09=85.87 10=85.96 13=86.69 14=86.63 15=86.37 16=86.57 17=86.55 21=86.58 22=86.34 23=86.42 24=86.2 27=86.34 28=86.52 29=86.61 30=86.55 31=86.54
2025-02 03=87.19 04=87.06 05=87.08 06=87.57 07=87.43 10=87.45 11=86.76 12=86.9 13=86.89 14=86.82 18=86.96 19=86.96 20=86.65 21=86.7 24=86.72 25=87.2 26=87.2 27=87.17 28=87.5
2025-03 03=87.35 04=87.26 05=86.95 06=87.11 07=86.88 10=87.27 11=87.16 12=87.16 13=87 14=87 17=86.79 18=86.5 19=86.43 20=86.31 21=86.01 24=85.56 25=85.77 26=85.71 27=85.79 28=85.51 31=85.43
2025-04 01=85.46 02=85.52 03=85.44 04=85.24 07=85.85 08=86.24 09=86.64 10=86.69 11=86.06 14=86.02 15=85.76 16=85.67 17=85.37 18=85.43 21=85.18 22=85.19 23=85.42 24=85.3 25=85.43 28=85.02 29=85.27 30=84.49
2025-05 01=84.58 02=84.5 05=84.27 06=84.45 07=84.82 08=85.67 09=85.38 12=85.38 13=85.35 14=85.29 15=85.52 16=85.49 19=85.37 20=85.63 21=85.65 22=85.97 23=85.17 27=85.3 28=85.39 29=85.49 30=85.5
2025-06 02=85.33 03=85.59 04=85.85 05=85.8 06=85.66 09=85.64 10=85.57 11=85.51 12=85.55 13=86.08 16=86.05 17=86.29 18=86.49 20=86.58 23=86.73 24=85.92 25=86.04 26=85.66 27=85.45 30=85.74
2025-07 01=85.58 02=85.7 03=85.3 07=85.86 08=85.75 09=85.69 10=85.65 11=85.8 14=85.99 15=85.82 16=85.96 17=86.08 18=86.1 21=86.3 22=86.37 23=86.41 24=86.39 25=86.48 28=86.67 29=86.83 30=87.44 31=87.6
2025-08 01=87.54 04=87.63 05=87.8 06=87.71 07=87.71 08=87.67 11=87.63 12=87.71 13=87.48 14=87.56 15=87.56 18=87.3 19=87.02 20=87.02 21=87.31 22=87.53 25=87.55 26=87.68 27=87.74 28=87.63 29=88.18
2025-09 02=88.15 03=88.06 04=88.17 05=88.25 08=88.25 09=88.12 10=88.09 11=88.44 12=88.28 15=88.22 16=88.05 17=87.77 18=88.17 19=88.06 22=88.29 23=88.76 24=88.73 25=88.7 26=88.65 29=88.76 30=88.78
2025-10 01=88.69 02=88.74 03=88.78 06=88.79 07=88.72 08=88.77 09=88.84 10=88.72 14=88.76 15=87.98 16=87.81 17=87.99 20=87.92 21=87.97 22=87.92 23=87.85 24=87.83 27=88.24 28=88.21 29=88.2 30=88.64 31=88.75
2025-11 03=88.78 04=88.67 05=88.66 06=88.65 07=88.68 10=88.7 12=88.58 13=88.66 14=88.74 17=88.58 18=88.6 19=88.58 20=88.69 21=89.54 24=89.23 25=89.16 26=89.27 28=89.43
2025-12 01=89.59 02=89.92 03=90.15 04=89.97 05=89.97 08=90.12 09=89.9 10=89.98 11=90.35 12=90.41 15=90.7 16=91.03 17=90.4 18=90.25 19=89.54 22=89.64 23=89.67 24=89.81 26=89.78 29=89.97 30=89.78 31=89.84
2026-01 02=90.19 05=90.28 06=90.18 07=89.9 08=90.02 09=90.16 12=90.12 13=90.19 14=90.24 15=90.26 16=90.87 20=91.01 21=91.68 22=91.62 23=91.95 26=91.95 27=91.72 28=91.78 29=91.95 30=91.98
2026-02 02=91.51 03=90.3 04=90.36 05=90.33 06=90.65 09=90.77 10=90.57 11=90.69 12=90.63 13=90.64 17=90.63 18=90.7 19=90.68 20=90.98 23=90.88 24=90.95 25=90.95 26=90.92 27=91.03
2026-03 02=91.47 03=91.47 04=92.08 05=91.58 06=91.73 09=92.31 10=91.85 11=92.03 12=92.18 13=92.47 16=92.42 17=92.36 18=92.87 19=92.62 20=93.73 23=93.96 24=93.86 25=93.97 26=93.97 27=94.83 30=94.41 31=93.83
2026-04 01=93.21 02=93.09 03=93.09 06=93.06 07=92.96 08=92.25 09=92.69 10=92.72 13=93.39 14=93.37 15=93.37 16=93.2 17=92.9 20=93.13 21=93.5 22=93.79 23=94.11 24=94.25 27=94.19 28=94.54 29=94.85 30=94.91
2026-05 01=94.9 04=95.09 05=95.32 06=94.61 07=94.25 08=94.49 11=95.31 12=95.63 13=95.69 14=95.76 15=95.97 18=96.35 19=96.53 20=96.82 21=96.2 22=95.69 26=95.68 27=95.69 28=95.69 29=95
2026-06 01=94.99 02=95.27 03=95.71 04=95.79 05=94.95 08=95.71 09=95.35 10=95.27 11=95.76 12=95.11 15=94.71 16=94.62 17=94.53 18=94.33 22=94.68 23=94.74 24=94.67 25=94.4 26=94.37 29=94.54 30=94.66
2026-07 01=95.25 02=95.39 06=95.4 07=94.97 08=95.56 09=95.39 10=95.33 13=95.62 14=96.2 15=96.26 16=96.35 17=96.28 20=96.45 21=96.24 22=96.57 23=96.57 24=96.56 27=95.91 28=95.85 29=95.65 30=95.68 31=95.38
2026-08 03=95.34 04=95.38 05=95.14 06=95.21 07=95.21 10=95.3 11=95.44 12=95.33 13=95.44 14=95.43 17=95.6 18=95.68 19=95.75 20=95.71 21=95.7 24=95.75 25=95.41 26=95.43 27=95.54 28=95.38 31=95.16
2026-09 01=94.95 02=94.97 03=94.49 04=94.49 08=94.82 09=95.09 10=95.44 11=95.55 14=95.55 15=95.95 16=95.96 17=95.93 18=95.87 21=95.81 22=95.59 23=95.74 24=95.96 25=95.81 28=95.98 29=95.98 30=95.83
2026-10 01=96.32 02=96.31 05=96.29 06=96.42 07=96.76 08=96.78 09=96.73 13=95.28 14=95.15 15=95.06 16=94.96 19=94.93 20=94.91 21=94.46 22=94.82 23=94.94 26=95.19 27=95.12 28=95.22 29=95.26 30=94.94
2026-11 02=94.9 03=94.74 04=94.64 05=94.48 06=93.91 09=93.93 10=93.93 12=94.04 13=94.24 16=93.92 17=93.47 18=93.47 19=93.29 20=92.67 23=92.91 24=92.91 25=92.23 27=92.99 30=92.3"""

    # Brent by observation month, DD=USD per barrel
    BRENT_DATA = """\
1989-11 01=19.23 02=19.2 03=19 06=18.95 07=18.9 08=18.9 09=18.85 10=19.05 13=18.85 14=18.7 15=18.65 16=18.65 17=18.75 20=18.8 21=18.68 22=18.6 23=18.4 24=18.48 27=18.5 28=18.23 29=18.15 30=18.48
1989-12 01=18.68 04=19.28 05=19.18 06=19.28 07=19.33 08=19.15 11=19.45 12=19.53 13=19.78 14=19.68 15=19.68 18=19.98 19=20.28 20=20.23 21=20.13 22=20.5 27=20.9 28=20.85 29=21.05
1990-01 02=21.2 03=22.65 04=22.5 05=23.13 08=21.38 09=21.03 10=21.95 11=21.88 15=21.6 16=21.15 17=20.45 18=20.78 19=21.28 22=20.88 23=20.23 25=20.55 26=20.63 29=20.73 30=20.73 31=20.5
1990-02 01=20.58 02=20.73 05=20.73 06=20.6 07=20.15 08=20.05 09=19.75 12=19.68 13=20.03 14=19.6 15=19.9 16=19.88 19=19.95 20=19.68 21=19.5 22=19.35 23=18.78 26=18.9 27=19.23 28=19.2
1990-03 01=19.33 02=19.18 05=19.15 06=19.18 07=18.95 08=18.73 09=18.68 12=18.3 13=18.53 14=18.33 15=18.48 16=18.4 19=17.83 20=17.75 21=17.78 22=17.83 23=17.88 26=18.23 27=18.1 28=18.03 29=17.9 30=17.95
1990-04 02=18.18 03=18.2 04=17.95 05=17.55 06=17.1 09=16.53 10=15.93 11=15.3 12=15.8 17=15.7 18=15.33 19=16.13 20=16.35 23=16.95 24=16.75 25=16.5 26=16.6 27=16.43 30=16.35
1990-05 01=16.43 02=16.58 03=15.93 04=15.58 07=15.65 08=16.18 09=16.45 10=16.7 11=16.73 14=17.4 15=17.4 16=17.25 17=17.05 18=17.08 21=16.65 22=16.48 23=15.7 24=15.8 25=15.95 29=15.48 30=15.98 31=15.3
1990-06 01=15.43 04=15.35 05=14.78 06=14.8 07=15.03 08=14.68 11=14.73 12=14.95 13=14.9 14=15.3 15=15.15 18=14.83 19=14.75 20=14.75 21=14.75 22=15.4 25=15.58 26=15.58 27=15.33 28=15.4 29=15.73
1990-07 02=15.4 03=15.48 04=15.48 05=15.23 06=15.35 09=14.98 10=15.58 11=15.7 12=15.88 13=17.03 16=17.7 17=17.58 18=17.7 19=17.85 20=18 23=18.73 24=19.08 25=19 26=18.73 27=19.03 30=18.98 31=19.23
1990-08 01=19.93 02=22.25 03=24.13 06=27.28 07=27.35 08=25.15 09=25.9 10=26.3 13=26.63 14=27.1 15=26.53 16=27.2 17=28.45 20=28.9 21=29.05 22=30.45 23=32.35 24=31.65 27=27.65 28=27.65 29=27.65 30=27.5 31=27.8
1990-09 03=30.53 04=30.08 05=31.23 06=32.15 07=31.45 10=31.45 11=32.1 12=31.28 13=31.88 14=33.35 17=34.9 18=35.95 19=35.08 20=35.65 21=36.95 24=40.75 25=39.9 26=40.85 27=41.45 28=41
1990-10 01=38.95 02=35.45 03=37.55 04=37.2 05=39.05 08=39.2 09=40.9 10=40.2 11=41.15 12=39.9 15=38.28 16=38.93 17=35.33 18=35.65 19=33.2 22=27.45 23=28.95 24=30.1 25=32.9 26=33.73 29=34.65 30=35.5 31=34.3
1990-11 01=35.65 02=35.05 05=33.8 06=33.2 07=34.55 08=34.85 09=34.25 12=32.85 13=33.65 14=31.95 15=32.2 16=30.55 19=30.85 20=30.1 21=30.65 22=31.4 23=32.05 26=35.1 27=34.83 28=34.1 29=34.65 30=31.2
1990-12 03=31.25 04=31.5 05=30.2 06=27.35 07=28.3 10=28.75 11=28.03 12=27.28 13=27.8 14=28.45 17=28.2 18=27.55 19=28.13 20=27.55 21=26.9 24=27.7 26=27.7 27=27.05 28=27.43 31=28.35
1991-01 02=26.78 03=25.05 04=24.08 07=25.93 08=25.73 09=22.35 10=26.58 11=26.05 14=29.55 15=29.25 16=30.28 17=21.1 18=19.1 21=19.25 22=20.73 23=22.15 24=20.9 25=20.8 28=20.4 29=20.75 30=20.95 31=20.7
1991-02 01=20.8 04=20.45 05=20.2 06=20.93 07=20.9 08=20.65 11=21.23 12=21.1 13=21 14=20.5 15=18.35 18=17.68 19=17.85 20=18.75 21=18.55 22=17.8 25=17.83 26=18 27=18.65 28=19.5
1991-03 01=19.33 04=20.2 05=20.05 06=19.85 07=19.65 08=19.1 11=18.6 12=18.43 13=20.33 14=19.98 15=19.05 18=18.3 19=18.95 20=18.98 21=18.8 22=18.95 25=18.6 26=18.35 27=18.15 28=18
1991-04 01=18 02=17.63 03=17.75 04=18 05=18.35 08=18.58 09=18.6 10=19.25 11=19.5 12=19.93 15=20.23 16=19.9 17=19.85 18=19.4 19=19.18 22=19.78 23=19.6 24=19.55 25=19.6 26=19.63 29=19.95 30=19.7
1991-05 01=19.7 02=19.7 03=19.55 06=19.8 07=19.85 08=19.8 09=20.08 10=19.53 13=19.25 14=18.95 15=18.8 16=18.75 17=18.75 20=18.9 21=19.03 22=18.58 23=18.78 24=18.83 28=19 29=18.75 30=18.73 31=19
1991-06 03=19 04=18.83 05=18.63 06=18.03 07=18.28 10=18 11=17.85 12=17.73 13=18 14=17.7 17=17.85 18=18 19=17.88 20=18.15 21=18.43 24=18.18 25=18.15 26=18.1 27=18.08 28=18.48
1991-07 01=18.53 02=18.55 03=18.5 04=18.48 05=18.7 08=18.98 09=19.03 10=19.23 11=19.2 12=19.78 15=19.6 16=19.83 17=20.13 18=20.28 19=20.28 22=20.08 23=19.58 24=19.33 26=19.73 29=19.58 30=19.48 31=19.65
1991-08 01=19.73 02=19.4 05=19.5 06=19.45 07=19.35 08=19.7 09=19.58 12=19.63 14=19.23 15=19.25 16=19.35 19=20.55 20=20.98 21=19.55 22=19.53 23=19.85 26=20.03 27=20.03 28=19.98 29=20.3 30=20.53
1991-09 02=20.65 03=20.55 05=20.1 06=20.13 09=19.85 10=19.93 11=20 12=20.25 13=20.35 16=20.53 17=20.3 18=20.53 19=20.43 20=20.55 23=20.83 24=20.75 25=20.65 26=21 27=21.48 30=21.43
1991-10 01=21.15 02=21.3 03=21.75 04=21.83 07=21.98 08=21.95 09=22.43 11=22.08 14=22.6 15=22.83 17=22.73 18=23 21=22.95 22=22.65 23=22.48 24=22.25 25=22.35 28=21.9 29=21.85 30=21.95 31=22
1991-11 01=22.53 04=22.73 05=22.53 06=22 07=21.85 08=21.8 11=21.45 12=21.2 13=21.5 14=21 15=21.63 18=21.35 19=21.08 20=20.48 21=20.73 22=20.15 25=19.78 26=19.78 27=19.65 28=19.98 29=20.08
1991-12 03=19.2 04=19.18 05=19.15 06=19.05 09=18.25 10=18.1 11=18.28 13=19.05 16=18.55 17=18.13 18=18.15 19=18.15 20=18.55 23=17.6 24=17.78 26=17.78 27=17.75 30=18 31=17.75
1992-01 02=18.45 03=18.5 06=18.75 07=18.4 08=17.3 09=17.18 10=17.23 13=18.08 14=18.23 15=18.38 16=18.68 17=18.48 20=18.45 21=17.85 22=17.83 23=18.1 24=18.33 27=18.55 28=18.43 29=18.15 30=18.1
1992-02 03=18.35 04=18.4 05=18.48 06=18.53 07=18.58 10=18.95 11=18.48 12=18.33 13=18.53 14=18.63 17=17.65 18=17.7 19=17.5 20=17.85 21=18 24=17.4 25=17.43 26=17.28 27=17.55 28=17.45
1992-03 02=17.35 03=17.05 04=17.28 05=17.43 06=17.3 09=17.35 10=17.35 11=17.2 12=17.35 13=17.73 16=17.73 17=17.88 18=17.65 19=17.65 20=17.75 23=17.58 24=17.65 25=17.7 26=17.98 27=17.85 31=19.09
1992-04 02=18.53 03=18.63 06=18.93 07=18.93 09=18.95 10=19.05 13=19.03 14=18.85 15=18.6 16=18.95 20=18.95 21=19 22=18.73 24=18.9 27=18.9 28=19.18 29=19.28 30=19.65
1992-05 01=19.83 04=19.88 05=19.98 06=19.68 07=19.65 08=19.63 12=19.8 13=19.95 14=19.75 15=19.7 18=19.7 19=19.3 20=19.28 22=19.58 27=20.8 28=20.73 29=20.7
1992-06 01=20.9 02=20.85 03=21.23 04=21.08 05=21.35 08=21.25 09=21.13 10=21.05 11=21.33 12=21.28 15=21.3 16=21.13 17=21.03 18=21.23 19=21.13 22=20.83 23=21.35 24=21.55 25=21.5 26=21.3 29=21.08 30=20.6
1992-07 01=20.25 02=20.53 03=20.65 06=20.45 07=19.8 08=19.7 09=19.78 10=20 13=19.83 14=19.98 15=19.85 16=20.23 17=20.2 20=19.95 21=20.03 23=20.48 24=20.6 27=20.58 28=20.78 29=20.68 30=20.48 31=20.38
1992-08 03=20.33 04=19.85 05=19.68 06=19.78 07=19.75 10=19.55 11=19.48 12=19.65 13=19.83 14=19.88 17=19.95 18=19.9 19=19.8 20=19.63 21=19.68 24=19.65 25=19.68 26=19.63 27=19.5 28=19.65 31=19.65
1992-09 01=19.88 02=20 03=19.95 04=20.03 07=20.13 08=20.3 10=20.3 11=20.35 14=20.68 15=20.5 16=20.43 17=20.35 18=20.3 21=20.15 22=20.33 23=20.53 24=20.43 28=20.28 29=20.18 30=20.18
1992-10 01=20.28 02=20.4 05=20.2 06=20.23 07=20.28 08=20.48 09=20.48 12=20.8 13=20.83 15=20.73 16=20.78 19=20.73 20=20.68 21=20.28 22=20.13 23=20.03 26=19.78 27=19.78 28=19.65 29=19.4 30=19.13
1992-11 02=19.25 03=19.35 04=19.03 05=19.2 06=19.13 09=19.1 10=19.53 11=19.4 12=19.18 13=19.05 16=19.2 17=19.15 18=19.1 19=19.48 20=19.48 23=19.15 24=19.18 25=19.28 26=18.93 27=19.08 30=19.25
1992-12 01=18.65 02=18.38 03=18.2 04=18.35 07=18.25 08=18.08 09=17.8 10=18.28 11=18.2 14=18.03 15=17.8 16=17.9 17=18.18 18=18.3 21=18.33 22=18.08 23=18.23 24=18.28 29=17.93 30=17.83 31=17.85
1993-01 04=17.73 05=17.48 06=17.53 08=17.23 11=17.28 12=16.85 13=16.85 14=17 15=17.28 18=17.25 19=16.98 20=16.7 21=16.88 22=17.08 25=17.58 26=17.93 27=17.88 28=18.15 29=18.48
1993-02 01=18.55 02=18.4 04=18.65 05=18.7 08=18.55 09=18.33 10=18.48 11=18.43 12=18.48 15=17.98 16=18.2 17=17.93 18=17.83 19=18.3 22=18.63 23=18.88 24=18.88 25=18.83 26=18.83
1993-03 01=19.03 02=18.83 03=18.93 04=19.35 05=19.6 08=19.28 09=19.23 10=19.08 11=18.7 12=18.83 15=18.88 16=18.55 17=18.6 18=18.7 19=18.58 22=18.18 23=18.23 24=18.53 25=18.6 26=18.55 29=18.65 30=18.45 31=18.7
1993-04 01=18.98 02=18.88 05=18.95 06=18.65 07=18.7 08=18.53 13=18.8 14=18.73 15=18.63 16=18.5 19=18.48 20=18.53 21=18.68 23=18.63 26=18.63 27=18.58 28=18.48 29=18.8 30=18.85
1993-05 04=18.9 05=18.85 06=19.13 07=18.98 10=18.98 11=18.83 12=18.9 13=18.7 14=18.4 17=18.28 18=18.18 19=18.13 20=18.1 21=18.05 24=18.15 25=18.15 26=18.08 27=18.43 28=18.43
1993-06 01=18.48 02=18.48 03=18.15 04=18.25 07=18 08=18.23 09=18.23 10=18.2 11=17.63 14=17.58 15=17.3 16=17.33 17=17.23 18=17.13 21=17.18 22=17.18 23=17.18 24=17.23 25=17.23 28=17.23 29=17.48 30=17.43
1993-07 01=16.98 02=16.63 05=16.88 06=17.13 07=16.9 08=16.55 09=16.53 13=16.95 14=16.5 15=16.48 16=16.6 19=16.58 20=16.58 21=16.73 23=16.85 29=17.08
1993-08 02=16.85 03=16.53 04=16.63 05=16.6 09=16.45 10=16.3 11=16.58 12=16.78 13=16.93 16=16.8 17=16.88 19=16.63 20=16.68 23=16.83 24=16.93 25=16.68 26=16.75 27=17.05
1993-09 01=16.55 02=16.5 03=16.33 06=16.23 07=15.85 08=15.65 09=15.73 10=15.43 13=15.43 14=15.58 15=15.35 16=15.43 17=15.55 20=16.03 22=15.88 23=15.88 27=16.1 30=17.23
1993-10 01=17.08 05=16.78 06=16.98 07=16.88 08=16.98 11=17.13 12=17.15 14=16.8 19=16.53 20=16.68 21=16.88 22=16.48 28=15.83 29=15.43
1993-11 01=15.83 04=15.78 05=15.73 09=15.33 10=15.23 12=15.08 16=15.33 17=15.55 18=15.4 19=15.25 23=15.25 25=14.35 26=14.28 29=14.05 30=14.23
1993-12 01=14.43 02=14.15 08=13.45 09=13.6 14=14.78 16=13.63 17=13.85 21=13.45 22=13.6 24=13.38 29=13.13 30=13.2 31=13.18
1994-01 05=14.1 10=14.15 11=14.1 12=13.9 13=13.75 14=14.1 17=14.4 18=14.1 20=14.1 21=14.23 24=14.35 25=14.63 27=14.78 28=14.65 31=14.83
1994-02 01=15.03 07=14.6 08=14.13 11=13.7 14=13.4 16=13.08 18=13 21=13.05 24=13.4 25=13.33 28=13.59
1994-03 01=13.45 02=13.5 03=13.55 08=13.15 09=13.3 11=13.7 14=14.03 15=14.28 17=14.25 18=14.05 21=14.55 22=14.8 23=14.5 29=13.38
1994-04 08=14.3 12=14.8 14=15.28 15=15.23 20=15.3 22=16.28 25=16.38 26=16.05 27=15.75
1994-05 04=15.95 05=15.85 06=16.25 17=15.83 18=15.98 23=16.63 24=16.63 25=16.33 31=16.18
1994-06 01=16.4 02=16.35 08=15.65 16=16.88 17=17.13 28=16.98 30=17.45
1994-07 05=17.13 06=16.9 08=17 13=18.25 14=18.33 15=18.15 26=17.43 27=17.83 29=18.48
1994-08 01=19.03 02=18.48 03=18.48 04=18.43 08=17.93 10=17.33 11=17.5 12=17.1 15=16.75 16=16.68 17=16.28 19=16.13 22=15.25 23=15.3 25=15.75 26=15.85
1994-09 01=16.03 08=16.05 12=15.83 14=15.4 15=15.25 16=15.3 19=15.45 20=15.78 22=15.9 23=16.3 26=16.1 27=16.1 30=16.73
1994-10 03=16.85 05=16.5 06=16.63 13=15.63 19=16.28 20=16.53 21=16.35 25=16.48 26=16.88 27=17.08 28=17.18
1994-11 01=17.4 03=17.75 04=18 07=17.78 08=17.38 09=17.55 11=17.38 14=17.25 15=16.98 16=16.8 17=16.53 18=16.45 23=16.88 25=17 29=17 30=16.95
1994-12 01=16.98 05=15.93 08=16.13 13=15.73 15=15.6 16=15.48 19=15.58 21=15.65
1995-01 03=15.88 12=16.48 17=16.78 19=17.08 20=17.23 26=16.73 30=16.68
1995-02 01=17.05 06=17.08 08=17.03 17=17.4 20=17.43 21=17.18 22=17.08 23=17.1 24=17.1 28=17.23
1995-03 03=16.68 10=16.5 13=16.3 24=17.65 27=17.83 28=17.85 29=18.05 30=17.98 31=17.98
1995-04 05=18.35 10=18.15 12=18.73 13=17.98 18=18.55 24=19.05 27=19.08 28=18.98
1995-05 01=19.38 03=18.33 04=18.68 08=18.78 09=18.12 15=18.43 16=18.53 18=18.23 19=18.43 26=17.8 31=17.58
1995-06 05=18.23 07=18.13 08=17.93 09=17.68 12=17.63 13=17.83 14=17.63 15=17.95 16=17.75 29=16.5
1995-07 06=16.15 07=16.1 10=15.88 13=15.98 14=15.8 17=15.73 18=15.68 24=15.38 26=16 27=15.98 31=15.78
1995-08 02=16.13 03=15.99 04=16.08 07=15.9 08=16 10=16.08 14=15.93 16=15.78 17=15.85 18=16.03 24=16.3 25=16.15 29=16.23 30=16.18 31=16.2
1995-09 01=16.25 04=16.62 05=16.68 08=16.93 14=17 15=17.18 18=17.23 19=17.23 20=17 22=16.4 25=16.18 27=16.28 29=16.58
1995-10 02=16.55 03=16.58 04=16.4 05=15.85 06=15.75 11=16.05 12=15.9 13=15.98 16=16.15 17=16.03 19=15.85 23=15.88 25=15.98
1995-11 03=16.88 06=16.78 10=16.83 17=17.03 20=16.8 21=16.6 22=16.9 24=16.93 27=17.2 29=17.3 30=17.13
1995-12 07=17.48 08=17.73 11=17.68 14=17.9 15=18.15 18=18.33 20=18.05 27=18.73 29=18.65
1996-01 02=18.95 04=19.13 05=19.5 08=19.68 09=19.05 10=18.48 11=17.85 12=17.58 17=17.43 18=17.88 23=17.38 26=16.7 30=16.53 31=16.63
1996-02 01=16.78 07=16.93 08=17.05 09=17.23 12=17.18 13=18.08 14=18.28 15=18.18 19=18.2 20=18.58 22=19.28 27=19 29=18.8
1996-03 05=18.75 06=19.18 07=19.03 11=18.93 12=19.3 13=19.58 14=19.4 18=20.5 19=20.35 20=20.38 21=20.35 25=21.3 26=21.68 28=20.25 29=20.33
1996-04 01=20.8 02=21.18 03=20.93 04=20.85 10=22.63 11=23.9 12=22.73 15=22.68 17=19.88 19=19.53 22=19.38 23=20.88 24=20.73 25=20.35 26=20.05 29=20.05 30=19.5
1996-05 02=19.45 03=19.38 07=20.08 08=19.85 09=19.35 10=19.23 14=19.63 15=19.5 16=18.63 17=18.05 20=18.63 21=18.7 22=19.4 23=19.53 24=19.73 28=19.53 29=18.95 30=18.1 31=18.1
1996-06 04=18.5 07=18.4 10=18.48 12=18.23 13=17.98 20=18.43 21=18.45 25=18.38 27=19.38
1996-07 02=19.43 04=19.77 05=19.99 08=19.62 11=20.01 12=19.93 15=20.2 16=20.3 17=19.75 18=19.95 19=19.45 24=19.36 26=18.92 29=18.99
1996-08 01=18.84 02=19.63 05=19.65 06=19.45 07=19.48 08=20.03 12=20.65 13=21.03 15=20.88 19=21.58 22=21.25 23=20.78 27=20.45 30=20.98
1996-09 02=22.23 03=21.9 04=22.2 06=22.43 09=22.25 10=22.68 11=23.3 12=23.35 16=22.6 17=21.7 18=22.38 19=22.08 20=21.78 24=22.78 25=23.05 26=23.35 27=22.9 30=24.15
1996-10 02=23.13 03=23.63 07=24.28 08=24.55 09=24.58 10=23.63 14=24.75 15=24.58 17=24.83 18=25.18 21=25.08 22=25.4 25=24.13 30=23.15
1996-11 01=22.3 04=22.1 05=21.85 06=21.85 11=22.7 12=22.38 13=22.88 15=23.28 18=22.75 20=23.4 21=22.9 22=23.86 25=23.22 26=22.78 27=23.07 28=23 29=23.17
1996-12 02=23.5 03=24.12 04=24.21 05=24.49 06=24.56 09=24.18 10=23.74 11=22.95 12=22.65 13=22.83 16=23.98 17=24.05 18=23.69 19=24.18 20=23.96 23=23.51 24=23.66 30=23.95 31=23.9
1997-01 02=24.45 03=24.19 06=24.76 07=24.76 08=24.78 09=24.83 15=23.31 16=23.31 17=22.87 20=22.86 21=22.98 22=22.93 23=22.93 24=22.8 27=22.56 28=22.62 29=23.01 30=23.43 31=23.28
1997-02 03=22.91 04=22.65 05=22.69 06=21.86 10=20.73 12=21.15 13=20.47 14=20.56 17=20.48 18=20.56 19=20.98 20=20.57 21=20.13 24=19.87 25=20.08 26=19.82 27=19.96 28=19.44
1997-03 03=19.1 04=19.4 10=19.21 11=18.57 12=18.98 13=19.3 14=19.44 17=18.98 18=19.54 20=19.62 21=19.39 24=18.93 25=18.77 26=18.91 27=18.53 28=18.53 31=18.53
1997-04 01=18.15 02=17.97 03=17.28 04=17.25 07=16.92 08=16.98 09=17.02 11=17.54 17=17 18=17.26 21=17.74 22=17.72 23=17.46 24=17.8 25=18.07 28=17.92 29=18.27 30=18.25
1997-05 01=18.24 05=17.72 06=17.82 07=17.84 08=18.32 09=18.62 12=19.42 14=19.1 16=19.77 19=19.92 20=19.75 21=19.7 22=20.03 23=20.15 27=19.33 28=18.88 30=18.99
1997-06 02=19.17 03=18.59 04=18.36 05=17.96 06=17.43 10=17.01 13=16.83 16=17.15 18=17.22 19=17.34 20=17.09 23=17.8 30=18.22
1997-07 02=18.83 03=18.18 07=18.28 09=18.25 11=18 14=17.79 15=18.19 16=18.27 17=18.83 18=18.21 21=18.23 22=18.47 23=18.71 24=18.66 25=18.77 28=18.76 29=18.74 30=19.02
1997-08 05=19.51 07=18.94 08=18.56 12=18.56 13=18.63 14=19 15=18.77 18=18.41 19=18.88 20=18.83 21=18.26 25=17.87 26=17.58 27=17.83 28=17.91 29=17.98
1997-09 02=18.22 03=18.12 04=17.92 05=18.15 08=18.03 11=18.21 15=18.05 16=18.4 18=18.14 19=18.32 23=18.57 24=18.52
1997-10 01=19.87 02=20.08 03=21.29 06=20.94 07=20.71 09=20.6 13=20.08 16=19.56 17=19.43 20=19.29 22=19.86 28=18.86 29=19 31=19.42
1997-11 03=19.48 04=19.1 05=18.93 06=18.97 07=19.24 10=19.14 12=19.26 14=20.24 17=19.54 20=18.82 24=19.01 25=19.14
1997-12 02=18.04 03=17.94 04=17.7 08=17.87 09=17.57 10=17.08 11=16.98 12=17.12 17=16.98 18=17.34 24=17.04 30=16.01
1998-01 02=15.77 05=15.29 07=15.33 08=15.47 09=15.33 12=15.07 13=15.08 14=14.81 15=14.75 16=14.89 19=15.38 21=14.67 22=14.35 23=14.26 26=14.79 27=15.74 28=15.64 29=16.28 30=15.59
1998-02 02=15.28 03=14.87 04=14.56 05=14.83 06=15.05 09=14.77 10=14.6 11=14.35 12=14.04 13=14.05 18=13.46 19=14.02 24=13.08 26=13.38 27=13.53
1998-03 02=13.37 03=13.18 04=13.09 05=13.18 06=12.85 09=12.24 10=12.36 11=12.41 12=12.3 13=12.25 16=11.74 17=11.05 18=12.21 19=12.41 20=12.35 23=14.53 24=14.02 25=14.41 26=15.18 27=14.92 31=13.87
1998-04 03=13.63 14=13.15 20=13.82 21=13.95 22=13.71 23=13.42 29=14.09
1998-05 11=14.41 12=14.75 13=14.15 15=14.33 19=14.87 20=14.58 21=14.29 22=14.33 29=14.03
1998-06 01=13.66 04=13.71 05=13.95 08=13.56 11=12.12 12=11.62 15=10.77 16=10.77 17=11.3 18=10.88 19=10.89 22=11.23 23=12.09 24=12.5 25=11.94 26=12.04 29=11.83 30=11.84
1998-07 02=11.95 03=11.79 06=11.7 07=11.66 08=11.71 10=11.61 14=11.83 15=11.79 16=12.65 17=12.38 20=12.11 21=12.01 22=12.21 23=12.23 24=12.05 27=12.53 28=12.74 30=12.55
1998-08 03=12.04 04=12.03 05=12.32 06=12.08 07=12.05 10=11.62 11=11.16 12=11.24 13=11.48 14=11.46 17=11.93 18=11.87 27=11.9 28=12.06
1998-09 02=12.05 03=12.54 04=12.96 07=12.51 08=12.53 10=12.82 11=12.66 14=12.47 16=12.65 17=12.97 18=13.92 21=14.31 22=14.36 23=14.67 24=14.84 25=14.55 28=14.41 29=14.38 30=14.71
1998-10 01=14.46 02=14.21 05=14.1 07=13.88 08=13.23 09=12.87 14=12.26 15=11.98 19=11.6 20=11.29 21=11.94 22=11.68 23=12.18 26=12.74 27=12.46 28=12.26 29=12.31
1998-11 02=12.43 03=11.93 04=11.88 05=11.73 10=11.18 12=11.56 13=11.46 17=10.62 18=10.25 19=10.45 20=10.4 24=10.58 25=10.51 26=10.41 27=10.77 30=9.91
1998-12 01=9.87 02=9.71 03=10.05 04=9.73 07=9.7 08=9.68 09=9.46 10=9.1 16=10.87 17=9.92 18=9.62 21=9.45 22=9.83 23=9.91 24=9.91 31=10.54
1999-01 04=10.94 05=10.3 06=10.67 11=12.07 13=10.9 14=11.1 18=10.81 19=11.19 20=10.85 22=11.23 25=11.21 27=11.03 28=11.14 29=11.34
1999-02 01=10.81 02=10.39 03=10.78 05=10.18 08=9.97 09=9.77 10=9.88 11=9.82 17=10.09 18=9.93 19=10.29 22=10.24 24=10.64 25=10.84 26=10.58
1999-03 01=10.52 03=10.81 05=11.02 09=11.25 15=12.17 16=12.11 17=12.95 18=13.35 22=13.37 23=13.64 24=13.37 25=13.5 26=13.97 29=14.34 31=15.02
1999-04 01=14.6 06=14.53 07=14.14 08=13.72 09=14.11 12=14.23 15=14.82 21=15.96 23=16.07 26=15.63 27=15.91 28=16.38 29=16.53 30=16.45
1999-05 04=16.98 05=16.85 06=16.44 11=15.23 13=15.21 18=14.43 21=14.49 24=14.83 25=14.71 26=15.18
1999-06 02=14.28 03=14.26 08=16.25 09=16.19 11=16.25 14=16.05 15=16.33 16=16.29 17=16 18=15.93 22=15.91 23=16.04 25=16.27 28=16.27 29=16.38 30=16.97
1999-07 07=18.36 08=18.74 09=18.9 12=18.94 13=19.49 14=19.48 15=18.9 19=19.75 20=19.33 22=19.01 23=19.69 26=19.73 27=19.46 28=19.65
1999-08 02=19.21 03=19.32 05=19.64 06=19.66 10=20.18 12=20.32 13=20.61 16=20.68 20=21.11 24=20.48 27=20.32
1999-09 07=21.71 08=21.96 09=22.51 10=22.36 13=22.98 14=23.18 15=23.25 16=23.06 21=22.68 22=22.49 23=23.41 24=23.66 27=23.6 28=23.24 29=23.46 30=22.98
1999-10 04=23.3 05=22.64 06=23.07 07=22.33 08=20.78 11=20.84 12=21.89 13=22.26 14=22.28 15=21.65 18=22.26 21=21.68 27=22.18 28=21.22 29=21.11
1999-11 01=21.32 04=22.64 05=22.8 08=23.62 09=24.44 10=25.42 11=24.96 12=25.39 16=24.88 17=24.98 18=25.02 19=25.14 22=25.86 23=25.66 24=25.77 25=25.94
1999-12 01=24.2 02=25.52 03=26.17 06=26.46 07=26.1 08=25.45 09=25.85 10=24.86 15=25.68 16=26.09 17=26.22 20=25.98 21=25.51 22=25.04 23=25.11 29=25.63 30=24.93
2000-01 04=23.95 05=23.72 06=23.55 07=23.35 10=22.77 11=23.93 12=24.62 13=24.9 17=25.99 18=26.31 19=26.17 20=26.26 21=27.18 25=27.24 26=27.18 27=26.91 28=26.59 31=27.08
2000-02 01=27.35 02=27.15 03=27.6 04=27.48 08=27.61 09=27.44 10=27.32 11=27.82 14=28.03 15=28.12 16=28.11 17=27.54 18=27.26 21=26.93 22=27.22 23=27.92 24=28.21 25=28.53 28=28.7 29=29.01
2000-03 01=29.78 03=29.83 06=30.08 07=31.93 08=31.41 09=29.11 10=28.97 13=29.25 14=28.83 15=28.03 16=27.97 17=27.87 20=25.59 21=24.93 22=25.77 23=25.32 24=25.74 27=25.16 31=23.98
2000-04 04=23.26 05=22.98 06=22.9 10=21.08 11=21.05 12=21.4 13=22.65 14=22.13 17=22.2 19=23.5 20=23.57 25=23.36 26=22.9 27=23.07 28=23.79
2000-05 02=24.73 03=25.13 05=24.93 08=26.03 09=26.69 10=26.59 15=28.26 16=28.78 17=28.4 22=28.45 23=28.12 24=28.97 25=29.62 30=29.89 31=29.64
2000-06 01=29.69 02=29.35 05=28.27 06=28.42 07=28.32 08=29.34 09=29 12=30.1 13=30.4 15=29.77 19=27.69 20=28.86 21=30.71 23=31.02 26=30.9 27=30.47 28=31.15 29=31.05 30=31.58
2000-07 03=32.15 04=30.73 05=30.35 06=30.67 07=30.62 10=30.58 11=29.83 12=30.27 13=31.15 14=30.82 17=28.44 18=28.46 19=28.33 20=27.85 21=26.68 24=26.84 26=25.92 31=25.3
2000-08 01=25.24 02=26.8 03=27.04 04=28.01 07=27.56 08=27.58 18=30.76 21=31.34 22=30.18 23=32.38 24=31.67 25=33.26 29=34.03 30=34.13
2000-09 01=35.09 04=36.02 05=35.72 06=36.7 07=37.43 08=36.27 11=36.87 13=31.08 14=31.35 15=33.68 18=34.55 19=33.48 21=32.18 22=31.59 25=30.01 26=29.94 28=28.91 29=28.42
2000-10 03=30.64 04=30.07 05=29.19 06=29.62 09=29.99 10=30.95 11=31.25 12=33.45 16=32.03 17=30.38 18=30.98 19=31.29 20=30.16 24=31.81 25=31.17 26=31.48 27=31.31 30=31.09 31=30.15
2000-11 01=31.62 02=30.81 03=30.81 07=31.59 10=32.26 14=33.05 15=33.82 16=34.16 17=33.09 20=34.23 21=33.33 22=33.11 23=33.29 24=33.35 27=33.47 28=32.59 30=32.53
2000-12 01=31.59 04=30.37 06=27.47 11=27.28 15=24.44 18=25.11 19=24.36 20=23.29 27=22.58 28=22.29
2001-01 02=23.43 03=23.44 04=24.57 05=24.77 08=24.75 09=24.13 12=25.63 18=24.74 23=27.02 24=27.04 25=26.94 26=27.04 29=26.95 30=26.32
2001-02 01=27.17 02=28.9 05=29.25 06=29.1 08=30.68 13=28 15=26.33 16=26.61 19=27.05 20=26.45 21=26.1 22=25.75 26=25.84 28=25.16
2001-03 01=24.76 06=25.59 08=26.37 16=23.84 19=23.19 20=23.63 21=23.21 22=23.45 23=23.94 26=24.01 27=24.41 28=24.5 29=23.77
2001-04 03=23.47 04=24.35 05=24.87 06=24.02 09=24.37 10=25.64 11=26.08 12=27.12 13=26.8 16=26.8 17=26.99 18=26.11 19=25.86 20=25.57 23=25.42 24=25.76 25=25.49 26=26.71 27=26.85 30=27.21
2001-05 01=27.31 02=26.82 03=27.46 04=27.59 07=27.71 08=27.45 09=27.46 10=28.27 11=27.97 14=27.77 15=27.88 16=28.19 17=28.57 18=29.3 21=29.8 22=29.72 23=29.51 24=28.85 25=28.69 29=29.11 30=28.92 31=28.55
2001-06 01=28.86 04=28.95 05=29.25 06=28.73 07=28.55 12=29.03 13=29.13 14=28.5 15=28.13 18=27.61 19=26.68 20=26.24 21=26.7 22=26.86 25=27.36 26=27.66 27=26.25 29=26.21
2001-07 03=25.56 04=25.97 05=25.69 06=26.55 09=25.59 10=24.69 11=24.44 12=23.62 13=24.02 16=23.58 18=23.1 19=23.35 20=23.43 23=24.44 24=24.37 25=24.9 26=24.94 27=24.82 30=24.46 31=24.35
2001-08 01=24.23 02=25.49 03=25.6 06=25.39 07=25.94 08=25.61 09=25.28 16=25.18 17=24.68 20=24.35 22=25.71 23=25.66 24=26.33 28=26.46 29=26.67 30=26.7
2001-09 03=26.52 05=26.27 06=26.61 10=27.59 13=28.2 19=25.44 21=25.17 24=20.63 25=20.13 26=20.67 27=21.47 28=21.87
2001-10 01=21.22 02=21.29 10=21.02 11=21.38 12=20.57 16=20.47 17=19.47 18=19.21 19=19.91 23=20.56 24=20.37 25=20.67 26=20.31 29=20.55 30=20.41 31=19.63
2001-11 01=19.39 02=18.63 05=18.78 06=18.64 07=18.86 08=19.54 09=20.72 12=19.48 13=20.47 14=18.78 15=16.51 16=16.86 19=16.55 21=18.44 23=19.4 28=18.81 30=18.92
2001-12 04=19.28 05=19.27 06=18.57 07=17.81 11=17.61 17=18.58 18=18.51 19=19.03 20=18.87 21=18.73 24=18.65 31=19.35
2002-01 02=20.13 03=20.47 04=21.2 07=21.08 08=21.03 09=20.21 10=19.71 11=20.08 14=18.89 15=18.86 21=18.32 22=18.7 23=18.89 24=18.91 25=19.04 28=19.74 29=19.26 31=19.07
2002-02 01=19.7 04=20.26 05=19.9 07=19.42 08=20.01 19=20.18 20=19.44 22=20.14 26=19.95 27=20.73 28=20.73
2002-03 01=21.83 04=21.59 06=22.11 07=23.1 08=22.32 11=23.14 12=22.7 13=23.6 14=23.76 15=23.9 18=23.8 19=24.51 20=24.78 21=24.25 22=24.83 25=24.75 26=24.6 27=25.13 28=25.34 29=25.34
2002-04 01=26.06 02=26.97 03=26.72 04=26.97 05=25.39 08=26.36 09=25.48 10=25.13 11=24.22 15=23.39 16=24.03 17=25.26 18=25.9 19=25.86 22=25.96 23=26.26 24=26.2 25=26.47 26=26.32 29=26.85 30=26.98
2002-05 01=26.67 02=25.73 07=25.53 08=26.09 09=26.09 10=26.89 13=26.3 14=27.12 15=27.17 16=25.71 21=24.99 22=24.32 23=24.01 24=23.76 27=23.52 28=24.71 29=24.18
2002-06 05=23.19 06=22.79 07=22.99 10=22.83 11=22.37 13=23.72 14=23.97 19=24.85 24=24.99 25=25.32 27=25.39 28=25.33
2002-07 01=25.65 02=25.64 03=25.59 04=25.51 08=25.08 09=24.9 10=25.82 11=25.83 16=25.94 18=26.72 19=26.37 22=25.7 24=25.43 26=25.1 29=25.2 30=25.95 31=26.28
2002-08 01=25.79 02=25.17 06=25.69 07=25.7 08=25.51 09=25.49 12=25.63 13=26.11 14=26.47 15=26.66 16=27.33 19=27.44 21=27.53 22=27.81 26=27.56 28=27.54 29=27.11
2002-09 02=27.45 03=26.58 04=27.31 05=27.54 10=28.92 11=28.68 12=27.76 13=28.53 17=27.76 18=28.41 19=28.45 20=28.61 23=29.36 25=29.11 26=28.93 27=29 30=29.11
2002-10 01=29.42 02=29.14 07=28.38 08=28.28 09=28.29 11=28.18 14=28.56 15=28.66 16=28.61 17=28.22 18=28.2 21=27.01 24=26.78 29=25.71 30=25.29 31=25.51
2002-11 01=25.78 04=25.21 07=24.36 15=23.33 18=23.41 19=24.05 20=24.05 25=24.85 28=25.7 29=25.74
2002-12 02=25.73 03=26.09 04=25.99 05=26.07 06=25.67 09=26.06 10=26.35 11=26.85 12=27.29 13=27.64 16=28.73 17=29.25 18=29.95 19=30.26 20=29.59 23=30.61 27=31.49 30=32.02
2003-01 02=30.32 03=31.43 06=31.43 07=30.78 08=29.3 09=30.26 10=30.07 13=30.46 14=31.36 15=31.73 16=32.29 17=31.57 20=32.23 21=31.72 22=32.07 23=31.4 24=31.62 27=31.02 28=30.73 29=31.26 30=31.42 31=31.57
2003-02 03=30.95 04=31.13 05=31.77 06=31.81 07=32.23 10=32.47 12=32.46 13=33.23 14=33.26 17=33.06 19=33.16 20=32.76 21=32.76 25=33.64 26=33.46 27=34.09
2003-03 03=33.4 04=34.37 05=33.92 06=34.39 07=34.47 10=34.94 11=34.06 12=34.16 13=33.98 14=31.48 17=30.35 18=28.55 19=28.4 20=28 21=25.59 24=26.54 25=27.28 26=25.98 27=27.29 28=27.66
2003-04 01=27.94 02=26.29 03=26.75 04=25.62 07=25.27 08=24.88 09=25.11 10=25.16 14=24.72 15=24.74 18=25.76 21=25.76 22=25.72 23=24.56 24=24.06 25=24.29 29=23.23
2003-05 01=23.79 02=23.73 05=23.59 06=23.91 09=25.55 12=25.69 14=25.98 15=26.77 16=27.18 19=27.23 20=26.69 21=27.58 22=27.32 23=27.14 26=26.78 27=26.55 28=26.48 29=26.39 30=26.58
2003-06 02=27.56 03=27.99 04=27.49 10=28.44 11=28.97 12=28.48 13=27.39 17=27.14 18=26.43 19=26.21 20=27.13 24=26.96 25=27.34 26=27.06 30=28.88
2003-07 01=28.33 02=28.2 03=28.63 07=27.23 09=28.21 16=28.51 17=28.59 18=29.2 23=27.67 24=27.73 25=28.3 28=27.71 29=28.27 30=28.31 31=28.68
2003-08 01=29.63 04=29.91 05=30.37 06=30.01 07=30.06 08=30.59 11=30.05 13=29.66 14=28.96 15=29.18 18=29.88 19=29.18 20=29.28 21=29.95 22=30.22 25=29.98 26=30.08 27=30.05 28=30.1 29=30.38
2003-09 01=29.64 02=28.08 03=27.89 04=27.49 05=27.72 08=28.47 09=27.64 10=27.76 11=27.48 12=26.52 15=26.38 17=25.76 18=25.56 19=25.51 24=26.81 25=27.04 30=28.09
2003-10 01=27.98 02=28.9 07=29.35 08=28.96 09=30.21 10=31.13 13=31 14=31.45 15=31.23 16=31.05 17=30.27 21=29.61 22=29.25 23=29.63 24=30.01 27=29.38 28=28.99 29=28.56 30=27.47 31=27.88
2003-11 03=27.78 05=27.9 06=28.52 07=28.73 10=28.82 11=28.88 12=28.58 13=29.01 14=29.78 17=28.98 18=29.26 19=30.13 24=27.99 26=28.23 27=28.9 28=28.95
2003-12 01=28.17 02=29.1 03=29.26 04=29.25 05=28.87 09=30.27 10=30.02 11=29.79 12=30.24 15=30.89 16=30.64 17=31.01 18=30.79 19=31.03 22=28.78 23=28.3 29=29.17 30=30.1 31=30.3
2004-01 06=31.2 07=30.99 13=32.55 14=31.84 15=31.43 16=31.26 19=31.67 20=32.26 21=31.95 22=31.42 23=32.08 26=31.15 27=31.05 28=30.77 29=29.47
2004-02 04=29.63 05=29.02 06=29.26 11=30.33 16=31.08 17=31.43 18=31.57 19=31.63 23=31.89 24=31.6 25=32.46 27=32.94
2004-03 01=33.34 02=34.15 03=33.32 04=33.45 05=34.4 09=33.72 10=32.83 11=33.22 12=32.76 15=34.39 16=34.72 17=34.95 19=34.33 22=33.57 23=34.4 24=34.14 25=33.32 26=32.51 29=32.04 30=33.04 31=32.29
2004-04 01=32.59 02=31.19 05=31.17 06=31.48 07=33.07 08=33.98 09=34.03 12=34.51 14=33.54 15=33.72 16=33.85 19=34.71 21=33.23 23=33.78 26=34.18 27=34.11 30=35.23
2004-05 03=34.97 04=36.07 05=36.58 06=37.05 07=37.25 10=35.83 11=36.97 13=38.3 14=39.04 17=38.88 18=38.43 19=38.35 20=38.89 21=37.6 24=39.22 25=38.46 27=37.03 28=37 31=37
2004-06 01=39.05 02=37.99 03=36.26 04=35.97 07=35.57 08=35.47 09=34.69 10=35.75 11=35.23 14=35.22 16=34.56 17=35.58 18=35.43 21=34.82 22=34.95 23=34.81 24=34.71 25=34.25 28=33.24 29=32.61 30=33.22
2004-07 01=35.58 02=35.36 05=35.73 06=36.47 07=35.62 08=37.13 09=37.58 12=37.73 13=36.68 14=37.51 15=38.41 16=38.49 19=39.07 20=38.96 21=38.48 22=39.16 23=39.59 26=39.75 27=40.09 28=41.08 29=40.93 30=41.47
2004-08 02=41.35 03=41.82 04=41.75 05=42.49 06=42.63 09=43.21 10=42.5 11=42.45 13=44.13 16=44.35 17=44.05 18=44.12 19=44.84 20=45.46 23=44.39 24=42.99 25=42.39 26=40.65 27=40.72 31=39.8
2004-09 02=42.39 03=41.07 07=40.19 09=41.45 10=41.03 13=40.63 14=41.34 16=40.68 17=43.08 20=43.6 21=44.56 22=45.66 23=46.53 24=46.13 27=46.87 28=47.52 29=46.54 30=47.76
2004-10 01=46.86 04=46.99 05=47.1 06=47.95 07=48.98 08=49.41 11=50.75 12=51.28 13=50.42 14=51.31 15=51.02 18=49.16 19=49.21 20=50.78 21=51.06 22=52.28 25=51.68 26=52.04 27=49.99 28=48.88 29=48.16
2004-11 01=46.84 02=46.25 03=46.14 04=45.32 05=44.37 08=44.78 09=43.27 10=42.57 11=42.22 12=41.33 15=39.32 16=40.48 17=40.27 18=40.8 19=42.29 22=42.26 23=43.03 24=42.62 25=43.12 26=42.87 29=44.05 30=44.23
2004-12 01=41.19 02=38.49 03=38.57 06=38.43 07=37.11 08=36.9 09=38.33 10=37.24 13=36.77 14=37.03 15=41.53 16=41.49 17=43.06 20=42.67 21=42.76 22=40.44 23=40.29 24=39.6 27=39.6 28=40.24 30=39.8 31=40.38
2005-01 04=40.75 05=41 06=43.25 07=43.28 10=44.71 11=43.45 12=43.75 13=45.76 17=45.1 18=45.18 19=45.16 20=44.06 24=45.74 25=46.14 26=45.94 27=46.51 28=44.75 31=44.51
2005-02 01=45.12 02=44.17 03=43.13 04=43.26 07=42.7 08=42.79 10=44.04 11=44.41 14=44.51 15=44.91 16=45.42 17=45.42 18=45.86 21=46.09 22=47.6 23=48.16 24=49.24 25=50.05 28=50.13
2005-03 02=51.05 03=52.89 04=52.1 07=51.87 08=53.29 17=56.03 18=55.97 21=55.79 22=55.39 23=51.52 24=52.35 31=53.22
2005-04 04=55.92 05=54.53 06=54.08 07=52.57 08=51.83 11=51.21 12=51.53 18=48.58 20=51.53 22=53.51 25=53.1 27=51.29 28=50.74
2005-05 05=49.81 06=49.7 09=49.71 10=50.61 11=48.91 12=47.4 13=46.85 16=46.42 17=47.31 18=47.35 20=46.91 23=47.28 24=47.29 25=49.24 26=49.71 27=49.42 30=49.33 31=49.3
2005-06 01=50.46 02=51.3 03=51.9 06=52.61 07=51.62 08=51.92 09=51.36 10=51.98 13=52 14=53.52 17=56.92 20=57.1 21=57.36 22=56.06 23=57.03 24=57.21 27=58.5 28=57.75 29=55.42 30=55.36
2005-07 01=56.41 04=57.13 05=57.86 06=58.38 07=57.55 08=59 11=56.1 13=58.33 14=56.79 15=56.98 18=56.25 19=56.75 20=56.39 21=55.59 22=56.98 25=57.51 26=58.58 27=58.34 28=58.28 29=59.77
2005-08 01=60.56 02=60.13 03=60.04 04=60.62 05=60.73 08=62.56 09=62.79 10=63.77 11=65.9 12=67.26 15=66.68 16=65.1 17=63.41 18=61.75 19=64.21 22=65.87 23=65.16 24=65.25 25=65.88 26=66.23 29=64.77 30=66.15 31=66.8
2005-09 01=66.79 02=65.95 05=64.16 06=64.16 07=63.6 08=61.66 09=62.62 12=60.69 13=61.31 14=61.7 15=61.9 19=64.04 20=62.98 21=64.31 22=64.64 26=61.73 27=62.56 28=62.81 29=62.02 30=61.7
2005-10 03=61.64 04=59.17 05=59.33 06=57.2 07=57.29 10=57.01 11=58.1 12=59.91 13=59.48 14=58.45 17=59.81 19=58.13 20=57.04 21=56.94 24=57.64 25=58.72 26=58.56 27=58.1 28=59.47 31=58.47
2005-11 01=56.69 02=58.53 03=59.55 04=60.48 07=58.19 09=57.71 10=55.85 11=54.3 14=54.1 15=54.45 16=53.68 18=52.84 21=53.36 22=54.21 23=53.73 24=53.41 25=53.15 28=52.91 29=53.24 30=53.25
2005-12 01=53.65 02=54.91 05=56.05 06=55.68 07=55.17 08=56.26 09=57.18 12=57.23 13=59.16 14=59.59 15=59.67 16=58.11 19=56.09 20=56.08 21=56.05 22=57.3 23=56.28 26=56.54 28=56.91 29=57.72 30=58.34
2006-01 03=61.51 04=61.25 05=61.68 06=62.43 09=62.51 10=62.32 16=62.34 17=63.22 18=63.6 19=63.64 20=64.92 23=64.56 24=63.82 25=62.61 26=62.93 27=64.95 30=65.14 31=63.19
2006-02 01=65.64 02=63.49 06=63.32 07=61.64 08=60.82 09=60.7 10=59.66 13=59.16 14=58.27 15=57.67 16=56.78 17=58.34 20=60.05 21=59.35 22=58.71 23=58.71 24=60.13 27=59.44 28=59.78
2006-03 01=61.12 07=59.79 08=58.42 10=59.04 13=60.99 22=61.23 24=62.78 27=62.59 30=65.95
2006-04 03=67.28 06=67.58 12=69.54 13=69.39 18=70.97 19=72.69 20=72.57 21=73.94 24=73.96 25=72.86 26=73.46 27=71.79 28=72.15
2006-05 01=73.37 02=74.45 03=73.73 04=71.84 05=71.22 08=68.26 10=69.83 15=68.69 16=68.66 17=67.52 18=67.39 19=66.93 22=66.52 23=68.97 24=68.45 25=68.51 26=69.88 29=69.16 30=69.82 31=67.57
2006-06 01=68.77 02=68.42 05=69.13 06=68.25 07=67.17 08=65.76 09=69.13 12=68.62 13=65.67 14=65.52 15=66.04 16=65.01 19=66.4 20=67.57 21=68.17 22=69.6 23=69.91 26=69.85 27=71.26 28=71.76 29=73.02 30=73.2
2006-07 03=73.94 04=73.17 05=72.88 06=73.12 07=74.14 10=72.39 11=73.14 12=73.04 13=75.23 14=76.13 17=75.12 18=75.32 19=71.62 20=72.56 21=72.96 24=72.09 25=72.49 26=73.76 27=75.36 28=73.95 31=74.75
2006-08 01=76.39 02=77.63 03=76.28 04=76.53 07=77.82 08=77.93 09=78.26 10=75.69 11=75.19 14=73.78 15=73.57 16=72.67 17=70.42 18=71.3 21=72.42 22=72.06 23=71.12 24=71.4 25=72.58 28=69.44 29=67.01 30=67.15 31=67.66
2006-09 01=70.49 04=68.62 05=65.94 06=65.41 07=64.52 08=64.3 11=62.41 12=62.23 13=61.28 14=60.75 15=60.23 18=61.47 19=62.52 20=59.09 21=59.27 22=58.81 25=57.89 26=58.53 27=57.6 28=60.68 29=59.09
2006-10 02=58.8 03=56.28 04=55.82 05=57.93 06=56.9 09=59.25 10=57.8 11=57.75 12=57.87 13=58.97 16=58.22 17=60.13 18=58.51 19=57.74 20=57.94 23=56.56 24=56.56 25=58.79 26=58.76 27=57.99 30=57.08 31=56.13
2006-11 01=56.37 02=56.26 03=56.55 06=57.02 07=56.99 08=57.18 09=59.72 10=59.18 13=56.88 14=57.9 15=57.97 16=59.5 17=57.01 20=57.38 21=59.53 22=58.66 23=59.7 24=60.72 27=60.52 28=61.22 29=62.13 30=64.36
2006-12 01=64.74 04=63.97 05=63.65 06=63.7 07=63.17 08=63.67 11=62.59 12=62.58 13=61.89 14=62.85 15=62.91 18=62.81 19=62.19 20=63.13 21=62.13 22=61.92 27=60.7 28=59.41 29=58.96
2007-01 02=58.49 03=56.63 04=54.58 05=52.82 08=52.82 09=52.38 10=52.11 11=51.68 12=49.95 16=51.28 17=51.19 18=50.83 19=52.29 22=54.34 23=53.93 24=55.11 25=55.67 26=55.29 29=54.71 30=54.69 31=56.52
2007-02 01=56.74 02=56.93 05=58.67 08=57.24 09=57.21 12=55.52 13=56.12 14=55.05 15=54.25 16=56.78 20=55.91 21=57.74 22=58.62 23=60.38 26=60.34 27=60.28 28=59.39
2007-03 01=61.18 02=61.92 06=59.68 07=61.13 08=60.9 09=60.25 12=60.59 13=61.52 14=60.89 15=60.4 16=60.93 19=60.49 20=60.11 21=60.18 22=61.57 23=63.1 26=64.43 27=64.25 28=66.15 29=67.19 30=68.47
2007-04 02=68.94 03=68 04=68.09 05=69.15 10=67.64 11=68.6 12=67.79 13=68.78 16=67.1 17=66.34 18=65.09 19=66.17 20=66.34 23=66.8 24=67.94 25=67.44 26=67.51 27=67.28 30=67.23
2007-05 01=67.4 02=65.57 03=64.85 04=65.14 07=62.7 08=63.55 09=63.5 10=64.63 11=65.18 14=65.86 15=66.74 16=66.83 17=69.08 18=69.26 21=69.51 22=70.05 23=71.01 24=71.96 25=70.72 29=69.31 30=67.64 31=68.18
2007-06 01=68.65 04=70.9 05=71.36 06=71.5 07=72.36 08=70.04 11=68.85 12=68.56 13=69.24 14=71.18 15=71.63 18=72.33 19=72.17 20=70.55 21=71.81 22=72.04 25=71.36 26=71.41 27=71.84 28=71.96 29=72.22
2007-07 02=72.9 03=74.26 05=75.4 06=76.58 09=77.1 10=77.88 11=77.44 12=78.24 13=78.12 16=78.17 17=77.59 18=78 19=78.37 20=79.09 23=78.36 24=75.88 25=75.21 26=77.28 27=76.58 30=76.07 31=77.01
2007-08 01=77.11 02=76.14 03=75.36 06=72.69 07=70.42 08=70.73 09=70.08 10=69.57 13=71.3 14=69.29 15=71.3 16=68.77 17=69.8 20=68.37 21=67.88 22=67.73 23=68.73 24=69.49 27=68.85 28=69.66 29=70.48 30=71.46 31=72.29
2007-09 04=74.22 05=74.72 06=76.21 07=75.08 10=74.97 11=76.23 12=77.15 13=77.84 14=78.27 17=77.99 18=77 19=78.47 20=78.48 21=78.91 24=77.87 25=76.82 26=76.21 27=78.88 28=80.97
2007-10 01=78.33 02=76.87 03=77.8 04=77.84 05=79.05 08=76.94 09=77.82 10=77.85 11=80.83 12=80.82 15=82.5 16=84.43 17=85.24 18=85.03 19=84.25 22=82.72 23=82.31 24=83.47 25=85.4 26=84.71 29=89.87 30=89.87 31=89.87
2007-11 01=90.36 02=92.11 05=92.16 06=93.99 07=94.85 08=94.4 09=92.32 12=91.56 13=89.09 14=90.73 15=90.32 16=91.99 19=91.59 20=94.13 21=94.97 23=95.33 26=94.88 27=93.23 28=91.64 29=92.34 30=88.71
2007-12 03=87.85 04=89.97 05=90.7 06=88.46 07=88.46 10=87.33 11=87.77 12=91.69 13=92.57 14=91.86 17=90.32 18=90.71 19=90.98 20=91.06 21=91.03 24=91.59 27=95.66 28=95.92 31=93.68
2008-01 02=97.01 03=98.45 04=96.87 07=94.19 08=96.37 09=96.76 10=92.8 11=91.86 14=92.58 15=90.87 16=88.1 17=88.96 18=89.66 22=88.11 23=87.06 24=87.69 25=90.96 28=90.91 29=92.49 30=92.46 31=91.58
2008-02 01=91.41 04=91.09 05=89.6 06=88.73 07=88.55 08=91.45 11=93.93 12=94.28 13=93.82 14=95.92 15=96.96 19=97.03 20=97.88 21=97.52 22=96.07 25=97.43 26=99.05 27=98.28 28=99.83 29=100.9
2008-03 03=101.83 04=98.6 05=100.95 06=103.47 07=104.66 10=105.33 11=106.78 12=107.99 13=109.18 14=109.16 17=104.41 18=105.35 19=102.65 20=99.78 24=100.93 25=99.91 26=102.83 27=103.89 28=102.68 31=102.33
2008-04 01=98.69 02=98.85 03=102.31 04=102.21 07=105.98 08=105.05 09=107.46 10=107.37 11=107.15 14=108.32 15=110.84 16=110.95 17=111.34 18=110.67 21=111.35 22=113.54 23=115.34 24=114.85 25=116.62 28=115.7 29=113.86 30=111.12
2008-05 01=107.3 02=111.92 05=115.68 06=119.88 07=120.27 08=119.85 09=123.54 12=122.89 13=123.11 14=121.18 15=122.76 16=122.98 19=122.19 20=124.12 21=127.28 22=129.04 23=129.72 27=128.92 28=128.93 29=129.33 30=127.85
2008-06 02=128.5 03=126.28 04=121.72 05=122.36 06=132.81 09=134.43 10=135.24 11=134.52 12=132.11 13=134.29 16=133.9 17=131.27 18=129.12 19=131.84 20=134.28 23=134.54 24=135.37 25=131.59 26=136.82 27=139.38 30=138.4
2008-07 01=140.67 02=141.24 03=143.95 07=139.62 08=134.15 09=133.91 10=135.81 11=143.68 14=142.43 15=136.02 16=133.31 17=134.16 18=129.34 21=129.34 22=127.18 23=126.86 24=125.43 25=124.7 28=125.67 29=125.77 30=122.46 31=124.1
2008-08 01=124.16 04=121.87 05=116.5 06=114.47 07=116.94 08=113.03 11=110.54 12=108.98 13=110.68 14=111.82 15=108.8 18=109.33 19=109.02 20=108.72 21=117.24 22=113.99 25=109.74 26=112.2 27=113.05 28=113.54 29=113.49
2008-09 02=104.94 03=103.88 04=103.41 05=102.51 08=101.08 09=98.94 10=96 11=96.01 12=94.37 15=90.45 16=85.85 17=86.09 18=90.89 19=93.46 22=100.43 23=100.72 24=102.09 25=100.45 26=100.88 29=95.96 30=93.52
2008-10 01=92.19 02=88.88 03=88.95 06=84.71 07=83.17 08=80.77 09=81.65 10=74.58 13=74.37 14=74.98 15=66.86 16=64.14 17=66.05 20=67.45 21=65.99 22=62.95 23=65.06 24=60.57 27=59.34 28=58.87 29=64 30=60.86 31=60
2008-11 03=60.32 04=62.78 05=61.09 06=56.14 07=56.84 10=57.08 11=54.76 12=52.47 13=51.32 14=50.7 17=50.82 18=49.1 19=48.35 20=45.79 21=44.91 24=49.51 25=47.51 26=49.39 28=47.72
2008-12 01=47.58 02=45.64 03=44.39 04=43.83 05=37.04 08=40.02 09=39.77 10=39.34 11=43.54 12=42.38 15=45.02 16=42 17=41.84 18=40.19 19=39.52 22=38.08 23=35.27 24=34.45 26=33.73 29=34.16 30=35.22 31=35.82
2009-01 02=42.94 05=45.84 06=48.89 07=46.23 08=42.94 09=42.34 12=40.86 13=43.05 14=42.27 15=42.32 16=43.42 20=41.22 21=39.9 22=42.42 23=43.13 26=48 27=42.86 28=42.86 29=43.13 30=44.17
2009-02 02=42.96 03=43.15 04=43.68 05=43.92 06=44.49 09=47.23 10=45.88 11=44.24 12=47.23 13=43.36 17=39.69 18=39.41 19=42.36 20=42.19 23=41.27 24=40.18 25=42.37 26=45.15 27=44.41
2009-03 02=42.6 03=42.72 04=46.07 05=44.45 06=43.48 09=44.55 10=44.99 11=43.2 12=42.19 13=44.97 16=44.12 17=45.53 18=45.22 19=48.03 20=49.27 23=51.84 24=51.32 25=51.46 26=51.89 27=50.81 30=49.05 31=46.13
2009-04 01=45.92 02=50.89 03=50.48 06=50.91 07=50.62 08=52.06 09=52.33 13=50.73 14=52.06 15=51.31 16=51.83 17=52.02 20=49.06 21=48.69 22=48.5 23=48.29 24=50.29 27=48.67 28=48.64 29=50.22 30=50.3
2009-05 01=51.75 04=53.26 05=53.16 06=55.07 07=56.63 08=56.02 11=55.99 12=56.52 13=56.84 14=56.25 15=56.33 18=56.51 19=57.12 20=59.1 21=58.02 22=58.7 26=59.05 27=61.28 28=63.47 29=64.98
2009-06 01=66.6 02=67.67 03=66.15 04=67.68 05=67.77 08=67.61 09=68.94 10=70.52 11=71.71 12=70.62 15=68.49 16=70.52 17=68.95 18=69.96 19=70.48 22=66.13 23=66.36 24=68.47 25=68.82 26=68.1 29=69.75 30=68.11
2009-07 01=68.52 02=65.74 06=63.12 07=61.54 08=59.71 09=59.17 10=58.43 13=58.25 14=60.48 15=61.25 16=62.02 17=63.54 20=64.64 21=65.93 22=65.36 23=68.06 24=68.82 27=69.78 28=68.53 29=65.79 30=68.82 31=70.08
2009-08 03=72.9 04=73.82 05=74.39 06=74.61 07=74.21 10=73.79 11=71.58 12=74.03 13=73.76 14=71.33 17=68.65 18=68.66 19=72.81 20=73.75 21=73.71 24=74.34 25=73.1 26=70.74 27=70.68 28=72.8 31=69.02
2009-09 01=68.78 02=67.6 03=66.78 04=65.84 08=69.2 09=69.76 10=68.96 11=68.76 14=66.91 15=66.53 16=68.51 17=71.56 18=70.72 21=68.11 22=69.65 23=67.43 24=64.99 25=64.6 28=65.43 29=64.63 30=65.82
2009-10 01=67.12 02=66.5 05=65.26 06=68.51 07=67.65 08=68.47 09=69.45 12=70.75 13=70.81 14=72.16 15=73.14 16=74.58 19=75.86 20=76.51 21=77.74 22=78.36 23=77.72 26=76.45 27=76.69 28=75.11 29=77.18 30=74.91
2009-11 02=75.56 03=75.68 04=78.21 05=78.02 06=75.51 09=77.18 10=77.07 11=76.99 12=75.18 13=74.81 16=77.14 17=77.36 18=78.64 19=76.45 20=75.61 23=78.14 24=75.35 25=76.57 27=76 30=77.77
2009-12 01=78.68 02=76.96 03=77.76 04=77.74 07=76.18 08=74.93 09=73.63 10=70.91 11=70.07 14=71.19 15=71.33 16=73.34 17=71.28 18=71.87 21=72.74 22=71.64 23=73.87 24=75.15 28=76.59 29=76.65 30=77.62 31=77.91
2010-01 04=79.05 05=79.27 06=80.14 07=80.57 08=80.06 11=80.14 12=79.38 13=77.57 14=77.61 15=76.85 19=75.18 20=75.09 21=74.13 22=72.73 25=72.18 26=72.63 27=72.75 28=70.65 29=71.2
2010-02 01=71.58 02=73.94 03=75.77 04=71.3 05=70.11 08=69.62 09=70.4 10=70.4 11=72.35 12=71.49 16=74.82 17=74.89 18=76.61 19=76.88 22=76.95 23=76.44 24=77 25=74.38 26=76.36
2010-03 01=76.07 02=77.5 03=78.66 04=77.88 05=79.2 08=78.94 09=78.77 10=80.29 11=79.44 12=79.38 15=77.08 16=79.45 17=80.28 18=80.09 19=78.37 22=78.09 23=79.17 24=78.03 25=78.64 26=77.98 29=79.89 30=79.46 31=80.37
2010-04 01=82.63 05=84.48 06=85.05 07=84.49 08=82.63 09=82.77 12=85.21 13=83.44 14=85.81 15=86.9 16=84.81 19=83.09 20=84.73 21=84.55 22=84.58 23=86.09 26=86.72 27=85.59 28=84.59 29=86.82 30=86.19
2010-05 03=88.09 04=85.39 05=82.31 06=80.21 07=76.48 10=78.08 11=79 12=78.7 13=79.41 14=76.43 17=73.87 18=75.12 19=71.86 20=69.56 21=70.45 24=69.62 25=67.18 26=70.59 27=73.56 28=73
2010-06 01=73.08 02=72.78 03=73.12 04=71.84 07=71.09 08=71.43 09=73.68 10=74.33 11=73.28 14=75.11 15=75.29 16=76.12 17=77.52 18=77.05 21=78.53 22=78.08 23=75.22 24=75.17 25=76.21 28=76.66 29=74.21 30=74.94
2010-07 01=71.73 02=71.75 06=73.08 07=72.97 08=74.56 09=75.2 12=74.35 13=76.45 14=76.63 15=75.52 16=75.55 19=76.29 20=76.31 21=75.75 22=77.59 23=77.27 26=77.9 27=75.52 28=76.66 29=78.6 30=77.5
2010-08 02=81.93 03=83.6 04=83.76 05=82.9 06=81.28 09=81.54 10=79.89 11=77.83 12=76.63 13=75.14 16=74.56 17=76.74 18=75.1 19=74.84 20=73.48 23=73.08 24=70.61 25=70.74 26=74.5 27=75.16 30=76.05 31=75.51
2010-09 01=75.53 02=74.93 03=75.03 07=75.78 08=77.48 09=77.87 10=77.54 13=78.52 14=78.89 15=78.46 16=78.89 17=77.43 20=79.42 21=78.76 22=77.29 23=77.69 24=78.73 27=77.71 28=79.14 29=78.79 30=80.77
2010-10 01=82.69 04=83.42 05=83.35 06=85.01 07=83.67 08=83.88 11=83.08 12=82.99 13=84.01 14=83.55 15=81.94 18=82.3 19=81.12 20=81.68 21=81.28 22=80.75 25=81.91 26=82.62 27=81.27 28=82.97 29=82.47
2010-11 01=84.06 02=84.71 03=85.33 04=86.83 05=87.05 08=87.15 09=87.93 10=87.92 11=88.08 12=86.07 15=85.49 16=83.98 17=83.36 18=83.7 19=83.17 22=82.34 23=82.37 24=84.53 26=84.78 29=85.9 30=86.02
2010-12 01=88.56 02=89.37 03=90.65 06=91.25 07=90.78 08=89.74 09=89.93 10=89.54 13=90.4 14=90.63 15=91.33 16=91.09 17=91.11 20=91.31 21=93.11 22=93.55 23=93.63 27=93.08 28=93.52 29=93.52 30=92.5 31=93.23
2011-01 03=95.82 04=93.52 05=95.07 06=94.95 07=94.25 10=95.05 11=96.8 12=97.86 13=97.86 14=97.86 18=97.83 19=98.42 20=96.27 21=96.84 24=96.76 25=96.76 26=96.04 27=96.48 28=97.06 31=98.97
2011-02 01=100.4 02=101.3 03=101.69 04=99.43 07=99.44 08=99.25 09=100.16 10=100.74 11=99.93 14=103.12 15=102.48 16=102.78 17=103.45 18=102.2 22=106.82 23=109.77 24=113.91 25=111.47 28=112.27
2011-03 01=113.34 02=116.89 03=114.42 04=115.71 07=116.58 08=112.32 09=115.19 10=114.07 11=114.07 14=112.95 15=111.11 16=110.96 17=114.18 18=114.13 21=114.92 22=115.63 23=115.65 24=115.41 25=115.45 28=115.95 29=115.58 30=115.35 31=116.94
2011-04 01=118.63 04=120.07 05=122.87 06=123.01 07=122.9 08=126.3 11=126.46 12=121.33 13=122.7 14=122.74 15=124.63 18=121.69 19=121.35 20=124.26 21=123.64 26=124.55 27=124.94 28=126.59
2011-05 02=126.64 03=124.01 04=121.55 05=111.93 06=113.69 09=113.21 10=117.82 11=115.66 12=112.87 13=113.08 16=113.72 17=109.39 18=112.54 19=113.2 20=111.25 23=110.13 24=112.52 25=114.47 26=115.06 27=114.85 31=117.18
2011-06 01=116.15 02=114.3 03=115.09 06=115.4 07=116.14 08=118.43 09=119.95 10=118.71 13=120.49 14=120.35 15=114.67 16=114.69 17=113.74 20=112.21 21=112.02 22=113.59 23=108.27 24=104.79 27=104.57 28=107.57 29=111.49 30=111.71
2011-07 01=109.82 05=113.21 06=113.55 07=117.4 08=117.4 11=117.35 12=117.36 13=118.46 14=117.38 15=118.06 18=117.05 19=118.18 20=118.52 21=118.25 22=118.99 25=118.27 26=118.14 27=117.99 28=118.16 29=115.93
2011-08 01=116.37 02=116.02 03=113.74 04=110.22 05=106.92 08=103.06 09=103.63 10=103.84 11=107.82 12=108.17 15=108.89 16=109.69 17=111.37 18=108.36 19=109.37 22=108.83 23=110.35 24=111.91 25=111.91 26=112.29 30=115.59 31=116.48
2011-09 01=116.43 02=115.92 06=113.29 07=117.5 08=117.99 09=115.1 12=114.75 13=114.08 14=113.1 15=116.71 16=116.26 19=112.89 20=114.39 21=114.26 22=109.21 23=109.17 26=107.9 27=109.54 28=108.52 29=107.08 30=105.42
2011-10 03=103.61 04=101.84 05=103.77 06=104.38 07=106.56 10=109.49 11=109.22 12=112.44 13=112.45 14=114.33 17=112.92 18=112.08 19=111.76 20=109 21=111.6 24=111.67 25=112.11 26=110.43 27=112.45 28=110.01 31=108.43
2011-11 01=106.97 02=110.82 03=110.76 04=112.22 07=114.75 08=115.61 09=115.29 10=113.32 11=114.43 14=112.57 15=111.9 16=111.91 17=109.25 18=107.82 21=105.98 22=107.77 23=106.83 25=106.08 28=109.38 29=111.25 30=111.22
2011-12 01=108.83 02=109.59 05=110.18 06=110.16 07=110.07 08=108.23 09=107.91 12=107.82 13=109.25 14=105.72 15=104.52 16=104 19=104.55 20=107.8 21=108 22=108.98 23=109.28 28=107.54 29=106.89 30=108.09
2012-01 03=111.12 04=113.37 05=113.59 06=111.96 09=111.07 10=113.3 11=111.66 12=112.97 13=109.88 17=110.55 18=109.81 19=109.54 20=108.5 23=109.46 24=108.38 25=108.48 26=109.08 27=110.5 30=110.24 31=110.26
2012-02 01=111.96 02=110.96 03=112.56 06=115.47 07=116.86 08=117.18 09=118.4 10=118.13 13=118.73 14=118.3 15=120.25 16=121 17=120.69 21=120.85 22=123.07 23=124.53 24=124.89 27=126.46 28=124.02 29=122.23
2012-03 01=125.76 02=125.93 05=126.68 06=125.03 07=125.37 08=127.96 09=128.08 12=127.27 13=128.14 14=126.98 15=123.63 16=125.09 19=125.76 20=124.38 21=123.89 22=122.49 23=125.21 26=125.85 27=125.25 28=124.41 29=123.23 30=123.41
2012-04 02=124.44 04=123.04 05=123.58 10=121.89 11=120.41 12=120.57 13=120.62 16=118.23 17=117.41 18=115.18 19=117 20=118.08 23=116.66 24=117.74 25=117.45 26=119.33 27=119.3 30=118.66
2012-05 01=119.57 02=117.57 03=115.91 04=111.66 08=110.48 09=111.89 10=112.24 11=112.5 14=110.79 15=111.4 16=109.8 17=109.31 18=108.03 21=109.02 22=109.76 23=106.88 24=107.2 25=107.86 29=107.55 30=103.85 31=103.86
2012-06 01=98.63 04=97.74 05=98.65 06=101.14 07=100.05 08=97.57 11=98.6 12=96.59 13=97.29 14=96.46 15=97.13 18=95.21 19=95.14 20=93.5 21=89.22 22=89.22 25=88.69 26=90.19 27=92.06 28=91.02 29=94.17
2012-07 02=95.28 03=99.89 05=101.54 06=98.5 09=99.94 10=99.15 11=99.23 12=99.18 13=101.91 16=102.1 17=104.21 18=105.92 19=107.79 20=106.98 23=103.91 24=103.57 25=102.35 26=104.77 27=106.3 30=106.54 31=105.93
2012-08 01=106.78 02=107.55 03=109.57 06=110.01 07=112.39 08=113.42 09=113.52 10=113.13 13=114.48 14=113.9 15=115.51 16=116.12 17=115.2 20=115.5 21=116.03 22=115.77 23=117.45 24=115.76 27=113.74 28=112.62 29=112.53 30=112.28 31=113.93
2012-09 04=114.98 05=113.32 06=114.5 07=113.64 10=113.84 11=114.86 12=114.86 13=116 14=117.48 17=116.7 18=113.29 19=108.49 20=109.41 21=111.27 24=109.2 25=110.77 26=108.99 27=111.45 28=111.36
2012-10 01=112.58 02=112.49 03=109.32 04=110.48 05=112.17 08=112.6 09=114.32 10=116.11 11=116.18 12=115.17 15=115 16=115 17=113.49 18=112.58 19=111.89 22=109.62 23=107.53 24=107.66 25=107.64 26=108.9 29=109.33 30=109.4 31=109.89
2012-11 01=108.84 02=106.79 05=105.59 06=109.27 07=108.21 08=107.23 09=108.61 12=110.23 13=108.82 14=109.66 15=110.07 16=106.81 19=110.06 20=110.01 21=110.81 23=110.14 26=110.18 27=109.33 28=108.26 29=110.47 30=110.84
2012-12 03=111.27 04=109.99 05=108.96 06=108.01 07=107.16 10=108.25 11=107.6 12=110.17 13=110.18 14=109.28 17=109.35 18=109.96 19=109.95 20=110.57 21=109.13 24=108.44 26=110.72 27=110.04 28=110.05 31=110.8
2013-01 02=112.98 03=113.03 04=112.58 07=112.49 08=113.03 09=113.07 10=112.97 11=110.3 14=111.32 15=111.72 16=110.97 17=111.01 18=111.71 22=112.72 23=113.68 24=114.59 25=113.88 28=113.92 29=115.22 30=115.42 31=115.55
2013-02 01=115.55 04=116.06 05=117.03 06=116.61 07=117.17 08=118.9 11=118.29 12=117.89 13=118.43 14=118.48 15=117.4 19=117.04 20=116.23 21=114.19 22=113.74 25=114.55 26=112.96 27=112.24 28=112.2
2013-03 01=110.14 04=109.9 05=110.42 06=110.27 07=110.42 08=108.91 11=108.64 12=108.48 13=107.51 14=108.1 15=109.32 18=108.54 19=106.91 20=108.27 21=106.41 22=106.51 25=106.66 26=107.1 27=108.51 28=108.46
2013-04 01=108.76 02=109.66 03=107.82 04=105.09 05=103.98 08=103.16 09=104.08 10=104.8 11=103.62 12=100.58 15=99.32 16=97.88 17=96.84 18=97.48 19=98.94 22=99.07 23=99.25 24=100.71 25=101.62 26=102.39 29=102.88 30=101.53
2013-05 01=98.34 02=100.32 03=104.6 06=105 07=105.18 08=103.79 09=103.59 10=101.31 13=102.17 14=102.7 15=101.57 16=104.27 17=103.83 20=104.55 21=103.1 22=102.14 23=100.46 24=101.24 28=103.77 29=102.14 30=101.79 31=100.43
2013-06 03=101.63 04=102.04 05=103.51 06=103.37 07=104.07 10=103.87 11=101.5 12=103.11 13=103.38 14=105.1 17=105.8 18=105.21 19=105.56 20=102.72 21=100.36 24=99.8 25=101.51 26=100.62 27=102.74 28=102.49
2013-07 01=103.19 02=103.96 03=106.12 05=107.46 08=107.75 09=107.9 10=108.43 11=108.18 12=109.03 15=109.05 16=109.29 17=109.67 18=109.71 19=109.34 22=108.82 23=109.27 24=108.23 25=108.1 26=107.57 29=108.1 30=107.47 31=107.89
2013-08 01=109.94 02=109.63 05=109.81 06=108.77 07=108.39 08=107.32 09=108.49 12=109.28 13=110.69 14=110.26 15=111.58 16=111.82 19=111.41 20=110.74 21=110.82 22=110.51 23=112.12 26=112.23 27=115.21 28=116.27 29=116.91 30=115.97
2013-09 03=115.49 04=115.65 05=115.81 06=117.15 09=115.2 10=112.1 11=112.37 12=113.11 13=113.31 16=110.86 17=109.05 18=109.09 19=110.66 20=110.22 23=108.56 24=107.68 25=109.46 26=108.86 27=109.45 30=107.85
2013-10 01=107.32 02=109.09 03=109.49 04=109.42 07=109.66 08=110.56 09=109.02 10=111.63 11=110.65 14=110.13 15=110.67 16=110.79 17=109.55 18=109.4 21=109.47 22=109.57 23=107.74 24=106.63 25=105.7 28=108.29 29=108.04 30=108.41 31=107.53
2013-11 01=105.78 04=104.85 05=105.01 06=105.46 07=103.08 08=104.29 11=105.76 12=106.29 13=106.9 14=108.29 15=108.25 18=108.8 19=108.29 20=108.27 21=109.9 22=111.36 25=110.83 26=112.04 27=111.32 29=111.07
2013-12 02=111.49 03=113.06 04=113.27 05=112.07 06=111.5 09=110.07 10=108.91 11=109.47 12=108.99 13=108.08 16=110.3 17=108.91 18=109.56 19=110.78 20=112.15 23=111.58 24=111.57 26=111.65 27=112.06 30=110.47 31=109.95
2014-01 02=107.94 03=106.57 06=106.71 07=107.01 08=107.42 09=107.49 10=106.44 13=108.02 14=107.12 15=108.09 16=107.46 17=108.45 20=108.01 21=109.17 22=109.69 23=109.69 24=109.14 27=108.72 28=109.1 29=108.83 30=109.36 31=108.16
2014-02 03=106.55 04=107.04 05=106.81 06=108.15 07=110.12 10=110.18 11=109.21 12=108.62 13=108.98 14=108.63 18=110.14 19=110.37 20=109.42 21=109.03 24=109.76 25=109.19 26=109.39 27=108.54 28=108.98
2014-03 03=111.26 04=109.17 05=108.15 06=107.99 07=109.14 10=108.27 11=108.35 12=107.88 13=107.48 14=108.08 17=106.99 18=106.79 19=105.95 20=105.73 21=107.2 24=106.59 25=107.01 26=105.9 27=106.58 28=106.64 31=105.95
2014-04 01=105.7 02=103.37 03=104.88 04=106.41 07=104.89 08=105.83 09=107.39 10=107.1 11=107.34 14=107.68 15=109.1 16=109.71 17=109.79 21=109.69 22=108.54 23=108.48 24=109.79 25=109.53 28=109.12 29=109.89 30=108.63
2014-05 01=108.63 02=109.48 05=109.48 06=108.3 07=108.17 08=108.19 09=108.26 12=108.37 13=108.78 14=109.87 15=109.74 16=110.9 19=110.84 20=110.35 21=111.32 22=110.89 23=110.19 26=110.01 27=109.81 28=109.09 29=109.98 30=109.21
2014-06 02=109.34 03=108.87 04=109.07 05=108.43 06=109.21 09=110.55 10=109.18 11=109.83 12=112.18 13=113.15 16=113.42 17=114.02 18=114.25 19=115.19 20=114.55 23=113.62 24=113.74 25=112.84 26=112.61 27=112.62 30=111.03
2014-07 01=110.84 02=110.18 03=108.98 07=108.7 08=107.65 09=106.84 10=106.2 11=105.77 14=104.73 15=104.73 16=105.41 17=106.04 18=106.03 21=105.71 22=106.48 23=106.85 24=105.78 25=106.89 28=106.7 29=106.98 30=106.47 31=104.94
2014-08 01=103.45 04=103.63 05=102.82 06=104.17 07=104.02 08=103.36 11=103.47 12=101.68 13=102.27 14=101.15 15=101.13 18=99.37 19=99.74 20=99.92 21=100.28 22=100.09 25=100.49 26=100.5 27=100.4 28=100.71 29=101.12
2014-09 02=100.21 03=100.88 04=101.21 05=99.51 08=99.53 09=98.08 10=96.26 11=96.42 12=96.31 15=96.43 16=97.39 17=97.7 18=96.82 19=96.75 22=95.37 23=94.87 24=94.53 25=95.2 26=95.08 29=95.7 30=94.67
2014-10 01=94.57 02=91.29 03=90.8 06=90.65 07=90.9 08=90.25 09=90.47 10=88.66 13=87.82 15=84.02 16=84.02 17=85.27 20=84.42 21=85.17 22=86.38 23=85.94 24=86 27=85.64 28=85.57 29=86.91 30=85.5 31=84.17
2014-11 03=84.9 04=82.12 05=82.88 06=82.08 07=83.2 10=82.9 11=80.94 12=80.42 13=77.74 14=77.51 17=76.86 18=77.23 19=77.21 20=77.61 21=79.2 24=79.62 25=77.62 26=77.39 28=71.89
2014-12 01=70.87 02=71.13 03=70.13 04=68.48 05=68 08=65.64 09=66.11 10=63.32 11=63.65 12=61.67 15=61.09 16=60.26 17=59.84 18=58.81 19=58.87 22=58.31 23=59.07 24=58.67 26=58.72 29=57.86 30=55.6 31=55.27
2015-01 02=55.38 05=51.08 06=50.12 07=49.06 08=49.43 09=47.64 12=46.9 13=45.13 14=45.82 15=47.66 16=47.38 20=46.49 21=46.5 22=46.09 23=46.69 26=46.07 27=46.55 28=47.07 29=46.61 30=47.52
2015-02 02=51.74 03=54.41 04=55.07 05=55.98 06=55.88 09=57 10=55.79 11=53.48 12=56.23 13=60.33 16=61.57 17=60.78 18=60.72 19=58.78 20=60.99 23=59.78 24=60.33 25=59.77 26=61.39 27=61.89
2015-03 02=60.75 03=61.18 04=59.18 05=60.33 06=59.15 09=58.67 10=55.95 11=56.46 12=56.66 13=54.8 16=52 17=52.17 18=52.59 19=52.96 20=53.88 23=53.82 24=53.61 25=54.18 26=57.02 27=56.44 30=53.99 31=53.69
2015-04 01=55.73 02=55.73 06=55.73 07=57.55 08=56.42 09=56.04 10=56.82 13=57.14 14=57.69 15=59.32 16=60.13 17=61.31 20=61.2 21=60.12 22=60.12 23=62.66 24=62.96 27=62.86 28=62.61 29=63.97 30=63.9
2015-05 01=64.13 04=64.62 05=65.44 06=66.22 07=64.93 08=63.82 11=62.82 12=65.09 13=66.33 14=65.58 15=64.69 18=65.15 19=63.48 20=63.52 21=64.7 22=64.7 26=61.65 27=61.35 28=60.12 29=63.16
2015-06 01=62.87 02=63.14 03=62.78 04=60.34 05=60.36 08=61.33 09=63.23 10=64.68 11=63.76 12=63.19 15=60.99 16=60.75 17=60.75 18=61.37 19=59.41 22=60.54 23=61.67 24=61.63 25=60.24 26=60.14 29=59.03 30=60.31
2015-07 01=61.65 02=61.73 03=59.06 06=57.19 07=54.72 08=55.7 09=57.83 10=57.72 13=57.63 14=57.2 15=57.34 16=57.31 17=56.38 20=56.42 21=55.94 22=56.36 23=55.76 24=54.29 27=54.07 28=54.3 29=54.73 30=54.29 31=53.29
2015-08 03=49.49 04=49.08 05=49.04 06=47.8 07=47.54 10=48.3 11=47.33 12=48.29 13=48.01 14=47.79 17=47.77 18=47 19=45.75 20=45.63 21=43.84 24=41.59 25=41.86 26=41.76 27=44.46 28=47.97
2015-09 01=48.8 02=47.67 03=50.41 04=48.59 07=46.42 08=48.88 09=48.04 10=47.77 11=46.87 14=45.87 15=45.91 16=49.35 17=48.27 18=47.28 21=47.64 22=46.69 23=48 24=47.06 25=47.28 28=46.04 29=47.58 30=47.29
2015-10 01=47.48 02=46.55 05=49.45 06=51.34 07=51.66 08=52.13 09=52.08 12=50.95 13=48.94 14=48.25 15=47.87 16=48.96 19=47.51 20=46.93 21=46.72 22=46.59 23=46.3 26=46.57 27=45.54 28=47.6 29=48.04 30=48
2015-11 02=47.91 03=48 04=46.96 05=47.19 06=46.09 09=45.38 10=46.44 11=44.98 12=44.98 13=41.98 16=40.28 17=41.28 18=41.45 19=42.22 20=42.49 23=43.7 24=44.38 25=43.56 26=43.55 27=43.07 30=43.73
2015-12 01=42.97 02=41.92 03=42 04=41.44 07=39.69 08=39.44 09=39.04 10=38.65 11=36.99 14=36.51 15=37.66 16=36.96 17=36.29 18=36.76 21=35.34 22=35.26 23=35.79 24=37.22 28=37.08 29=36.85 30=35.65 31=36.61
2016-01 04=36.28 05=35.56 06=33.89 07=33.57 08=31.67 11=30.14 12=29.14 13=28.58 14=28.84 15=28.8 18=27.36 19=27.36 20=26.01 21=27.59 22=30.46 25=29.82 26=30.94 27=31.83 28=33.01 29=33.14
2016-02 01=32.45 02=30.98 03=32.38 04=32.76 05=32.35 08=31.64 09=30.15 10=29.64 11=28.82 12=31.8 16=31.09 17=33.21 18=33.2 19=31.66 22=33.59 23=31.9 24=31.5 25=32.83 26=35.76 29=35.92
2016-03 01=35.73 02=36.38 03=35.75 04=37.61 07=39.02 08=39.16 09=40.26 10=38.63 11=39.41 14=38.06 15=37.49 16=38.38 17=39.29 18=39.26 21=39.91 22=40.54 23=38.84 24=38.33 28=38.33 29=36.75 30=36.75 31=36.75
2016-04 01=36.42 04=36.05 05=35.88 06=37.77 07=37.15 08=40.71 11=41.58 12=43.02 13=42.81 14=43.02 15=41.32 18=41.64 19=43.02 20=43.09 21=43.48 22=43.97 25=42.97 26=43.94 27=44.17 28=45.6 29=45.64
2016-05 02=45.82 03=43.09 04=43.08 05=44.39 06=44.6 09=42.43 10=44.01 11=46.08 12=46.43 13=47.05 16=48.49 17=48.71 18=48.93 19=47.01 20=48.54 23=47.77 24=48.42 25=48.87 26=49.52 27=49.09 31=49.26
2016-06 01=48.81 02=49.05 03=48.5 06=48.94 07=49.76 08=50.73 09=50.59 10=49.7 13=49.36 14=47.88 15=47.47 16=45.66 17=46.57 20=48.68 21=48.18 22=48.43 23=48.63 24=46.69 27=45.07 28=46.29 29=48.4 30=48.05
2016-07 01=47.65 04=48.02 05=45.64 06=45.7 07=45.93 08=44.53 11=44.04 12=46.72 13=44.67 14=46.01 15=46.25 18=45.35 19=45.7 20=45.82 21=44.99 22=44.24 25=43.76 26=43.56 27=42.78 28=41.87 29=40.76
2016-08 01=40.17 02=40 03=40.45 04=41.33 05=42.47 08=43.24 09=43.37 10=42.19 11=44.23 12=45.12 15=47.31 16=48.27 17=48.58 18=49.46 19=49.39 22=48.1 23=48.7 24=47.56 25=49.25 26=49.66 29=49.66 30=47.94 31=47.94
2016-09 01=45.05 02=45.96 05=46.72 06=46.21 07=47 08=49.23 09=48.37 12=47.82 13=46.48 14=45.65 15=45.83 16=45.26 19=46.04 20=45.24 21=45.99 22=47.21 23=46.71 26=46.61 27=44.95 28=45.49 29=48.43 30=48.24
2016-10 03=48.61 04=48.81 05=49.57 06=50.14 07=50.49 10=51.54 11=50.48 12=49.53 13=49.29 14=48.87 17=49.31 18=49.81 19=51.85 20=50.42 21=50.28 24=49.8 25=49.08 26=48.98 27=49.13 28=47.78 31=46.2
2016-11 01=45.77 02=44.26 03=43.84 04=43.06 07=42.83 08=43.47 09=43.88 10=43.67 11=41.61 14=41.83 15=44.15 16=45.07 17=44.57 18=44.41 21=45.96 22=46.1 23=46.54 24=47.54 25=46.32 28=46.64 29=44.68 30=47.95
2016-12 01=52.28 02=52.35 05=53.3 06=52.31 07=51.9 08=51.6 09=52.19 12=53.99 13=53.28 14=53.15 15=51.72 16=54.15 19=53.53 20=54.56 21=53.01 22=54.04 23=53.93 28=54.95 29=54.97 30=54.96
2017-01 03=55.05 04=54.57 05=54.99 06=55.9 09=54.39 10=53.2 11=53.61 12=54.51 13=54.37 16=54.3 17=54.68 18=53.77 19=53.18 20=55.04 23=54.8 24=54.7 25=54.34 26=55.89 27=54.8 30=54.77 31=55.25
2017-02 01=55.79 02=55.94 03=55.92 06=55.02 07=53.79 08=54.42 09=53.98 10=55.2 13=54.15 14=54.96 15=54.57 16=54.16 17=54.48 20=55.25 21=56.34 22=54.9 23=55.82 24=54.69 27=54.65 28=53.36
2017-03 01=55.72 02=54.16 03=54.12 06=54.73 07=54.61 08=53.3 09=50.65 10=50.63 13=50.1 14=49.6 15=50.63 16=50.56 17=50.58 20=50.67 21=50.14 22=49.56 23=50.17 24=49.97 27=50.12 28=50.72 29=51.36 30=52.25 31=52.2
2017-04 03=52.04 04=53.08 05=53.41 06=53.62 07=54.24 10=54.79 11=54.73 12=54.75 13=55.05 17=54.79 18=52.6 19=52.43 20=50.66 21=49.93 24=49.45 25=49.37 26=49.99 27=49.46 28=49.46
2017-05 01=50.41 02=49.31 03=48.82 04=47.53 05=47.45 08=46.61 09=47.06 10=48.09 11=49.18 12=49.08 15=51.29 16=51.21 17=51.76 18=51.71 19=52.78 22=53.35 23=53.19 24=53.29 25=52.25 26=50.84 29=52.25 30=50.65 31=49.4
2017-06 01=50.41 02=48.46 05=48.25 06=48.11 07=47.08 08=46.3 09=46.64 12=47.18 13=46.95 14=45.47 15=45.61 16=45.7 19=45.93 20=43.98 21=44.62 22=44.46 23=44.14 26=44.09 27=46.17 28=46.45 29=47.02 30=47.08
2017-07 03=49.13 04=49.15 05=47.58 06=48.53 07=46.47 10=46.57 11=46.68 12=46.73 13=47.65 14=47.89 17=47.66 18=47.92 19=48.34 20=48.54 21=47.47 24=47.81 25=49.19 26=50.08 27=50.67 28=52 31=51.99
2017-08 01=50.77 02=52.09 03=52.88 04=52.48 07=51.42 08=52.18 09=52.16 10=52.59 11=51.47 14=51.29 15=49.9 16=50.39 17=50.37 18=50.96 21=51.94 22=52.29 23=52.31 24=51.73 25=51.87 28=51.87 29=51.64 30=51.91 31=52.69
2017-09 01=53.15 04=52.6 05=53.63 06=54.48 07=54.16 08=54.55 11=54.2 12=55.06 13=55.52 14=56.76 15=56.18 18=55.5 19=56.58 20=57.2 21=57.73 22=58.16 25=59.42 26=59.77 27=58.74 28=58.8 29=57.02
2017-10 02=55.67 03=56.12 04=56 05=57.09 06=55.5 09=55.29 10=56.62 11=56.13 12=56.13 13=56.86 16=57.49 17=57.63 18=58.05 19=57.82 20=57.89 23=57.69 24=57.84 25=58.45 26=58.75 27=60.15 30=60.65 31=61.35
2017-11 01=60.98 02=60.79 03=61.42 06=64.27 07=64.36 08=63.96 09=64.49 10=64.35 13=62.94 14=60.91 15=61.25 16=61.18 17=61.34 20=61.34 21=62.28 22=62.92 23=63.27 24=63.58 27=63.25 28=63.56 29=63.74 30=63.53
2017-12 01=64.57 04=63.45 05=63.45 06=62.25 07=62.37 08=63.86 11=65.62 12=64.96 13=63.66 14=63.72 15=63.81 18=64.45 19=63.69 20=64.43 21=64.64 22=64.61 27=66.03 28=66.8 29=66.73
2018-01 02=66.65 03=67.85 04=68.73 05=68.01 08=68.48 09=69.08 10=69.79 11=70.36 12=69.64 15=70.31 16=69.4 17=69.19 18=69.48 19=68.56 22=69.32 23=69.81 24=69.91 25=71.08 26=70.08 29=68.41 30=67.78 31=67.78
2018-02 01=68.6 02=67.45 05=67.69 06=66.75 07=65.74 08=64.26 09=63.04 12=62.2 13=61.94 14=62.29 15=62.86 16=64.3 19=64.95 20=64.68 21=64.81 22=66.12 23=67.04 26=67.96 27=67.59 28=66.08
2018-03 01=64.23 02=64.26 05=65.78 06=65.67 07=65.09 08=63.87 09=65.19 12=64.53 13=64.2 14=63.61 15=63.67 16=64.68 19=64.82 20=66 21=68.15 22=68.98 23=69.03 26=68.81 27=68.63 28=68.13 29=69.02
2018-04 03=69.02 04=66.04 05=66.54 06=66.51 09=68.19 10=70.67 11=72.74 12=71.44 13=73.18 16=72.05 17=71.71 18=73.73 19=74.85 20=74.62 23=74.54 24=75.86 25=73.79 26=75.39 27=75.33 30=75.92
2018-05 01=74.85 02=73.14 03=73.45 04=74.75 08=74.16 09=77.6 10=77.59 11=77.37 14=78.17 15=78.94 16=78.19 17=80.09 18=78.38 21=78.34 22=80.42 23=78.69 24=78.9 25=76.6 29=74.51 30=75.89 31=76.45
2018-06 01=74.54 04=73.41 05=72.91 06=73.23 07=75.23 08=75.11 11=74.58 12=74.86 13=75.07 14=74.77 15=72.02 18=74.87 19=74.92 20=74.25 21=72.87 22=73.67 25=72.82 26=73.58 27=76.09 28=76.26 29=77.44
2018-07 02=76.71 03=75.87 04=76.99 05=77.09 06=74.98 09=77.08 10=77.8 11=75.35 12=72.11 13=74.11 16=71.03 17=70.87 18=70.52 19=71.94 20=71.99 23=73.45 24=73.53 25=73.67 26=74.51 27=74.84 30=74.99 31=74.16
2018-08 01=72.28 02=72.95 03=72.48 06=72.51 07=72.31 08=70.71 09=70.55 10=71 13=70.62 14=70.77 15=68.38 16=69.21 17=70.14 20=71.11 21=71.65 22=72.96 23=73.73 24=74.41 27=74.41 28=75.91 29=76.07 30=77.05 31=76.94
2018-09 03=77.81 04=77.51 05=76.68 06=75.67 07=75.55 10=76.77 11=78.22 12=80.02 13=77.66 14=77.87 17=78.22 18=79.25 19=79.43 20=79.03 21=78.9 24=80.89 25=82.21 26=81.87 27=81.54 28=82.72
2018-10 01=84.94 02=85.63 03=85.45 04=86.07 05=85.12 08=84.22 09=85.16 10=83.82 11=81.35 12=80.71 15=80.91 16=80.53 17=79.91 18=80.3 19=80.38 22=80.45 23=78.67 24=77.34 25=77.3 26=77.4 29=77.56 30=75.68 31=74.84
2018-11 01=71.25 02=71.11 05=72.68 06=70.64 07=70.1 08=69.29 09=69.01 12=69.81 13=65.45 14=64.88 15=65.61 16=65.29 19=64.14 20=61.5 21=61.65 22=61.11 23=57.69 26=59.7 27=59.58 28=57.97 29=58.29 30=57.71
2018-12 03=60.17 04=61.22 05=61.4 06=57.83 07=61.71 10=60.29 11=59.73 12=59.94 13=59.03 14=58.56 17=57.59 18=55.26 19=55.6 20=52.84 21=51.93 27=51.49 28=50.57
2019-01 02=54.06 03=53.23 04=55.64 07=57.1 08=56.91 09=59.46 10=60.47 11=59.24 14=58.8 15=58.65 16=59.81 17=59.85 18=62.04 21=62.18 22=60.9 23=61.05 24=61.09 25=61.49 28=59.71 29=60.98 30=61.89 31=62.46
2019-02 01=61.86 04=62.26 05=61.67 06=62.22 07=61.01 08=61.37 11=61.3 12=62.58 13=63.27 14=64 15=65.65 18=66.41 19=65.86 20=66.82 21=66.91 22=66.91 25=64.02 26=64.51 27=65.55 28=65.03
2019-03 01=63.71 04=64.44 05=64.24 06=64.51 07=64.82 08=65.66 11=65.06 12=65.33 13=65.89 14=66.18 15=66.11 18=66.65 19=67.13 20=68.35 21=68.3 22=66.29 25=67.37 26=67.51 27=67.35 28=66.08 29=67.93
2019-04 01=69.08 02=69.68 03=69.21 04=69.8 05=69.93 08=71.12 09=71.02 10=71.63 11=71.3 12=71.57 15=70.9 16=70.74 17=71.14 18=70.71 22=70.71 23=74.39 24=73.59 25=74.94 26=71.03 29=71.22 30=72.19
2019-05 01=72.01 02=70.56 03=71.95 06=71.95 07=70.98 08=71.09 09=70.61 10=71.63 13=72.35 14=72.53 15=73.09 16=74.7 17=73.94 20=73.21 21=72.94 22=71.94 23=68.37 24=67.98 28=70.19 29=70.64 30=69.55 31=66.78
2019-06 03=63.16 04=63.56 05=62.14 06=62.77 07=64.1 10=64.31 11=63.56 12=61.66 13=63.28 14=63.13 17=62.56 18=63.35 19=62.85 20=65.44 21=65.99 24=65.16 25=66.24 26=66.85 27=66.78 28=67.52
2019-07 01=65.1 02=62.72 03=63.53 04=63.62 05=64.23 08=64.89 09=64.3 10=66.41 11=67.64 12=66.65 15=66.86 16=65.87 17=63.67 18=60.7 19=61.04 22=61.96 23=62.28 24=63.83 25=63.47 26=62.46 29=62.29 30=62.55 31=64.07
2019-08 01=62.9 02=61.12 05=59.32 06=58.63 07=55.03 08=56.29 09=57.37 12=57.13 13=59.9 14=57.86 15=57.37 16=59 19=59.79 20=59.03 21=60.6 22=59.81 23=58.64 26=58.64 27=58.44 28=60.42 29=60.59 30=61.04
2019-09 02=58.55 03=57.93 04=60.68 05=62.7 06=61.28 09=63.99 10=64.67 11=63.02 12=60.76 13=61.25 16=68.42 17=65.59 18=64.29 19=64.25 20=65.23 23=64.66 24=64.13 25=62.41 26=62.08 27=62.48 30=60.99
2019-10 01=60.06 02=57.92 03=58.01 04=59.13 07=59.46 08=58.14 09=59.7 10=59.08 11=60.59 14=58.81 15=59.19 16=59.3 17=59.35 18=59.96 21=58.95 22=60.5 23=60.52 24=61.71 25=62.06 28=60.39 29=61.05 30=60.22 31=59.3
2019-11 01=60.17 04=62.52 05=62.72 06=62.11 07=62.6 08=62 11=62.58 12=62.19 13=62.27 14=62.46 15=63.32 18=62.82 19=62.37 20=63.8 21=64.99 22=64.83 25=64.67 26=64.82 27=65.03 28=64.68 29=64.5
2019-12 02=63.2 03=62.95 04=65.25 05=65.67 06=66.5 09=66.44 10=66.57 11=65.37 12=66.67 13=67.44 16=68.04 17=68.99 18=69.12 19=69.7 20=68.66 23=67.49 24=69.26 26=69.26 27=68.91 30=68.3 31=67.77
2020-01 02=67.05 03=69.08 06=70.25 07=68.74 08=67.31 09=66.58 10=66.77 13=64.14 14=64.45 15=63.29 16=64.63 17=64.05 20=64.63 21=63.66 22=62.11 23=61.26 24=59.34 27=58.54 28=59.37 29=59.46 30=57.72 31=57.77
2020-02 03=54 04=53.9 05=55.36 06=55.18 07=54.53 10=53.39 11=54 12=55.54 13=56.34 14=57.37 17=57.83 18=57.35 19=59.72 20=59.57 21=58.6 24=56.71 25=55.29 26=54.96 27=52.19 28=51.31
2020-03 02=52.52 03=52.24 04=51.86 05=51.29 06=45.6 09=35.33 10=35.57 11=34.45 12=31.02 13=32.25 16=27.98 17=27.97 18=22.79 19=23.98 20=25.55 23=23.75 24=24.5 25=25.62 26=23.55 27=22.39 30=19.19 31=14.85
2020-04 01=14.97 02=20.24 03=24.33 06=22.58 07=22.1 08=25.22 09=20.23 14=21.74 15=19.8 16=18.69 17=19.75 20=17.36 21=9.12 22=13.77 23=15.06 24=15.87 27=15.17 28=15.6 29=17.86 30=18.11
2020-05 01=18.49 04=20.4 05=25.46 06=24.2 07=24.23 11=25.53 12=26.67 13=27.89 14=29.87 15=30.95 18=33.3 19=33.06 20=34.76 21=34.78 22=33.8 26=33.95 27=32.73 28=33.98 29=34.15
2020-06 01=36.74 02=37.72 03=37.98 04=38.41 05=41 08=39.66 09=40.45 10=41.18 11=37.76 12=38.54 15=39.44 16=40.75 17=40.47 18=41.75 19=42.33 22=43.2 23=42.72 24=40.4 25=41.18 26=40.97 29=41.58 30=41.64
2020-07 01=42.18 02=43.19 03=42.92 06=42.73 07=43.28 08=43.67 09=42.35 10=43.27 13=42.85 14=42.97 15=43.96 16=43.71 17=43.53 20=43.3 21=44.31 22=43.98 23=42.96 24=43.29 27=43.39 28=43.11 29=43.51 30=42.98 31=43.13
2020-08 03=43.76 04=43.99 05=44.92 06=45.04 07=44.07 10=44.19 11=43.68 12=45.09 13=44.87 14=44.86 17=44.91 18=45.34 19=45.21 20=44.56 21=43.94 24=44.43 25=46.01 26=45.79 27=44.84 28=45.22
2020-09 01=45.72 02=42.7 03=42.72 04=41.1 07=40.67 08=38.53 09=39.98 10=39.27 11=38.8 14=38.57 15=39.54 16=41.23 17=42.35 18=42.16 21=40.37 22=40.84 23=41.09 24=41.24 25=40.91 28=41.59 29=40.33 30=40.3
2020-10 01=39.75 02=38 05=39.78 06=41.27 07=40.62 08=42 09=41.63 12=40.5 13=41.34 14=41.81 15=41.61 16=41.34 19=41.29 20=41.62 21=40.09 22=41.28 23=40.71 26=39.06 27=39.72 28=37.86 29=36.56 30=36.33
2020-11 02=37.78 03=38.17 04=39.68 05=39.47 06=38.08 09=40.93 10=42.25 11=42.5 12=42.16 13=41.51 16=42.71 17=42.54 18=42.91 19=43.09 20=43.79 23=45 24=46.63 25=47.3 26=46.32 27=46.88 30=46.84
2020-12 01=47.03 02=47.8 03=48.37 04=49.1 07=48.63 08=48.84 09=48.81 10=50.33 11=50.01 14=50.27 15=50.77 16=50.83 17=51.2 18=52.17 21=50.61 22=49.88 23=51.05 24=50.88 28=50.88 29=50.44 30=50.74 31=51.22
2021-01 04=50.37 05=53.16 06=53.8 07=53.7 08=55.51 11=54.84 12=55.98 13=55.52 14=55.76 15=54.8 18=54.21 19=55.38 20=55.66 21=55.68 22=55.22 25=55.44 26=55.26 27=55.07 28=54.87 29=55.25
2021-02 01=56.42 02=57.62 03=58.61 04=58.98 05=59.48 08=60.17 09=60.74 10=61.17 11=61.09 12=62.47 15=63.58 16=63.96 17=65.02 18=64.09 19=62.84 22=64.73 23=65.16 24=66.85 25=66.69 26=65.86
2021-03 01=64.56 02=63.17 03=64.7 04=67.32 05=69.95 08=68 09=67.03 10=67.53 11=69.34 12=68.87 15=68.78 16=67.95 17=67.73 18=62.11 19=64 22=63.89 23=59.96 24=63.7 25=61.21 26=63.77 29=64.06 30=63.28 31=63.52
2021-04 01=63.85 06=61.47 07=61.86 08=62.09 09=61.89 12=62.38 13=62.83 14=66.11 15=66.13 16=65.98 19=66.54 20=65.34 21=64.02 22=65.07 23=65.75 26=65.5 27=66.25 28=67.08 29=68.26 30=67.73
2021-05 04=68.91 05=69.71 06=68.62 07=68.73 10=68.61 11=68.83 12=69.62 13=67.36 14=69.24 17=69.62 18=69.01 19=66.88 20=65.18 21=66.72 24=68.59 25=68.8 26=68.93 27=69.43 28=69.36
2021-06 01=70.03 02=70.6 03=70.71 04=71.3 07=70.89 08=71.39 09=71.31 10=71.65 11=72.05 14=72.27 15=73.38 16=73.88 17=72.92 18=73.1 21=74.49 22=74.92 23=75.22 24=75.95 25=76.45 28=74.78 29=75.38 30=76.94
2021-07 01=76.69 02=77.51 05=78.34 06=75.81 07=74.31 08=75.07 09=77.14 12=76.77 13=77.5 14=75.74 15=74.53 16=74.46 19=69.33 20=70.03 21=72.54 22=74.25 23=74.86 26=74.79 27=74.87 28=75.09 29=76.3 30=77.72
2021-08 02=73.91 03=73.24 04=70.99 05=72.14 06=71.02 09=69.65 10=71.14 11=71.99 12=71.79 13=70.9 16=70.07 17=69.4 18=68.61 19=66.8 20=65.51 23=69.07 24=71.21 25=72.12 26=70.42 27=72.26 31=73.45
2021-09 01=71.99 02=73.56 03=73.07 06=72.43 07=71.52 08=72.36 09=71.32 10=72.44 13=72.97 14=73.05 15=74.84 16=75.14 17=74.64 20=73.59 21=73.65 22=75.5 23=76.44 24=77.42 27=78.85 28=78.3 29=77.86 30=77.81
2021-10 01=79.4 04=81.44 05=82.72 06=81.39 07=82.34 08=82.17 11=83.75 12=83.53 13=83.53 14=83.86 15=84.67 18=84.13 19=85.02 20=85.76 21=84.58 22=85.43 25=84.85 26=85.11 27=84.12 28=83.4 29=83.1
2021-11 01=84.51 02=84.42 03=81.1 04=80.15 05=82.43 08=83.22 09=84.52 10=82.91 11=83.4 12=82.9 15=81.94 16=82.85 17=80.67 18=82.45 19=80.24 22=80.97 23=83.43 24=82.37 25=82.05 26=72.37 29=73.34 30=70.86
2021-12 01=69.53 02=70.56 03=70.71 06=73.38 07=75.54 08=75.94 09=74.1 10=74.98 13=74.12 14=73.37 15=73.71 16=74.64 17=72.97 20=70.51 21=72.85 22=74.69 23=76.26 24=75.24 29=78.63 30=78.61 31=77.24
2022-01 03=78.25 04=79.39 05=80.6 06=81.99 07=82.28 10=81.56 11=84.98 12=85.83 13=85.8 14=87.17 17=87.82 18=88.83 19=89.64 20=89.75 21=89.75 24=87.74 25=89.49 26=91.22 27=90.7 28=91.47 31=92.35
2022-02 01=90.24 02=91.43 03=92.99 04=96.86 07=97.28 08=96.07 09=94.95 10=96.37 11=97.5 14=101.66 15=98.43 16=97.44 17=95.28 18=96.18 21=98.95 22=98.73 23=99.29 24=101.29 25=98.56 28=103.08
2022-03 01=110.93 02=118.94 03=115.36 04=123.86 07=129.02 08=133.18 09=116.58 10=114.54 11=118.11 14=110.39 15=105.14 16=104.61 17=113.5 18=114.32 21=122.29 22=121.53 23=127.52 24=123.98 25=122.67 28=114.5 29=112.79 30=115.59 31=107.29
2022-04 01=106.13 04=108.15 05=106.6 06=100.81 07=99.83 08=101.26 11=97.92 12=104.42 13=108.49 14=110.83 19=105.49 20=105.05 21=107.2 22=105.15 25=99.27 26=102.89 27=103.3 28=105.78 29=108.36
2022-05 03=104.94 04=110.53 05=112.11 06=113.86 09=106.67 10=102.61 11=107.7 12=108.06 13=112.12 16=114.86 17=112.89 18=110.04 19=113.22 20=113.63 23=115.13 24=115.77 25=116.41 26=119.81 27=121.19 30=123.01 31=125.53
2022-06 01=122.2 03=125.68 06=124.99 07=126.89 08=129.2 09=128.47 10=127.44 13=128.44 14=127.02 15=124.96 16=125.78 17=119.22 20=118.25 21=118.51 22=115.54 23=114.5 24=117.36 27=119.69 28=122.21 29=120.8 30=119.78
2022-07 01=119.21 04=121.8 05=110.49 06=108.54 07=113.4 08=113.95 11=114.85 12=106.98 13=107.17 14=107.74 15=112.26 18=117.27 19=114.96 20=115.86 21=112.81 22=106.77 25=108.23 26=107.32 27=109.64 28=109.68 29=111.51
2022-08 01=106.09 02=106.51 03=101.82 04=97.99 05=100.31 08=103.46 09=103.81 10=105.06 11=107.19 12=103.7 15=98.25 16=95.36 17=97.22 18=96.35 19=96.45 22=95.06 23=99.49 24=99.87 25=98.81 26=101.13 30=99.34 31=96.55
2022-09 01=92.24 02=93.09 05=94.22 06=91.43 07=86.83 08=87.99 09=91.68 12=93.45 13=92.04 14=92.83 15=89.28 16=89.43 20=89.62 21=89.86 22=90.4 23=84.29 26=82.55 27=85.97 28=89.55 29=89.41 30=88.9
2022-10 03=90.68 04=93.74 05=94.35 06=95.65 07=98.88 10=97.13 11=95.17 12=93.44 13=95.16 14=92.22 17=91.04 18=89.46 19=91.34 20=91.52 21=91.82 24=91.57 25=91.76 26=92.93 27=94.17 28=94.64 31=93.3
2022-11 01=95.12 02=96.07 03=95.29 04=99.53 07=99.87 08=96.85 09=93.05 10=94.25 11=96.37 14=93.59 15=94.3 16=92.61 17=91 18=88.93 21=88.44 22=88.65 23=85.9 24=85.59 25=83.4 28=83.5 29=83.22 30=85.61
2022-12 01=86.28 02=86.54 05=83.36 06=79.92 07=77.11 08=76.02 09=76.37 12=78 13=80.14 14=83.33 15=82.34 16=80.2 19=81.66 20=79.45 21=80.25 22=79.58 23=82.45 28=81.7 29=80.96 30=82.82
2023-01 03=80.36 04=75.31 05=76.73 06=76.41 09=77.5 10=78.4 11=81.11 12=82.59 13=83.43 16=82.65 17=84.38 18=83.78 19=85.08 20=86.96 23=87.54 24=85.25 25=85.08 26=86.29 27=85.36 30=84.9 31=83.42
2023-02 01=81.61 02=80.57 03=78.85 06=80.48 07=82.92 08=84.17 09=83.46 10=85.46 13=85.98 14=84.96 15=84.11 16=83.84 17=81.97 20=82.79 21=82.14 22=79.55 23=82.08 24=82.31 27=81.24 28=83.21
2023-03 01=83.68 02=84.15 03=85.74 06=85.86 07=83.03 08=82.1 09=81 10=82.3 13=79.67 14=76.77 15=74.3 16=73.12 17=71.03 20=72.42 21=74.78 22=76.08 23=74.31 24=73.63 27=76.8 28=78.07 29=77.51 30=78.45 31=79.19
2023-04 03=85.81 04=85.7 05=85.89 06=86.56 11=87.32 12=88.31 13=86.51 14=87.31 17=85.63 18=85.48 19=85.34 20=83.29 21=83.36 24=84.23 25=82.13 26=79.19 27=80.11 28=81.32
2023-05 02=76.71 03=72.91 04=73 05=75.85 09=77.76 10=76.7 11=75.32 12=74.54 15=75.46 16=75.15 17=76.98 18=75.75 19=75.42 22=75.77 23=76.66 24=77.99 25=75.66 26=76.33 30=73.38 31=71.98
2023-06 01=74.18 02=76 05=76.61 06=76.22 07=76.85 08=75.88 09=74.74 12=71.8 13=74.24 14=73.39 15=75.75 16=76.76 19=76.09 20=75.79 21=76.92 22=73.93 23=73.56 26=73.86 27=71.88 28=73.64 29=73.86 30=74.51
2023-07 03=74.52 04=76.23 05=76.74 06=76.72 07=78.77 10=77.83 11=79.54 12=80.35 13=81.31 14=79.9 17=77.8 18=79.54 19=79.38 20=79.62 21=81.06 24=82.53 25=83.46 26=82.98 27=84.28 28=84.49 31=85.22
2023-08 01=85.34 02=84.01 03=86.19 04=87.38 07=86.47 08=88 09=89.31 10=87.44 11=87.93 14=87.4 15=86.28 16=84.49 17=85.24 18=85.92 21=85.44 22=84.7 23=83.94 24=84.07 25=85.42 29=86.37 30=86.62 31=87.29
2023-09 01=89.98 04=90.42 05=91.25 06=91.79 07=91.16 08=91.85 11=91.97 12=93.58 13=93.04 14=95.2 15=95.55 18=95.95 19=96.11 20=94.56 21=93.7 22=93.99 25=94.01 26=94.46 27=97.1 28=96.64 29=95.86
2023-10 02=91.21 03=94.46 04=89.83 05=88.28 06=87.86 09=91.37 10=90.7 11=87.58 12=88.4 13=94.33 16=90.99 17=92.52 18=91.99 19=93.12 20=93.72 23=91.88 24=88 25=90.14 26=88.45 27=90.73 30=90.73 31=86.82
2023-11 01=86.92 02=89.02 03=87.55 06=87.31 07=83.43 08=81.46 09=81.74 10=83.66 13=84.09 14=84.2 15=82.4 16=77.73 17=81.22 20=83.25 21=82.42 22=81.76 23=80.85 24=79.82 27=79.49 28=81.66 29=82.98 30=81.72
2023-12 01=78.72 04=78.16 05=77.27 06=74.33 07=74.21 08=75.94 11=75.75 12=74.11 13=74.14 14=77.05 15=76.84 18=78.89 19=79.82 20=81.1 21=80.73 22=80.23 27=80.97 28=79.04 29=77.69
2024-01 02=76.24 03=77.18 04=75.79 05=78.31 08=75.47 09=77.97 10=78.46 11=80.21 12=79.89 15=79.76 16=80.15 17=78.88 18=81.04 19=80.71 22=81.7 23=82.04 24=82.15 25=82.33 26=83.34 29=83.99 30=84.14 31=82.98
2024-02 01=82.2 02=79.54 05=79.3 06=80.46 07=81.18 08=83.01 09=83.58 12=83.88 13=84.72 14=84.41 15=84.33 16=84.88 19=85.52 20=84.78 21=84.77 22=85.84 23=84.18 26=84.01 27=83.8 28=84.08 29=84.57
2024-03 01=84.82 04=86.58 05=85.82 06=86.59 07=84.88 08=84.29 11=83.44 12=83.66 13=83.95 14=86.16 15=85.39 18=86.47 19=87.36 20=85.77 21=84.92 22=84.87 25=86.18 26=85.91 27=84.94 28=86.17
2024-04 02=87.63 03=90.6 04=90.32 05=92.81 08=91.73 09=92.13 10=91.57 11=91.49 12=93.12 15=90.84 16=91.29 17=89.54 18=88.34 19=87.96 22=87.3 23=88.29 24=89.02 25=88.1 26=89.95 29=88.44 30=88.23
2024-05 01=83.55 02=84.81 03=83.6 07=82.69 08=82.44 09=83.27 10=83.39 13=83.18 14=81 15=79.98 16=81.65 17=82.24 20=81.91 21=81.22 22=79.9 23=79.25 24=78.92 28=81.34 29=81.5 30=81.42 31=79.41
2024-06 03=76.45 04=75.33 05=75.41 06=77.62 07=78.12 10=79.59 11=80.15 12=80.52 13=81.44 14=81.49 17=82.45 18=84.79 19=85.64 20=85.92 21=86.42 24=86.75 25=86.81 26=85.76 27=87 28=87.26
2024-07 01=86.57 02=88.28 03=88.25 04=88.34 05=88.66 08=87.15 09=86.48 10=86.55 11=86.49 12=87.35 15=86.42 16=86.6 17=85.76 18=86.26 19=85.19 22=83.44 23=82.2 24=83.01 25=82.58 26=81.35 29=80.94 30=79.26 31=81.39
2024-08 01=81.37 02=78.35 05=77.51 06=76.62 07=78.26 08=80.76 09=81.07 12=83.06 13=82.51 14=82.15 15=83.09 16=81.56 19=81.09 20=78.85 21=78.77 22=78.8 23=80.34 27=81.51 28=80.04 29=81.55 30=80.2
2024-09 02=77.82 03=76.46 04=74.67 05=74.47 06=72.82 09=72.37 10=70.34 11=70.31 12=73.81 13=73.68 16=73.96 17=74.55 18=74.52 19=75.93 20=75.96 23=74.95 24=75.29 25=75.4 26=73.06 27=71.63 30=72.35
2024-10 01=75.3 02=74.86 03=77.57 04=79.32 07=81.74 08=78.19 09=77.06 10=79.45 11=80.27 14=78.47 15=73.68 16=73.65 17=74.37 18=72.75 21=73.29 22=75.59 23=74.68 24=74.27 25=75.62 28=71.87 29=71.09 30=73.21 31=73.25
2024-11 01=73.63 04=74.89 05=76.98 06=76.52 07=75.73 08=74.04 11=72.19 12=72.56 13=72.86 14=73.39 15=73.45 18=74.35 19=74.32 20=74.33 21=75.09 22=76.1 25=74.27 26=74.56 27=73.91 28=73.92 29=74.16
2024-12 02=72.81 03=74.8 04=74.68 05=73.78 06=73.78 09=73.73 10=73.64 11=74.38 12=73.52 13=74.89 16=74.3 17=73.16 18=74.57 19=73.75 20=73.19 23=72.12 24=73.5 27=73.77 30=74.24 31=74.58
2025-01 02=76.14 03=76.72 06=77.27 07=77.84 08=77.37 09=78.44 10=79.76 13=82.69 14=82.39 15=83.48 16=82.39 17=83.02 20=81.68 21=80.57 22=80 23=78.62 24=78.71 27=77.3 28=78.01 29=77.02 30=77.42 31=77.11
2025-02 03=76.49 04=76.58 05=74.71 06=74.54 07=74.68 10=76.23 11=77.65 12=75.38 13=75.61 14=75.19 17=75.81 18=76.46 19=76.34 20=76.95 21=74.88 24=74.89 25=73.11 26=73.49 27=75.01 28=74.76
2025-03 03=72.85 04=72.31 05=70.92 06=71.08 07=72.49 10=71.08 11=71.51 12=72.36 13=70.82 14=71.94 17=71.93 18=71.93 19=71.94 20=72.61 21=72.64 24=73.96 25=73.78 26=74.6 27=74.72 28=74.69 31=77.23
2025-04 01=77.78 02=77.27 03=72.54 04=68.36 07=66.13 08=64.86 09=67.3 10=65.37 11=66.83 14=67.18 15=66.58 16=67.94 17=69.33 22=68.93 23=68.26 24=67.5 25=66.99 28=66.13 29=64.04 30=63.37
2025-05 01=62.37 02=61.57 06=62.37 07=60.31 08=62.22 09=64.26 12=65.28 13=66.93 14=65.91 15=64.36 16=65.2 19=66.25 20=66.93 21=65.86 22=64.87 23=65.41 27=64.32 28=65.72 29=64.6 30=64.32
2025-06 02=66.55 03=67.48 04=66.69 05=67.14 06=68.02 09=68.73 10=68.41 11=71.29 12=70.84 13=76 16=75.05 17=78.7 18=78.38 19=80.37 20=78.73 23=74.34 24=69.13 25=68.4 26=68.57 27=69.37 30=68.15
2025-07 01=67.63 02=70.8 03=70.42 04=71.03 07=71.95 08=72.5 09=71.98 10=70.38 11=72.06 14=70.96 15=70.27 16=69.67 17=71.32 18=71.06 21=71.92 22=69.69 23=69.17 24=70.42 25=69.23 28=70.87 29=73.21 30=73.98 31=73.43
2025-08 01=70.55 04=69.56 05=69.14 06=67.97 07=66.99 08=67.17 11=67.36 12=66.8 13=66.25 14=68.12 15=67.3 18=68.18 19=66.62 20=67.61 21=68.41 22=68.29 26=66.89 27=67.75 28=68.61 29=67.83
2025-09 01=67.09 02=68.09 03=67.76 04=66.41 05=64.92 08=65.44 09=67.97 10=67.62 11=67.25 12=67.87 15=67.88 16=69.69 17=69.19 18=67.83 19=67.05 22=66.87 23=67.96 24=69.64 25=70.48 26=71.15 29=69 30=68.52
2025-10 01=66.67 02=65.44 03=66.13 06=67.09 07=67.1 08=67.42 09=67.23 10=64.41 13=64.15 14=63 15=62.33 16=61.08 17=61.23 20=60.71 21=61 22=62.28 23=66.32 24=65.8 27=65.52 28=64.03 29=65.01 30=65.11 31=65.44
2025-11 03=65.79 04=65.04 05=63.54 06=63.41 07=63.72 10=63.01 11=63.86 12=61.88 13=62.14 14=63.45 17=63.16 18=64.86 19=63.78 20=63.64 21=62.78 24=64.83 25=63.99 26=64.81 27=64.18 28=64.07
2025-12 01=64.22 02=63.37 03=63.75 04=64.15 05=64.42 08=63.3 09=62.62 10=63.12 11=61.87 12=62.11 15=61.55 16=59.93 17=60.61 18=60.69 19=61.35 22=62.22 23=63.7 24=63.7 29=63.1 30=62.3 31=61.35
2026-01 02=61.98 05=63 06=62.1 07=61.08 08=63.34 09=65.11 12=65.4 13=67.58 14=68.87 15=66.16 16=66.97 19=66.91 20=67.68 21=66.72 22=65.46 23=68.16 26=67.7 27=70.28 28=70.9 29=71 30=72.25
2026-02 02=67.72 03=70.01 04=71.15 05=69.87 06=70.45 09=71.19 10=71.01 11=71.52 12=69.8 13=69.96 16=70.81 17=69.77 18=71.78 19=73.17 20=72.75 23=71.9 24=71.21 25=70.69 26=71.66 27=71.32
2026-03 02=77.24 03=83.28 04=81.56 05=88.59 06=95.74 09=94.35 10=89.84 11=90.98 12=102.38 13=103.23 16=101.04 17=108.39 18=118.09 19=111.05 20=118.42 23=103.79 24=108.42 25=109.14 26=113.39 27=121.47 30=121.88 31=126.69
2026-04 01=119.56 02=127.61 07=138.21 08=122.11 09=119.03 10=119.07 13=123.28 14=118.69 15=114.93 16=116.63 17=98.63 20=103.4 21=106.14 22=113.44 23=113.25 24=111.86 27=113.89 28=117.62 29=124.16 30=124.24
2026-05 01=118.26 05=114.51 06=103.7 07=101.82 08=103.48 11=106.11 12=111.37 13=110.28 14=110.91 15=113.96 18=116.73 19=114.64 20=108.93 21=105.84 22=106.9 26=102.75 27=97.11 28=95.47 29=92.88
2026-06 01=98.29 02=98.49 03=101.69 04=98.98 05=97.29 08=97.46 09=94.15 10=95.73 11=92.84 12=88.64 15=84.36 16=80.5 17=80.33 18=79.35 19=80.46 22=76.49 23=75.69 24=72.09 25=73.74 26=70.16 29=71.59 30=70.46
2026-07 01=69.24 02=68.53 03=68.68 06=69.56 07=71.78 08=76.5 09=74.46 10=74.34 13=81.62 14=83.69 15=83.08 16=81.23 17=85.01 20=86.99 21=93.85 22=94.12 23=105.32 24=100.31 27=91.82 28=85.51 29=91.95 30=91.91 31=96.95
2026-08 03=88.9 04=86.47 05=86.65 06=89.65 07=87.62 10=92.74 11=93.26 12=92.52 13=92.03 14=92.02 17=92.43 18=95.29 19=92.37 20=94 21=96.92 24=92.71 25=88.24 26=87.77 27=90.18 28=89.75
2026-09 01=96.02 02=97.59 03=100.52 04=102.24 07=104.47 08=106.12 09=109.51 10=120.98 11=118.06 14=121.25 15=130.8 16=127.84 17=121.18 18=119.66 21=116.15 22=114.89 23=117.45 24=120.92 25=116.01 28=119.97 29=113.96 30=115.91
2026-10 01=114.82 02=135.51 05=125.51 06=125.44 07=126 08=130.18 09=130.03 12=129.95 13=125.78 14=126.55 15=126.35 16=119.33 19=118.82 20=115.22 21=117.37 22=125.39 23=128.3 26=128.12 27=123.1 28=119.2 29=115.28 30=120.15
2026-11 02=107.39 03=107.03 04=91.84 05=97.96 06=97.83 09=91.03 10=90.16 11=92.14 12=95.42 13=95.17 16=92.9 17=92.94 18=92.88 19=95.17 20=92.76 23=91.2 24=91.8 25=96.11 26=98.14 27=99.91 30=99.13"""


    def _entry():
        sys.exit(main())

    return _entry


if __name__ == "__main__":
    sys.exit(run_all())
