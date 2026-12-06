"""站點狀態資料：讀 TDX 每日 parquet／收集器 CSV，統一成 long table，並補成固定時間格點。

統一欄位：station_id (int32), ts (Asia/Taipei), rent, return, rent_general, rent_electric, in_service (bool)
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.dataset as ds

ROOT = Path(__file__).resolve().parents[2]
TDX_DIR = ROOT / "data" / "tdx_history" / "parquet"
COLLECTOR_DIR = ROOT / "data" / "status"
SNAPSHOT = ROOT / "data" / "raw" / "youbike_realtime_20261119_0930.json"
TZ = "Asia/Taipei"

URBAN_DISTRICTS = ["中區", "東區", "西區", "南區", "北區", "西屯區", "南屯區", "北屯區"]
DAY_START_HOUR = 6  # 一天從 06:00 起算，00:00–05:59 算前一天


def _dates(start, end) -> list[dt.date]:
    d0, d1 = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    return [d0 + dt.timedelta(days=i) for i in range((d1 - d0).days + 1)]


def load_stations(snapshot: str | Path = SNAPSHOT) -> pd.DataFrame:
    """站點靜態資料（來自即時 API 快照）：station_id, name, sarea, tot, lat, lng, act, urban。"""
    st = pd.DataFrame(json.load(open(snapshot, encoding="utf-8")))
    out = pd.DataFrame({
        "station_id": st["sno"].astype("int32"),
        "name": st["sna"].str.replace("YouBike2.0_", "", regex=False),
        "sarea": st["sarea"],
        "tot": pd.to_numeric(st["tot"]).astype("int16"),
        "lat": pd.to_numeric(st["lat"]),
        "lng": pd.to_numeric(st["lng"]),
        "act": pd.to_numeric(st["act"]).astype("int8"),
    })
    out["urban"] = out["sarea"].isin(URBAN_DISTRICTS)
    return out


def load_tdx(start, end, stations=None, tdx_dir: Path = TDX_DIR) -> pd.DataFrame:
    """讀 TDX 每日 parquet（含 start、end 兩日，台灣日期）。stations 給站號清單可只讀部分站。"""
    files = [tdx_dir / f"{d}.parquet" for d in _dates(start, end)]
    missing = [f.stem for f in files if not f.exists()]
    files = [f for f in files if f.exists()]
    if missing:
        print(f"[load_tdx] 缺 {len(missing)} 天：{', '.join(missing[:10])}{' …' if len(missing) > 10 else ''}")
    if not files:
        return pd.DataFrame(columns=["station_id", "ts", "rent", "return", "rent_general",
                                     "rent_electric", "in_service"])
    flt = ds.field("station_id").isin(list(stations)) if stations is not None else None
    df = ds.dataset(files, format="parquet").to_table(filter=flt).to_pandas()
    # TDX 偶爾整批重複回傳（如 2026-10-14 有 745,200 列完全重複），同站同時間只留一筆
    df = df.drop_duplicates(["station_id", "ts"], keep="last").reset_index(drop=True)
    df["in_service"] = df.pop("service_status").astype(str).eq("正常營運")
    df["ts"] = df["ts"].dt.tz_convert(TZ)
    return df


def load_collector(start, end, collector_dir: Path = COLLECTOR_DIR) -> pd.DataFrame:
    """讀 scripts/collect_taichung_realtime.py 的每日 CSV，轉成統一欄位。"""
    parts = []
    for d in _dates(start, end):
        f = collector_dir / f"{d:%Y%m%d}.csv"
        if f.exists():
            parts.append(pd.read_csv(f, dtype={"mday": str}))
    if not parts:
        return pd.DataFrame(columns=["station_id", "ts", "rent", "return", "rent_general",
                                     "rent_electric", "in_service"])
    raw = pd.concat(parts, ignore_index=True)
    return pd.DataFrame({
        "station_id": raw["sno"].astype("int32"),
        "ts": pd.to_datetime(raw["mday"], format="%Y%m%d%H%M%S").dt.tz_localize(TZ),
        "rent": raw["sbi"].astype("int16"),
        "return": raw["bemp"].astype("int16"),
        "rent_general": raw["sbi_2_0"].fillna(0).astype("int16"),
        "rent_electric": raw["sbi_2_0E"].fillna(0).astype("int16"),
        "in_service": raw["act"].eq(1),
    }).drop_duplicates(["station_id", "ts"])


def load_status(start, end, stations=None, source: str = "tdx") -> pd.DataFrame:
    """主要入口：回傳 long table，依 station_id, ts 排序、同站同時間去重。

    source: "tdx"、"collector" 或 "both"（同站同時間以 TDX 為準）。
    """
    parts = []
    if source in ("tdx", "both"):
        parts.append(load_tdx(start, end, stations).assign(source="tdx"))
    if source in ("collector", "both"):
        c = load_collector(start, end)
        if stations is not None:
            c = c[c["station_id"].isin(list(stations))]
        parts.append(c.assign(source="collector"))
    df = pd.concat(parts, ignore_index=True)
    df = (df.sort_values(["station_id", "ts", "source"], ascending=[True, True, False])
            .drop_duplicates(["station_id", "ts"]).reset_index(drop=True))
    df["source"] = df["source"].astype("category")
    return df


def service_date(ts: pd.Series) -> pd.Series:
    """營運日：06:00 起算，凌晨 00:00–05:59 歸前一天。"""
    return (ts - pd.Timedelta(hours=DAY_START_HOUR)).dt.date


def to_grid(df: pd.DataFrame, freq: str = "5min", max_ffill: str | None = "60min") -> pd.DataFrame:
    """補成每站固定時間格點（左閉，取該格點當下最後一筆狀態 = 前值填補）。

    - 每個格點的值 = 該時刻以前最近一筆紀錄（as-of）。
    - filled = 該格點區間內沒有新紀錄；stale_min = 距最近一筆紀錄的分鐘數。
    - 距最近一筆超過 max_ffill 的格點設為 NaN（視為缺資料），None 表示不限。
    格點範圍：每站第一筆所在日期 00:00 到最後一筆所在日期 23:55。
    """
    cols = ["rent", "return", "rent_general", "rent_electric", "in_service"]
    f = pd.Timedelta(freq)
    out = []
    for sid, g in df.groupby("station_id", sort=True):
        g = g.sort_values("ts")
        lo = g["ts"].iloc[0].normalize()
        hi = g["ts"].iloc[-1].normalize() + pd.Timedelta(days=1) - f
        grid = pd.DataFrame({"ts": pd.date_range(lo, hi, freq=freq).astype(g["ts"].dtype)})
        m = pd.merge_asof(grid, g[["ts"] + cols].assign(obs_ts=g["ts"]), on="ts", direction="backward")
        m["stale_min"] = (m["ts"] - m["obs_ts"]).dt.total_seconds() / 60
        m["filled"] = m["stale_min"] >= f.total_seconds() / 60
        if max_ffill is not None:
            bad = m["stale_min"].isna() | (m["stale_min"] > pd.Timedelta(max_ffill).total_seconds() / 60)
            m.loc[bad, cols] = np.nan
        m.insert(0, "station_id", np.int32(sid))
        out.append(m.drop(columns="obs_ts"))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()
