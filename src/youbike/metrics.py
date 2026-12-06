"""站點服務指標（Phase 2）：見車率、見位率、空／滿站時長、淨流量、累積淨流量振幅、活動量下限。

做法：把單日原始紀錄補成每分鐘格點（as-of 前值填補，距上一筆 > 15 分視為缺資料），
只看 06:00–24:00。所有「分鐘」都是有效分鐘（有資料的分鐘）。

流量全部由「可借車數的逐分鐘變化 Δ」推估，**不是借車次數**：
- 淨流量 = Σ Δ（還 − 借），兩次更新之間一借一還會互相抵銷 → 低估。
- 活動量下限 = Σ|Δ|。
- 公開資料沒有調度紀錄，**分不出調度與使用**，所以基準版（無後綴）用全部 Δ，調度量包含在內。
  原本把「單分鐘 |Δ| ≥ 5」當成疑似調度扣除，但這類大跳動集中在 7、16、17 時的學校與捷運站，
  主要是放學、到站的集中借車；扣掉它們、留下零星還車，累積曲線會單向漂移，振幅被灌大。
- 因為累積淨流量 = 當下車數 − 06:00 車數，基準版振幅（觀測擺盪）不會超過柱數（柱數本身變動除外）。

敏感度對照版本：
- *_nojump：扣除大跳動（單分鐘 |Δ| ≥ JUMP_THRESHOLD = 5）。
- *_run：再扣除連續同向段（相鄰非零 Δ 間隔 ≤ 3 分、10 分鐘內合計 ≥ 10 輛）。
抖動（flicker）：±1 之後 2 分鐘內出現反向 ±1，兩筆都標記；activity_nf 為扣除抖動的活動量。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from youbike.status import to_grid

WINDOW_START_H, WINDOW_END_H = 6, 24
JUMP_THRESHOLD = 5        # 單分鐘 |Δ可借| ≥ 5 → 大跳動（只在敏感度版扣除；基準版不扣）
RUN_GAP_MIN = 3           # 敏感度版：同向連續變化的最大間隔
RUN_TOTAL = 10            # 敏感度版：連續段合計 ≥ 10 輛
RUN_MAX_DUR_MIN = 10      # 敏感度版：連續段長度 ≤ 10 分
FLICKER_WINDOW_MIN = 2
MAX_FFILL = "15min"


def minute_grid(raw: pd.DataFrame, day) -> pd.DataFrame:
    """單日原始紀錄 → 06:00–24:00 每分鐘格點，附 Δ、空／滿旗標。"""
    day = pd.Timestamp(day)
    day = day.tz_localize("Asia/Taipei") if day.tzinfo is None else day
    g = to_grid(raw, freq="1min", max_ffill=MAX_FFILL)
    g = g[(g["ts"] >= day + pd.Timedelta(hours=WINDOW_START_H)) &
          (g["ts"] < day + pd.Timedelta(hours=WINDOW_END_H))].copy()
    g = g.sort_values(["station_id", "ts"]).reset_index(drop=True)
    g["valid"] = g["rent"].notna() & g["in_service"].eq(True)
    for c in ("rent", "return"):
        g.loc[~g["valid"], c] = np.nan
    g["cap"] = g["rent"] + g["return"]
    g["hour"] = g["ts"].dt.hour.astype("int8")
    # 前一分鐘也有效才算 Δ（跨缺資料不算）
    d = g.groupby("station_id")["rent"].diff()
    g["delta"] = d
    g["jump"] = d.abs() >= JUMP_THRESHOLD
    g["delta_use"] = d                                        # 基準：全部 Δ
    g["delta_nojump"] = d.where(~g["jump"], 0.0)              # 敏感度：扣除大跳動
    _flag_runs_and_flicker(g)
    g["delta_run"] = d.where(~(g["jump"] | g["run"]), 0.0)    # 敏感度：再扣除連續同向段
    g["empty"] = g["rent"].eq(0)            # 可借 = 0
    g["low"] = g["rent"].le(1)               # 台北定義：可借 ≤ 1
    g["full"] = g["return"].eq(0)            # 可還 = 0
    g["high"] = g["return"].le(1)
    return g


def _flag_runs_and_flicker(g: pd.DataFrame) -> None:
    """在 g 上加 run（連續同向段，敏感度版）與 flicker 欄位（就地修改）。"""
    g["run"] = False
    g["flicker"] = False
    nz = g.loc[g["delta"].fillna(0) != 0, ["station_id", "ts", "delta"]]
    if nz.empty:
        return
    sid, ts, dl = nz["station_id"], nz["ts"], nz["delta"]
    sign = np.sign(dl)
    gap = ts.diff().dt.total_seconds() / 60
    new_station = sid != sid.shift()
    brk = new_station | (sign != sign.shift()) | (gap > RUN_GAP_MIN)
    run = brk.cumsum()
    tot = dl.groupby(run).transform("sum")
    dur = (ts.groupby(run).transform("max") - ts.groupby(run).transform("min")).dt.total_seconds() / 60 + 1
    g.loc[nz.index[(tot.abs() >= RUN_TOTAL) & (dur <= RUN_MAX_DUR_MIN)], "run"] = True
    # 抖動：±1 後 FLICKER_WINDOW_MIN 分內下一個非零 Δ 正好反向 ±1
    nxt_d, nxt_t = dl.shift(-1), ts.shift(-1)
    same = sid == sid.shift(-1)
    fl = same & (dl.abs() == 1) & (nxt_d == -dl) & ((nxt_t - ts).dt.total_seconds() <= FLICKER_WINDOW_MIN * 60)
    idx = nz.index[fl.values]
    nxt_idx = nz.index[np.flatnonzero(fl.values) + 1]
    g.loc[idx.union(nxt_idx), "flicker"] = True


def _longest_run(flag: pd.Series, key: pd.Series) -> pd.Series:
    """每個 key 內 flag 連續為 True 的最長長度（分鐘）。"""
    brk = (flag != flag.shift()) | (key != key.shift())
    run_id = brk.cumsum()
    runs = flag.groupby(run_id).agg(["first", "size"])
    runs["key"] = key.groupby(run_id).first()
    return runs[runs["first"]].groupby("key")["size"].max()


def day_metrics(raw: pd.DataFrame, day) -> tuple[pd.DataFrame, pd.DataFrame]:
    """回傳 (hourly, daily) 兩張表，每站 × 小時、每站 × 日。"""
    g = minute_grid(raw, day)
    g["delta_nf"] = g["delta_use"].where(~g["flicker"], 0.0)
    v = g[g["valid"]]
    date = pd.Timestamp(day).date()

    agg = dict(valid_min=("valid", "size"), empty_min=("empty", "sum"), low_min=("low", "sum"),
               full_min=("full", "sum"), high_min=("high", "sum"),
               net_flow=("delta_use", "sum"), activity=("delta_use", lambda s: s.abs().sum()),
               activity_nf=("delta_nf", lambda s: s.abs().sum()),
               net_flow_nojump=("delta_nojump", "sum"), activity_nojump=("delta_nojump", lambda s: s.abs().sum()),
               net_flow_run=("delta_run", "sum"), activity_run=("delta_run", lambda s: s.abs().sum()),
               jump_n=("jump", "sum"), flicker_n=("flicker", "sum"),
               rent_mean=("rent", "mean"), cap_mean=("cap", "mean"))
    hourly = v.groupby(["station_id", "hour"]).agg(**agg).reset_index()
    hourly.insert(1, "date", date)

    daily = v.groupby("station_id").agg(**agg)
    daily["cap_median"] = v.groupby("station_id")["cap"].median()
    first = v.groupby("station_id").first()  # 06:00 後第一個有效分鐘
    daily["rent_start"] = first["rent"]
    daily["start_ts"] = first["ts"]
    jp = v[v["jump"]]
    daily["jump_in"] = jp[jp["delta"] > 0].groupby("station_id")["delta"].sum()
    daily["jump_out"] = -jp[jp["delta"] < 0].groupby("station_id")["delta"].sum()
    # 連續空／滿站最長時長（缺資料分鐘會中斷連續）
    daily["max_empty_run"] = _longest_run(g["empty"] & g["valid"], g["station_id"])
    daily["max_full_run"] = _longest_run(g["full"] & g["valid"], g["station_id"])
    # 累積淨流量振幅：從 06:00 起累加全部 Δ 的 max − min（= 觀測到的車數擺盪）
    cum = v.groupby("station_id")["delta_use"].cumsum()
    cr = cum.groupby(v["station_id"]).agg(["max", "min"])
    daily["cum_max"] = cr["max"].clip(lower=0)
    daily["cum_min"] = cr["min"].clip(upper=0)
    for col, name in [("delta_nojump", "amplitude_nojump"), ("delta_run", "amplitude_run")]:
        c = v.groupby("station_id")[col].cumsum().groupby(v["station_id"]).agg(["max", "min"])
        daily[name] = c["max"].clip(lower=0) - c["min"].clip(upper=0)
    daily = daily.fillna({"jump_in": 0, "jump_out": 0, "max_empty_run": 0, "max_full_run": 0})
    daily["amplitude"] = daily["cum_max"] - daily["cum_min"]
    daily = daily.reset_index()
    daily.insert(1, "date", date)
    return hourly, daily


def add_rates(df: pd.DataFrame) -> pd.DataFrame:
    """由分鐘數算比例：見車率（可借 ≥ 1）、見車率_台北（可借 ≥ 2）、見位率、見位率_台北、在站率。"""
    df = df.copy()
    m = df["valid_min"].replace(0, np.nan)
    df["avail_bike"] = 1 - df["empty_min"] / m
    df["avail_bike_tp"] = 1 - df["low_min"] / m
    df["avail_dock"] = 1 - df["full_min"] / m
    df["avail_dock_tp"] = 1 - df["high_min"] / m
    df["fill_rate"] = df["rent_mean"] / df["cap_mean"].replace(0, np.nan)
    if {"cap_median", "amplitude"} <= set(df.columns):  # 每站 × 日表才有
        cap = df["cap_median"].replace(0, np.nan)
        df["amplitude_ratio"] = df["amplitude"] / cap
        df["activity_per_dock"] = df["activity"] / cap
        df["amplitude_nojump_ratio"] = df["amplitude_nojump"] / cap
        df["amplitude_run_ratio"] = df["amplitude_run"] / cap
    return df
