"""時間型態分群（Phase 4 第二部分）

前置: scripts/compute_metrics.py、scripts/classify_stations.py、scripts/spatial_analysis.py
用法: python scripts/temporal_clusters.py [--k 4]
輸出:
    data/processed/station_clusters.csv、cluster_severity.csv（時間型態 × 缺車分級）
    reports/temporal_clusters.md
    reports/figures/clusters_profiles.png、clusters_map.png
"""
import argparse

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from youbike import plotstyle as ps
from youbike.clustering import (HOURS, MIN_DAILY_ACTIVITY, PM, SCHOOL_NAME, choose_k, fit, name_cluster, normalize,
                                profile_matrix)
from youbike.spatial import load_villages
from youbike.status import ROOT

PROC, REP = ROOT / "data" / "processed", ROOT / "reports"


def md_table(df):
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + " --- |" * len(df.columns)]
    lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=4)
    a = ap.parse_args()
    ps.setup()

    prof = pd.read_parquet(PROC / "station_hourly_profile.parquet")
    summ = pd.read_parquet(PROC / "station_metrics.parquet")
    wk = summ[(summ["day_type"] == "平日") & ~summ["exclude"].fillna(False).astype(bool)].set_index("station_id")
    sp = pd.read_csv(PROC / "station_spatial.csv", encoding="utf-8-sig").set_index("station_id")
    ok = wk.index[wk["activity"] >= MIN_DAILY_ACTIVITY]
    raw = profile_matrix(prof)
    X = normalize(raw.loc[raw.index.isin(ok)])

    ks = choose_k(X.values)
    km = fit(X.values, a.k)
    centers = pd.DataFrame(km.cluster_centers_, columns=X.columns)
    names = {i: name_cluster(centers.loc[i]) for i in centers.index}
    # 名稱重複時加編號
    dup = pd.Series(names).duplicated(keep=False)
    names = {i: (f"{n}-{i + 1}" if dup[i] else n) for i, n in names.items()}
    # 依早上淨流量排序群（流入多的在前），讓圖與表順序固定
    order = centers[[6, 7, 8, 9]].sum(axis=1).sort_values(ascending=False).index.tolist()

    lab = pd.Series(km.labels_, index=X.index).map(names)
    out = wk[["name", "sarea", "cap_median", "activity", "avail_bike", "avail_dock", "amplitude_ratio"]].copy()
    out["cluster"] = lab.reindex(out.index).fillna("低活動（不分群）")
    out = out.join(sp[["dist_mrt_m", "mrt_500m", "bus_stops_200m", "pop_density", "n_within_300m"]])
    # 學校型驗證：站名含國高中；各站自己的傍晚流出高峰時刻（16–19 時標準化淨流量最低的小時）
    out["school_name"] = out["name"].str.contains(SCHOOL_NAME, regex=True)
    out["pm_out_peak"] = X[PM].idxmin(axis=1).reindex(out.index)
    out.reset_index().round(4).to_csv(PROC / "station_clusters.csv", index=False, encoding="utf-8-sig")

    # ---- 圖 1：各群曲線（小多圖） ----
    names_ord = [names[i] for i in order]
    fig, axes = plt.subplots(1, a.k, figsize=(3.1 * a.k, 3.2), sharey=True)
    for ax, i, nm in zip(axes, order, names_ord):
        mem = X[lab == nm]
        sample = mem.sample(min(60, len(mem)), random_state=0)
        for _, r in sample.iterrows():
            ax.plot(HOURS, r.values, color=ps.MUTED, linewidth=0.5, alpha=0.35)
        ax.plot(HOURS, centers.loc[i].values, color=ps.SERIES[0], linewidth=2.4)
        ax.axhline(0, color=ps.TEXT_2, linewidth=0.8)
        ax.set_title(f"{nm}\n{len(mem)} 站", loc="left", fontsize=10)
        ax.set_xticks([6, 9, 12, 15, 18, 21])
        ax.set_xlabel("時")
    axes[0].set_ylabel("標準化淨流量（> 0 流入）")
    fig.suptitle("平日每小時淨流量型態（藍線 = 群中心，灰線 = 抽樣站）", x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    f1 = ps.save(fig, "clusters_profiles.png")

    # ---- 圖 2：各群分布地圖（分面，每面只標一群） ----
    vil = load_villages()
    uv = vil[vil["urban"]]
    dist = uv.dissolve("TOWNNAME")
    pts = out.join(sp[["x", "y"]])
    ncol = 2 if a.k <= 4 else 3
    nrow = int(np.ceil(a.k / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(5.2 * ncol, 2.9 * nrow + 0.4))
    for ax, nm in zip(axes.ravel(), names_ord):
        uv.plot(ax=ax, facecolor="#f3f2ef", edgecolor="none")
        dist.boundary.plot(ax=ax, color="#bdbcb7", linewidth=0.6)
        ax.scatter(pts["x"], pts["y"], s=2, color="#cfcec9", linewidths=0)
        m = pts[pts["cluster"] == nm]
        ax.scatter(m["x"], m["y"], s=6, color=ps.SERIES[0], linewidths=0)
        ax.set_title(f"{nm}（{len(m)} 站）", loc="left", fontsize=10)
        ax.set_axis_off()
        ax.set_aspect("equal")
    for ax in axes.ravel()[a.k:]:
        ax.set_axis_off()
    fig.suptitle("各時間型態群的空間分布（原市區 8 區）", x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    f2 = ps.save(fig, "clusters_map.png")

    # ---- 摘要表 ----
    grp = out.groupby("cluster").agg(
        站數=("name", "size"), 活動量中位=("activity", "median"), 見車率中位=("avail_bike", "median"),
        振幅比中位=("amplitude_ratio", "median"), 捷運500m內比例=("mrt_500m", "mean"),
        距捷運中位_m=("dist_mrt_m", "median"), 公車站中位=("bus_stops_200m", "median"),
        人口密度中位=("pop_density", "median")).reindex(names_ord + ["低活動（不分群）"])
    dist_tab = pd.crosstab(out["sarea"], out["cluster"]).reindex(columns=names_ord + ["低活動（不分群）"], fill_value=0)
    cen = centers.loc[order].round(2)
    cen.index = names_ord

    # ---- k − 1 會併掉哪兩群 ----
    km_m1 = fit(X.values, a.k - 1)
    ct = pd.crosstab(lab, pd.Series(km_m1.labels_, index=X.index))
    to = ct.idxmax(axis=1)                      # 每個 k 群主要落到 k − 1 的哪一群
    merged = to[to.duplicated(keep=False)]
    merge_txt = "、".join(f"「{n}」" for n in merged.index) if len(merged) else "（沒有明顯合併）"
    ks_row = ks.set_index("k")

    # ---- 學校型驗證 ----
    cl_ok = out[out["cluster"] != "低活動（不分群）"]
    val = cl_ok.groupby("cluster").agg(
        站數=("name", "size"), 站名含國高中=("school_name", "mean"),
        傍晚流出高峰16時=("pm_out_peak", lambda v: (v == 16).mean()),
        傍晚流出高峰17時=("pm_out_peak", lambda v: (v == 17).mean())).reindex(names_ord)
    school_nm = [n for n in names_ord if n.startswith("學校型")]
    n_sch = int(out["school_name"].sum())
    if school_nm:
        sc = school_nm[0]
        in_sc = int((out["school_name"] & (out["cluster"] == sc)).sum())
        mem = out[out["cluster"] == sc]
        non = mem[~mem["school_name"]].sort_values("activity", ascending=False)
        school_txt = (f"- 站名含國高中的 {n_sch} 站，有 **{in_sc} 站（{in_sc / n_sch:.0%}）在{sc}**；"
                      f"{sc}裡 {mem['school_name'].mean():.0%} 是國高中站名，其他群 ≤ {val.drop(index=sc)['站名含國高中'].max():.0%}。\n"
                      f"- 但這群 {1 - mem['school_name'].mean():.0%} 的站站名不含學校，活動量高的例如{'、'.join(non['name'].head(5))}。"
                      "火車站「早進、16 時出」可能是學生通勤（早上騎到車站搭車、傍晚搭回再騎回家），沒有驗證，所以名稱是「以學校為核心」，不是「全是學校」。\n"
                      f"- 16 時和 17 時的界線不明顯：{sc}的成員，各站傍晚流出高峰在 16 時的占 {val.loc[sc, '傍晚流出高峰16時']:.0%}、17 時的占 {val.loc[sc, '傍晚流出高峰17時']:.0%}；"
                      "名稱依群中心形狀而定，個別站不一定。")
    else:
        school_txt = "- 這次分群沒有出現學校型。"

    # ---- 時間型態 × 缺車分級（平日） ----
    cls = pd.read_csv(REP / "station_classification.csv", encoding="utf-8-sig").set_index("station_id")
    sev_lab = cls["category_平日"].copy()
    has_sev = sev_lab.isin(["缺車", "缺位", "兩頭缺"])
    sev_lab[has_sev] = cls.loc[has_sev, "severity_平日"] + sev_lab[has_sev]
    cs = out[["cluster"]].join(sev_lab.rename("lab")).join(cls["peak_flag"])
    sev_cols = [c for c in ["嚴重缺車", "輕度缺車", "嚴重兩頭缺", "輕度兩頭缺", "正常", "閒置柱"] if (cs["lab"] == c).any()]
    sev_tab = pd.crosstab(cs["cluster"], cs["lab"]).reindex(index=names_ord + ["低活動（不分群）"], columns=sev_cols, fill_value=0)
    sev_tab.insert(0, "站數", sev_tab.sum(axis=1))
    sev_tab["嚴重缺車比例"] = (sev_tab["嚴重缺車"] / sev_tab["站數"]).round(3)
    sev_tab["尖峰缺車旗標比例"] = cs.groupby("cluster")["peak_flag"].apply(
        lambda v: v.fillna("").str.contains("尖峰缺車").mean()).reindex(sev_tab.index).round(3)
    sev_tab.rename_axis("cluster").reset_index().to_csv(PROC / "cluster_severity.csv", index=False, encoding="utf-8-sig")
    n_sev = int(sev_tab["嚴重缺車"].sum())
    res_nm = [n for n in names_ord if n.startswith("住宅型")]
    n_res = int(sev_tab.loc[res_nm, "嚴重缺車"].sum())
    top_sev = sev_tab.loc[names_ord, "嚴重缺車比例"].idxmax()
    top_peak = sev_tab.loc[names_ord, "尖峰缺車旗標比例"].idxmax()
    sev_txt = (f"- 嚴重缺車 {n_sev} 站中，**{n_res} 站（{n_res / n_sev:.0%}）是住宅型**（{'、'.join(res_nm)}）。\n"
               f"- 嚴重缺車比例最高的是「{top_sev}」（{sev_tab.loc[top_sev, '嚴重缺車比例']:.1%}）；"
               + "、".join(f"{n} {sev_tab.loc[n, '嚴重缺車比例']:.1%}" for n in names_ord if n != top_sev) + "。\n"
               f"- 平日尖峰缺車旗標（07–09 或 17–19 時見車率 < 0.8，不分類別）比例最高的是「{top_peak}」"
               f"（{sev_tab.loc[top_peak, '尖峰缺車旗標比例']:.1%}）：全日不一定缺，但尖峰時段容易空站。\n"
               "- 這是描述性的交叉表：時間型態和缺車都和區位、需求有關，不代表「住宅型造成缺車」。")

    md = f"""# 時間型態分群（原市區 8 區，平日）

由 `scripts/temporal_clusters.py` 產生。特徵：各站平日 06–23 時每小時平均淨流量（全部 Δ，含調度；公開資料分不出），除以 L2 範數只比形狀；
平日每日活動量下限 < {MIN_DAILY_ACTIVITY} 的站（{int((wk['activity'] < MIN_DAILY_ACTIVITY).sum())} 站）曲線以雜訊為主，不參與分群。分群站數 {len(X)}。

## 1. 選 k

{md_table(ks.round(3))}

重抽穩定度：站點有放回重抽 50 次，各自分群後預測全部站，和全樣本結果比 ARI（1 = 完全一致）。

silhouette 全部偏低（≤ {ks['silhouette'].max():.2f}），代表站點時間型態是**連續光譜**而不是界線分明的幾類；分群結果適合當作「典型型態」描述，不宜過度解讀邊界站的歸屬。
選 k = {a.k}：

- k = {a.k - 1} 會把{merge_txt}併成一群；分開後兩群的國高中站名比例差很多（見 2.1），這一刀有實際意義。
- k = {a.k} 的重抽穩定度 ARI 中位 {ks_row.loc[a.k, '重抽穩定度 ARI 中位']:.2f}；k = {a.k + 1} 掉到 {ks_row.loc[a.k + 1, '重抽穩定度 ARI 中位']:.2f}，多切出來的群不穩。

## 2. 各群特徵

{md_table(grp.round(3).rename_axis('群').reset_index())}

命名規則（`src/youbike/clustering.py` 的 `name_cluster`）：看 06–09 與 16–19 時淨流量合計的正負；早進晚出且傍晚流出高峰在 16 時判為學校型（中學放學時間），17–18 時判為就業型。

### 2.1 學校型的驗證

專案沒有學校座標，用站名含國中、高中、高職等字（`SCHOOL_NAME`）當代理指標。

{md_table(val.round(3).rename_axis('群').reset_index())}

{school_txt}

![]({f1.replace('reports/', '')})

群中心（標準化淨流量）：

{md_table(cen.rename_axis('群').reset_index().rename(columns={h: f'{h}時' for h in HOURS}))}

## 3. 空間分布

{md_table(dist_tab.rename_axis('行政區').reset_index())}

![]({f2.replace('reports/', '')})

## 4. 時間型態 × 缺車分級（平日）

缺車分級來自 `reports/station_classification.csv`（`scripts/classify_stations.py`）；分級規則見 `docs/parameters.md` §5。

{md_table(sev_tab.rename_axis('群').reset_index())}

{sev_txt}

完整清單：`data/processed/station_clusters.csv`；交叉表：`data/processed/cluster_severity.csv`。
"""
    (REP / "temporal_clusters.md").write_text(md, encoding="utf-8")
    print(grp.round(3).to_string())


if __name__ == "__main__":
    main()
