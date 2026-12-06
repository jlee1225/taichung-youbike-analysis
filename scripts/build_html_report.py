"""HTML 初步結果報告的資料匯出：把各分析步驟的輸出整理成 reports/report_data.js。

報告頁本身是 reports/preliminary_report.html（手寫 HTML + 原生 SVG 圖表），
它用 <script src="report_data.js"> 讀這裡產生的 window.REPORT_DATA。
pipeline 重跑後再執行一次本腳本，報告的圖表就會更新；文字中的數字仍需人工核對。

用法: python scripts/build_html_report.py
輸出: reports/report_data.js
"""
import json

import numpy as np
import pandas as pd

from youbike.status import ROOT, load_stations, load_tdx

PROC = ROOT / "data" / "processed"
REP = ROOT / "reports"


def main():
    R = {}
    cls = pd.read_csv(REP / "station_classification.csv", encoding="utf-8-sig")
    # 圖用的標籤：缺車依分級拆成嚴重／輕度，其他類別照舊
    for dt in ["平日", "假日"]:
        cls[f"lab_{dt}"] = [("嚴重缺車" if sv == "嚴重" else "輕度缺車") if c == "缺車" else (c if isinstance(c, str) else "異常")
                            for c, sv in zip(cls[f"category_{dt}"], cls[f"severity_{dt}"])]
    R["cat_counts"] = {dt: cls[f"lab_{dt}"].value_counts().to_dict() for dt in ["平日", "假日"]}
    ok = cls[cls["category_平日"].notna() & (cls["category_平日"] != "異常")]
    R["n_ok"] = len(ok)
    R["district"] = ok.groupby("sarea")["lab_平日"].value_counts().unstack(fill_value=0).to_dict(orient="index")
    R["hist"] = np.histogram(ok["avail_bike"].clip(0.5, 0.9999), bins=np.linspace(0.5, 1.0, 51))[0].tolist()  # 每格 1 個百分點
    R["wk_flip"] = int(((ok["category_平日"] == "缺車") & (ok["category_假日"] == "正常")).sum())
    R["avail_median"] = {"平日": round(float(ok["avail_bike"].median()), 4), "假日": round(float(ok["avail_bike_假日"].median()), 4)}
    R["dock_median"] = {"平日": round(float(ok["avail_dock"].median()), 4), "假日": round(float(ok["avail_dock_假日"].median()), 4)}

    # 站點地圖：名稱、區、緯度、經度、平日分類、平日見車率、時間分群、柱數、平日建議、假日分類、平日尖峰旗標
    sp = pd.read_csv(PROC / "station_spatial.csv", encoding="utf-8-sig")[["station_id", "lat", "lng"]]
    cl = pd.read_csv(PROC / "station_clusters.csv", encoding="utf-8-sig")[["station_id", "cluster"]]
    m = cls.merge(sp, on="station_id", how="left").merge(cl, on="station_id", how="left")
    m = m[m["lat"].notna()].rename(columns={"lab_平日": "cat", "lab_假日": "cat_we", "recommendation_平日": "rec"})
    s = lambda v: v if isinstance(v, str) else None
    R["stations"] = [[r.name, r.sarea, round(r.lat, 5), round(r.lng, 5), r.cat,
                      None if pd.isna(r.avail_bike) else round(r.avail_bike, 3), s(r.cluster),
                      None if pd.isna(r.cap_median) else int(r.cap_median), s(r.rec) or "", r.cat_we, s(r.peak_flag)]
                     for r in m.itertuples()]
    # 減柱建議：平日、假日都是閒置柱，且觀測式可減 ≥ 5 柱
    dc = cls[cls["idle_both"].astype(bool) & (cls["dock_gap"] <= -5)].sort_values("dock_gap")
    R["dock_cut"] = [[r.name, r.sarea, int(r.cap_median), int(r.max_bikes), int(r.ideal_docks), int(-r.dock_gap)] for r in dc.itertuples()]
    mrt = pd.read_csv(ROOT / "data/raw/mrt_green_line_stations.csv", encoding="utf-8-sig")
    mrt.columns = [c.lstrip("﻿") for c in mrt.columns]
    R["mrt"] = mrt[["車站中文", "緯度", "經度"]].values.tolist()

    # 全市（可判讀站）每小時見車率、見位率
    h = pd.read_parquet(PROC / "station_hourly_profile.parquet")
    h = h[h["station_id"].isin(ok["station_id"])]
    hh = h.groupby(["day_type", "hour"])[["valid_min", "empty_min", "full_min"]].sum()
    hh["avail_bike"] = 1 - hh["empty_min"] / hh["valid_min"]
    hh["avail_dock"] = 1 - hh["full_min"] / hh["valid_min"]
    R["hourly"] = {dt: hh.loc[dt][["avail_bike", "avail_dock"]].round(4).reset_index().values.tolist() for dt in ["平日", "假日"]}

    # 時間分群：各群平日每站每小時平均淨流量（輛／時，全部 Δ）
    hc = h[h["day_type"] == "平日"].merge(cl, on="station_id")
    R["cluster_prof"] = {k: g.groupby("hour")["net_flow_per_day"].mean().round(3).reset_index().values.tolist()
                         for k, g in hc.groupby("cluster")}
    R["cluster_n"] = cl["cluster"].value_counts().to_dict()

    R["monthly"] = pd.read_csv(PROC / "monthly_availability.csv", encoding="utf-8-sig").to_dict(orient="records")
    R["rep"] = pd.read_csv(PROC / "monthly_representativeness.csv", encoding="utf-8-sig").to_dict(orient="records")
    rs = pd.read_csv(PROC / "monthly_rental_stats.csv", encoding="utf-8-sig")
    R["rentals"] = rs[["年月", "租借車次"]].values.tolist()

    dens = pd.read_csv(PROC / "tdx_daily_density.csv", encoding="utf-8-sig")
    R["coverage"] = dens[["date", "density", "citywide_outage", "obs_per_station", "citywide_gap"]].values.tolist()

    # 颱風停駛前後（原市區 8 區，10 分鐘）：全區可借車總數、營運中站比例
    st = load_stations()
    raw = load_tdx("2026-10-21", "2026-10-26", stations=st.loc[st["urban"], "station_id"])
    raw["t"] = raw["ts"].dt.floor("10min")
    raw["ins"] = raw["in_service"].astype(bool)
    g = raw.groupby("t").agg(bikes=("rent", "sum"), n=("station_id", "nunique"), ins=("ins", "mean"), obs=("rent", "size"))
    g["bikes_avg"] = g["bikes"] / g["obs"] * g["n"]  # 10 分鐘內各站平均可借，再加總
    R["typhoon"] = [[t.strftime("%Y-%m-%dT%H:%M"), round(b), round(i, 4)] for t, b, i in zip(g.index, g["bikes_avg"], g["ins"])]

    out = REP / "report_data.js"
    js = json.dumps(R, ensure_ascii=False, separators=(",", ":"), default=lambda o: o.item() if hasattr(o, "item") else str(o))
    out.write_text("// 由 scripts/build_html_report.py 產生，請勿手改\nwindow.REPORT_DATA = " + js + ";\n", encoding="utf-8")
    print(f"→ {out.relative_to(ROOT)}（{out.stat().st_size / 1024:.0f} KB）")


if __name__ == "__main__":
    main()
