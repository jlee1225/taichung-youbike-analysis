"""空間分析（Phase 4 第一部分）：鄰站、空間群、服務涵蓋缺口、區位變數。

用法: python scripts/spatial_analysis.py
輸出:
    data/processed/station_spatial.csv      市區各站的空間與區位變數（utf-8-sig）
    data/processed/village_profile.csv      市區各里：人口、面積、站數、涵蓋率
    reports/spatial_analysis.md
    reports/figures/spatial_*.png
"""
import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from scipy.spatial import cKDTree

from youbike import plotstyle as ps
from youbike.spatial import (CRS, add_xy, coverage_grid, load_bus_points, load_mrt, load_villages,
                             neighbor_features, space_clusters)
from youbike.status import ROOT, URBAN_DISTRICTS, load_stations

PROC, REP = ROOT / "data" / "processed", ROOT / "reports"
CELL = 100


def md_table(df):
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + " --- |" * len(df.columns)]
    lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def main():
    ps.setup()
    st_all = add_xy(load_stations())
    st_all = st_all[st_all["act"] == 1].reset_index(drop=True)  # 涵蓋與鄰站用目前營運中的全市站點
    nb = neighbor_features(st_all)
    st_all["space_cluster"] = space_clusters(st_all).values
    st = st_all.merge(nb, on="station_id")

    # 捷運
    mrt = load_mrt()
    d, i = cKDTree(mrt[["x", "y"]].values).query(st[["x", "y"]].values)
    st["nearest_mrt"] = mrt["mrt_name"].values[i]
    st["dist_mrt_m"] = d
    st["mrt_riders_daily"] = mrt["mrt_riders_daily"].values[i]
    st["mrt_500m"] = st["dist_mrt_m"] <= 500
    # 公車
    bus = load_bus_points()
    btree = cKDTree(bus[["x", "y"]].values)
    nbrs = btree.query_ball_point(st[["x", "y"]].values, r=200)
    st["bus_stops_200m"] = [len(v) for v in nbrs]
    st["bus_routes_200m"] = [bus["n_routes"].values[v].sum() for v in nbrs]
    # 所在里與人口密度
    vil = load_villages()
    pts = gpd.GeoDataFrame(st[["station_id"]], geometry=gpd.points_from_xy(st["x"], st["y"]), crs=CRS)
    pts = gpd.sjoin(pts, vil[["VILLCODE", "TOWNNAME", "VILLNAME", "pop_density", "geometry"]], predicate="within", how="left")
    st = st.merge(pts.drop(columns=["geometry", "index_right"]).drop_duplicates("station_id"), on="station_id", how="left")

    urban = st[st["urban"]].copy()
    clu = urban[urban["space_cluster"] >= 0]
    urban["space_cluster"] = np.where(urban["space_cluster"] >= 0, "space_" + urban["space_cluster"].astype(str).str.zfill(4), "未分群")
    keep = ["station_id", "name", "sarea", "tot", "lat", "lng", "x", "y", "nn1_m", "nn3_mean_m", "n_within_100m",
            "n_within_300m", "docks_within_300m", "n_within_500m", "space_cluster", "nearest_mrt", "dist_mrt_m",
            "mrt_riders_daily", "mrt_500m", "bus_stops_200m", "bus_routes_200m", "VILLNAME", "pop_density"]
    urban[keep].round(3).to_csv(PROC / "station_spatial.csv", index=False, encoding="utf-8-sig")

    # 服務涵蓋（網格人口；站點用全市營運中站，邊界外的站也算）
    grid = coverage_grid(vil, st_all[["x", "y"]].values, CELL)
    tot_pop, tot_cells = grid["pop"].sum(), len(grid)
    cov = pd.DataFrame([{"距最近站": f"≤ {r} m", "面積比例": f"{(grid['dist_station_m'] <= r).mean():.1%}",
                         "人口比例": f"{grid.loc[grid['dist_station_m'] <= r, 'pop'].sum() / tot_pop:.1%}"}
                        for r in (200, 300, 500, 800)])
    gap = grid[grid["dist_station_m"] > 500]
    vstat = vil[vil["urban"]].copy()
    g_v = grid.groupby(["TOWNNAME", "VILLNAME"]).apply(
        lambda g: pd.Series({"cover300_pop": g.loc[g["dist_station_m"] <= 300, "pop"].sum() / max(g["pop"].sum(), 1e-9),
                             "gap500_pop": g.loc[g["dist_station_m"] > 500, "pop"].sum()}), include_groups=False).reset_index()
    vstat = vstat.merge(g_v, on=["TOWNNAME", "VILLNAME"], how="left")
    vstat = vstat.merge(urban.groupby(["sarea", "VILLNAME"]).size().rename("n_stations").reset_index()
                        .rename(columns={"sarea": "TOWNNAME"}), on=["TOWNNAME", "VILLNAME"], how="left").fillna({"n_stations": 0})
    vstat.drop(columns="geometry").round(3).to_csv(PROC / "village_profile.csv", index=False, encoding="utf-8-sig")
    worst = vstat.sort_values("gap500_pop", ascending=False).head(10)

    # ---- 圖 1：涵蓋缺口地圖 ----
    uv = vil[vil["urban"]]
    fig, ax = plt.subplots(figsize=(8.5, 8.5))
    uv.plot(ax=ax, facecolor="#f3f2ef", edgecolor="#d9d8d4", linewidth=0.4)
    band = pd.cut(grid["dist_station_m"], [0, 300, 500, np.inf], labels=["≤300", "300–500", ">500"])
    colors = {"≤300": None, "300–500": ps.SEQ_BLUE[1], ">500": ps.SERIES[1]}
    for b, c in colors.items():
        if c:
            g = grid[band == b]
            ax.scatter(g.geometry.x, g.geometry.y, s=1.6, marker="s", color=c, linewidths=0)
    uv.dissolve("TOWNNAME").boundary.plot(ax=ax, color=ps.TEXT_2, linewidth=0.9)
    ax.scatter(urban["x"], urban["y"], s=3, color=ps.SERIES[0], linewidths=0)
    mx = mrt[mrt["x"].between(*ax.get_xlim()) & mrt["y"].between(*ax.get_ylim())]
    ax.scatter(mx["x"], mx["y"], s=40, marker="D", color=ps.SERIES[2], edgecolor=ps.SURFACE, linewidth=1.5, zorder=5)
    for t, gg in uv.dissolve("TOWNNAME").iterrows():
        c = gg.geometry.representative_point()
        ax.text(c.x, c.y, t, fontsize=9, color=ps.TEXT, ha="center", fontweight="bold")
    ax.set_axis_off()
    ax.set_aspect("equal")
    ax.legend(handles=[Line2D([], [], marker="o", ls="", color=ps.SERIES[0], ms=4, label="YouBike 站"),
                       Line2D([], [], marker="D", ls="", color=ps.SERIES[2], ms=6, label="捷運綠線站"),
                       Patch(color=ps.SEQ_BLUE[1], label="距最近站 300–500 m"),
                       Patch(color=ps.SERIES[1], label="距最近站 > 500 m（服務缺口）")],
              loc="upper left", bbox_to_anchor=(0, 0.02), ncol=2, fontsize=9)
    ax.set_title("原市區 8 區 YouBike 服務涵蓋（100 m 網格）", loc="left")
    f1 = ps.save(fig, "spatial_coverage_gap.png")

    # ---- 圖 2：最近鄰站距離分布 ----
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.hist(urban["nn1_m"].clip(upper=800), bins=np.arange(0, 820, 20), color=ps.SERIES[0], edgecolor=ps.SURFACE, linewidth=1)
    for v_, lab in [(100, "100 m"), (300, "300 m"), (500, "500 m")]:
        ax.axvline(v_, color=ps.TEXT_2, linestyle="--", linewidth=0.9)
        ax.text(v_ + 6, ax.get_ylim()[1] * 0.9, lab, fontsize=9, color=ps.TEXT_2)
    ax.set_xlabel("到最近鄰站距離（m，> 800 併入最右格；鄰站含 8 區外）")
    ax.set_ylabel("站數")
    ax.set_title("原市區 8 區各站最近鄰站距離", loc="left")
    f2 = ps.save(fig, "spatial_nn_distance.png")

    big_clu = (clu.groupby("space_cluster").agg(n=("station_id", "size"), docks=("tot", "sum"),
                                                names=("name", lambda s: "、".join(s.head(5))))
               .sort_values("n", ascending=False).head(8))
    dist_tab = urban.groupby("sarea").agg(站數=("station_id", "size"), 最近鄰中位_m=("nn1_m", "median"),
                                          三百公尺內鄰站中位=("n_within_300m", "median"),
                                          捷運500m內站數=("mrt_500m", "sum")).reindex(URBAN_DISTRICTS).round(0).reset_index()
    md = f"""# 空間分析（原市區 8 區）

由 `scripts/spatial_analysis.py` 產生。站點：2026-11-19 快照中 act = 1 的站（市區 {len(urban)} 站；鄰站與涵蓋計算納入全市 {len(st_all)} 站）。
座標：TWD97 / TM2（EPSG:3826）。人口：112 年 5 月各里人口，依 2026-09 各區總人口等比例調整（村里界為內政部 2026-08 版）。

## 1. 站距與密度

- 最近鄰站距離中位數 **{urban['nn1_m'].median():.0f} m**；< 100 m 有 {(urban['nn1_m'] < 100).sum()} 站，> 500 m 有 {(urban['nn1_m'] > 500).sum()} 站。
- 300 m 內至少有 1 個替代站：{(urban['n_within_300m'] >= 1).mean():.1%} 的站；300 m 內 ≥ 3 站：{(urban['n_within_300m'] >= 3).mean():.1%}。

{md_table(dist_tab)}

![]({f2.replace('reports/', '')})

## 2. 空間群（DBSCAN，eps = 100 m）

{len(big_clu.index) and clu['space_cluster'].nunique()} 群、{len(clu)} 站彼此相距 < 100 m（可視為同一服務點的多個站）。最大的幾群：

{md_table(big_clu.reset_index().rename(columns={'space_cluster': '群', 'n': '站數', 'docks': '總柱數', 'names': '站名'}))}

## 3. 服務涵蓋與缺口

以 {CELL} m 網格計算格心到最近站距離，人口按所在里的人口密度均勻分配（里內分布不均時會有誤差）。

{md_table(cov)}

- 距最近站 > 500 m 的網格：{len(gap)} 格（約 {len(gap) * (CELL / 1000) ** 2:.1f} km²），估計人口 {gap['pop'].sum():,.0f} 人。
- 缺口人口最多的里：

{md_table(worst[['TOWNNAME', 'VILLNAME', 'pop_2026_est', 'area_km2', 'n_stations', 'cover300_pop', 'gap500_pop']].round(2).rename(columns={'TOWNNAME': '區', 'VILLNAME': '里', 'pop_2026_est': '人口(估)', 'area_km2': '面積km²', 'n_stations': '站數', 'cover300_pop': '300m涵蓋人口比', 'gap500_pop': '>500m人口'}))}

![]({f1.replace('reports/', '')})

## 4. 區位變數摘要

| 變數 | 中位數 | 說明 |
| --- | --- | --- |
| 距捷運站 | {urban['dist_mrt_m'].median():.0f} m | 500 m 內 {urban['mrt_500m'].sum()} 站 |
| 200 m 內公車站點 | {urban['bus_stops_200m'].median():.0f} | 站牌依站名＋位置去重 |
| 所在里人口密度 | {urban['pop_density'].median():,.0f} 人/km² | |

資料限制：
- 捷運九張犁站 2026-09 日均進出僅 {mrt.loc[mrt['mrt_name'] == '九張犁', 'mrt_riders_daily'].iloc[0]:.0f} 人次，遠低於其他站，疑似資料或營運狀態異常，相關分析時要留意。
- 臺中市「主要自行車道」圖資（data.gov.tw 176033）只有 10 條路線，幾乎都在豐原、潭子、后里、東勢一帶，原市區只有綠空廊道經過，**不適合當作市區站點的區位變數**。
- 村里人口是 112 年 5 月按區等比例推估，不反映區內各里的人口消長。
"""
    (REP / "spatial_analysis.md").write_text(md, encoding="utf-8")
    print(md[:2500])


if __name__ == "__main__":
    main()
