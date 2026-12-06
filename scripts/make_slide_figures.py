"""投影片用圖（16:9、大字；Phase 5 簡報）

前置: classify_stations.py、spatial_analysis.py、temporal_clusters.py、location_analysis.py、sparse_trend.py
用法: python scripts/make_slide_figures.py
輸出: reports/slides/figures/sNN_*.png（NN = 投影片頁碼）

圖不放標題：投影片標題就是結論句。每張圖左下角有資料來源與期間。
配色固定（src/youbike/plotstyle.py 的 SEV）：嚴重缺車、輕度缺車、正常（灰）、閒置柱。
"""
import matplotlib.patheffects as pe
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.colors import ListedColormap
from matplotlib.patches import FancyBboxPatch, Patch
from matplotlib.ticker import PercentFormatter

from youbike import plotstyle as ps
from youbike.spatial import add_xy, coverage_grid, load_mrt, load_villages
from youbike.status import ROOT, URBAN_DISTRICTS, load_stations

PROC, REP = ROOT / "data" / "processed", ROOT / "reports"
SRC_WK = "資料：TDX 每分鐘車位，2026-09-01～11-30 平日 57 天（原市區 8 區 886 站）"
SEV = ps.SEV
HALO = [pe.withStroke(linewidth=3.5, foreground="white")]


def note(fig, text, y=-0.01):
    fig.text(0.005, y, text, fontsize=12, color=ps.MUTED, ha="left", va="top")


def pct_axis(axis, decimals=0):
    axis.set_major_formatter(PercentFormatter(1.0, decimals=decimals))


def load_cls() -> pd.DataFrame:
    """可判讀站（排除異常）；lab = 圖上用的四類，輕度兩頭缺併入輕度缺車（只有 1 站，和報告「輕度 278 站」一致）。
    見車率、見位率改用 station_metrics.parquet 的未四捨五入值（CSV 只到小數 3 位，門檻邊界的站會落錯格）。"""
    c = pd.read_csv(REP / "station_classification.csv", encoding="utf-8-sig")
    c = c[c["category_平日"] != "異常"].copy()
    m = pd.read_parquet(PROC / "station_metrics.parquet")
    m = m[m["day_type"] == "平日"].set_index("station_id")
    c["avail_bike"] = c["station_id"].map(m["avail_bike"])
    c["avail_dock"] = c["station_id"].map(m["avail_dock"])
    sev = c["severity_平日"].fillna("")
    cat = c["category_平日"]
    c["lab"] = np.select([cat.isin(["缺車", "兩頭缺"]) & (sev == "嚴重"), cat.isin(["缺車", "兩頭缺"]) & (sev == "輕度"),
                          cat == "閒置柱"], ["嚴重缺車", "輕度缺車", "閒置柱"], "正常")
    return c


def short_cluster(name: str) -> tuple[str, str]:
    base, _, rest = name.partition("（")
    return base, rest.rstrip("）")


# ---------------------------------------------------------------- 第 4 張：分析流程
def fig_pipeline():
    fig = plt.figure(figsize=(13, 5.6))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 13)
    ax.set_ylim(0, 5.6)
    ax.axis("off")

    def box(x, y, w, h, title, body, fc="#f3f2ef", ec="#cfcec9", ls="-"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.12", fc=fc, ec=ec, lw=1.6, ls=ls))
        ax.text(x + 0.2, y + h - 0.22, title, fontsize=18, fontweight="bold", va="top", color=ps.TEXT)
        ax.text(x + 0.2, y + h - 0.78, body, fontsize=14, va="top", color=ps.TEXT_2, linespacing=1.55)

    def arrow(x0, y0, x1, y1):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="-|>", color=ps.TEXT_2, lw=1.8, mutation_scale=18, shrinkA=0, shrinkB=0))

    chain = [("資料", "TDX 每分鐘車位\n站點快照、捷運、\n公車、里人口"),
             ("品質檢查", "排除 29 站\n颱風停駛 2 天\n資料缺漏 3 天"),
             ("指標", "見車率、見位率\n淨流量\n活動量下限"),
             ("檢驗", "逐分鐘重算\n捕捉率 94.6%")]
    w, h, y0, gap = 2.0, 2.0, 2.05, 0.36
    for i, (t, b) in enumerate(chain):
        x = 0.1 + i * (w + gap)
        box(x, y0, w, h, t, b)
        if i:
            arrow(x - gap, y0 + h / 2, x, y0 + h / 2)
    xr, wr, hr = 0.1 + 3 * (w + gap) + w + 0.5, 3.25, 1.45
    right = [("RQ1　車流量合理性", "缺車分級、尖峰旗標\n閒置柱與減柱建議", "#eaf2fc", "#2a78d6", "-"),
             ("RQ2　站點分析", "空間結構、時間型態分群\n區位模型（空間誤差模型）", "#eaf2fc", "#2a78d6", "-"),
             ("背景", "季節變化與\n主分析代表性", "#f3f2ef", "#a3a29d", "--")]
    x_out, y_mid = 0.1 + 3 * (w + gap) + w, y0 + h / 2
    for j, (t, b, fc, ec, ls) in enumerate(right):
        yb = 3.95 - j * (hr + 0.2)
        box(xr, yb, wr, hr, t, b, fc, ec, ls)
        arrow(x_out, y_mid, xr, yb + hr / 2)
    ax.add_patch(FancyBboxPatch((0.1, 0.25), x_out - 0.1, 0.9, boxstyle="round,pad=0,rounding_size=0.12",
                                fc="white", ec="#cfcec9", lw=1.2))
    ax.text(0.3, 0.7, "全部用 Python：src/youbike/ 共用套件＋scripts/ 執行入口；", fontsize=14, va="center", color=ps.TEXT)
    ax.text(0.3, 0.45, "python scripts/run_pipeline.py 一鍵從原始資料重跑到報告", fontsize=14, va="center", color=ps.TEXT,
            family=["Menlo", "PingFang TC"])
    return ps.save_slide(fig, "s04_pipeline.png")


# ---------------------------------------------------------------- 第 7 張：見車率、見位率分布
def fig_avail_hist(c):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    bins = np.round(np.arange(0.65, 1.0001, 0.01), 2)
    n = c["lab"].value_counts()
    # 見車率
    ax = axes[0]
    edges = bins
    bottom = np.zeros(len(bins) - 1)
    for k in ["嚴重缺車", "輕度缺車", "正常"]:      # 依站的分級堆疊，顏色和分類完全一致
        sel = c["lab"] == k if k != "正常" else c["lab"].isin(["正常", "閒置柱"])
        cnt_k, _ = np.histogram(c.loc[sel, "avail_bike"].clip(upper=0.99999), bins)
        ax.bar(edges[:-1], cnt_k, width=0.01, bottom=bottom, align="edge", color=SEV[k], edgecolor="white", linewidth=1)
        bottom += cnt_k
    cnt = bottom
    med = c["avail_bike"].median()
    ax.axvline(med, color=ps.TEXT, lw=1.4, ls="--")
    ax.text(med + 0.004, cnt.max() * 1.02, f"中位 {med:.1%}", fontsize=15, color=ps.TEXT, va="bottom")
    ax.set_ylim(0, cnt.max() * 1.15)
    ax.set_title("見車率（站上有車可借的時間比例）", loc="left", fontsize=16, color=ps.TEXT_2, fontweight="normal")
    ax.legend(handles=[Patch(color=SEV["嚴重缺車"], label=f"< 85%　嚴重缺車 {n['嚴重缺車']} 站"),
                       Patch(color=SEV["輕度缺車"], label=f"85–90%　輕度 {n['輕度缺車']} 站"),
                       Patch(color=SEV["正常"], label=f"≥ 90%　{len(c) - n['嚴重缺車'] - n['輕度缺車']} 站")],
              loc="upper left", fontsize=14, handlelength=1.2)
    # 見位率
    ax = axes[1]
    cnt2, _ = np.histogram(c["avail_dock"].clip(lower=0.65, upper=0.99999), bins)
    ax.bar(edges[:-1], cnt2, width=0.01, align="edge", color="#9a9891", edgecolor="white", linewidth=1)
    med2 = c["avail_dock"].median()
    ax.text(0.975, cnt2.max() * 0.98, f"中位 {med2:.1%}", fontsize=15, color=ps.TEXT, ha="right", va="top")
    ax.text(0.67, cnt2.max() * 0.55, f"見位率 < 90% 只有 {(c['avail_dock'] < 0.9).sum()} 站", fontsize=15, color=ps.TEXT_2)
    ax.set_ylim(0, cnt2.max() * 1.05)
    ax.set_title("見位率（站上有空位可還的時間比例）", loc="left", fontsize=16, color=ps.TEXT_2, fontweight="normal")
    for ax in axes:
        ax.set_xlim(0.65, 1.0)
        pct_axis(ax.xaxis)
        ax.set_ylabel("站數")
        ax.grid(axis="x", visible=False)
    fig.tight_layout(w_pad=3)
    note(fig, SRC_WK + "；每格 1 個百分點")
    return ps.save_slide(fig, "s07_avail_hist.png")


# ---------------------------------------------------------------- 第 8 張：門檻敏感度
def fig_threshold():
    s = pd.read_csv(PROC / "threshold_sensitivity.csv", encoding="utf-8-sig")
    own, tp = s[s["定義"].str.startswith("可借")].set_index("θ"), s[s["定義"].str.startswith("台北")].set_index("θ")
    total = int(s.iloc[0][["缺車", "缺位", "兩頭缺", "閒置柱", "正常"]].sum())
    n85, n90 = int(own.loc[0.85, "缺車"]), int(own.loc[0.9, "缺車"])
    rows = [("門檻 85%", [(n85, SEV["嚴重缺車"])], f"{n85} 站 ＝ 嚴重缺車"),
            ("門檻 90%（本報告，沿用台北）", [(n85, SEV["嚴重缺車"]), (n90 - n85, SEV["輕度缺車"])],
             f"{n90} 站（嚴重 {n85}＋輕度 {n90 - n85}）"),
            ("門檻 95%", [(int(own.loc[0.95, "缺車"]), "#b9b8b2")], f"{int(own.loc[0.95, '缺車'])} 站"),
            ("台北定義：可借 ≤ 1 就算無車，門檻 90%", [(int(tp.loc[0.9, "缺車"]), "#b9b8b2")], f"{int(tp.loc[0.9, '缺車'])} 站")]
    fig, ax = plt.subplots(figsize=(13, 4.9))
    for i, (lab, segs, val) in enumerate(rows):
        y = -i * 1.15
        x = 0
        for wdt, colr in segs:
            ax.barh(y, wdt, left=x, height=0.5, color=colr, edgecolor="white", linewidth=2)
            x += wdt
        ax.text(0, y + 0.36, lab, fontsize=16, color=ps.TEXT, va="bottom")
        ax.text(x + 10, y, val, fontsize=17, color=ps.TEXT, va="center", fontweight="bold")
    ax.axvline(total, color=ps.TEXT_2, lw=1, ls=":")
    ax.text(total, 0.75, f"可判讀 {total} 站", fontsize=13, color=ps.TEXT_2, ha="right", va="bottom")
    ax.set_xlim(0, total * 1.02)
    ax.set_ylim(-3 * 1.15 - 0.45, 1.15)
    ax.set_yticks([])
    ax.set_xlabel("缺車站數（見車率低於門檻）")
    ax.spines["left"].set_visible(False)
    ax.grid(axis="y", visible=False)
    fig.tight_layout()
    note(fig, SRC_WK + "；嚴重缺車 150 站在四種定義下見車率都低於門檻")
    return ps.save_slide(fig, "s08_threshold.png")


# ---------------------------------------------------------------- 第 9 張：全市每小時見車率
def fig_hourly(c):
    h = pd.read_parquet(PROC / "station_hourly_profile.parquet")
    h = h[h["station_id"].isin(c["station_id"])]
    hh = h.groupby(["day_type", "hour"])[["valid_min", "empty_min"]].sum()
    hh["avail_bike"] = 1 - hh["empty_min"] / hh["valid_min"]
    fig, ax = plt.subplots(figsize=(13, 5.2))
    for lo, hi, t in [(6.5, 9.5, "上午尖峰 07–09 時"), (16.5, 19.5, "傍晚尖峰 17–19 時")]:
        ax.axvspan(lo, hi, color="#f3f2ef", zorder=0)
        ax.text((lo + hi) / 2, 0.996, t, ha="center", va="top", fontsize=14, color=ps.TEXT_2)
    ax.axhline(0.9, color=ps.TEXT_2, lw=1.2, ls="--")
    ax.text(24.5, 0.9015, "門檻 90%", fontsize=14, color=ps.TEXT_2, va="bottom", ha="right")
    for dt, colr in [("平日", ps.WEEKDAY), ("假日", ps.HOLIDAY)]:
        s = hh.loc[dt, "avail_bike"]
        ax.plot(s.index, s.values, color=colr, marker="o", ms=7, mec="white", mew=1.5, label=dt, zorder=3)
    wk, we = hh.loc["平日", "avail_bike"], hh.loc["假日", "avail_bike"]
    ax.text(13, we[13] + 0.004, "假日", fontsize=16, color=ps.TEXT, fontweight="bold", ha="center", va="bottom")
    ax.text(13, wk[13] - 0.004, "平日", fontsize=16, color=ps.TEXT, fontweight="bold", ha="center", va="top")
    for hr in (8, 17):
        ax.annotate(f"{hr} 時 {wk[hr]:.1%}", xy=(hr, wk[hr]), xytext=(hr + 0.9, wk[hr] - 0.012), fontsize=16,
                    color=ps.TEXT, fontweight="bold", va="center",
                    arrowprops=dict(arrowstyle="-", color=ps.TEXT_2, lw=1))
    ax.set_xlim(5.6, 24.6)
    ax.set_ylim(0.82, 1.0)
    ax.set_yticks([0.85, 0.9, 0.95, 1.0])
    ax.set_xticks(range(6, 24, 2), [f"{x} 時" for x in range(6, 24, 2)])
    pct_axis(ax.yaxis)
    ax.set_ylabel("全市見車率")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="lower right", ncol=2, fontsize=14)
    fig.tight_layout()
    note(fig, "資料：TDX 每分鐘車位，2026-09-01～11-30（平日 57 天、假日 29 天）；全市 = 886 站的無車分鐘加總 ÷ 有效分鐘加總")
    return ps.save_slide(fig, "s09_hourly.png")


# ---------------------------------------------------------------- 第 10 張：站點分類地圖＋行政區
def map_size(uv, width=9.6):
    x0, y0, x1, y1 = uv.total_bounds
    return width, width * (y1 - y0 + 400) / (x1 - x0 + 400) + 0.25


def base_map(ax, uv, dist, label=True, shift=None):
    uv.plot(ax=ax, facecolor="#f3f2ef", edgecolor="none")
    dist.boundary.plot(ax=ax, color="#b9b8b2", linewidth=1)
    x0, y0, x1, y1 = uv.total_bounds
    ax.set_xlim(x0 - 200, x1 + 200)
    ax.set_ylim(y0 - 200, y1 + 200)
    ax.set_aspect("equal")
    ax.set_axis_off()
    if label:
        for t, g in dist.iterrows():
            p = g.geometry.representative_point()
            dx, dy = (shift or {}).get(t, (0, 0))
            ax.text(p.x + dx, p.y + dy, t, fontsize=15, ha="center", va="center", color=ps.TEXT, fontweight="bold",
                    path_effects=HALO, zorder=6)


def mrt_line(ax):
    m = load_mrt()
    m = m.assign(k=m["車站編號"].str.extract(r"(\d+)", expand=False).astype(float)).sort_values("k")
    ax.plot(m["x"], m["y"], color="#3d3c39", lw=2.6, zorder=4, solid_capstyle="round")
    ax.scatter(m["x"], m["y"], s=34, color="white", edgecolor="#3d3c39", linewidth=1.6, zorder=5)
    return m


def fig_map(c, vil):
    uv = vil[vil["urban"]]
    dist = uv.dissolve("TOWNNAME")
    sp = pd.read_csv(PROC / "station_spatial.csv", encoding="utf-8-sig")[["station_id", "x", "y"]]
    d = c.merge(sp, on="station_id")
    fig, ax = plt.subplots(figsize=map_size(uv))
    base_map(ax, uv, dist)
    mrt_line(ax)
    for lab, s, z in [("正常", 14, 2), ("閒置柱", 40, 3), ("輕度缺車", 26, 3), ("嚴重缺車", 44, 4)]:
        g = d[d["lab"] == lab]
        ax.scatter(g["x"], g["y"], s=s, color=SEV[lab], edgecolor="white", linewidth=0.6, zorder=z)
    n = d["lab"].value_counts()
    ax.legend(handles=[Line2D([], [], marker="o", ls="", ms=10, color=SEV[k], label=f"{k} {n.get(k, 0)} 站")
                       for k in ["嚴重缺車", "輕度缺車", "正常", "閒置柱"]]
              + [Line2D([], [], color="#3d3c39", lw=2.6, marker="o", mfc="white", ms=7, label="捷運綠線")],
              loc="lower right", fontsize=14, frameon=True, facecolor="white", edgecolor="none", framealpha=0.9)
    fig.tight_layout()
    note(fig, "資料：TDX 每分鐘車位，2026-09～11 平日；輕度缺車含兩頭缺 1 站")
    f1 = ps.save_slide(fig, "s10_map.png")

    # 行政區長條
    t = pd.crosstab(d["sarea"], d["lab"]).reindex(index=URBAN_DISTRICTS, columns=list(SEV), fill_value=0)
    t["缺車"] = t["嚴重缺車"] + t["輕度缺車"]
    t["其他"] = t["正常"] + t["閒置柱"]
    t = t.sort_values("缺車")
    fig, ax = plt.subplots(figsize=(6, 7.4))
    y = np.arange(len(t))
    left = np.zeros(len(t))
    for k, colr in [("嚴重缺車", SEV["嚴重缺車"]), ("輕度缺車", SEV["輕度缺車"]), ("其他", SEV["正常"])]:
        ax.barh(y, t[k], left=left, height=0.62, color=colr, edgecolor="white", linewidth=2, label=k if k != "其他" else "正常＋閒置柱")
        left += t[k].values
    for yi, (dn, r) in zip(y, t.iterrows()):
        ax.text(r["缺車"] + r["其他"] + 4, yi, f"{r['缺車']}／{r['缺車'] + r['其他']}", va="center", fontsize=15, color=ps.TEXT)
    ax.set_yticks(y, [s.replace("區", "") for s in t.index], fontsize=16)
    ax.set_xlim(0, (t["缺車"] + t["其他"]).max() * 1.32)
    ax.set_xlabel("站數（標籤：缺車／全部）")
    ax.grid(axis="y", visible=False)
    ax.spines["left"].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower right", fontsize=14)
    fig.tight_layout()
    top3 = t["缺車"].sort_values(ascending=False).head(3)
    n_both = int((d["category_平日"] == "兩頭缺").sum())
    note(fig, f"{'、'.join(s.replace('區', '') for s in top3.index)}合計 {top3.sum()} 站，占缺車站 {top3.sum() / t['缺車'].sum():.0%}"
              + (f"；輕度含兩頭缺 {n_both} 站" if n_both else ""))
    f2 = ps.save_slide(fig, "s10_district.png")
    return f1, f2


# ---------------------------------------------------------------- 第 12 張：服務缺口地圖
def fig_gap(vil):
    uv = vil[vil["urban"]]
    dist = uv.dissolve("TOWNNAME")
    st = add_xy(load_stations())
    st = st[st["act"] == 1]
    grid = coverage_grid(vil, st[["x", "y"]].values, 100)
    fig, ax = plt.subplots(figsize=map_size(uv))
    base_map(ax, uv, dist, label=False)
    lim = ax.get_xlim(), ax.get_ylim()
    x0, y0 = uv.total_bounds[:2]
    gx = np.round((grid.geometry.x.values - x0 - 50) / 100).astype(int)
    gy = np.round((grid.geometry.y.values - y0 - 50) / 100).astype(int)
    arr = np.full((gy.max() + 1, gx.max() + 1), np.nan)
    dd = grid["dist_station_m"].values
    arr[gy, gx] = np.where(dd > 500, 2, np.where(dd > 300, 1, np.nan))
    ax.imshow(arr, origin="lower", extent=(x0, x0 + 100 * arr.shape[1], y0, y0 + 100 * arr.shape[0]),
              cmap=ListedColormap(["#cdc3f3", "#5b3fd6"]), vmin=1, vmax=2, interpolation="nearest", zorder=2)
    ax.set_xlim(*lim[0])
    ax.set_ylim(*lim[1])
    inner = st["urban"].astype(bool)
    ax.scatter(st.loc[~inner, "x"], st.loc[~inner, "y"], s=5, color="#b9b8b2", linewidths=0, zorder=3)
    ax.scatter(st.loc[inner, "x"], st.loc[inner, "y"], s=5, color="#3d3c39", linewidths=0, zorder=3)
    for t, g in dist.iterrows():
        p = g.geometry.representative_point()
        dx, dy = {"北屯區": (2600, -1600)}.get(t, (0, 0))
        ax.text(p.x + dx, p.y + dy, t, fontsize=15, ha="center", va="center", color=ps.TEXT_2, path_effects=HALO, zorder=6)
    vp = pd.read_csv(PROC / "village_profile.csv", encoding="utf-8-sig").sort_values("gap500_pop", ascending=False).head(3)
    for _, r in vp.iterrows():
        geom = uv[(uv["TOWNNAME"] == r["TOWNNAME"]) & (uv["VILLNAME"] == r["VILLNAME"])].geometry.iloc[0]
        p = geom.representative_point()
        ax.annotate(f"{r['VILLNAME']}　約 {r['gap500_pop']:,.0f} 人", xy=(p.x, p.y), xytext=(0, 24), textcoords="offset points",
                    fontsize=14, color=ps.TEXT, fontweight="bold", ha="center", va="bottom", zorder=7,
                    bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="none", alpha=0.9),
                    arrowprops=dict(arrowstyle="-", color=ps.TEXT, lw=1.2))
        ax.scatter(p.x, p.y, s=40, color="white", edgecolor=ps.TEXT, linewidth=1.5, zorder=8)
    gap_pop = grid.loc[grid["dist_station_m"] > 500, "pop"].sum()
    ax.legend(handles=[Patch(color="#5b3fd6", label=f"距最近站 > 500 m（約 {gap_pop / 1e4:.1f} 萬人）"),
                       Patch(color="#cdc3f3", label="距最近站 300–500 m"),
                       Line2D([], [], marker="o", ls="", ms=5, color="#3d3c39", label="YouBike 站（灰 = 8 區外）")],
              loc="lower right", fontsize=14, frameon=True, facecolor="white", edgecolor="none", framealpha=0.9)
    fig.tight_layout()
    note(fig, "資料：2026-11-19 站點快照（含 8 區外營運中站）、內政部村里界；里人口 112 年 5 月按 2026-09 區人口調整，"
              "\n100 m 網格，人口依所在里的密度均勻分配")
    return ps.save_slide(fig, "s12_gap_map.png")


# ---------------------------------------------------------------- 第 13 張：四群淨流量剖面
def fig_clusters():
    cl = pd.read_csv(PROC / "station_clusters.csv", encoding="utf-8-sig")
    order = [n for n in pd.read_csv(PROC / "cluster_severity.csv", encoding="utf-8-sig")["cluster"] if not n.startswith("低活動")]
    h = pd.read_parquet(PROC / "station_hourly_profile.parquet")
    h = h[h["day_type"] == "平日"].merge(cl[["station_id", "cluster"]], on="station_id")
    fig, axes = plt.subplots(1, len(order), figsize=(13, 5), sharey=True)
    for ax, nm in zip(axes, order):
        g = h[h["cluster"] == nm].groupby("hour")["net_flow_per_day"]
        q1, q3, mean = g.quantile(0.25), g.quantile(0.75), g.mean()
        ax.fill_between(q1.index, q1.values, q3.values, color="#2a78d6", alpha=0.18, linewidth=0)
        ax.plot(mean.index, mean.values, color="#2a78d6", lw=2.8)
        ax.axhline(0, color=ps.TEXT_2, lw=1)
        base, detail = short_cluster(nm)
        ax.set_title(f"{base}\n{detail}・{(cl['cluster'] == nm).sum()} 站", loc="left", fontsize=16, linespacing=1.4)
        ax.set_xticks([6, 12, 18], ["6 時", "12 時", "18 時"])
        ax.set_xlim(6, 23)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("每站每小時淨流量（輛）")
    lo_, hi_ = axes[0].get_ylim()
    axes[0].text(6.4, hi_ * 0.92, "↑ 車變多（還 > 借）", fontsize=13, color=ps.TEXT_2, va="top")
    axes[0].text(6.4, lo_ * 0.92, "↓ 車變少（借 > 還）", fontsize=13, color=ps.TEXT_2, va="bottom")
    fig.tight_layout(w_pad=1.5)
    note(fig, SRC_WK.replace("（原市區 8 區 886 站）", "") + "；粗線 = 群平均，淺色帶 = 中間 50% 的站；"
              "淨流量含調度、一借一還會抵銷（下限）")
    return ps.save_slide(fig, "s13_clusters.png")


# ---------------------------------------------------------------- 第 14 張：型態 × 缺車分級
def fig_cluster_severity():
    cs = pd.read_csv(PROC / "cluster_severity.csv", encoding="utf-8-sig")
    cs = cs[~cs["cluster"].str.startswith("低活動")].copy()
    cs["輕度缺車"] = cs["輕度缺車"] + cs.filter(like="兩頭缺").sum(axis=1)
    cs = cs.sort_values("嚴重缺車比例")
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13, 5), sharey=True, gridspec_kw={"width_ratios": [3, 1.25]})
    y = np.arange(len(cs))
    left = np.zeros(len(cs))
    for k in ["嚴重缺車", "輕度缺車", "正常", "閒置柱"]:
        share = (cs[k] / cs["站數"]).values
        ax.barh(y, share, left=left, height=0.62, color=SEV[k], edgecolor="white", linewidth=2, label=k)
        if k == "嚴重缺車":
            for yi, sh, nn in zip(y, share, cs[k]):
                ax.text(0.012, yi, f"{sh:.1%}", va="center", fontsize=15, color="white", fontweight="bold")
        left += share
    labels = [f"{short_cluster(n)[0]}（{s} 站）\n{short_cluster(n)[1]}" for n, s in zip(cs["cluster"], cs["站數"])]
    ax.set_yticks(y, labels, fontsize=14)
    ax.set_xlim(0, 1)
    pct_axis(ax.xaxis)
    ax.set_xlabel("站數比例（平日分級）")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.13), ncol=4, fontsize=14, handlelength=1.2)
    ax2.barh(y, cs["尖峰缺車旗標比例"], height=0.62, color="#6f6e69")
    for yi, v in zip(y, cs["尖峰缺車旗標比例"]):
        ax2.text(v + 0.02, yi, f"{v:.0%}", va="center", fontsize=15, color=ps.TEXT, fontweight="bold")
    ax2.set_xlim(0, 0.8)
    pct_axis(ax2.xaxis)
    ax2.set_title("尖峰缺車旗標比例", loc="left", fontsize=15, color=ps.TEXT_2, fontweight="normal")
    for a in (ax, ax2):
        a.grid(axis="y", visible=False)
        a.spines["left"].set_visible(False)
        a.tick_params(axis="y", length=0)
    fig.tight_layout(w_pad=2)
    res = cs[cs["cluster"].str.startswith("住宅型")]["嚴重缺車"].sum()
    note(fig, SRC_WK.replace("（原市區 8 區 886 站）", "") + f"；嚴重缺車 {cs['嚴重缺車'].sum()} 站中 {res} 站是住宅型；"
              "輕度缺車含兩頭缺；\n尖峰缺車旗標 = 07–09 或 17–19 時見車率 < 80%（不分類別）；不含活動量太低、不分群的 46 站")
    return ps.save_slide(fig, "s14_cluster_severity.png")


# ---------------------------------------------------------------- 第 15 張：空間誤差模型係數
def fig_sem():
    co = pd.read_csv(PROC / "location_coef.csv", encoding="utf-8-sig")
    co = co[co["model"] == "SEM"]
    names = {"距捷運（log m）": "距捷運站距離", "500 m 內捷運日運量（千人次）": "500 m 內捷運日運量",
             "200 m 內公車站點數": "200 m 內公車站數", "里人口密度（log）": "里人口密度",
             "300 m 內鄰站數": "300 m 內鄰站數", "柱數（log）": "柱數"}
    ylab = list(names)[::-1]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), sharey=True)
    for ax, (oc, title) in zip(axes, [("見車率", "見車率"), ("活動量／柱", "活動量下限／柱")]):
        c = co[co["outcome"] == oc].set_index("var").loc[ylab]
        yy = np.arange(len(c))
        ax.axvline(0, color=ps.TEXT_2, lw=1.2)
        for yi, (_, r) in zip(yy, c.iterrows()):
            ok = bool(r["stable_monthly"]) and r["p"] < 0.05
            colr = "#2a78d6" if ok else "#a3a29d"
            ax.hlines(yi, r["lo"], r["hi"], color=colr, lw=3 if ok else 1.8)
            ax.scatter(r["beta"], yi, s=120, color=colr if ok else "white", edgecolor=colr, linewidth=2, zorder=3)
            if ok:
                right = r["beta"] >= 0
                ax.text(r["hi"] + 0.03 if right else r["lo"] - 0.03, yi, f"{r['beta']:+.2f}", fontsize=15, fontweight="bold",
                        color=ps.TEXT, va="center", ha="left" if right else "right")
        ax.set_yticks(yy, [names[v] for v in ylab], fontsize=15)
        ax.set_xlim(-0.75, 0.6)
        ax.set_title(title, loc="left", fontsize=17)
        ax.set_xlabel("標準化係數（← 越低　越高 →）")
        ax.grid(axis="y", visible=False)
        ax.tick_params(axis="y", length=0)
    fig.tight_layout(w_pad=2)
    fig.legend(handles=[Line2D([], [], marker="o", color="#2a78d6", ms=10, lw=3, label="9、10、11 月每月都顯著且方向相同"),
                        Line2D([], [], marker="o", color="#a3a29d", mfc="white", ms=10, lw=1.8, label="不穩定或不顯著")],
               loc="lower center", bbox_to_anchor=(0.55, 0.99), ncol=2, fontsize=14, columnspacing=2.5)
    note(fig, "空間誤差模型（8 最近鄰權重），平日，變數標準化；橫線 = 95% 信賴區間；距離、人口密度、柱數取 log。"
              "\n橫斷面相關，不是因果（例如高需求區本來就多設站）")
    return ps.save_slide(fig, "s15_sem.png")


# ---------------------------------------------------------------- 第 16 張：季節背景
def fig_seasonal():
    mon = pd.read_csv(PROC / "monthly_availability.csv", encoding="utf-8-sig")
    w = mon[mon["day_type"] == "平日"].set_index("month")["avail_mean_panel"]
    last12 = w.index[-12:]
    dense = mon[(mon["day_type"] == "平日") & mon["dense"]]["month"].tolist()
    yr, main = w[last12].mean(), w[dense].mean()
    rep = pd.read_csv(PROC / "monthly_representativeness.csv", encoding="utf-8-sig")
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13, 5), gridspec_kw={"width_ratios": [1.35, 1]})
    x = np.arange(len(last12))
    i0 = list(last12).index(dense[0])
    ax.axvspan(i0 - 0.45, len(last12) - 0.55, color="#eaf2fc", zorder=0)
    ax.text((i0 + len(last12) - 1) / 2, 0.948, f"主分析\n{main:.1%}", ha="center", va="top", fontsize=15, color=ps.WEEKDAY,
            fontweight="bold")
    ax.axhline(yr, color=ps.TEXT_2, lw=1.3, ls="--")
    ax.text(-0.4, yr + 0.003, f"12 個月平均 {yr:.1%}", fontsize=14, color=ps.TEXT_2, va="bottom")
    ax.plot(x, w[last12].values, color=ps.WEEKDAY, marker="o", ms=8, mec="white", mew=1.5)
    ax.set_xticks(x, [f"{int(m[5:])}" for m in last12], fontsize=13)
    ax.set_xlabel(f"月（{last12[0]}～{last12[-1]}）", fontsize=13)
    ax.set_ylim(0.79, 0.95)
    pct_axis(ax.yaxis)
    ax.set_ylabel("平日見車率（固定 743 站）")
    ax.grid(axis="x", visible=False)
    # 嚴重缺車名單在其他月份
    r = rep.set_index("month")["其中見車率 < 0.9"]
    xs = np.arange(len(r))
    ax2.bar(xs, r.values, color=SEV["嚴重缺車"], width=0.7)
    for xi, v in zip(xs, r.values):
        ax2.text(xi, v + 0.015, f"{v:.0%}", ha="center", fontsize=12, color=ps.TEXT)
    ax2.set_xticks(xs, [f"{int(m[5:])}" for m in r.index], fontsize=13)
    ax2.set_xlabel(f"月（{r.index[0]}～{r.index[-1]}）", fontsize=13)
    ax2.set_ylim(0, 1.12)
    ax2.set_yticks([0, 0.5, 1])
    pct_axis(ax2.yaxis)
    ax2.set_title("嚴重缺車 150 站在其他月份仍 < 90% 的比例", loc="left", fontsize=15, color=ps.TEXT_2, fontweight="normal")
    ax2.grid(axis="x", visible=False)
    fig.tight_layout(w_pad=2.5)
    note(fig, f"資料：TDX 歷史車位 {last12[0]}～{last12[-1]}；2026-08 以前每站每日只有數十筆，用 5 分鐘格點估計；"
              "固定樣本 = 每個月都有資料的 743 站；\n季節起伏的原因（天氣、需求、調度）分不出來，只當背景")
    return ps.save_slide(fig, "s16_seasonal.png")


def main():
    ps.setup_slides()
    c = load_cls()
    vil = load_villages()
    out = [fig_pipeline(), fig_avail_hist(c), fig_threshold(), fig_hourly(c), *fig_map(c, vil), fig_gap(vil),
           fig_clusters(), fig_cluster_severity(), fig_sem(), fig_seasonal()]
    print("\n".join(out))


if __name__ == "__main__":
    main()
