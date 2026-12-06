"""車流量合理性判讀（Phase 3）

前置: scripts/data_quality.py、scripts/compute_metrics.py
用法: python scripts/classify_stations.py [--theta 0.9]
輸出:
    reports/station_classification.csv     每站：平日／假日類別、指標、理想車數與柱數、建議（utf-8-sig）
    reports/station_classification.md      一頁摘要
    data/processed/threshold_sensitivity.csv  門檻 × 定義的各類站數（平日）
    reports/figures/classification_*.png
"""
import argparse

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from youbike import plotstyle as ps
from youbike.classify import (CATEGORIES, DOCK_BUFFER, DOCK_CUT_MIN, IDLE_AMP, IDLE_AVAIL, PEAK_HOURS, PEAK_THETA, SEVERE,
                              SEVERITIES, classify, dock_backtest, dock_settings, peak_availability, recommend,
                              robustness, sensitivity, severity)
from youbike.status import ROOT, URBAN_DISTRICTS

PROC = ROOT / "data" / "processed"
REP = ROOT / "reports"
# 問題類別用類別色（固定順序），正常用中性灰退到背景
CAT_COLORS = {"缺車": ps.SERIES[0], "缺位": ps.SERIES[1], "兩頭缺": ps.SERIES[2], "閒置柱": ps.SERIES[3],
              "正常": "#d9d8d4", "異常": ps.MUTED}
DARK_LABEL = {"閒置柱", "正常"}  # 淺色底用深色字


def md_table(df: pd.DataFrame) -> str:
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + " --- |" * len(df.columns)]
    lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(lines)


def fig_district(tab: pd.DataFrame) -> str:
    """各行政區類別組成（100% 堆疊橫條）。"""
    share = tab.div(tab.sum(axis=1), axis=0)
    order = share.sort_values("正常").index
    fig, ax = plt.subplots(figsize=(9, 4.2))
    left = np.zeros(len(order))
    for c in CATEGORIES:
        if c not in share:
            continue
        vals = share.loc[order, c].values
        ax.barh(order, vals, left=left, color=CAT_COLORS[c], edgecolor=ps.SURFACE, linewidth=2, height=0.7, label=c)
        for i, (l, v) in enumerate(zip(left, vals)):
            if v >= 0.06:
                ax.text(l + v / 2, i, f"{v:.0%}", ha="center", va="center", fontsize=8,
                        color=ps.TEXT if c in DARK_LABEL else "white")
        left += vals
    ax.set_xlim(0, 1)
    ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, _: f"{x:.0%}"))
    ax.grid(axis="y", visible=False)
    ax.legend(ncol=6, loc="lower left", bbox_to_anchor=(0, 1.02), borderaxespad=0.6)
    ax.set_title("各行政區站點類別組成（平日）", loc="left", pad=28)
    return ps.save(fig, "classification_by_district.png")


def fig_avail_hist(summ: pd.DataFrame, theta: float) -> str:
    """見車率、見位率分布（兩個小圖，同一 x 軸範圍）。"""
    s = summ[~summ["exclude"].fillna(False).astype(bool)]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    lo = np.floor(min(s["avail_bike"].quantile(0.005), s["avail_dock"].quantile(0.005), theta - 0.05) * 20) / 20
    for ax, col, title, color in [(axes[0], "avail_bike", "見車率（可借 ≥ 1 的時間比例）", ps.SERIES[0]),
                                  (axes[1], "avail_dock", "見位率（可還 ≥ 1 的時間比例）", ps.SERIES[1])]:
        bins = np.arange(lo, 1.0 + 1e-9, 0.01)
        ax.hist(s[col].clip(lower=lo), bins=bins, color=color, edgecolor=ps.SURFACE, linewidth=1)
        top = ax.get_ylim()[1] * 1.25  # 留出上方空間放標籤，不壓到長條
        ax.set_ylim(top=top)
        # θ 的標籤放線右側、分級線的標籤放線左側，兩條線才不會穿過文字
        for v, y, ls, dx, ha in [(theta, 0.95, "--", 0.004, "left"), (SEVERE, 0.95, ":", -0.004, "right")]:
            ax.axvline(v, color=ps.TEXT_2, linestyle=ls, linewidth=1)
            ax.text(v + dx, top * y, f"< {v}：{int((s[col] < v).sum())} 站", ha=ha, va="top", fontsize=9, color=ps.TEXT_2)
        ax.set_title(title, loc="left", fontsize=11)
        ax.set_xlabel(f"比例（< {lo:.2f} 併入最左格）")
        ax.set_ylabel("站數")
    fig.suptitle("原市區 8 區各站見車率與見位率分布（平日）", x=0.01, ha="left", fontsize=12, fontweight="bold")
    fig.tight_layout()
    return ps.save(fig, "classification_avail_hist.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--theta", type=float, default=0.9)
    a = ap.parse_args()
    ps.setup()

    summ_all = pd.read_parquet(PROC / "station_metrics.parquet")
    daily = pd.read_parquet(PROC / "station_daily_metrics.parquet")
    hourly = pd.read_parquet(PROC / "station_hourly_profile.parquet")
    period = f"{daily['date'].min()} ～ {daily['date'].max()}"

    res = {}
    for dt_ in ["平日", "假日"]:
        s = summ_all[summ_all["day_type"] == dt_].set_index("station_id")
        s["category"] = classify(s.reset_index(), a.theta).values
        s["severity"] = severity(s, s["category"]).values
        s = s.join(daily[daily["day_type"] == dt_].groupby("station_id")["rent_start"].median().rename("rent_start_median"))
        if dt_ == "平日":  # 尖峰旗標與穩健性只看平日（通勤尖峰）
            s = s.join(peak_availability(hourly[hourly["day_type"] == dt_]))
            s.loc[s["category"] == "異常", "peak_flag"] = ""
            s["peak_flag"] = s["peak_flag"].fillna("")
            s = s.join(robustness(daily[daily["day_type"] == dt_], a.theta).rename(columns={
                "months_below": "months_below_theta", "days_below_share": "days_below_theta_share",
                "ci_lo": "avail_bike_ci_lo", "ci_hi": "avail_bike_ci_hi", "vs_theta": "avail_bike_vs_theta"}))
        res[dt_] = s

    # 建議柱數（觀測式）：平日、假日一起看，兩種日型的值相同
    # 柱數用各日型自己的 cap_median，CSV 的柱數、建議柱數、可減柱數才會一致
    dock_cols = ["max_bikes", "amplitude_max", "ideal_docks", "dock_gap", "dock_gap_swing"]
    for dt_ in res:
        dock = dock_settings(daily, cap=res[dt_]["cap_median"]).set_index("station_id")
        res[dt_] = res[dt_].join(dock[dock_cols])
    # 減柱建議只給平日、假日都是閒置柱的站
    idle_both = (res["平日"]["category"] == "閒置柱") & (res["假日"]["category"].reindex(res["平日"].index) == "閒置柱")
    for dt_ in res:
        res[dt_]["idle_both"] = idle_both.reindex(res[dt_].index).fillna(False).astype(bool)
        res[dt_]["recommendation"] = res[dt_].apply(recommend, axis=1)
    wk, hd = res["平日"], res["假日"]
    keep = ["name", "sarea", "tot", "cap_median", "category", "severity", "peak_flag", "avail_bike", "avail_dock",
            "avail_bike_tp", "peak_bike_am", "peak_bike_pm", "peak_avail_bike", "peak_avail_dock",
            "months", "months_below_theta", "days_below_theta_share", "avail_bike_ci_lo", "avail_bike_ci_hi",
            "avail_bike_vs_theta",
            "max_empty_run_p90", "max_full_run_p90", "amplitude_ratio", "amplitude_ratio_p90", "amplitude_nojump_ratio",
            "amplitude_run_ratio", "activity_per_dock", "fill_rate", "jump_in", "jump_out", "rent_start_median",
            "max_bikes", "amplitude_max", "ideal_docks", "dock_gap", "dock_gap_swing", "idle_both", "recommendation",
            "exclude_reason", "n_days"]
    out = wk[keep].join(hd[["category", "severity", "avail_bike", "avail_dock", "amplitude_ratio", "recommendation"]]
                        .add_suffix("_假日"), how="left")
    out = out.rename(columns={"category": "category_平日", "severity": "severity_平日", "recommendation": "recommendation_平日"})
    # 完全沒有有效資料的市區站（不在 TDX、整段停止營運）也列入，類別為異常
    q = pd.read_csv(PROC / "station_quality.csv", encoding="utf-8-sig")
    q = q[q["urban"].fillna(False).astype(bool) & ~q["station_id"].isin(out.index)].set_index("station_id")
    if len(q):
        extra = q[["name", "sarea", "tot", "exclude_reason"]].assign(
            category_平日="異常", category_假日="異常", recommendation_平日="資料異常，先排除")
        out = pd.concat([out, extra])
        wk = pd.concat([wk, extra.rename(columns={"category_平日": "category"})[["name", "sarea", "category"]]])
        hd = pd.concat([hd, extra.rename(columns={"category_假日": "category"})[["name", "sarea", "category"]]])
    out.reset_index().round(3).to_csv(REP / "station_classification.csv", index=False, encoding="utf-8-sig")

    # ---- 摘要表 ----
    cnt = pd.DataFrame({"平日": wk["category"].value_counts(), "假日": hd["category"].value_counts()}).reindex(CATEGORIES).fillna(0).astype(int)
    by_dist = pd.crosstab(wk["sarea"], wk["category"]).reindex(index=URBAN_DISTRICTS, columns=CATEGORIES, fill_value=0)
    sens = sensitivity(wk.reset_index())
    sens.to_csv(PROC / "threshold_sensitivity.csv", index=False, encoding="utf-8-sig")  # 投影片圖用
    trans = pd.crosstab(out["category_平日"], out["category_假日"]).reindex(index=CATEGORIES, columns=CATEGORIES, fill_value=0)
    f1, f2 = fig_district(by_dist.drop(columns="異常")), fig_avail_hist(wk.reset_index(), a.theta)

    def top(cat, col, asc, n=10):
        t = wk[wk["category"] == cat].sort_values(col, ascending=asc).head(n)
        return md_table(t.reset_index()[["station_id", "name", "sarea", "severity", "cap_median", "avail_bike", "avail_dock",
                                         "amplitude_ratio", "activity_per_dock", "recommendation"]].round(2))

    ok = wk[wk["category"] != "異常"].copy()
    pct = lambda v: "" if pd.isna(v) else f"{v:.1%}"

    # ---- 閒置柱條件 ----
    hok = hd[hd["category"] != "異常"]
    idle_rows = []
    for av in (0.97, IDLE_AVAIL, 0.99):
        r = {"見車率、見位率 ≥": av}
        for amp in (0.4, IDLE_AMP, 0.6):
            r[f"P90 振幅比 < {amp}"] = int(((ok["avail_bike"] >= av) & (ok["avail_dock"] >= av) & (ok["amplitude_ratio_p90"] < amp)).sum())
        idle_rows.append(r)
    idle_sens = pd.DataFrame(idle_rows)
    is_idle_w = ok["category"] == "閒置柱"
    n_idle_w, n_idle_h, n_idle_both = int(is_idle_w.sum()), int((hok["category"] == "閒置柱").sum()), int(wk["idle_both"].sum())
    act_p25 = ok["activity_per_dock"].quantile(0.25)
    n_idle_above_p25 = int((is_idle_w & (ok["activity_per_dock"] > act_p25)).sum())
    # 見車率放寬到 θ 會多出的站（多是大型公園站，有時沒車：車放得少，不是柱太多）
    loose = ok[(ok["avail_bike"] >= a.theta) & (ok["avail_bike"] < IDLE_AVAIL) & (ok["avail_dock"] >= IDLE_AVAIL)
               & (ok["amplitude_ratio_p90"] < IDLE_AMP)].sort_values("cap_median", ascending=False)
    loose_names = "、".join(f"{n}（{c:.0f} 柱）" for n, c in zip(loose["name"].head(4), loose["cap_median"].head(4)))

    # ---- 建議柱數（觀測式） ----
    ib = wk[wk["idle_both"].fillna(False).astype(bool)].sort_values("dock_gap")
    cut = ib[ib["dock_gap"] <= -DOCK_CUT_MIN]
    cut_sw = ib[ib["dock_gap_swing"] <= -DOCK_CUT_MIN]
    dts = pd.to_datetime(daily["date"])
    split = dts.max().to_period("M").start_time.strftime("%Y-%m-%d")   # 最後一個月當驗證
    bt = dock_backtest(daily, ib.index, split)
    dock_tab = ib.reset_index()[["station_id", "name", "sarea", "cap_median", "max_bikes", "ideal_docks", "dock_gap",
                                 "amplitude_max", "dock_gap_swing"]].rename(columns={
        "cap_median": "柱數", "max_bikes": "最多在站車", "ideal_docks": "建議柱數", "dock_gap": "可減（觀測式）",
        "amplitude_max": "最大振幅", "dock_gap_swing": "可減上限（擺盪式）"}).round(1)

    # ---- 分級（缺車、缺位、兩頭缺 × 嚴重／輕度） ----
    def grade_tab(r):
        r = r[r["severity"].notna()]
        return pd.crosstab(r["category"].astype(str), r["severity"].astype(str)).reindex(
            index=["缺車", "缺位", "兩頭缺"], columns=SEVERITIES, fill_value=0)
    gt = pd.concat({"平日": grade_tab(wk), "假日": grade_tab(hd)}, axis=1)
    gt.columns = [f"{d}{s}" for d, s in gt.columns]
    n_sev = int(gt["平日嚴重"].sum())
    n_mild = int(gt["平日輕度"].sum())

    # ---- 見車率分布 ----
    edges = [0, 0.8, SEVERE, a.theta, 0.95, 1.0001]
    labs = [f"< {edges[1]:.0%}"] + [f"{lo:.0%}–{hi:.0%}" for lo, hi in zip(edges[1:-2], edges[2:-1])] + [f"≥ {edges[-2]:.0%}"]
    mins = [f"≥ {(1 - edges[1]) * 1080:.0f} 分"] + [f"{(1 - hi) * 1080:.0f}–{(1 - lo) * 1080:.0f} 分"
                                                    for lo, hi in zip(edges[1:-2], edges[2:-1])] + [f"< {(1 - edges[-2]) * 1080:.0f} 分"]
    bc = pd.cut(ok["avail_bike"], edges, right=False, labels=labs).value_counts().reindex(labs)
    band_t = pd.DataFrame({"見車率": labs, "站數": bc.values, "累計": bc.cumsum().values, "相當於每天（06–24 時）沒車": mins})


    # ---- 穩健性（依見車率分三組） ----
    grp_lab = [f"嚴重（< {SEVERE}）", f"輕度（{SEVERE}–{a.theta}）", f"≥ {a.theta}"]
    grp = pd.cut(ok["avail_bike"], [0, SEVERE, a.theta, 1.0001], right=False, labels=grp_lab)
    by = lambda m: m.groupby(grp, observed=False).sum().astype(int)
    has_bike_flag = ok["peak_flag"].str.contains("尖峰缺車")
    rob = pd.DataFrame({
        "站數": grp.value_counts().reindex(grp_lab),
        "各月都 < θ": by(ok["months_below_theta"] == ok["months"]),
        "至少一半日子 < θ": by(ok["days_below_theta_share"] >= 0.5),
        "區間確定 < θ": by(ok["avail_bike_vs_theta"] == "確定低於"),
        "區間無法判定": by(ok["avail_bike_vs_theta"] == "無法判定"),
        "07–09 時見車率中位": ok.groupby(grp, observed=False)["peak_bike_am"].median().map(pct),
        "17–19 時見車率中位": ok.groupby(grp, observed=False)["peak_bike_pm"].median().map(pct),
        "尖峰缺車旗標": by(has_bike_flag),
    }).rename_axis("見車率分組").reset_index()

    # ---- 尖峰旗標 ----
    pk = pd.crosstab(ok["category"].astype(str), ok["peak_flag"].replace("", "無")).reindex(
        index=[c for c in CATEGORIES if c != "異常"], fill_value=0)
    pk = pk[[c for c in ["尖峰缺車", "尖峰缺位", "尖峰缺車、尖峰缺位", "無"] if c in pk.columns]]
    normal_peak = ok[(ok["category"] == "正常") & has_bike_flag].sort_values("peak_avail_bike")
    np_dist = normal_peak["sarea"].value_counts()

    # ---- 行政區 × 問題類型 ----
    ok["problem"] = np.select(
        [ok["severity"].notna(), (ok["category"] == "正常") & has_bike_flag],
        [ok["category"].astype(str) + "（" + ok["severity"].astype(str) + "）", "正常但尖峰缺車"], "")
    order = [f"{c}（{s}）" for c in ["缺車", "兩頭缺", "缺位"] for s in SEVERITIES] + ["正常但尖峰缺車"]
    dist2 = pd.crosstab(ok["sarea"], ok["problem"]).reindex(index=URBAN_DISTRICTS, fill_value=0)
    dist2 = dist2[[c for c in order if c in dist2.columns]]

    # ---- 大跳動（單分鐘 |Δ| ≥ 5）與流量敏感度（平日、可判讀站） ----
    hw = hourly[(hourly["day_type"] == "平日") & hourly["station_id"].isin(ok.index)]
    jump_tot = hw["jump_n"].sum()
    jump_peak = hw.loc[hw["hour"].isin([7, 16, 17]), "jump_n"].sum() / max(jump_tot, 1)
    jvol = (ok["jump_in"] + ok["jump_out"]) * ok["n_days"]
    jump_share = jvol.sum() / (ok["activity"] * ok["n_days"]).sum()  # activity（基準版）已含大跳動
    jst = hw.groupby("station_id")["jump_n"].sum().sort_values(ascending=False)
    jump_top10 = jst.head(10).sum() / max(jump_tot, 1)
    jump_top_names = ok.loc[jst.head(5).index, "name"].tolist()
    flow_sens = pd.DataFrame([
        {"版本": "基準：全部 Δ", "振幅比中位": ok["amplitude_ratio"].median(),
         "振幅比 > 1 站數": int((ok["amplitude_ratio"] > 1).sum())},
        {"版本": "扣除大跳動（單分鐘 |Δ| ≥ 5）", "振幅比中位": ok["amplitude_nojump_ratio"].median(),
         "振幅比 > 1 站數": int((ok["amplitude_nojump_ratio"] > 1).sum())},
        {"版本": "扣除大跳動＋連續同向段（10 分內同向 ≥ 10）", "振幅比中位": ok["amplitude_run_ratio"].median(),
         "振幅比 > 1 站數": int((ok["amplitude_run_ratio"] > 1).sum())},
    ]).round(3)
    md = f"""# 車流量合理性判讀（原市區 8 區）

由 `scripts/classify_stations.py` 產生。期間 {period}（TDX 每分鐘資料），平日 {int(wk['n_days'].median())} 天、假日 {int(hd['n_days'].median())} 天（依政府行政機關辦公日曆）。
門檻 θ = {a.theta}，缺車／缺位／兩頭缺再分兩級：相關比率 < {SEVERE} 為**嚴重**，{SEVERE} ～ θ 為**輕度**（理由見第 3 節）。
見車率 = 可借 ≥ 1 的時間比例，見位率 = 可還 ≥ 1 的時間比例（06:00–24:00）。
平日另加**尖峰旗標**：07–09 或 17–19 時的見車率（見位率）< {PEAK_THETA} 標記為尖峰缺車（尖峰缺位），只是補充欄位，不另設類別。

> **流量是推估值。** 淨流量、振幅、活動量都由「可借車數的逐分鐘變化」推得，兩次更新之間一借一還會抵銷，所以是**下限**；
> 公開資料分不出調度，基準版用全部變化（含調度），振幅是「觀測到的車數擺盪」（第 4 節）。
> 缺車站空站後的需求看不到，所以不估「06:00 補車幾輛」；建議柱數只用觀測到的最多在站車數（3.6 節）。

## 1. 各類站數

{md_table(cnt.rename_axis('類別').reset_index())}

分級：

{md_table(gt.rename_axis('類別').reset_index())}

- 平日可判讀 {len(ok)} 站中：缺車 {cnt.loc['缺車','平日']}、缺位 {cnt.loc['缺位','平日']}、兩頭缺 {cnt.loc['兩頭缺','平日']}、閒置柱 {cnt.loc['閒置柱','平日']}、正常 {cnt.loc['正常','平日']}。
- 有問題的站分級後：**嚴重 {n_sev} 站**（{n_sev / len(ok):.0%}），輕度 {n_mild} 站（{n_mild / len(ok):.0%}）。
- 「正常」的站裡，有 **{len(normal_peak)} 站**全日見車率 ≥ θ，但尖峰時段見車率 < {PEAK_THETA}（尖峰缺車）。
- 平日見車率中位數 {ok['avail_bike'].median():.1%}、見位率中位數 {ok['avail_dock'].median():.1%}：台中市區的問題以**缺車**為主，缺位很少。
- 振幅比（觀測擺盪 ÷ 柱數）平日中位數 {ok['amplitude_ratio'].median():.2f}：一般站一天用掉約 {ok['amplitude_ratio'].median():.0%} 的柱數。

![]({f2.replace('reports/', '')})

## 2. 行政區分布（平日）

{md_table(by_dist.rename_axis('行政區').reset_index())}

![]({f1.replace('reports/', '')})

依分級與尖峰旗標：

{md_table(dist2.rename_axis('行政區').reset_index())}

## 3. 門檻與分級（平日）

### 3.1 見車率分布

{md_table(band_t)}

見車率中位數 {ok['avail_bike'].median():.1%}，θ = {a.theta} 正好在分布中間：θ 兩側的 {labs[2]}、{labs[3]} 兩段合計 {int(bc.iloc[2] + bc.iloc[3])} 站（{(bc.iloc[2] + bc.iloc[3]) / len(ok):.0%}），
所以門檻只要移動一點，缺車站數就差很多（見 3.4）。

### 3.2 分級與穩健性

{md_table(rob)}

- 各月都 < θ：{period} 內每個月各自計算見車率，每個月都 < θ（月內分鐘加總後再算）。
- 至少一半日子 < θ：當日見車率 < θ 的日子 ≥ 50%。
- 區間：每站以「日」為單位重抽 1,000 次（seed 0）算見車率，取 95% 區間；整段 < θ 為「確定 < θ」，跨過 θ 為「無法判定」。
- 嚴重組在每種檢查下幾乎都低於 θ，是報告的主要結論；輕度組約一半在門檻附近擺盪，列為「觀察」。
- 分級線 {SEVERE} 也接近見車率最差 20% 的切點（P20 = {ok['avail_bike'].quantile(0.2):.1%}），所以嚴重組同時符合絕對與相對標準。

### 3.3 尖峰旗標

規則：平日 07–09 時（{', '.join(map(str, PEAK_HOURS['am']))} 時）或 17–19 時（{', '.join(map(str, PEAK_HOURS['pm']))} 時）的見車率（見位率）< {PEAK_THETA}。
尖峰見車率 = 該時段的無車分鐘加總 ÷ 有效分鐘加總。

{md_table(pk.rename_axis('平日類別').reset_index())}

- 全日正常、但尖峰缺車的站：{len(normal_peak)} 站（{'、'.join(f'{k} {v}' for k, v in np_dist.items())}）。全日平均會把這些站的尖峰缺車蓋掉。
- 這是補充欄位，不改變類別；建議文字會提醒「尖峰前補車」。

### 3.4 門檻敏感度

{md_table(sens)}

θ = {a.theta} 沿用台北專案門檻，方便比較；但見車率中位數就在 θ 附近，單一門檻的站數很敏感，所以再以 {SEVERE} 分級（3.2）。
台北定義（可借 ≤ 1 就算無車）較嚴格，缺車站數會明顯增加，報告以「可借 ≥ 1」為主、台北定義為輔。

### 3.5 閒置柱條件

規則：見車率、見位率都 ≥ {IDLE_AVAIL}，且 P90 振幅比 < {IDLE_AMP}（90% 的日子，觀測到的車數擺盪不到柱數一半）。

- 原本還有「活動量／柱 ≤ 可判讀站 P25（{act_p25:.2f}）」，但{'符合其他條件的站活動量全部 ≤ P25' if n_idle_above_p25 == 0 else f'符合其他條件的站只有 {n_idle_above_p25} 站高於 P25'}，這個條件沒有作用，所以拿掉。
- 閒置柱平日 {n_idle_w} 站、假日 {n_idle_h} 站，**兩者都是 {n_idle_both} 站**。減柱建議只給兩者都是的站；只有一種日型閒置的站寫「低使用，持續觀察」。
- 見車率也要 ≥ {IDLE_AVAIL} 是刻意的：放寬到 θ 會多出 {len(loose)} 站，多是大型公園站（{loose_names}）。這些站有時沒車，是車放得少，不是柱太多。
- 台北的閒置柱是「理想柱數（各日交易振幅最大值）− 柱數 ≤ −5」。台中沒有交易資料，振幅又包含調度，所以不直接套用。

站數對門檻的敏感度（平日）：

{md_table(idle_sens)}

### 3.6 建議柱數（減柱建議）

規則：建議柱數 = 期間內最多同時在站車數 + {DOCK_BUFFER}（平日、假日一起看），不超過現有柱數；可減 ≥ {DOCK_CUT_MIN} 柱（同台北門檻）才給減柱建議，而且只看平日、假日都是閒置柱的站。
意思是「照現在的配車，最滿的時候也用不到的柱」：只用觀測值，不需要流量推估，也不用改配車。

- 平日、假日都是閒置柱的 {len(ib)} 站中，可減 ≥ {DOCK_CUT_MIN} 柱的有 **{len(cut)} 站，合計 {-cut['dock_gap'].sum():.0f} 柱**；其他 {len(ib) - len(cut)} 站最滿時幾乎把柱用滿，照現行配車不宜減柱。
- 擺盪式（台北：建議柱數 = 各日振幅最大值）可減 ≥ {DOCK_CUT_MIN} 柱的有 {len(cut_sw)} 站，合計 {-cut_sw['dock_gap_swing'].sum():.0f} 柱。這是**上限**：要同時把 06:00 車數調低才成立，所以只放在這裡參考。
- 回測：用 {split} 以前的日子算建議柱數，{split} 起的日子驗證（{bt['n_station_days']} 站日）。照現行配車改成建議柱數後，某個時刻會滿站的日子：觀測式 {bt['full_observed']:.1%}（不改柱數本來就有 {bt['full_current']:.1%}），擺盪式 {bt['full_swing']:.1%}。
- 不模擬 06:00 車數與 16:00 第二次調度：累積淨流量含調度，也沒有調度紀錄可以校正。

{md_table(dock_tab)}

## 4. 流量推估與調度（為什麼不扣除大跳動）

公開資料沒有調度紀錄，分不出調度車與使用者。原本把「單分鐘 |Δ可借| ≥ 5」當成疑似調度扣掉，但資料顯示這類大跳動是集中使用：

- 平日大跳動共 {int(jump_tot):,} 次，占總變動量 {jump_share:.1%}；{jump_peak:.0%} 發生在 7、16、17 時（上學、放學、下班尖峰），
  而一般調度作業的離峰時段很少。
- 大跳動集中在少數站：前 10 站占 {jump_top10:.0%}，多是學校與捷運站（{'、'.join(jump_top_names)}）。

扣掉這些集中借車、留下零星還車，累積淨流量會單向漂移，振幅被灌大。所以**基準版用全部 Δ**：

- 累積淨流量 = 當下車數 − 06:00 車數，振幅就是「觀測到的車數擺盪」，不會超過柱數。
- 調度量包含在活動量裡，無法分開；但大跳動只占總變動量的 {jump_share:.1%}，影響很小。
- 「振幅超過柱數（不調度一定空或滿）」與「06:00 補車幾輛」需要先分出調度，公開資料做不到，所以不再列為結論或建議。

敏感度對照（平日、可判讀站中位數）：

{md_table(flow_sens)}

## 5. 平日 → 假日 類別轉換

{md_table(trans.rename_axis('平日＼假日').reset_index())}

## 6. 重點清單

### 缺車最嚴重（平日見車率最低）

{top('缺車', 'avail_bike', True)}

### 全日正常、但尖峰缺車（尖峰見車率最低）

{md_table(normal_peak.head(10).reset_index()[["station_id", "name", "sarea", "cap_median", "avail_bike", "peak_bike_am",
                                                "peak_bike_pm", "recommendation"]].round(2)) if len(normal_peak) else '（無）'}

### 兩頭缺

{top('兩頭缺', 'amplitude_ratio', False)}

### 缺位

{top('缺位', 'avail_dock', True)}

### 閒置柱（活動量最低）

條件見 3.5；減柱建議只給平日、假日都是閒置柱的站。

{top('閒置柱', 'activity_per_dock', True)}

完整清單：`reports/station_classification.csv`（含分級、尖峰旗標、穩健性檢查、假日類別、06:00 車數中位、建議柱數）。
"""
    (REP / "station_classification.md").write_text(md, encoding="utf-8")
    print(cnt.to_string()); print(sens.to_string(index=False))


if __name__ == "__main__":
    main()
