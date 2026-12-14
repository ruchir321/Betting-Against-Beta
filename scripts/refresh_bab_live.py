"""Fetch live AQR and Kenneth French datasets and build docs/data/bab-live.json.

Preserves summary_tables.json untouched as the frozen UBC Sauder BAFI-508
classroom replication record (1930-06 to 2023-12) while live-wiring full-sample
and post-2023 out-of-sample Betting Against Beta (BAB) analytics.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import math
import re
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import openpyxl
import pandas as pd
import statsmodels.api as sm
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parent.parent
SUMMARY_TABLES_PATH = REPO_ROOT / "summary_tables.json"
OUTPUT_PATH = REPO_ROOT / "docs" / "data" / "bab-live.json"

AQR_BAB_URL = (
    "https://www.aqr.com/-/media/AQR/Documents/Insights/Data-Sets/"
    "Betting-Against-Beta-Equity-Factors-Monthly.xlsx"
)
KF_BETA_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "Portfolios_Formed_on_BETA_CSV.zip"
)
KF_FF3_URL = (
    "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
    "F-F_Research_Data_Factors_CSV.zip"
)

OOS_CUTOFF = "2023-12"
OOS_START = "2024-01"
MAX_JSON_BYTES = 250_000

AQR_REGIONS: list[tuple[str, str, str]] = [
    ("USA", "USA", "United States"),
    ("Global", "Global", "Global"),
    ("Global_Ex_USA", "Global Ex USA", "Global ex-USA"),
    ("CAN", "CAN", "Canada"),
    ("Europe", "Europe", "Europe"),
    ("Pacific", "Pacific", "Pacific"),
]

KF_QUINTILE_COLS = ["Lo 20", "Qnt 2", "Qnt 3", "Qnt 4", "Hi 20"]

REGIME_WINDOWS: list[tuple[str, str, str, str]] = [
    ("flattish_1970s", "Flattish (1970s)", "1970-01", "1980-01"),
    ("bearish_2000s", "Bearish / Volatile (2000s)", "2000-01", "2010-01"),
    ("bullish_2010s", "Bullish Expansion (2010s)", "2011-01", "2020-01"),
    ("rates_2020_2023", "COVID & Rate Hike Cycle", "2020-02", "2023-12"),
    ("post_2023_oos", "Post-2023 Out-of-Sample", "2024-01", "2099-12"),
]


def fetch_bytes(url: str, max_attempts: int = 3, timeout: int = 60) -> bytes:
    """Download raw bytes with retry and exponential backoff."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; BAB-Live-Refresh/1.0)",
            "Accept": "*/*",
        },
    )
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if not data:
                    raise ValueError(f"Empty response from {url}")
                return data
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            last_exc = exc
            if attempt < max_attempts:
                time.sleep(2**attempt)
    raise RuntimeError(f"Failed to fetch {url} after {max_attempts} attempts: {last_exc}")


def _parse_aqr_date(val: Any) -> str | None:
    """Convert AQR date cell (MM/DD/YYYY string or datetime) to YYYY-MM."""
    if val is None:
        return None
    if isinstance(val, (dt.datetime, dt.date)):
        return f"{val.year:04d}-{val.month:02d}"
    s = str(val).strip()
    if not s:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            parsed = dt.datetime.strptime(s, fmt)
            return f"{parsed.year:04d}-{parsed.month:02d}"
        except ValueError:
            continue
    return None


def parse_aqr_sheet(wb: openpyxl.Workbook, sheet_name: str) -> pd.DataFrame:
    """Parse one monthly factor sheet from the AQR BAB workbook."""
    ws = wb[sheet_name]
    header: list[str] | None = None
    records: list[tuple[str, list[float]]] = []
    col_indices: list[int] = []
    col_names: list[str] = []

    for row in ws.iter_rows(values_only=True):
        if not row or row[0] is None:
            continue
        first = str(row[0]).strip()
        if header is None:
            if first.upper() == "DATE":
                header = [str(c).strip() if c is not None else "" for c in row]
                for idx, name in enumerate(header[1:], start=1):
                    if name:
                        col_indices.append(idx)
                        col_names.append(name)
            continue

        ym = _parse_aqr_date(row[0])
        if ym is None:
            continue
        vals: list[float] = []
        for idx in col_indices:
            raw = row[idx] if idx < len(row) else None
            if isinstance(raw, (int, float)) and math.isfinite(float(raw)):
                vals.append(float(raw))
            else:
                vals.append(math.nan)
        records.append((ym, vals))

    if not records:
        raise ValueError(f"No monthly records parsed from AQR sheet '{sheet_name}'")

    idx_dates = [r[0] for r in records]
    df = pd.DataFrame([r[1] for r in records], index=idx_dates, columns=col_names)
    df.index.name = "ym"
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def load_aqr_data(raw_bytes: bytes) -> dict[str, pd.DataFrame]:
    """Load relevant AQR sheets into monthly DataFrames keyed by sheet name."""
    wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    sheets = ["BAB Factors", "MKT", "SMB", "HML FF", "UMD", "RF"]
    out: dict[str, pd.DataFrame] = {}
    for name in sheets:
        if name not in wb.sheetnames:
            raise KeyError(f"Expected sheet '{name}' not found in AQR workbook")
        out[name] = parse_aqr_sheet(wb, name)
    wb.close()
    return out


def _parse_kf_monthly_block(lines: list[str], start_line: int) -> pd.DataFrame:
    """Parse a Ken French CSV monthly table starting at its column header line."""
    header_cols = [c.strip() for c in lines[start_line].split(",")[1:]]
    rows: list[tuple[str, list[float]]] = []
    ym_re = re.compile(r"^\s*(\d{6})\s*,")

    for line in lines[start_line + 1 :]:
        m = ym_re.match(line)
        if not m:
            if rows:
                break
            continue
        parts = [p.strip() for p in line.split(",")]
        ym_raw = parts[0]
        ym = f"{ym_raw[:4]}-{ym_raw[4:6]}"
        vals: list[float] = []
        for token in parts[1 : 1 + len(header_cols)]:
            try:
                v = float(token)
                # Ken French missing sentinels are -99.99 or -999
                if v <= -99.0 or not math.isfinite(v):
                    vals.append(math.nan)
                else:
                    vals.append(v / 100.0)
            except ValueError:
                vals.append(math.nan)
        rows.append((ym, vals))

    if not rows:
        raise ValueError(f"Failed to parse Ken French monthly block at line {start_line}")

    df = pd.DataFrame([r[1] for r in rows], index=[r[0] for r in rows], columns=header_cols)
    df.index.name = "ym"
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def load_kf_ff3(raw_bytes: bytes) -> pd.DataFrame:
    """Parse Kenneth French 3-factor monthly returns (decimal)."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        csv_name = zf.namelist()[0]
        text = zf.read(csv_name).decode("latin-1")
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if "Mkt-RF" in line and "SMB" in line and "HML" in line:
            return _parse_kf_monthly_block(lines, i)
    raise ValueError("Could not locate Mkt-RF header in Ken French FF3 CSV")


def load_kf_beta_portfolios(raw_bytes: bytes) -> dict[str, pd.DataFrame]:
    """Parse Kenneth French monthly Value-Weighted and Equal-Weighted beta portfolios."""
    with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
        csv_name = zf.namelist()[0]
        text = zf.read(csv_name).decode("latin-1")
    lines = text.splitlines()

    vw_header_idx: int | None = None
    ew_header_idx: int | None = None

    for i, line in enumerate(lines):
        if "Value Weighted Returns -- Monthly" in line:
            vw_header_idx = i + 1
        elif "Equal Weighted Returns -- Monthly" in line:
            ew_header_idx = i + 1

    if vw_header_idx is None or ew_header_idx is None:
        raise ValueError("Could not locate monthly VW/EW headers in Ken French BETA CSV")

    return {
        "vw": _parse_kf_monthly_block(lines, vw_header_idx),
        "ew": _parse_kf_monthly_block(lines, ew_header_idx),
    }


def rnum(val: float, digits: int = 5) -> float:
    """Round finite float cleanly, raising on NaN/Inf."""
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"Non-finite numeric value encountered: {val}")
    return round(f, digits)


def compute_drawdown_stats(series: pd.Series) -> tuple[pd.Series, float, str, str]:
    """Compute cumulative wealth drawdown series and max drawdown peak/trough."""
    wealth = (1.0 + series).cumprod()
    running_peak = wealth.cummax()
    dd = (wealth / running_peak) - 1.0
    trough_ym = str(dd.idxmin())
    max_dd = float(dd.loc[trough_ym])
    peak_ym = str(wealth.loc[:trough_ym].idxmax())
    return dd, max_dd, peak_ym, trough_ym


def compute_moments(series: pd.Series) -> dict[str, Any]:
    """Compute monthly and annualized moments, Sharpe, t-stat, and drawdown."""
    s = series.dropna().astype(float)
    n = int(len(s))
    if n < 2:
        raise ValueError(f"Insufficient observations for moments: n={n}")

    mean_m = float(s.mean())
    sd_m = float(s.std(ddof=1))
    sharpe_m = mean_m / sd_m if sd_m > 0 else 0.0
    t_res = stats.ttest_1samp(s.to_numpy(), 0.0)
    t_stat = float(t_res.statistic)
    p_val = float(t_res.pvalue)
    skew = float(stats.skew(s.to_numpy(), bias=False)) if n >= 3 else 0.0
    kurt = float(stats.kurtosis(s.to_numpy(), bias=False)) if n >= 4 else 0.0

    wealth_end = float((1.0 + s).prod())
    cagr = (wealth_end ** (12.0 / n) - 1.0) if wealth_end > 0 else -1.0
    _, max_dd, peak_ym, trough_ym = compute_drawdown_stats(s)

    return {
        "nMonths": n,
        "meanMonthly": rnum(mean_m, 6),
        "sdMonthly": rnum(sd_m, 6),
        "annReturn": rnum(mean_m * 12.0, 5),
        "annVol": rnum(sd_m * math.sqrt(12.0), 5),
        "cagr": rnum(cagr, 5),
        "sharpeMonthly": rnum(sharpe_m, 4),
        "sharpeAnnual": rnum(sharpe_m * math.sqrt(12.0), 4),
        "tStat": rnum(t_stat, 3),
        "pValue": rnum(p_val, 5),
        "skewness": rnum(skew, 3),
        "kurtosis": rnum(kurt, 3),
        "minMonthly": rnum(float(s.min()), 5),
        "maxMonthly": rnum(float(s.max()), 5),
        "hitRate": rnum(float((s > 0).mean()), 4),
        "maxDrawdown": rnum(max_dd, 5),
        "maxDrawdownPeak": peak_ym,
        "maxDrawdownTrough": trough_ym,
    }


def compute_capm_ols(y: pd.Series, mkt_rf: pd.Series) -> dict[str, float]:
    """Run CAPM time-series OLS regression: y = alpha + beta * Mkt-RF."""
    df = pd.concat([y.rename("y"), mkt_rf.rename("mkt")], axis=1).dropna()
    X = sm.add_constant(df["mkt"])
    model = sm.OLS(df["y"], X).fit()
    alpha = float(model.params["const"])
    return {
        "nMonths": int(len(df)),
        "alpha": rnum(alpha, 6),
        "alphaAnnual": rnum(alpha * 12.0, 5),
        "alphaTStat": rnum(float(model.tvalues["const"]), 3),
        "alphaPValue": rnum(float(model.pvalues["const"]), 5),
        "betaMkt": rnum(float(model.params["mkt"]), 4),
        "betaMktTStat": rnum(float(model.tvalues["mkt"]), 3),
        "betaMktPValue": rnum(float(model.pvalues["mkt"]), 5),
        "r2Pct": rnum(float(model.rsquared * 100.0), 3),
        "rmse": rnum(float(math.sqrt(model.mse_resid)), 5),
    }


def compute_ff3_ols(
    y: pd.Series, mkt_rf: pd.Series, smb: pd.Series, hml: pd.Series
) -> dict[str, float]:
    """Run Fama-French 3-factor OLS regression: y = alpha + bM*Mkt + bS*SMB + bH*HML."""
    df = pd.concat(
        [y.rename("y"), mkt_rf.rename("mkt"), smb.rename("smb"), hml.rename("hml")],
        axis=1,
    ).dropna()
    X = sm.add_constant(df[["mkt", "smb", "hml"]])
    model = sm.OLS(df["y"], X).fit()
    alpha = float(model.params["const"])
    return {
        "nMonths": int(len(df)),
        "alpha": rnum(alpha, 6),
        "alphaAnnual": rnum(alpha * 12.0, 5),
        "alphaTStat": rnum(float(model.tvalues["const"]), 3),
        "alphaPValue": rnum(float(model.pvalues["const"]), 5),
        "betaMkt": rnum(float(model.params["mkt"]), 4),
        "betaMktTStat": rnum(float(model.tvalues["mkt"]), 3),
        "betaSmb": rnum(float(model.params["smb"]), 4),
        "betaSmbTStat": rnum(float(model.tvalues["smb"]), 3),
        "betaHml": rnum(float(model.params["hml"]), 4),
        "betaHmlTStat": rnum(float(model.tvalues["hml"]), 3),
        "r2Pct": rnum(float(model.rsquared * 100.0), 3),
        "r2AdjPct": rnum(float(model.rsquared_adj * 100.0), 3),
        "rmse": rnum(float(math.sqrt(model.mse_resid)), 5),
    }


def compute_rolling_60m(
    bab: pd.Series, mkt_rf: pd.Series, window: int = 60
) -> dict[str, list[Any]]:
    """Compute rolling 60-month annualized Sharpe, CAPM alpha, and CAPM beta."""
    df = pd.concat([bab.rename("bab"), mkt_rf.rename("mkt")], axis=1).dropna()
    dates = df.index.tolist()
    y_arr = df["bab"].to_numpy(dtype=float)
    x_arr = df["mkt"].to_numpy(dtype=float)

    out_dates: list[str] = []
    sharpe_ann: list[float] = []
    alpha_ann: list[float] = []
    beta_mkt: list[float] = []

    sqrt12 = math.sqrt(12.0)
    for i in range(window - 1, len(df)):
        yw = y_arr[i - window + 1 : i + 1]
        xw = x_arr[i - window + 1 : i + 1]
        y_mean = float(yw.mean())
        y_sd = float(yw.std(ddof=1))
        sr = (y_mean / y_sd) * sqrt12 if y_sd > 0 else 0.0

        x_mean = float(xw.mean())
        dx = xw - x_mean
        denom = float(np.dot(dx, dx))
        beta = float(np.dot(dx, yw - y_mean) / denom) if denom > 0 else 0.0
        alpha = (y_mean - beta * x_mean) * 12.0

        out_dates.append(dates[i])
        sharpe_ann.append(rnum(sr, 3))
        alpha_ann.append(rnum(alpha, 4))
        beta_mkt.append(rnum(beta, 3))

    return {
        "dates": out_dates,
        "sharpeAnnual": sharpe_ann,
        "capmAlphaAnnual": alpha_ann,
        "capmBeta": beta_mkt,
    }


def evaluate_window(
    y: pd.Series, mkt_rf: pd.Series, smb: pd.Series, hml: pd.Series
) -> dict[str, Any]:
    """Compute moments, CAPM, and FF3 regressions on aligned series."""
    aligned = pd.concat(
        [y.rename("y"), mkt_rf.rename("mkt"), smb.rename("smb"), hml.rename("hml")],
        axis=1,
    ).dropna()
    return {
        "startMonth": str(aligned.index[0]),
        "endMonth": str(aligned.index[-1]),
        "nMonths": int(len(aligned)),
        "moments": compute_moments(aligned["y"]),
        "capm": compute_capm_ols(aligned["y"], aligned["mkt"]),
        "ff3": compute_ff3_ols(aligned["y"], aligned["mkt"], aligned["smb"], aligned["hml"]),
    }


def compute_recent_perf(series: pd.Series) -> dict[str, Any]:
    """Compute latest month, YTD, trailing 12M, and trailing 36M annualized returns."""
    s = series.dropna().astype(float)
    latest_ym = str(s.index[-1])
    latest_year = latest_ym[:4]
    ytd_slice = s.loc[s.index.str.startswith(latest_year)]
    t12 = s.iloc[-12:]
    t36 = s.iloc[-36:]
    t36_cum = float((1.0 + t36).prod())
    t36_ann = (t36_cum ** (12.0 / len(t36)) - 1.0) if t36_cum > 0 else -1.0

    return {
        "latestMonth": latest_ym,
        "latestMonthReturn": rnum(float(s.iloc[-1]), 5),
        "ytdYear": latest_year,
        "ytdReturn": rnum(float((1.0 + ytd_slice).prod() - 1.0), 5),
        "trailing12mReturn": rnum(float((1.0 + t12).prod() - 1.0), 5),
        "trailing36mAnnReturn": rnum(t36_ann, 5),
    }


def load_classroom_baseline() -> dict[str, Any]:
    """Read frozen summary_tables.json without modifying it."""
    raw = json.loads(SUMMARY_TABLES_PATH.read_text(encoding="utf-8"))
    bab_t1 = raw["table_1_excess_returns"]["BettingAgainstBeta"]
    bab_t2 = raw["table_2_capm_ols"]["BettingAgainstBeta"]
    bab_t3 = raw["table_3_ff3_ols"]["BettingAgainstBeta"]
    return {
        "sourceNotebook": raw["source_notebook"],
        "startMonth": raw["sample"]["portfolio_start_month"],
        "endMonth": raw["sample"]["portfolio_end_month"],
        "nMonths": raw["sample"]["portfolio_months"],
        "crspStockMonths": raw["sample"]["crsp_stock_months_with_valid_beta"],
        "formula": raw["sample"]["bab_formula"],
        "weighting": raw["sample"]["weighting"],
        "babMoments": {
            "meanMonthly": bab_t1["mean"],
            "sdMonthly": bab_t1["sd"],
            "sharpeMonthly": bab_t1["sharpe_ratio_monthly"],
            "sharpeAnnual": rnum(bab_t1["sharpe_ratio_monthly"] * math.sqrt(12.0), 3),
            "tStat": bab_t1["t_stat"],
            "skewness": bab_t1["skewness"],
            "kurtosis": bab_t1["kurtosis"],
        },
        "babCapm": {
            "alphaMonthly": bab_t2["alpha"],
            "alphaAnnual": rnum(bab_t2["alpha"] * 12.0, 4),
            "alphaTStat": bab_t2["alpha_t_stat"],
            "betaMkt": bab_t2["beta"],
            "betaMktTStat": bab_t2["beta_t_stat"],
            "r2Pct": bab_t2["r2_pct"],
        },
        "babFf3": {
            "alphaMonthly": bab_t3["alpha"],
            "alphaAnnual": rnum(bab_t3["alpha"] * 12.0, 4),
            "alphaTStat": bab_t3["alpha_t_stat"],
            "betaMkt": bab_t3["beta_mkt"],
            "betaSmb": bab_t3["beta_smb"],
            "betaHml": bab_t3["beta_hml"],
            "r2Pct": bab_t3["r2_pct"],
        },
    }


def assert_no_nans(obj: Any, path: str = "root") -> None:
    """Recursively ensure the serialized JSON contains zero NaN/Inf/None floats."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert_no_nans(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            assert_no_nans(v, f"{path}[{i}]")
    elif isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"Non-finite float at {path}: {obj}")
    elif obj is None:
        raise ValueError(f"Unexpected null at {path}")


def build_payload() -> dict[str, Any]:
    """Fetch all 3 live sources and assemble the compact dashboard JSON payload."""
    print("Fetching AQR BAB Equity Factors workbook...")
    aqr_data = load_aqr_data(fetch_bytes(AQR_BAB_URL))

    print("Fetching Kenneth French Beta-Sorted Portfolios...")
    kf_beta = load_kf_beta_portfolios(fetch_bytes(KF_BETA_URL))

    print("Fetching Kenneth French 3-Factor Research Data...")
    kf_ff3 = load_kf_ff3(fetch_bytes(KF_FF3_URL))

    aqr_bab = aqr_data["BAB Factors"]
    aqr_mkt = aqr_data["MKT"]
    aqr_smb = aqr_data["SMB"]
    aqr_hml = aqr_data["HML FF"]

    # 1. AQR Regional BAB Factors (full-sample + post-2023 out-of-sample)
    aqr_regions_out: dict[str, Any] = {}
    for key, col, label in AQR_REGIONS:
        bab_s = aqr_bab[col].dropna()
        if col == "USA":
            # Use Ken French US factors for direct alignment with BAFI-508 US regressions
            mkt_s = kf_ff3["Mkt-RF"]
            smb_s = kf_ff3["SMB"]
            hml_s = kf_ff3["HML"]
            factor_source = "Ken French US FF3"
        else:
            mkt_s = aqr_mkt[col]
            smb_s = aqr_smb[col]
            hml_s = aqr_hml[col]
            factor_source = f"AQR {col} MKT/SMB/HML FF"

        oos_bab = bab_s.loc[bab_s.index >= OOS_START]
        aqr_regions_out[key] = {
            "label": label,
            "aqrColumn": col,
            "factorSource": factor_source,
            "startMonth": str(bab_s.index[0]),
            "endMonth": str(bab_s.index[-1]),
            "nMonths": int(len(bab_s)),
            "fullSample": evaluate_window(bab_s, mkt_s, smb_s, hml_s),
            "post2023": evaluate_window(oos_bab, mkt_s, smb_s, hml_s),
            "recent": compute_recent_perf(bab_s),
        }

    # 2. Kenneth French Beta-Sorted Quintiles (VW and EW, excess of RF + Lo20-Hi20)
    kf_out: dict[str, Any] = {}
    rf = kf_ff3["RF"]
    mkt_rf = kf_ff3["Mkt-RF"]
    smb = kf_ff3["SMB"]
    hml = kf_ff3["HML"]

    for mode, key_name in [("vw", "valueWeighted"), ("ew", "equalWeighted")]:
        df_p = kf_beta[mode][KF_QUINTILE_COLS].dropna()
        quintiles_list: list[dict[str, Any]] = []
        for col in KF_QUINTILE_COLS:
            ex_ret = (df_p[col] - rf).dropna()
            ex_oos = ex_ret.loc[ex_ret.index >= OOS_START]
            quintiles_list.append(
                {
                    "name": col,
                    "isSpread": False,
                    "fullSample": evaluate_window(ex_ret, mkt_rf, smb, hml),
                    "post2023": evaluate_window(ex_oos, mkt_rf, smb, hml),
                }
            )
        # Self-financing Low-minus-High Beta quintile spread (no RF subtraction needed)
        spread = (df_p["Lo 20"] - df_p["Hi 20"]).dropna()
        spread_oos = spread.loc[spread.index >= OOS_START]
        quintiles_list.append(
            {
                "name": "Lo 20 - Hi 20",
                "isSpread": True,
                "fullSample": evaluate_window(spread, mkt_rf, smb, hml),
                "post2023": evaluate_window(spread_oos, mkt_rf, smb, hml),
            }
        )
        kf_out[key_name] = {"quintiles": quintiles_list}

    kf_vw_dates = kf_beta["vw"][KF_QUINTILE_COLS].dropna().index
    kf_oos_dates = kf_vw_dates[kf_vw_dates >= OOS_START]
    kf_section = {
        "startMonth": str(kf_vw_dates[0]),
        "endMonth": str(kf_vw_dates[-1]),
        "nMonths": int(len(kf_vw_dates)),
        "oosStartMonth": str(kf_oos_dates[0]),
        "oosEndMonth": str(kf_oos_dates[-1]),
        "oosMonths": int(len(kf_oos_dates)),
        **kf_out,
    }

    # 3. Time Series for Interactive Charts
    usa_aligned = pd.concat(
        [aqr_bab["USA"].rename("bab"), mkt_rf.rename("mkt")], axis=1
    ).dropna()
    usa_cum = (1.0 + usa_aligned["bab"]).cumprod()
    mkt_cum = (1.0 + usa_aligned["mkt"]).cumprod()
    usa_dd, _, _, _ = compute_drawdown_stats(usa_aligned["bab"])

    rolling_60m = compute_rolling_60m(usa_aligned["bab"], usa_aligned["mkt"], window=60)

    # Common overlap across 5 major AQR regions (USA, Global, CAN, Europe, Pacific)
    reg_cols = ["USA", "Global", "CAN", "Europe", "Pacific"]
    reg_df = aqr_bab[reg_cols].dropna()
    aqr_regions_cum: dict[str, Any] = {"dates": reg_df.index.tolist()}
    for col in reg_cols:
        aqr_regions_cum[col] = [rnum(v, 4) for v in (1.0 + reg_df[col]).cumprod().tolist()]

    # Post-2023 Out-of-Sample Cumulative Growth (anchored at 2023-12 = 1.0000)
    kf_vw_spread = (kf_beta["vw"]["Lo 20"] - kf_beta["vw"]["Hi 20"]).rename("kfVw")
    kf_ew_spread = (kf_beta["ew"]["Lo 20"] - kf_beta["ew"]["Hi 20"]).rename("kfEw")
    oos_df = pd.concat(
        [
            aqr_bab["USA"].rename("aqrUsa"),
            aqr_bab["Global"].rename("aqrGlobal"),
            aqr_bab["CAN"].rename("aqrCan"),
            aqr_bab["Europe"].rename("aqrEurope"),
            aqr_bab["Pacific"].rename("aqrPacific"),
            kf_vw_spread,
            kf_ew_spread,
            mkt_rf.rename("mktRf"),
        ],
        axis=1,
    ).dropna()
    oos_df = oos_df.loc[oos_df.index >= OOS_START]
    oos_cum: dict[str, Any] = {"dates": [OOS_CUTOFF] + oos_df.index.tolist()}
    for col in oos_df.columns:
        vals = [1.0] + [rnum(v, 4) for v in (1.0 + oos_df[col]).cumprod().tolist()]
        oos_cum[col] = vals

    # Ken French Quintiles Cumulative Growth (total returns, 1963-07 to latest)
    kf_vw_clean = kf_beta["vw"][KF_QUINTILE_COLS].dropna()
    kf_ew_clean = kf_beta["ew"][KF_QUINTILE_COLS].dropna()
    kf_common_idx = kf_vw_clean.index.intersection(kf_ew_clean.index)
    kf_vw_clean = kf_vw_clean.loc[kf_common_idx]
    kf_ew_clean = kf_ew_clean.loc[kf_common_idx]
    kf_quintiles_cum = {
        "dates": kf_common_idx.tolist(),
        "vw": {
            col: [rnum(v, 3) for v in (1.0 + kf_vw_clean[col]).cumprod().tolist()]
            for col in KF_QUINTILE_COLS
        },
        "ew": {
            col: [rnum(v, 3) for v in (1.0 + kf_ew_clean[col]).cumprod().tolist()]
            for col in KF_QUINTILE_COLS
        },
    }

    # 4. Market Regime Analysis (extending BAFI-508 regimes through live 2026 data)
    regimes_out: list[dict[str, Any]] = []
    for rid, rlabel, rstart, rend in REGIME_WINDOWS:
        sub = usa_aligned.loc[(usa_aligned.index >= rstart) & (usa_aligned.index <= rend)]
        if len(sub) < 6:
            continue
        bab_m = compute_moments(sub["bab"])
        mkt_m = compute_moments(sub["mkt"])
        regimes_out.append(
            {
                "id": rid,
                "label": rlabel,
                "startMonth": str(sub.index[0]),
                "endMonth": str(sub.index[-1]),
                "nMonths": int(len(sub)),
                "babCumReturn": rnum(float((1.0 + sub["bab"]).prod() - 1.0), 4),
                "mktCumReturn": rnum(float((1.0 + sub["mkt"]).prod() - 1.0), 4),
                "babAnnReturn": bab_m["annReturn"],
                "mktAnnReturn": mkt_m["annReturn"],
                "babSharpe": bab_m["sharpeAnnual"],
                "mktSharpe": mkt_m["sharpeAnnual"],
                "babMaxDrawdown": bab_m["maxDrawdown"],
                "mktMaxDrawdown": mkt_m["maxDrawdown"],
            }
        )

    now_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    usa_bab_valid = aqr_bab["USA"].dropna()
    payload: dict[str, Any] = {
        "meta": {
            "schemaVersion": "1.0.0",
            "refreshedAt": now_utc,
            "oosCutoff": OOS_CUTOFF,
            "oosStart": OOS_START,
            "sources": {
                "aqr_bab": {
                    "name": "AQR Betting Against Beta: Equity Factors (Monthly)",
                    "url": AQR_BAB_URL,
                    "startMonth": str(usa_bab_valid.index[0]),
                    "latestMonth": str(usa_bab_valid.index[-1]),
                    "months": int(len(usa_bab_valid)),
                },
                "kf_beta": {
                    "name": "Kenneth R. French Portfolios Formed on Beta (Monthly)",
                    "url": KF_BETA_URL,
                    "startMonth": str(kf_vw_dates[0]),
                    "latestMonth": str(kf_vw_dates[-1]),
                    "months": int(len(kf_vw_dates)),
                },
                "kf_ff3": {
                    "name": "Kenneth R. French 3 Research Data Factors (Monthly)",
                    "url": KF_FF3_URL,
                    "startMonth": str(kf_ff3.index[0]),
                    "latestMonth": str(kf_ff3.index[-1]),
                    "months": int(len(kf_ff3)),
                },
                "classroom_baseline": {
                    "name": "UBC Sauder BAFI-508 CRSP Replication (Frozen)",
                    "file": "summary_tables.json",
                    "startMonth": "1930-06",
                    "latestMonth": "2023-12",
                    "months": 1123,
                },
            },
        },
        "classroomBaseline": load_classroom_baseline(),
        "aqrRegions": aqr_regions_out,
        "kenFrenchBeta": kf_section,
        "regimes": regimes_out,
        "series": {
            "aqrUsa": {
                "dates": usa_aligned.index.tolist(),
                "babCum": [rnum(v, 3) for v in usa_cum.tolist()],
                "mktCum": [rnum(v, 3) for v in mkt_cum.tolist()],
                "drawdown": [rnum(v, 4) for v in usa_dd.tolist()],
            },
            "rolling60m": rolling_60m,
            "aqrRegionsCum": aqr_regions_cum,
            "oosCum": oos_cum,
            "kfQuintilesCum": kf_quintiles_cum,
        },
    }

    assert_no_nans(payload)
    return payload


def main() -> None:
    payload = build_payload()
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, separators=(",", ":"), allow_nan=False)
    size_bytes = len(serialized.encode("utf-8"))
    if size_bytes > MAX_JSON_BYTES:
        raise RuntimeError(
            f"Output JSON size {size_bytes:,} bytes exceeds {MAX_JSON_BYTES:,} byte budget"
        )
    OUTPUT_PATH.write_text(serialized + "\n", encoding="utf-8")

    usa_full = payload["aqrRegions"]["USA"]["fullSample"]
    usa_oos = payload["aqrRegions"]["USA"]["post2023"]
    print(f"Wrote {OUTPUT_PATH} ({size_bytes:,} bytes, {size_bytes / 1024:.1f} KB)")
    print(
        f"Latest months -> AQR: {payload['meta']['sources']['aqr_bab']['latestMonth']}, "
        f"KF Beta: {payload['meta']['sources']['kf_beta']['latestMonth']}, "
        f"KF FF3: {payload['meta']['sources']['kf_ff3']['latestMonth']}"
    )
    print(
        f"AQR USA Full ({usa_full['startMonth']}..{usa_full['endMonth']}, N={usa_full['nMonths']}): "
        f"AnnRet={usa_full['moments']['annReturn']*100:.2f}%, "
        f"Sharpe={usa_full['moments']['sharpeAnnual']:.2f}, "
        f"CAPM Alpha={usa_full['capm']['alphaAnnual']*100:.2f}% (t={usa_full['capm']['alphaTStat']:.2f}), "
        f"FF3 Alpha={usa_full['ff3']['alphaAnnual']*100:.2f}% (t={usa_full['ff3']['alphaTStat']:.2f})"
    )
    print(
        f"AQR USA OOS  ({usa_oos['startMonth']}..{usa_oos['endMonth']}, N={usa_oos['nMonths']}): "
        f"AnnRet={usa_oos['moments']['annReturn']*100:.2f}%, "
        f"Sharpe={usa_oos['moments']['sharpeAnnual']:.2f}, "
        f"CAPM Alpha={usa_oos['capm']['alphaAnnual']*100:.2f}% (t={usa_oos['capm']['alphaTStat']:.2f}), "
        f"FF3 Alpha={usa_oos['ff3']['alphaAnnual']*100:.2f}% (t={usa_oos['ff3']['alphaTStat']:.2f})"
    )


if __name__ == "__main__":
    main()
