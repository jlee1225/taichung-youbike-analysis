"""資料品質：每站 × 日的觀測統計，彙整成每站品質表與排除清單。

只看營運時段 06:00–24:00（同 metrics 的定義）。逐日計算，避免一次讀入整年。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW_START_H, WINDOW_END_H = 6, 24
SLOT_MIN = 5
N_SLOTS = (WINDOW_END_H - WINDOW_START_H) * 60 // SLOT_MIN  # 216

# 排除門檻
MIN_VALID_DAY_SHARE = 0.8     # 有效天數 / 期間天數
MIN_SLOT_COVERAGE = 0.9       # 一天 5 分鐘格有觀測的比例，達到才算「有效日」（僅密集資料）
MAX_GAP_MIN = 60              # 一天內最長無資料間隔超過 60 分 → 非有效日
DOCK_CHANGE = 5               # 有效柱數（可借+可還）日最大值變動 ≥ 5 → 疑似柱數變動
MIN_IN_SERVICE = 0.9          # 營運中觀測比例
CITYWIDE_OUTAGE_SHARE = 0.5   # 全市站日平均營運中比例低於此 → 全市停駛日，整天不列入評估


def daily_station_stats(df: pd.DataFrame, day) -> pd.DataFrame:
    """單日原始紀錄（load_tdx 輸出）→ 每站一列的觀測統計。day 為台灣日期。"""
    day = pd.Timestamp(day).tz_localize("Asia/Taipei") if pd.Timestamp(day).tzinfo is None else pd.Timestamp(day)
    w0 = day + pd.Timedelta(hours=WINDOW_START_H)
    w1 = day + pd.Timedelta(hours=WINDOW_END_H)
    d = df[(df["ts"] >= w0) & (df["ts"] < w1)].sort_values(["station_id", "ts"])
    if d.empty:
        return pd.DataFrame()
    # 停止營運時可借、可還都回報 0，柱數只看營運中的紀錄（否則全市停駛日會被當成柱數歸零）
    cap = (d["rent"] + d["return"]).where(d["in_service"].astype(bool)).rename("cap")
    g = d.assign(cap=cap).groupby("station_id")
    out = g.agg(n_obs=("ts", "size"), first_ts=("ts", "min"), last_ts=("ts", "max"),
                cap_min=("cap", "min"), cap_max=("cap", "max"), cap_median=("cap", "median"),
                in_service_share=("in_service", "mean"))
    # 最長無資料間隔：站內相鄰紀錄差，加上 06:00→第一筆、最後一筆→24:00
    gap = d.groupby("station_id")["ts"].diff().dt.total_seconds() / 60
    out["max_gap_min"] = np.maximum.reduce([
        gap.groupby(d["station_id"]).max().reindex(out.index).fillna(0).values,
        ((out["first_ts"] - w0).dt.total_seconds() / 60).values,
        ((w1 - out["last_ts"]).dt.total_seconds() / 60).values,
    ])
    slot = d["ts"].dt.floor(f"{SLOT_MIN}min")
    out["slot_coverage"] = slot.groupby(d["station_id"]).nunique().reindex(out.index) / N_SLOTS
    out["median_gap_min"] = gap.groupby(d["station_id"]).median().reindex(out.index)
    out.insert(0, "date", day.date())
    return out.drop(columns=["first_ts", "last_ts"]).reset_index()


def classify_days(daily: pd.DataFrame) -> pd.DataFrame:
    """依全市中位間隔判斷每天是「密集」（約每分鐘）還是「稀疏」資料。"""
    by_day = daily.groupby("date").agg(stations=("station_id", "nunique"),
                                       obs_per_station=("n_obs", "median"),
                                       median_gap_min=("median_gap_min", "median"),
                                       in_service_share=("in_service_share", "mean"),
                                       slot_cov_median=("slot_coverage", "median"))
    by_day["density"] = np.where(by_day["median_gap_min"] <= 2, "dense", "sparse")
    # 全市多數站整天停止營運（例如 2026-10-23 00:20 起，薔琵颱風全市可借＝可還＝0），不是單站問題，整天排除
    by_day["citywide_outage"] = by_day["in_service_share"] < CITYWIDE_OUTAGE_SHARE
    # 全市資料缺漏：TDX 整段沒有回傳（例如 2026-11-19 00–10 時、11-25 07–11 時），一般站都達不到有效日標準。
    # 只看密集期；停駛日另計。
    by_day["citywide_gap"] = ((by_day["density"] == "dense") & (by_day["slot_cov_median"] < MIN_SLOT_COVERAGE)
                              & ~by_day["citywide_outage"])
    return by_day.reset_index()


def station_quality(daily: pd.DataFrame, stations: pd.DataFrame, dates: list) -> pd.DataFrame:
    """彙整每站品質並標記排除原因。daily 只放要評估的日期（例如密集期）。"""
    n_days = len(dates)
    d = daily[daily["date"].isin(dates)].copy()
    d["valid_day"] = (d["slot_coverage"] >= MIN_SLOT_COVERAGE) & (d["max_gap_min"] <= MAX_GAP_MIN)
    q = d.groupby("station_id").agg(
        days_with_data=("date", "nunique"), valid_days=("valid_day", "sum"),
        slot_coverage=("slot_coverage", "mean"), max_gap_min=("max_gap_min", "max"),
        cap_max_min=("cap_max", "min"), cap_max_max=("cap_max", "max"),
        cap_median=("cap_median", "median"), in_service_share=("in_service_share", "mean"),
    ).reset_index()
    q = stations.merge(q, on="station_id", how="outer", indicator=True)
    q["in_snapshot"] = q["_merge"].ne("right_only")
    q["in_tdx"] = q["_merge"].ne("left_only")
    q = q.drop(columns="_merge")
    q["valid_day_share"] = q["valid_days"].fillna(0) / n_days
    q["cap_change"] = q["cap_max_max"] - q["cap_max_min"]
    q["cap_vs_tot"] = q["cap_median"] - q["tot"]  # 負值 = 平常有故障柱／車

    reasons, notes = [], []
    for r in q.itertuples():
        rs = []
        # act 是快照當下（2026-11-19）狀態，不代表分析期間；只當備註，期間內是否營運看 TDX 的 in_service_share
        notes.append("快照時 act≠1（目前停用）" if r.in_snapshot and r.act != 1 else "")
        if not r.in_tdx:
            rs.append("TDX 無資料（期間後新設？）")
        if not r.in_snapshot:
            rs.append("快照無此站（已裁撤？無柱數與座標）")
        if r.in_tdx and r.valid_day_share < MIN_VALID_DAY_SHARE:
            rs.append(f"有效天數不足（{int(r.valid_days)}/{n_days}）")
        if r.in_tdx and r.cap_change >= DOCK_CHANGE:
            rs.append(f"柱數疑似變動（可借+可還 日最大值差 {int(r.cap_change)}）")
        if r.in_tdx and r.in_service_share < MIN_IN_SERVICE:
            rs.append(f"停止營運比例高（營運 {r.in_service_share:.0%}）")
        reasons.append("；".join(rs))
    q["exclude_reason"] = reasons
    q["note"] = notes
    q["exclude"] = q["exclude_reason"].ne("")
    return q
