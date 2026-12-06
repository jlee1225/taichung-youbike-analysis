"""車流量合理性判讀（Phase 3）：站點分類、門檻敏感度、理想初始車數與柱數（近似）。

分類規則（沿用台北「全策略」，門檻 θ 預設 0.9）：
    異常   品質檢查排除的站（station_quality.csv 的 exclude）
    兩頭缺 見車率 < θ 且 見位率 < θ（不看振幅；台北全策略沒有這一類）
    缺車   見車率 < θ，見位率 ≥ θ
    缺位   見位率 < θ，見車率 ≥ θ
    閒置柱 見車率、見位率都 ≥ IDLE_AVAIL，振幅比 P90 < IDLE_AMP（90% 的日子觀測擺盪不到柱數一半）
           原本還有「活動量／柱 ≤ 全體 P25」，但符合其他條件的站全都符合，沒有作用，所以拿掉。
           減柱建議只給平日、假日都是閒置柱的站（recommend 的 idle_both）；只有一種日型閒置的寫「低使用，持續觀察」。
    正常   其他

分級：見車率中位數約 0.90，θ 正好切在分布最密處，85–90% 的站逐月、逐日都不穩定，
所以缺車／缺位／兩頭缺再依相關比率分兩級（缺車看見車率、缺位看見位率、兩頭缺看兩者較低者）：
    嚴重   比率 < SEVERE（0.85，約每天沒車 ≥ 162 分）
    輕度   SEVERE ≤ 比率 < θ
尖峰旗標（只算平日）：07–09 或 17–19 時的見車率（見位率）< PEAK_THETA，補充全日平均看不到的尖峰缺車（缺位），
不另設類別。穩健性：每站逐月見車率、低於 θ 的日子比例、以日重抽的 95% 區間（robustness）。

（原本另有「依賴日間調度」旗標：振幅超過柱數的日子 ≥ 50%。後來發現，振幅超過柱數完全是
扣掉「單分鐘 |Δ| ≥ 5」造成的，而那些大跳動主要是學校、捷運站的集中借車，所以旗標撤回。）

建議柱數（觀測式）：建議柱數 = 期間內最多同時在站車數 + DOCK_BUFFER（平日、假日一起看），
不超過現有柱數；意思是「照現在的配車，最滿的時候也用不到的柱」。只用觀測值，不需要流量推估，也不用改配車。
可減 ≥ DOCK_CUT_MIN 柱、且平日假日都是閒置柱，才給減柱建議。
擺盪式（台北：理想柱數 = 各日振幅最大值）只當上限（dock_gap_swing）：要同時把 06:00 車數調低才成立，
回測（9–10 月算、11 月驗）照現行配車會有約 3 成日子滿站。
不估「06:00 補車幾輛」、不模擬 16:00 第二次調度：公開資料分不出調度（cum 含調度），缺車站空站後的需求也看不到，
沒有調度紀錄可以校正。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

THETA = 0.9
IDLE_AVAIL = 0.98
IDLE_AMP = 0.5
DOCK_BUFFER = 2                             # 建議柱數 = 最多同時在站車數 + 2（還車緩衝）
DOCK_CUT_MIN = 5                            # 可減 ≥ 5 柱才給減柱建議（同台北 reduce_threshould = −5）
SEVERE = 0.85                               # 分級：比率 < 0.85 為嚴重，0.85 ≤ 比率 < θ 為輕度
PEAK_HOURS = {"am": [7, 8], "pm": [17, 18]}  # 平日尖峰：07–09 時、17–19 時
PEAK_THETA = 0.8                            # 尖峰時段見車率（見位率）< 0.8 → 尖峰旗標
CATEGORIES = ["缺車", "缺位", "兩頭缺", "閒置柱", "正常", "異常"]
SEVERITIES = ["嚴重", "輕度"]


def classify(summ: pd.DataFrame, theta: float = THETA, bike_col: str = "avail_bike",
             dock_col: str = "avail_dock") -> pd.Series:
    """summ：每站一列（同一 day_type）。回傳類別 Series。"""
    b, d = summ[bike_col], summ[dock_col]
    cat = np.select(
        # 沒有指標（見車率或見位率為空值，例如整段停止營運、TDX 無資料的站）也算異常，
        # 否則所有比較都不成立，會落到預設的「正常」
        [summ["exclude"].fillna(False).astype(bool) | b.isna() | d.isna(),
         (b < theta) & (d < theta),
         (b < theta),
         (d < theta),
         (b >= IDLE_AVAIL) & (d >= IDLE_AVAIL) & (summ["amplitude_ratio_p90"] < IDLE_AMP)],
        ["異常", "兩頭缺", "缺車", "缺位", "閒置柱"], default="正常")
    return pd.Series(pd.Categorical(cat, categories=CATEGORIES), index=summ.index)


def severity(summ: pd.DataFrame, cat: pd.Series, severe: float = SEVERE,
             bike_col: str = "avail_bike", dock_col: str = "avail_dock") -> pd.Series:
    """缺車看見車率、缺位看見位率、兩頭缺看兩者較低者：< severe 為嚴重，其餘為輕度；其他類別為空值。"""
    b, d = summ[bike_col].to_numpy(float), summ[dock_col].to_numpy(float)
    c = np.asarray(cat, dtype=object)
    rate = np.select([c == "缺車", c == "缺位", c == "兩頭缺"], [b, d, np.fmin(b, d)], np.nan)
    sev = np.where(np.isnan(rate), None, np.where(rate < severe, "嚴重", "輕度"))
    return pd.Series(pd.Categorical(sev, categories=SEVERITIES), index=summ.index)


def peak_availability(hourly: pd.DataFrame, peak_theta: float = PEAK_THETA) -> pd.DataFrame:
    """hourly：同一 day_type 的每站每小時剖面（station_hourly_profile）。

    回傳每站早上、傍晚尖峰的見車率與見位率（尖峰時段內的分鐘加總後再算），兩窗較低者，
    以及尖峰旗標 peak_flag（「尖峰缺車」「尖峰缺位」或兩者，以「、」分隔；都沒有為空字串）。
    """
    out = {}
    for w, hs in PEAK_HOURS.items():
        x = hourly[hourly["hour"].isin(hs)].groupby("station_id")[["valid_min", "empty_min", "full_min"]].sum()
        m = x["valid_min"].replace(0, np.nan)
        out[f"peak_bike_{w}"] = 1 - x["empty_min"] / m
        out[f"peak_dock_{w}"] = 1 - x["full_min"] / m
    df = pd.DataFrame(out)
    df["peak_avail_bike"] = df[[f"peak_bike_{w}" for w in PEAK_HOURS]].min(axis=1)
    df["peak_avail_dock"] = df[[f"peak_dock_{w}" for w in PEAK_HOURS]].min(axis=1)
    lb, ld = df["peak_avail_bike"] < peak_theta, df["peak_avail_dock"] < peak_theta
    df["peak_flag"] = np.where(lb & ld, "尖峰缺車、尖峰缺位", np.where(lb, "尖峰缺車", np.where(ld, "尖峰缺位", "")))
    return df


def robustness(daily: pd.DataFrame, theta: float = THETA, n_boot: int = 1000, seed: int = 0) -> pd.DataFrame:
    """daily：同一 day_type 的每站每日表。檢查每站見車率相對 θ 的穩定度：

    months / months_below  有資料的月數、該月見車率 < θ 的月數（月內分鐘加總後再算）
    days_below_share       當日見車率 < θ 的日子比例
    ci_lo / ci_hi          以日為單位重抽 n_boot 次（分鐘加權）的 95% 區間
    vs_theta               區間整段 < θ →「確定低於」，整段 ≥ θ →「確定高於」，跨過 θ →「無法判定」
    """
    d = daily[["station_id", "date", "empty_min", "valid_min", "avail_bike"]].copy()
    d["month"] = pd.to_datetime(d["date"]).dt.to_period("M")
    mon = d.groupby(["station_id", "month"])[["empty_min", "valid_min"]].sum()
    mon["below"] = 1 - mon["empty_min"] / mon["valid_min"].replace(0, np.nan) < theta
    out = mon.groupby("station_id")["below"].agg(months="size", months_below="sum")
    out["days_below_share"] = (d["avail_bike"] < theta).groupby(d["station_id"]).mean()
    rng = np.random.default_rng(seed)
    ci = {}
    for sid, g in d.groupby("station_id"):
        e, v = g["empty_min"].to_numpy(float), g["valid_min"].to_numpy(float)
        idx = rng.integers(0, len(e), (n_boot, len(e)))
        bs = 1 - e[idx].sum(axis=1) / np.where(v[idx].sum(axis=1) > 0, v[idx].sum(axis=1), np.nan)
        ci[sid] = np.nanquantile(bs, [0.025, 0.975])
    ci = pd.DataFrame(ci, index=["ci_lo", "ci_hi"]).T
    out = out.join(ci)
    out["vs_theta"] = np.where(out["ci_hi"] < theta, "確定低於", np.where(out["ci_lo"] >= theta, "確定高於", "無法判定"))
    return out


def sensitivity(summ: pd.DataFrame, thetas=(0.85, 0.9, 0.95)) -> pd.DataFrame:
    """不同門檻 × 見車率定義（可借 ≥ 1／台北 ≥ 2）的各類站數。"""
    rows = []
    for defn, bc, dc in [("可借≥1、可還≥1", "avail_bike", "avail_dock"),
                         ("台北定義（≤1 視為無車／無位）", "avail_bike_tp", "avail_dock_tp")]:
        for t in thetas:
            vc = classify(summ, t, bc, dc).value_counts().reindex(CATEGORIES, fill_value=0)
            rows.append({"定義": defn, "θ": t, **vc.to_dict()})
    return pd.DataFrame(rows)


def dock_settings(daily: pd.DataFrame, cap: pd.Series | None = None) -> pd.DataFrame:
    """每站建議柱數（觀測式）。daily 傳入平日、假日全部日子，等於兩種日型取較大。

    max_bikes：期間內最多同時在站車數（每日 06:00 車數 + max(cum)，cum = 當下車數 − 06:00 車數）。
    ideal_docks = min(max_bikes + DOCK_BUFFER, 柱數)；dock_gap = ideal_docks − 柱數（≤ 0）。
    dock_gap_swing：擺盪式上限 = min(最大振幅 − 柱數, 0)，要同時調低 06:00 車數才成立。
    柱數預設用全部日子有效柱數的中位數；傳入 cap（index 為 station_id）就改用它，
    例如平日的 cap_median，CSV 的柱數、建議柱數、可減柱數才會一致。
    """
    d = daily.copy()
    d["max_bikes"] = d["rent_start"] + d["cum_max"]
    out = d.groupby("station_id").agg(
        max_bikes=("max_bikes", "max"),
        amplitude_max=("amplitude", "max"),
        cap_all=("cap_median", "median"),
    )
    c = out["cap_all"] if cap is None else cap.reindex(out.index).fillna(out["cap_all"])
    out["ideal_docks"] = np.minimum(out["max_bikes"] + DOCK_BUFFER, c)
    out["dock_gap"] = out["ideal_docks"] - c
    out["dock_gap_swing"] = np.minimum(out["amplitude_max"] - c, 0)
    return out.reset_index()


def dock_backtest(daily: pd.DataFrame, station_ids, split: str) -> dict:
    """split 之前的日子算建議柱數，之後的日子驗證：照現行配車把柱數改成建議值，
    當天最多在站車數 ≥ 新柱數（某個時刻滿站）的日子比例。觀測式與擺盪式（最大振幅）各算一次。"""
    dt = pd.to_datetime(daily["date"])
    ds = dock_settings(daily[dt < split]).set_index("station_id")
    te = daily[(dt >= split) & daily["station_id"].isin(station_ids)].copy()
    te["max_bikes"] = te["rent_start"] + te["cum_max"]
    te = te.join(ds[["ideal_docks", "amplitude_max", "cap_all"]], on="station_id")
    swing_docks = np.minimum(te["amplitude_max"], te["cap_all"])
    return {"n_station_days": len(te),
            "full_current": float((te["max_bikes"] >= te["cap_median"]).mean()),
            "full_observed": float((te["max_bikes"] >= te["ideal_docks"]).mean()),
            "full_swing": float((te["max_bikes"] >= swing_docks).mean())}


def recommend(row) -> str:
    """依類別與理想值給一句建議（給清單用）。"""
    c = row["category"]
    if c == "異常":
        return "資料異常，先排除"
    tips = []
    # 06:00 補車／移出數與「振幅超過柱數」不再放進建議（公開資料分不出調度，缺車站需求被截斷）
    if c == "兩頭缺":
        tips.append("時常空站也時常滿站，需日間調度或增柱")
    # 減柱只給平日、假日都閒置的站，柱數用觀測式：最多同時在站車數 + 2，可減 ≥ 5 柱才建議
    if c == "閒置柱" and row.get("idle_both", False):
        if row.get("dock_gap", 0) <= -DOCK_CUT_MIN:
            tips.append(f"可考慮減柱約 {-row['dock_gap']:.0f} 柱或移撥他站")
        else:
            tips.append("低使用，但照現行配車柱數大致用得到")
    elif c == "閒置柱":
        tips.append("低使用，持續觀察（只有平日或假日閒置）")
    if c == "缺車" and not tips:
        tips.append("車數不足，提高配車")
    if c == "缺位" and not tips:
        tips.append("空位不足，增柱或加強移出")
    flag = row.get("peak_flag")
    if c == "正常" and isinstance(flag, str) and "尖峰缺車" in flag:
        tips.append("全日正常，但尖峰時段常無車，尖峰前補車")
    if c == "正常" and isinstance(flag, str) and "尖峰缺位" in flag:
        tips.append("全日正常，但尖峰時段常滿站，尖峰前移出")
    return "；".join(tips) if tips else ("維持" if c == "正常" else "")
