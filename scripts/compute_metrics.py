"""站點服務指標（Phase 2）：逐日計算原市區 8 區各站的小時／日指標，再彙整成每站 × 平日／假日。

用法:
    python scripts/compute_metrics.py                                  # 預設主分析期間 2026-09-01 ~ 2026-11-30
    python scripts/compute_metrics.py --start 2026-09-01 --end 2026-11-30 --all-districts

輸出:
    data/interim/metrics/hourly/YYYY-MM-DD.parquet   每站 × 小時（快取）
    data/interim/metrics/daily/YYYY-MM-DD.parquet    每站 × 日（快取）
    data/processed/station_daily_metrics.parquet     合併的每站 × 日
    data/processed/station_hourly_profile.parquet    每站 × 平日/假日 × 小時 平均
    data/processed/station_metrics.parquet / .csv    每站 × 平日/假日 彙整（含品質排除旗標）
"""
import argparse
import time

import pandas as pd

from youbike.calendar import day_type
from youbike.metrics import add_rates, day_metrics
from youbike.status import ROOT, TDX_DIR, load_stations, load_tdx

OUT = ROOT / "data" / "interim" / "metrics"
PROC = ROOT / "data" / "processed"


def run_days(days, stations, force=False):
    (OUT / "hourly").mkdir(parents=True, exist_ok=True)
    (OUT / "daily").mkdir(parents=True, exist_ok=True)
    for d in days:
        fh, fd = OUT / "hourly" / f"{d}.parquet", OUT / "daily" / f"{d}.parquet"
        src = TDX_DIR / f"{d}.parquet"
        if not src.exists():
            print(f"缺 {d}，跳過")
            continue
        if not force and fd.exists() and fd.stat().st_mtime >= src.stat().st_mtime:
            continue
        t = time.time()
        h, dd = day_metrics(load_tdx(d, d, stations=stations), d)
        h.to_parquet(fh, index=False)
        dd.to_parquet(fd, index=False)
        print(f"{d} {len(dd)} 站 {time.time() - t:.1f}s", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-09-01")
    ap.add_argument("--end", default="2026-11-30")  # 主分析期間到 11 月底
    ap.add_argument("--all-districts", action="store_true", help="算全市（預設只算原市區 8 區）")
    ap.add_argument("--force", action="store_true", help="忽略快取重算")
    a = ap.parse_args()

    st = load_stations()
    ids = st["station_id"] if a.all_districts else st.loc[st["urban"], "station_id"]
    days = [d.date().isoformat() for d in pd.date_range(a.start, a.end)]
    # 全市停駛日（由 data_quality.py 標記，如 2026-10-23 00:20～10-24 15:00 薔琵颱風）整天不列入：
    # 半天停駛的日子活動量、振幅會被低估，留著會拉低該日類型的中位數
    dens_f = PROC / "tdx_daily_density.csv"
    if dens_f.exists():
        dens = pd.read_csv(dens_f, encoding="utf-8-sig")
        flags = [c for c in ["citywide_outage", "citywide_gap"] if c in dens]
        if flags:
            # 全市資料缺漏日（TDX 整段沒回傳，如 2026-11-19 00–10 時）同樣整天不列入
            outage = set(dens.loc[dens[flags].astype(bool).any(axis=1), "date"].astype(str))
            if outage & set(days):
                print(f"[compute_metrics] 排除全市停駛／資料缺漏日：{'、'.join(sorted(outage & set(days)))}")
            days = [d for d in days if d not in outage]
    run_days(days, ids, a.force)

    files = [OUT / "daily" / f"{d}.parquet" for d in days if (OUT / "daily" / f"{d}.parquet").exists()]
    daily = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    daily = daily[daily["station_id"].isin(ids)]
    daily["day_type"] = day_type(daily["date"]).values
    daily = add_rates(daily)
    daily.to_parquet(PROC / "station_daily_metrics.parquet", index=False)

    hfiles = [OUT / "hourly" / f"{d}.parquet" for d in days if (OUT / "hourly" / f"{d}.parquet").exists()]
    hourly = pd.concat([pd.read_parquet(f) for f in hfiles], ignore_index=True)
    hourly = hourly[hourly["station_id"].isin(ids)]
    hourly["day_type"] = day_type(hourly["date"]).values
    sums = ["valid_min", "empty_min", "low_min", "full_min", "high_min", "net_flow", "activity",
            "activity_nf", "net_flow_nojump", "activity_nojump", "net_flow_run", "activity_run", "jump_n", "flicker_n"]
    prof = hourly.groupby(["station_id", "day_type", "hour"]).agg(
        n_days=("date", "nunique"), **{c: (c, "sum") for c in sums},
        rent_mean=("rent_mean", "mean"), cap_mean=("cap_mean", "mean")).reset_index()
    for c in ["net_flow", "activity", "activity_nf", "net_flow_nojump", "activity_nojump", "net_flow_run", "activity_run"]:
        prof[c + "_per_day"] = prof[c] / prof["n_days"]
    prof = add_rates(prof)
    prof.to_parquet(PROC / "station_hourly_profile.parquet", index=False)

    # 每站 × 平日/假日 彙整：比例用總分鐘重算；振幅、活動量取日平均與 P90
    g = daily.groupby(["station_id", "day_type"])
    summ = g.agg(n_days=("date", "nunique"), **{c: (c, "sum") for c in
                 ["valid_min", "empty_min", "low_min", "full_min", "high_min"]},
                 rent_mean=("rent_mean", "mean"), cap_mean=("cap_mean", "mean"),
                 cap_median=("cap_median", "median"),
                 max_empty_run_p90=("max_empty_run", lambda s: s.quantile(.9)),
                 max_full_run_p90=("max_full_run", lambda s: s.quantile(.9)),
                 amplitude_ratio=("amplitude_ratio", "mean"),
                 amplitude_ratio_p90=("amplitude_ratio", lambda s: s.quantile(.9)),
                 amplitude_nojump_ratio=("amplitude_nojump_ratio", "mean"),
                 amplitude_run_ratio=("amplitude_run_ratio", "mean"),
                 activity_per_dock=("activity_per_dock", "mean"),
                 activity=("activity", "mean"), activity_nf=("activity_nf", "mean"),
                 activity_nojump=("activity_nojump", "mean"),
                 activity_run=("activity_run", "mean"), net_flow=("net_flow", "mean"),
                 jump_in=("jump_in", "mean"), jump_out=("jump_out", "mean"),
                 flicker_n=("flicker_n", "mean")).reset_index()
    summ = add_rates(summ)
    qf = PROC / "station_quality.csv"
    if qf.exists():
        q = pd.read_csv(qf, encoding="utf-8-sig")[["station_id", "exclude", "exclude_reason"]]
        summ = summ.merge(q, on="station_id", how="left")
    summ = st[["station_id", "name", "sarea", "tot", "lat", "lng"]].merge(summ, on="station_id", how="right")
    summ.to_parquet(PROC / "station_metrics.parquet", index=False)
    summ.round(4).to_csv(PROC / "station_metrics.csv", index=False, encoding="utf-8-sig")
    print(f"完成：{daily['date'].nunique()} 天、{summ['station_id'].nunique()} 站 → data/processed/station_metrics.csv")
    print(summ.groupby("day_type")[["avail_bike", "avail_bike_tp", "avail_dock", "amplitude_ratio",
                                     "activity_per_dock"]].median().round(3).to_string())


if __name__ == "__main__":
    main()
