"""Phase 2 完成條件：抽 3 站畫一天的可借車曲線，並用獨立算法核對 metrics.py 的結果。

獨立算法：直接用原始紀錄（不補格點），每筆狀態持續到下一筆（最多 15 分），以時間加權算空站比例；
Σ|Δ| 直接用相鄰原始紀錄差。兩種算法應該非常接近（差異來自分鐘格點的取整）。

用法: python scripts/validate_metrics.py [--date 2026-09-02]
輸出: reports/figures/validate_<站號>_<日期>.png、reports/metrics_validation.md
"""
import argparse

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from youbike import plotstyle as ps
from youbike.metrics import JUMP_THRESHOLD, add_rates, minute_grid
from youbike.status import ROOT, load_stations, load_tdx

STATIONS = {500607001: "大站", 500602017: "一般站", 500608197: "低活動站"}


def independent(raw: pd.DataFrame, day: str) -> dict:
    """不經格點、直接由原始紀錄算 06:00–24:00 的見車率、見位率、Σ|Δ|。"""
    t0 = pd.Timestamp(day, tz="Asia/Taipei") + pd.Timedelta(hours=6)
    t1 = t0 + pd.Timedelta(hours=18)
    r = raw.sort_values("ts")
    r = r[r["in_service"]]
    before = r[r["ts"] <= t0].tail(1).assign(ts=t0)            # 06:00 當下的狀態
    w = pd.concat([before, r[(r["ts"] > t0) & (r["ts"] < t1)]])
    nxt = w["ts"].shift(-1).fillna(t1)
    dur = (nxt - w["ts"]).dt.total_seconds().clip(upper=15 * 60) / 60
    valid = dur.sum()
    d = w["rent"].diff().dropna()
    return {
        "valid_min": valid,
        "avail_bike": 1 - dur[w["rent"] == 0].sum() / valid,
        "avail_dock": 1 - dur[w["return"] == 0].sum() / valid,
        "activity": d.abs().sum(),   # 基準版用全部 Δ
        "net_flow": d.sum(),
    }


def plot_station(g: pd.DataFrame, info: pd.Series, label: str, day: str, m: pd.Series) -> str:
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True,
                                   gridspec_kw={"height_ratios": [3, 2], "hspace": 0.12})
    # 上：可借車數與有效柱數
    ax1.fill_between(g["ts"], 0, g["cap"].max() * 1.05, where=g["rent"].eq(0), color=ps.STATUS["critical"],
                     alpha=0.12, linewidth=0, step="post", label="空站（可借 = 0）")
    ax1.fill_between(g["ts"], 0, g["cap"].max() * 1.05, where=g["return"].eq(0), color=ps.STATUS["warning"],
                     alpha=0.18, linewidth=0, step="post", label="滿站（可還 = 0）")
    ax1.step(g["ts"], g["cap"], where="post", color=ps.MUTED, linewidth=1.2, linestyle="--", label="有效柱數（可借 + 可還）")
    ax1.step(g["ts"], g["rent"], where="post", color=ps.SERIES[0], label="可借車數")
    reb = g[g["jump"]]
    ax1.scatter(reb["ts"], reb["rent"], s=36, color=ps.SERIES[1], edgecolor=ps.SURFACE, linewidth=1.5, zorder=5,
                label=f"大跳動（單分鐘 |Δ| ≥ {JUMP_THRESHOLD}，不扣除）")
    ax1.set_ylim(0, g["cap"].max() * 1.05)
    ax1.set_ylabel("車數")
    ax1.set_title(f"{info['name']}（{info['sarea']}，{label}）— {day} 06:00–24:00", loc="left")
    ax1.legend(loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0)
    # 下：累積淨流量（全部 Δ = 當下車數 − 06:00 車數）
    cum = g["delta_use"].fillna(0).cumsum()
    ax2.axhline(0, color=ps.MUTED, linewidth=0.8)
    ax2.step(g["ts"], cum, where="post", color=ps.SERIES[2])
    ax2.set_ylabel("累積淨流量（輛）")
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=g["ts"].dt.tz))
    ax2.xaxis.set_major_locator(mdates.HourLocator(byhour=range(6, 25, 3), tz=g["ts"].dt.tz))
    txt = (f"見車率 {m['avail_bike']:.1%}　見位率 {m['avail_dock']:.1%}　"
           f"活動量下限 {m['activity']:.0f}（每柱 {m['activity_per_dock']:.1f}）　"
           f"振幅 {m['amplitude']:.0f} 輛 ÷ 柱數 {m['cap_median']:.0f} = {m['amplitude_ratio']:.2f}")
    ax2.text(0, -0.32, txt, transform=ax2.transAxes, fontsize=9, color=ps.TEXT_2)
    return ps.save(fig, f"validate_{info['station_id']}_{day}.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-09-02")
    a = ap.parse_args()
    ps.setup()
    st = load_stations().set_index("station_id")
    raw = load_tdx(a.date, a.date, stations=list(STATIONS))
    g_all = minute_grid(raw, a.date)
    daily = add_rates(pd.read_parquet(ROOT / f"data/interim/metrics/daily/{a.date}.parquet")).set_index("station_id")

    rows, figs = [], []
    for sid, label in STATIONS.items():
        info = st.loc[sid].copy()
        info["station_id"] = sid
        m = daily.loc[sid]
        figs.append(plot_station(g_all[g_all["station_id"] == sid], info, label, a.date, m))
        ind = independent(raw[raw["station_id"] == sid], a.date)
        for k in ["valid_min", "avail_bike", "avail_dock", "activity", "net_flow"]:
            rows.append({"站": f"{info['name']}（{label}）", "指標": k,
                         "metrics.py": round(float(m[k]), 4), "獨立算法": round(float(ind[k]), 4),
                         "差": round(float(m[k]) - float(ind[k]), 4)})
    tab = pd.DataFrame(rows)
    md = ["# 指標核對（Phase 2）", "",
          f"日期：{a.date}（平日）。由 `scripts/validate_metrics.py` 產生。", "",
          "## 數值核對：metrics.py（每分鐘格點）vs 獨立算法（原始紀錄時間加權）", "",
          "| 站 | 指標 | metrics.py | 獨立算法 | 差 |", "| --- | --- | --- | --- | --- |"]
    md += [f"| {r.站} | {r.指標} | {r._3} | {r.獨立算法} | {r.差} |" for r in tab.itertuples()]
    md += ["", "活動量差異來源：格點版在 06:00 第一分鐘不算 Δ、且以分鐘取整；獨立算法直接用原始紀錄差。", "",
           "## 一天的曲線", ""]
    md += [f"![]({f.replace('reports/', '')})" for f in figs]
    (ROOT / "reports/metrics_validation.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(tab.to_string(index=False))
    print("\n".join(figs))


if __name__ == "__main__":
    main()
