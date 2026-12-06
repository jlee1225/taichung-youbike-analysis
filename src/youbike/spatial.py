"""空間分析（Phase 4）：TWD97 座標、鄰站、空間群、服務涵蓋、捷運／公車／人口等區位變數。

距離一律在 TWD97 / TM2（EPSG:3826，公尺）計算。鄰站與涵蓋都用**全市**站點，
避免原市區 8 區邊界上的站因為區外鄰站沒算到而被誤判為孤立。
"""
from __future__ import annotations

import json

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.cluster import DBSCAN

from youbike.status import ROOT, URBAN_DISTRICTS

RAW = ROOT / "data" / "raw"
CRS = "EPSG:3826"
_to_twd97 = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)


def to_xy(lng, lat) -> tuple[np.ndarray, np.ndarray]:
    return _to_twd97.transform(np.asarray(lng, float), np.asarray(lat, float))


def add_xy(df: pd.DataFrame, lng="lng", lat="lat") -> pd.DataFrame:
    df = df.copy()
    df["x"], df["y"] = to_xy(df[lng], df[lat])
    return df


# ---------- 鄰站與空間群 ----------

def neighbor_features(st: pd.DataFrame, radius=(100, 300, 500)) -> pd.DataFrame:
    """st 需有 x, y（全市站點）。回傳最近鄰距離、半徑內站數與柱數。"""
    xy = st[["x", "y"]].values
    tree = cKDTree(xy)
    d, _ = tree.query(xy, k=4)
    out = pd.DataFrame({"station_id": st["station_id"].values, "nn1_m": d[:, 1], "nn3_mean_m": d[:, 1:4].mean(axis=1)})
    tot = st["tot"].values
    for r in radius:
        nb = tree.query_ball_point(xy, r=r)
        out[f"n_within_{r}m"] = [len(v) - 1 for v in nb]
        out[f"docks_within_{r}m"] = [tot[v].sum() - tot[i] for i, v in enumerate(nb)]
    return out


def space_clusters(st: pd.DataFrame, eps=100, min_samples=2) -> pd.Series:
    """參考專案做法：DBSCAN(eps=100 m, min_samples=2)。-1 = 未分群。"""
    return pd.Series(DBSCAN(eps=eps, min_samples=min_samples).fit_predict(st[["x", "y"]].values), index=st.index)


# ---------- 區位資料 ----------

def load_mrt() -> pd.DataFrame:
    """捷運綠線站點 + 2026-09 入出站人次（站名去掉「站」字尾後合併）。"""
    m = pd.read_csv(RAW / "mrt_green_line_stations.csv", encoding="utf-8-sig")
    m.columns = [c.replace("﻿", "") for c in m.columns]
    m = add_xy(m.rename(columns={"經度": "lng", "緯度": "lat", "車站中文": "mrt_name"}))
    r = pd.DataFrame(json.load(open(RAW / "mrt_station_ridership_202609.json", encoding="utf-8-sig")))
    r = r[r["欄位名稱"].str.strip() != ""]
    raw_name = r["欄位名稱"].str.strip()
    # 先用原名比對（北屯總站、高鐵臺中站本身就以「站」結尾），對不到才去掉「站」字尾
    r["mrt_name"] = raw_name.where(raw_name.isin(m["mrt_name"]), raw_name.str.replace(r"站$", "", regex=True))
    r["數值"] = pd.to_numeric(r["數值"], errors="coerce")
    r["kind"] = np.select([r["項目"].str.contains("團體票"), r["項目"].str.contains("其他"),
                           r["項目"].str.contains("入站"), r["項目"].str.contains("出站")],
                          ["group", "other", "in", "out"], "x")
    piv = r[r["kind"].isin(["in", "out"])].pivot_table(index="mrt_name", columns="kind", values="數值", aggfunc="sum")
    piv["mrt_riders_daily"] = (piv["in"] + piv["out"]) / 30  # 2026-09 共 30 天
    m = m.merge(piv[["mrt_riders_daily"]], left_on="mrt_name", right_index=True, how="left")
    return m


def load_bus_points() -> pd.DataFrame:
    """公車站牌依（站名、位置四捨五入到 ~10 m）去重，並記路線數。"""
    b = pd.read_csv(RAW / "bus_stops.csv", encoding="utf-8-sig", dtype=str, engine="python", on_bad_lines="skip")
    b.columns = [c.replace("﻿", "") for c in b.columns]
    b["lat"] = pd.to_numeric(b["緯度"], errors="coerce")
    b["lng"] = pd.to_numeric(b["經度"], errors="coerce")
    b = b.dropna(subset=["lat", "lng"])
    b["k"] = b["站點名稱"] + "_" + b["lat"].round(4).astype(str) + "_" + b["lng"].round(4).astype(str)
    pts = b.groupby("k").agg(lat=("lat", "mean"), lng=("lng", "mean"), n_routes=("路線名稱", "nunique")).reset_index()
    return add_xy(pts)


def load_villages() -> gpd.GeoDataFrame:
    """台中村里界（內政部 2026-08 版）+ 人口：112 年 5 月各里人口，依 2026-09 各區總人口等比例調整。"""
    v = gpd.read_file(RAW / "village_boundary" / "VILLAGE_NLSC_1150817.shp")
    v = v[v["COUNTYNAME"] == "臺中市"].to_crs(CRS)[["VILLCODE", "TOWNNAME", "VILLNAME", "geometry"]]
    v["area_km2"] = v.area / 1e6
    p = pd.DataFrame(json.load(open(RAW / "village_population_11205.json", encoding="utf-8-sig")))
    p["pop_2023"] = pd.to_numeric(p["人口數_總計數量"], errors="coerce")
    p = p.rename(columns={"區域別": "TOWNNAME", "里名": "VILLNAME"})[["TOWNNAME", "VILLNAME", "pop_2023"]]
    # 2026-09 各區人口（男 + 女）
    d = pd.DataFrame(json.load(open(RAW / "village_population_202609.json", encoding="utf-8-sig")))
    d = d[d["項目"].str.contains(r"-人口數\(單位:人\)") & d["欄位名稱"].isin(["男", "女"])]
    d["TOWNNAME"] = d["地區"].str.replace("臺中市", "", regex=False)
    dist26 = d.assign(v=pd.to_numeric(d["數值"])).groupby("TOWNNAME")["v"].sum()
    factor = dist26 / p.groupby("TOWNNAME")["pop_2023"].sum()
    v = v.merge(p, on=["TOWNNAME", "VILLNAME"], how="left")
    v["pop_2026_est"] = v["pop_2023"] * v["TOWNNAME"].map(factor)
    v["pop_density"] = v["pop_2026_est"] / v["area_km2"]
    v["urban"] = v["TOWNNAME"].isin(URBAN_DISTRICTS)
    return v


# ---------- 服務涵蓋 ----------

def coverage_grid(villages: gpd.GeoDataFrame, st_xy: np.ndarray, cell=100) -> gpd.GeoDataFrame:
    """原市區 8 區切 cell × cell 公尺網格，算格心到最近站距離；人口依所在里的人口密度均勻分配。"""
    urban = villages[villages["urban"]]
    x0, y0, x1, y1 = urban.total_bounds
    xs = np.arange(x0 + cell / 2, x1, cell)
    ys = np.arange(y0 + cell / 2, y1, cell)
    gx, gy = np.meshgrid(xs, ys)
    pts = gpd.GeoDataFrame(geometry=gpd.points_from_xy(gx.ravel(), gy.ravel()), crs=CRS)
    pts = gpd.sjoin(pts, urban[["TOWNNAME", "VILLNAME", "pop_density", "geometry"]], predicate="within", how="inner")
    d, _ = cKDTree(st_xy).query(np.c_[pts.geometry.x, pts.geometry.y])
    pts["dist_station_m"] = d
    pts["pop"] = pts["pop_density"].fillna(0) * (cell / 1000) ** 2
    return pts.drop(columns="index_right")
