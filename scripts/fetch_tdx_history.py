"""
TDX 公共自行車「歷史即時車位」補抓（台中市），逐日下載並轉成 parquet
- 可回溯 2021-06-01 以後的資料
- 需先到 https://tdx.transportdata.tw 註冊會員並建立 API 金鑰，填入專案根目錄 .env
  （TDX_CLIENT_ID / TDX_CLIENT_SECRET，範本見 .env.example）

用法:
    python scripts/fetch_tdx_history.py --start 2025-11-01 --end 2026-10-31
    python scripts/fetch_tdx_history.py --convert data/tdx_history/Taichung_2026-10-01~2026-10-07.csv

輸出:
    data/tdx_history/parquet/YYYY-MM-DD.parquet   每日一檔（欄位見 src/youbike/tdx.py）
    data/tdx_history/fetch_log.csv                每次下載的紀錄
- 已存在的日期會跳過，中斷後重跑即可續抓。
- 原始 CSV 每日約 27 MB（gzip）／285 MB（解壓），預設轉檔後刪除；--keep-raw 保留 .csv.gz。
- TDX 限流每分鐘 5 次；每次請求之間固定 sleep，失敗會退避重試。
"""
import argparse
import csv
import datetime as dt
import os
import sys
import time
import urllib.error
from pathlib import Path

from youbike.tdx import TokenManager, download_day_gz, load_dotenv, read_tdx_csv, split_csv_to_days, \
    local_date, write_day_parquet

import pyarrow.compute as pc


def log_row(log_path: Path, **kw):
    new = not log_path.exists()
    with open(log_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["logged_at", "date", "status", "rows", "stations",
                                          "gz_bytes", "parquet_bytes", "seconds", "message"])
        if new:
            w.writeheader()
        w.writerow({"logged_at": dt.datetime.now().isoformat(timespec="seconds"), **kw})


def fetch_one(day: dt.date, a, tokens: TokenManager, pq_dir: Path, raw_dir: Path, log_path: Path) -> bool:
    dest = pq_dir / f"{day}.parquet"
    gz = raw_dir / f"Taichung_{day}.csv.gz"
    for attempt in range(1, a.retries + 1):
        t0 = time.time()
        try:
            nbytes = gz.stat().st_size if gz.exists() else download_day_gz(day, gz, tokens, a.city)
            tb = read_tdx_csv(gz)
            days = local_date(tb)
            other = tb.num_rows - pc.sum(pc.equal(days, str(day))).as_py()
            if other:  # 理論上不會發生；有的話只留當日
                tb = tb.filter(pc.equal(days, str(day)))
            if tb.num_rows == 0:
                raise RuntimeError("當日 0 筆")
            write_day_parquet(tb, dest)
            if not a.keep_raw:
                gz.unlink(missing_ok=True)
            nst = pc.count_distinct(tb["station_id"]).as_py()
            sec = round(time.time() - t0, 1)
            log_row(log_path, date=day, status="ok", rows=tb.num_rows, stations=nst, gz_bytes=nbytes,
                    parquet_bytes=dest.stat().st_size, seconds=sec,
                    message=f"捨棄非當日 {other} 筆" if other else "")
            print(f"{dt.datetime.now():%F %T} OK {day} {tb.num_rows:,} 列 {nst} 站 "
                  f"gz {nbytes/1e6:.1f} MB → parquet {dest.stat().st_size/1e6:.1f} MB ({sec}s)", flush=True)
            return True
        except urllib.error.HTTPError as e:
            msg = f"HTTP {e.code}"
            if e.code == 401:
                try:
                    tokens.get(force=True)
                except urllib.error.HTTPError as te:
                    body = te.read()[:200].decode("utf-8", "replace")
                    log_row(log_path, date=day, status="error", message=f"token 失敗 HTTP {te.code}: {body}")
                    sys.exit(f"TDX 金鑰無法取得 token（HTTP {te.code}：{body}）。"
                             "請到 TDX 會員中心確認金鑰是否有效，更新 .env 後重跑同一指令即可續抓。")
            wait = 70 if e.code == 429 else 30 * attempt
        except Exception as e:  # 網路中斷、解析失敗等
            msg = f"{type(e).__name__}: {str(e)[:200]}"
            gz.unlink(missing_ok=True)  # 可能是不完整的檔
            wait = 30 * attempt
        print(f"{dt.datetime.now():%F %T} 失敗 {day} 第 {attempt} 次: {msg}；{wait}s 後重試", flush=True)
        log_row(log_path, date=day, status="error", seconds=round(time.time() - t0, 1), message=msg)
        time.sleep(wait)
    return False


def main():
    os.chdir(Path(__file__).resolve().parents[1])  # 專案根目錄
    load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", default="Taichung")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out", default="data/tdx_history")
    ap.add_argument("--keep-raw", action="store_true", help="保留原始 .csv.gz")
    ap.add_argument("--sleep", type=float, default=15, help="每次請求之間的秒數")
    ap.add_argument("--retries", type=int, default=4)
    ap.add_argument("--convert", nargs="+", help="只把已下載的 TDX CSV 轉成每日 parquet，不連網")
    a = ap.parse_args()

    out = Path(a.out)
    pq_dir, raw_dir = out / "parquet", out / "raw"
    pq_dir.mkdir(parents=True, exist_ok=True)
    raw_dir.mkdir(parents=True, exist_ok=True)

    if a.convert:
        for p in a.convert:
            res = split_csv_to_days(p, pq_dir)
            for d, n in sorted(res.items()):
                print(f"{p} → {d}.parquet {n:,} 列")
        return

    if not (a.start and a.end):
        ap.error("需要 --start 與 --end（或用 --convert）")
    tokens = TokenManager(os.environ["TDX_CLIENT_ID"], os.environ["TDX_CLIENT_SECRET"])
    d, d1 = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    todo = [d + dt.timedelta(days=i) for i in range((d1 - d).days + 1)]
    todo = [x for x in todo if not (pq_dir / f"{x}.parquet").exists()]
    print(f"待抓 {len(todo)} 天（{a.start} ~ {a.end}，已存在的跳過）", flush=True)
    failed = []
    for i, day in enumerate(todo):
        if not fetch_one(day, a, tokens, pq_dir, raw_dir, out / "fetch_log.csv"):
            failed.append(day)
        if i < len(todo) - 1:
            time.sleep(a.sleep)
    print(f"完成。失敗 {len(failed)} 天" + (f"：{', '.join(map(str, failed))}（重跑同指令即可補）" if failed else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
