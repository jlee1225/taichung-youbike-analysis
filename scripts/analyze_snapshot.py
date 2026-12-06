"""台中 YouBike 站點快照初步整理
用法: python3 -I analyze_snapshot.py <realtime.json> <aux_dir> <out_dir>
"""
import json, sys, os, io
import numpy as np
import pandas as pd
from sklearn.cluster import DBSCAN
from scipy.spatial import cKDTree

rt_path, aux_dir, out_dir = sys.argv[1:4]
os.makedirs(out_dir, exist_ok=True)

# ---- 站點即時資料 ----
raw = json.load(open(rt_path, encoding="utf-8"))
st = pd.DataFrame(raw)
for c in ["tot", "sbi", "bemp", "lat", "lng", "act"]:
    st[c] = pd.to_numeric(st[c], errors="coerce")
st["sbi_2_0"] = st["sbi_detail"].str.split(",").str[0].astype(float)
st["sbi_2_0E"] = st["sbi_detail"].str.split(",").str[1].astype(float)
st["mday"] = pd.to_datetime(st["mday"], format="%Y%m%d%H%M%S", errors="coerce")
st["sna_clean"] = st["sna"].str.replace("YouBike2.0_", "", regex=False)

# 平面座標 (以台中市中心為原點的等距近似, 公尺)
lat0 = np.deg2rad(24.15)
st["x"] = np.deg2rad(st["lng"]) * 6371000 * np.cos(lat0)
st["y"] = np.deg2rad(st["lat"]) * 6371000

# ---- 資料品質 ----
qc = {
    "站數": len(st),
    "營運中(act=1)": int((st["act"] == 1).sum()),
    "非營運": int((st["act"] != 1).sum()),
    "sbi+bemp≠tot 站數": int(((st["sbi"] + st["bemp"]) != st["tot"]).sum()),
    "sbi+bemp>tot 站數": int(((st["sbi"] + st["bemp"]) > st["tot"]).sum()),
    "重複 sno": int(st["sno"].duplicated().sum()),
    "缺座標": int(st[["lat", "lng"]].isna().any(axis=1).sum()),
    "mday 最舊": str(st["mday"].min()),
    "mday 最新": str(st["mday"].max()),
    "mday 落後最新 >30 分鐘站數": int((st["mday"] < st["mday"].max() - pd.Timedelta(minutes=30)).sum()),
}

op = st[st["act"] == 1].copy()
op["fill_ratio"] = op["sbi"] / op["tot"]
op["is_empty"] = op["sbi"] == 0
op["is_full"] = op["bemp"] == 0
op["is_low"] = op["sbi"] <= 1          # 參考專案的「無車」定義: 可借 <= 1
op["is_high"] = (op["tot"] - op["sbi"]) <= 1  # 「無位」: 柱數-可借 <= 1

# ---- 最近鄰距離 ----
tree = cKDTree(op[["x", "y"]].values)
d, idx = tree.query(op[["x", "y"]].values, k=4)
op["nn1_m"] = d[:, 1]
op["nn3_mean_m"] = d[:, 1:4].mean(axis=1)
op["n_within_300m"] = [len(v) - 1 for v in tree.query_ball_point(op[["x", "y"]].values, r=300)]

# ---- 空間群 (參考專案: DBSCAN eps=100m, min_samples=2) ----
lab = DBSCAN(eps=100, min_samples=2).fit_predict(op[["x", "y"]].values)
op["space_cluster"] = np.where(lab == -1, "未分群", ["space_%04d" % l for l in lab])

# ---- 捷運站 ----
mrt = pd.read_csv(os.path.join(aux_dir, "mrt_green_line_stations.csv"), encoding="utf-8-sig")
mrt.columns = [c.replace("﻿", "") for c in mrt.columns]
mrt["x"] = np.deg2rad(mrt["經度"]) * 6371000 * np.cos(lat0)
mrt["y"] = np.deg2rad(mrt["緯度"]) * 6371000
mtree = cKDTree(mrt[["x", "y"]].values)
dm, im = mtree.query(op[["x", "y"]].values)
op["nearest_mrt"] = mrt["車站中文"].values[im]
op["dist_mrt_m"] = dm

# ---- 公車站牌 (去重站點位置) ----
bus = pd.read_csv(os.path.join(aux_dir, "bus_stops.csv"), encoding="utf-8-sig", dtype=str, engine="python", on_bad_lines="skip")
bus.columns = [c.replace("﻿", "") for c in bus.columns]
bus["緯度"] = pd.to_numeric(bus["緯度"], errors="coerce")
bus["經度"] = pd.to_numeric(bus["經度"], errors="coerce")
bus = bus.dropna(subset=["緯度", "經度"])
bus_pts = bus.groupby(["站點名稱"]).agg(lat=("緯度", "mean"), lng=("經度", "mean"),
                                       n_routes=("路線名稱", "nunique")).reset_index()
bus_pts["x"] = np.deg2rad(bus_pts["lng"]) * 6371000 * np.cos(lat0)
bus_pts["y"] = np.deg2rad(bus_pts["lat"]) * 6371000
btree = cKDTree(bus_pts[["x", "y"]].values)
op["bus_stops_200m"] = [len(v) for v in btree.query_ball_point(op[["x", "y"]].values, r=200)]

# ---- 行政區人口 ----
pop = pd.DataFrame(json.load(open(os.path.join(aux_dir, "village_population_11205.json"), encoding="utf-8-sig")))
pop["人口數_總計數量"] = pd.to_numeric(pop["人口數_總計數量"], errors="coerce")
pop_yymm = pop["年月"].iloc[0] if "年月" in pop.columns else ""
dist_pop = pop.groupby("區域別")["人口數_總計數量"].sum()

# ---- 行政區彙整 ----
dist = op.groupby("sarea").agg(
    站數=("sno", "count"), 總柱數=("tot", "sum"), 在站車=("sbi", "sum"),
    平均柱數=("tot", "mean"), 空站=("is_empty", "sum"), 滿站=("is_full", "sum"),
    最近鄰距離中位數_m=("nn1_m", "median"),
).reset_index()
dist["人口"] = dist["sarea"].map(dist_pop)
dist["每萬人站數"] = dist["站數"] / dist["人口"] * 1e4
dist["每萬人柱數"] = dist["總柱數"] / dist["人口"] * 1e4
dist["在站率"] = dist["在站車"] / dist["總柱數"]
dist = dist.sort_values("站數", ascending=False)

# ---- 輸出 ----
keep = ["sno", "sna_clean", "sarea", "ar", "lat", "lng", "tot", "sbi", "sbi_2_0", "sbi_2_0E",
        "bemp", "act", "mday", "fill_ratio", "is_empty", "is_full", "nn1_m", "nn3_mean_m",
        "n_within_300m", "space_cluster", "nearest_mrt", "dist_mrt_m", "bus_stops_200m"]
op[keep].to_csv(os.path.join(out_dir, "taichung_stations_profile.csv"), index=False, encoding="utf-8-sig")
dist.to_csv(os.path.join(out_dir, "taichung_district_summary.csv"), index=False, encoding="utf-8-sig")

summary = {
    "qc": qc,
    "snapshot_time": str(op["mday"].max()),
    "pop_yymm": str(pop_yymm),
    "op_stations": len(op),
    "total_docks": int(op["tot"].sum()),
    "bikes_on_dock": int(op["sbi"].sum()),
    "bikes_2_0": int(op["sbi_2_0"].sum()),
    "bikes_2_0E": int(op["sbi_2_0E"].sum()),
    "stations_with_E": int((op["sbi_2_0E"] > 0).sum()),
    "empty": int(op["is_empty"].sum()), "full": int(op["is_full"].sum()),
    "low(<=1)": int(op["is_low"].sum()), "high(空位<=1)": int(op["is_high"].sum()),
    "tot_describe": op["tot"].describe().round(1).to_dict(),
    "tot_bins": pd.cut(op["tot"], [0, 10, 15, 20, 30, 50, 200]).value_counts().sort_index().astype(int).rename(str).to_dict(),
    "nn1_describe": op["nn1_m"].describe(percentiles=[.1, .25, .5, .75, .9]).round(0).to_dict(),
    "nn1_lt_100": int((op["nn1_m"] < 100).sum()),
    "nn1_gt_500": int((op["nn1_m"] > 500).sum()),
    "nn1_gt_1000": int((op["nn1_m"] > 1000).sum()),
    "space_clusters": int(op.loc[op["space_cluster"] != "未分群", "space_cluster"].nunique()),
    "stations_in_clusters": int((op["space_cluster"] != "未分群").sum()),
    "largest_clusters": op[op["space_cluster"] != "未分群"].groupby("space_cluster")["sna_clean"]
        .agg(lambda s: f"{len(s)}站: " + "、".join(s.head(6))).sort_values(key=lambda s: s.str.split("站").str[0].astype(int), ascending=False).head(5).tolist(),
    "within_300m_mrt": int((op["dist_mrt_m"] <= 300).sum()),
    "within_500m_mrt": int((op["dist_mrt_m"] <= 500).sum()),
    "mrt_n": len(mrt),
    "top_capacity": op.nlargest(8, "tot")[["sna_clean", "sarea", "tot", "sbi"]].values.tolist(),
    "most_isolated": op.nlargest(8, "nn1_m")[["sna_clean", "sarea", "nn1_m"]].round(0).values.tolist(),
    "empty_examples": op[op["is_empty"]].nlargest(8, "tot")[["sna_clean", "sarea", "tot"]].values.tolist(),
    "full_examples": op[op["is_full"]].nlargest(8, "tot")[["sna_clean", "sarea", "tot"]].values.tolist(),
}
json.dump(summary, open(os.path.join(out_dir, "snapshot_summary.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1, default=str)
print(json.dumps(summary, ensure_ascii=False, indent=1, default=str))
print(dist.round(2).to_string())
