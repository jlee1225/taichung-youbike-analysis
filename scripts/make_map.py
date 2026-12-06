"""互動地圖（Phase 4）：站點分類與時間型態群，每個類別一個可開關的圖層。

前置: classify_stations.py、temporal_clusters.py
用法: python scripts/make_map.py
輸出: reports/map_stations.html（用瀏覽器開啟）
"""
import folium
import pandas as pd

from youbike import plotstyle as ps
from youbike.status import ROOT, load_stations

REP, PROC = ROOT / "reports", ROOT / "data" / "processed"
CAT_COLORS = {"缺車": ps.SERIES[0], "缺位": ps.SERIES[1], "兩頭缺": ps.SERIES[2], "閒置柱": ps.SERIES[3],
              "正常": "#9c9b97", "異常": "#5f5e5a"}


def pct(v):
    return "—" if pd.isna(v) else f"{v:.1%}"


def main():
    c = pd.read_csv(REP / "station_classification.csv", encoding="utf-8-sig").set_index("station_id")
    cl = pd.read_csv(PROC / "station_clusters.csv", encoding="utf-8-sig").set_index("station_id")[["cluster"]]
    sp = pd.read_csv(PROC / "station_spatial.csv", encoding="utf-8-sig").set_index("station_id")[["nearest_mrt", "dist_mrt_m"]]
    xy = load_stations().set_index("station_id")[["lat", "lng"]]  # 含目前停用站
    d = c.join(cl, how="left").join(xy, how="left").join(sp, how="left").dropna(subset=["lat", "lng"])
    d["cluster"] = d["cluster"].fillna("—")

    _sev = lambda v: f"（{v}）" if isinstance(v, str) and v else ""
    _peak = lambda r: (f"<b>{r['peak_flag']}</b>：早上 {pct(r['peak_bike_am'])}、傍晚 {pct(r['peak_bike_pm'])}（07–09／17–19 時見車率）<br>"
                       if isinstance(r.get("peak_flag"), str) and r["peak_flag"] else "")

    m = folium.Map(location=[d["lat"].mean(), d["lng"].mean()], zoom_start=13, tiles="OpenStreetMap",
                   control_scale=True)
    for cat, color in CAT_COLORS.items():
        sub = d[d["category_平日"] == cat]
        if sub.empty:
            continue
        fg = folium.FeatureGroup(name=f"分類：{cat}（{len(sub)} 站）", show=True)
        for sid, r in sub.iterrows():
            html = (f"<b>{r['name']}</b>（{r['sarea']}，站號 {sid}）<br>"
                    f"平日分類：<b>{cat}{_sev(r.get('severity_平日'))}</b>；假日：{r.get('category_假日', '—')}{_sev(r.get('severity_假日'))}<br>"
                    f"{_peak(r)}"
                    f"時間型態：{r['cluster']}<br>"
                    f"柱數 {r['tot']:.0f}｜見車率 {pct(r['avail_bike'])}｜見位率 {pct(r['avail_dock'])}<br>"
                    f"振幅比 {r['amplitude_ratio']:.2f}｜活動量／柱 {r['activity_per_dock']:.1f}<br>"
                    f"06:00 車數中位 {r['rent_start_median']:.0f} 輛<br>"
                    f"建議：{r['recommendation_平日']}<br>"
                    f"最近捷運：{r['nearest_mrt']}（{r['dist_mrt_m']:.0f} m）") if cat != "異常" else \
                   f"<b>{r['name']}</b>（站號 {sid}）<br>異常：{r.get('exclude_reason', '')}"
            folium.CircleMarker([r["lat"], r["lng"]], radius=4 + min(r["tot"], 60) / 12, color="white", weight=1,
                                fill=True, fill_color=color, fill_opacity=0.9,
                                tooltip=f"{r['name']}｜{cat}", popup=folium.Popup(html, max_width=320)).add_to(fg)
        fg.add_to(m)
    for clu in sorted(d["cluster"].unique()):
        if clu == "—":
            continue
        sub = d[d["cluster"] == clu]
        fg = folium.FeatureGroup(name=f"型態：{clu}（{len(sub)} 站）", show=False)
        for sid, r in sub.iterrows():
            folium.CircleMarker([r["lat"], r["lng"]], radius=4, color=ps.SERIES[6], weight=1, fill=True,
                                fill_color=ps.SERIES[6], fill_opacity=0.8, tooltip=f"{r['name']}｜{clu}").add_to(fg)
        fg.add_to(m)
    folium.LayerControl(collapsed=False).add_to(m)
    title = ("<div style='position:fixed;top:10px;left:50px;z-index:9999;background:#fcfcfb;padding:8px 12px;"
             "border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.2);font-family:PingFang TC,sans-serif;font-size:14px'>"
             "<b>台中 YouBike 站點分類（原市區 8 區，平日）</b><br>"
             "<span style='font-size:12px;color:#52514e'>圓點大小 = 柱數；點擊看指標與建議；右上可切換圖層。流量為差分法推估下限。</span></div>")
    m.get_root().html.add_child(folium.Element(title))
    out = REP / "map_stations.html"
    m.save(out)
    print(out, f"{len(d)} 站")


if __name__ == "__main__":
    main()
