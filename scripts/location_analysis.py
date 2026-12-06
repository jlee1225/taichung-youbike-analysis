"""區位關聯（Phase 4 第三部分）：服務指標 vs 捷運、公車、人口密度、站點密度。

前置: compute_metrics.py、spatial_analysis.py、temporal_clusters.py
用法: python scripts/location_analysis.py
輸出: reports/location_analysis.md、reports/figures/location_*.png、data/processed/location_model_data.csv、location_coef.csv

方法：
1. Spearman 相關（不假設線性、對離群值穩健）
2. 分組比較（Mann-Whitney U）：捷運 500 m 內 vs 外、300 m 內鄰站數
3. 主模型：空間誤差模型（SEM，k = 8 最近鄰權重），附 LM 檢定、AIC、逐月穩定度
4. 穩健性：OLS（變數標準化、HC3 穩健標準誤）＋殘差 Moran's I、OLS 加行政區固定效果
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats
from scipy.spatial import cKDTree

from youbike import plotstyle as ps
from youbike.spatial_reg import Logdet, fit_sem, fit_slm, knn_weights, lm_tests
from youbike.status import ROOT

PROC, REP = ROOT / "data" / "processed", ROOT / "reports"

OUTCOMES = {"avail_bike": "見車率", "activity_per_dock": "活動量／柱", "amplitude_ratio": "振幅比"}
PREDICTORS = {"log_dist_mrt": "距捷運（log m）", "mrt_riders_500m": "500 m 內捷運日運量（千人次）",
              "bus_stops_200m": "200 m 內公車站點數", "log_pop_density": "里人口密度（log）",
              "n_within_300m": "300 m 內鄰站數", "log_cap": "柱數（log）"}
K_NEIGHBORS = 8   # 空間權重與 Moran's I 都用 k 最近鄰


def md_table(df):
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + " --- |" * len(df.columns)]
    lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def stars(p):
    return "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else ""


def morans_i(values: np.ndarray, xy: np.ndarray, k: int = 8, n_perm: int = 999, seed: int = 0):
    """k 最近鄰（列標準化）權重的 Moran's I 與置換檢定 p 值。"""
    _, idx = cKDTree(xy).query(xy, k=k + 1)
    nb = idx[:, 1:]
    z = values - values.mean()

    def I(zz):
        return (zz * zz[nb].mean(axis=1)).sum() / (zz ** 2).sum()

    obs = I(z)
    rng = np.random.default_rng(seed)
    perm = np.array([I(rng.permutation(z)) for _ in range(n_perm)])
    p = (np.sum(np.abs(perm) >= abs(obs)) + 1) / (n_perm + 1)
    return obs, p


def build() -> pd.DataFrame:
    summ = pd.read_parquet(PROC / "station_metrics.parquet")
    wk = summ[(summ["day_type"] == "平日") & ~summ["exclude"].fillna(False).astype(bool)].set_index("station_id")
    sp = pd.read_csv(PROC / "station_spatial.csv", encoding="utf-8-sig").set_index("station_id")
    cl = pd.read_csv(PROC / "station_clusters.csv", encoding="utf-8-sig").set_index("station_id")[["cluster"]]
    d = wk[list(OUTCOMES) + ["cap_median", "activity"]].join(sp, how="inner").join(cl, how="left")
    d["log_dist_mrt"] = np.log(d["dist_mrt_m"])
    d["mrt_riders_500m"] = np.where(d["dist_mrt_m"] <= 500, d["mrt_riders_daily"] / 1000, 0)
    d["log_pop_density"] = np.log(d["pop_density"].clip(lower=100))
    d["log_cap"] = np.log(d["cap_median"])
    return d.dropna(subset=list(OUTCOMES) + list(PREDICTORS))


def monthly_sem(d: pd.DataFrame) -> pd.DataFrame:
    """逐月（平日）重算三個指標，各月各跑一次 SEM，回傳 月 × 指標 × 變數 的係數與 p 值。"""
    dl = pd.read_parquet(PROC / "station_daily_metrics.parquet")
    dl = dl[dl["day_type"] == "平日"].copy()
    dl["station_id"] = dl["station_id"].astype(d.index.dtype)
    dl["month"] = pd.to_datetime(dl["date"]).dt.to_period("M").astype(str)
    g = dl.groupby(["station_id", "month"])
    mo = pd.DataFrame({"avail_bike": 1 - g["empty_min"].sum() / g["valid_min"].sum(),
                       "activity_per_dock": g["activity_per_dock"].mean(),
                       "amplitude_ratio": g["amplitude_ratio"].mean()}).reset_index()
    rows = []
    for m in sorted(mo["month"].unique()):
        dm = d[list(PREDICTORS) + ["x", "y"]].join(mo[mo["month"] == m].set_index("station_id")[list(OUTCOMES)], how="inner").dropna()
        X = dm[list(PREDICTORS)]
        Xm = sm.add_constant((X - X.mean()) / X.std()).values
        W = knn_weights(dm[["x", "y"]].values, K_NEIGHBORS)
        ld = Logdet(W)
        for o in OUTCOMES:
            y = ((dm[o] - dm[o].mean()) / dm[o].std()).values
            r = fit_sem(y, Xm, W, ld)
            for j, v in enumerate(PREDICTORS, start=1):
                rows.append({"month": m, "outcome": o, "var": v, "beta": r["beta"][j], "p": r["p"][j]})
    return pd.DataFrame(rows)


def main():
    ps.setup()
    d = build()
    d.round(4).to_csv(PROC / "location_model_data.csv", encoding="utf-8-sig")

    # ---- 1. Spearman ----
    rho = pd.DataFrame(index=list(PREDICTORS), columns=list(OUTCOMES), dtype=float)
    pv = rho.copy()
    for o in OUTCOMES:
        for p in PREDICTORS:
            r, pp = stats.spearmanr(d[p], d[o])
            rho.loc[p, o], pv.loc[p, o] = r, pp
    fig, ax = plt.subplots(figsize=(6.6, 4.2))
    cmap = plt.matplotlib.colors.LinearSegmentedColormap.from_list(
        "div", [ps.DIVERGING["neg"], ps.DIVERGING["mid"], ps.DIVERGING["pos"]])
    im = ax.imshow(rho.values.astype(float), cmap=cmap, vmin=-0.5, vmax=0.5, aspect="auto")
    ax.set_xticks(range(len(OUTCOMES)), list(OUTCOMES.values()))
    ax.set_yticks(range(len(PREDICTORS)), list(PREDICTORS.values()))
    ax.grid(False)
    for i in range(len(PREDICTORS)):
        for j in range(len(OUTCOMES)):
            ax.text(j, i, f"{rho.iat[i, j]:+.2f}{stars(pv.iat[i, j])}", ha="center", va="center", fontsize=9, color=ps.TEXT)
    cb = fig.colorbar(im, ax=ax, shrink=0.8)
    cb.set_label("Spearman ρ")
    cb.outline.set_visible(False)
    ax.set_title(f"區位變數與服務指標的相關（平日，n = {len(d)}）", loc="left")
    f1 = ps.save(fig, "location_spearman.png")

    # ---- 2. 分組比較 ----
    rows = []
    groups = {"捷運 500 m 內": d["dist_mrt_m"] <= 500,
              "300 m 內鄰站 ≥ 3": d["n_within_300m"] >= 3,
              "200 m 內公車站 ≥ 4": d["bus_stops_200m"] >= 4}
    for gname, mask in groups.items():
        for o, oname in OUTCOMES.items():
            a, b = d.loc[mask, o], d.loc[~mask, o]
            u, p = stats.mannwhitneyu(a, b)
            rows.append({"分組": gname, "指標": oname, "是（n）": f"{a.median():.3f}（{len(a)}）",
                         "否（n）": f"{b.median():.3f}（{len(b)}）", "p": f"{p:.3g}{stars(p)}"})
    grp = pd.DataFrame(rows)

    # ---- 3. 空間誤差模型（主模型）與 OLS（穩健性） ----
    X = d[list(PREDICTORS)]
    Xz = sm.add_constant((X - X.mean()) / X.std())
    xy = d[["x", "y"]].values
    W = knn_weights(xy, K_NEIGHBORS)
    ld = Logdet(W)
    models, coef_rows, lm_rows, sem_fit = {}, [], [], []
    for o, oname in OUTCOMES.items():
        y = (d[o] - d[o].mean()) / d[o].std()
        m = sm.OLS(y, Xz).fit(cov_type="HC3")
        mi, mp = morans_i(m.resid.values, xy, K_NEIGHBORS)
        sem = fit_sem(y.values, Xz.values, W, ld)
        slm = fit_slm(y.values, Xz.values, W, ld)
        mi_s, _ = morans_i(sem["resid"], xy, K_NEIGHBORS)
        models[o] = (m, mi, mp, sem, mi_s)
        ci = m.conf_int()
        for j, p in enumerate(PREDICTORS, start=1):
            b, se = sem["beta"][j], sem["se"][j]
            coef_rows.append({"outcome": oname, "var": PREDICTORS[p], "model": "SEM", "beta": b,
                              "lo": b - 1.96 * se, "hi": b + 1.96 * se, "p": sem["p"][j]})
            coef_rows.append({"outcome": oname, "var": PREDICTORS[p], "model": "OLS", "beta": m.params[p],
                              "lo": ci.loc[p, 0], "hi": ci.loc[p, 1], "p": m.pvalues[p]})
        lm_rows.append({"指標": oname, **{k: f"{v:.1f}{stars(pv)}" for k, (v, pv) in lm_tests(y.values, Xz.values, W).items()}})
        sem_fit.append({"指標": oname, "n": int(m.nobs), "λ": round(sem["lam"], 3), "λ = 0 概似比 p": f"{sem['lr_p']:.2g}",
                        "AIC：OLS": round(sem["aic_ols"]), "AIC：SEM": round(sem["aic"]), "AIC：SLM": round(slm["aic"]),
                        "SLM ρ": round(slm["rho"], 3), "殘差 Moran's I：OLS": round(mi, 3), "殘差 Moran's I：SEM": round(mi_s, 3)})
    coef = pd.DataFrame(coef_rows)
    lm_tab, sem_fit = pd.DataFrame(lm_rows), pd.DataFrame(sem_fit)

    fig, axes = plt.subplots(1, 3, figsize=(12, 3.9), sharey=True)
    ylab = list(PREDICTORS.values())[::-1]
    for ax, (o, oname) in zip(axes, OUTCOMES.items()):
        ax.axvline(0, color=ps.TEXT_2, linewidth=0.8)
        for mdl, dy, filled in [("SEM", 0.12, True), ("OLS", -0.18, False)]:
            c = coef[(coef["outcome"] == oname) & (coef["model"] == mdl)].set_index("var").loc[ylab]
            yy = np.arange(len(c)) + dy
            col = np.where(c["p"] < 0.05, ps.SERIES[0], ps.MUTED)
            ax.hlines(yy, c["lo"], c["hi"], color=col, linewidth=2 if filled else 1)
            ax.scatter(c["beta"], yy, s=40 if filled else 28, color=col if filled else ps.SURFACE,
                       edgecolor=col, linewidth=1.5, zorder=3, label=mdl)
        ax.set_yticks(np.arange(len(ylab)), ylab)
        m, mi, mp, sem, mi_s = models[o]
        ax.set_title(f"{oname}\nλ = {sem['lam']:.2f}，殘差 Moran's I {mi:.2f} → {mi_s:.2f}", loc="left", fontsize=10)
        ax.set_xlabel("標準化係數（95% CI）")
    axes[0].legend(loc="lower left", fontsize=8, frameon=False)
    fig.suptitle("空間誤差模型（實心）與 OLS（空心）標準化係數（藍 = p < 0.05，灰 = 不顯著）",
                 x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    f2 = ps.save(fig, "location_models.png")

    def coef_table(model):
        c = coef[coef["model"] == model]
        return c.assign(係數=lambda t: t["beta"].round(3).astype(str) + t["p"].map(stars)) \
            .pivot(index="var", columns="outcome", values="係數").reindex(list(PREDICTORS.values()))[list(OUTCOMES.values())]
    sem_tab, reg_tab = coef_table("SEM"), coef_table("OLS")
    fit_rows = pd.DataFrame([{"模型": OUTCOMES[o], "n": int(m.nobs), "R²": round(m.rsquared, 3),
                              "殘差 Moran's I": round(mi, 3), "Moran p": round(mp, 3)} for o, (m, mi, mp, _, _) in models.items()])

    # 逐月穩定度：每月各跑一次 SEM
    mon = monthly_sem(d)
    months = sorted(mon["month"].unique())
    mon["cell"] = mon["beta"].round(2).astype(str) + mon["p"].map(stars)
    mon_tab = mon.pivot_table(index="var", columns="outcome", values="cell", aggfunc=lambda v: "／".join(v)) \
        .reindex(index=list(PREDICTORS), columns=list(OUTCOMES)).rename(index=PREDICTORS, columns=OUTCOMES)
    stab = mon.groupby(["outcome", "var"]).apply(
        lambda z: bool((z["p"] < 0.05).all() and np.sign(z["beta"]).nunique() == 1), include_groups=False)
    full_p = coef[coef["model"] == "SEM"].set_index(["outcome", "var"])
    stable_txt = []
    for o, oname in OUTCOMES.items():
        vs = [v for v in PREDICTORS if stab.get((o, v), False)]
        parts = [f"{PREDICTORS[v]}（{'+' if full_p.loc[(oname, PREDICTORS[v]), 'beta'] > 0 else '−'}）" for v in vs]
        stable_txt.append(f"- {oname}：" + ("、".join(parts) if parts else "（無）"))
    stable_txt = "\n".join(stable_txt)
    # 係數檔（投影片圖用）：全期間 SEM／OLS 係數＋逐月是否每月都顯著且同號
    inv_o, inv_p = {v: k for k, v in OUTCOMES.items()}, {v: k for k, v in PREDICTORS.items()}
    coef.assign(stable_monthly=[bool(stab.get((inv_o[o], inv_p[v]), False)) for o, v in zip(coef["outcome"], coef["var"])]) \
        .round(4).to_csv(PROC / "location_coef.csv", index=False, encoding="utf-8-sig")

    # 穩健性：加行政區固定效果（吸收區域層級差異，降低空間自相關）
    fe = pd.get_dummies(d["sarea"], prefix="區", drop_first=True, dtype=float)
    Xfe = pd.concat([Xz, fe], axis=1)
    fe_rows = []
    for o, oname in OUTCOMES.items():
        y = (d[o] - d[o].mean()) / d[o].std()
        m2 = sm.OLS(y, Xfe).fit(cov_type="HC3")
        mi2, mp2 = morans_i(m2.resid.values, xy, K_NEIGHBORS)
        row = {"模型": oname + "（含區固定效果）", "R²": round(m2.rsquared, 3), "殘差 Moran's I": round(mi2, 3)}
        for pkey, pname in PREDICTORS.items():
            row[pname] = f"{m2.params[pkey]:.3f}{stars(m2.pvalues[pkey])}"
        fe_rows.append(row)
    fe_tab = pd.DataFrame(fe_rows)

    # 捷運站周邊：依最近捷運站分組
    near = d[d["dist_mrt_m"] <= 500].groupby("nearest_mrt").agg(
        站數=("name", "size"), 日運量=("mrt_riders_daily", "first"), 見車率中位=("avail_bike", "median"),
        活動量每柱中位=("activity_per_dock", "median")).sort_values("日運量", ascending=False).round(3)

    md = f"""# 區位關聯（原市區 8 區，平日）

由 `scripts/location_analysis.py` 產生。樣本：品質檢查通過、有完整區位變數的 {len(d)} 站。
顯著水準：\\* p < 0.05、\\*\\* p < 0.01、\\*\\*\\* p < 0.001。

## 1. Spearman 相關

![]({f1.replace('reports/', '')})

## 2. 分組比較（中位數，Mann-Whitney U）

{md_table(grp)}

## 3. 空間誤差模型（主模型）

所有變數標準化；空間權重為 {K_NEIGHBORS} 個最近鄰站、列標準化。主模型用空間誤差模型（SEM：y = Xβ + u，u = λWu + ε，最大概似估計），
理由是 OLS 殘差有明顯的空間自相關，而且 LM 檢定與 AIC 都指向 SEM。
程式在 `src/youbike/spatial_reg.py`（專案沒有裝 PySAL，用 numpy／scipy 實作）。

{md_table(sem_tab.rename_axis('變數').reset_index())}

{md_table(sem_fit)}

LM 檢定（OLS 殘差；穩健版是控制另一種空間效果之後的檢定）：

{md_table(lm_tab)}

- 穩健 LM-error 都顯著、穩健 LM-lag 不顯著或較弱，AIC 也是 SEM 最低：鄰近站殘差相似，是沒觀測到的區域因素（商圈、地形、營運區）造成的，不是「鄰站的指標影響本站」，所以用 SEM、不用 SLM（空間落後模型）。
- SEM 的殘差 Moran's I 接近 0，空間自相關已被模型吸收，標準誤不再偏樂觀。

![]({f2.replace('reports/', '')})

### 3.1 逐月穩定度

每月（{'、'.join(months)}）各自重算三個指標，各跑一次 SEM；格子內依序是各月係數（{'／'.join(months)}）：

{md_table(mon_tab.rename_axis('變數').reset_index())}

**每個月都顯著、方向一致的變數**（報告只寫這些）：

{stable_txt}

（距捷運是 log 距離，係數為負代表離捷運越近、數值越高。）

### 3.2 穩健性：OLS 與行政區固定效果

OLS（HC3 穩健標準誤）：

{md_table(reg_tab.rename_axis('變數').reset_index())}

{md_table(fit_rows)}

加入行政區固定效果的 OLS：

{md_table(fe_tab)}

OLS 的殘差 Moran's I 顯著大於 0，標準誤會被低估、顯著性偏樂觀；部分變數（例如距捷運）在 OLS 只是邊緣顯著，加入區固定效果或改用 SEM 後才變得明顯，代表 OLS 把捷運沿線的區域特性混進了殘差。

**解讀注意**：
- 解釋力有限：OLS 見車率模型 R² 只有 {models['avail_bike'][0].rsquared:.2f}。區位只解釋一小部分差異，缺車主要是配車與營運問題。
- 這是橫斷面相關，不代表因果（例如「鄰站多 → 見車率低」也可能是營運單位在高需求區多設站）。
- 活動量是差分法下限，捷運站等高周轉站被低估得更多（同一分鐘一借一還互相抵銷的機率較高）。

## 4. 捷運站周邊（500 m 內）

{md_table(near.reset_index().rename(columns={'nearest_mrt': '最近捷運站'}))}
"""
    (REP / "location_analysis.md").write_text(md, encoding="utf-8")
    print(rho.round(2).to_string()); print(sem_fit.to_string(index=False)); print(sem_tab.to_string())
    print(mon_tab.to_string())


if __name__ == "__main__":
    main()
