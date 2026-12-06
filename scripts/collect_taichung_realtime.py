"""
台中 YouBike 2.0 即時站點資料收集器
資料來源: 政府資料開放平臺 136781「臺中市公共自行車(YouBike2.0)租借站&即時車位資料」(每 10 分更新)

用法:
    python collect_taichung_realtime.py --out data/status --interval 300
    (建議每 5 分鐘抓一次，以免漏掉 10 分鐘更新點；同一 mday 會自動去重)

輸出: data/status/YYYYMMDD.csv  (一天一檔，long format: 每站每次更新一列)
欄位: fetch_time, mday, sno, sna, sarea, tot, sbi, sbi_2_0, sbi_2_0E, bemp, act, lat, lng
"""
import argparse, csv, json, os, time, datetime as dt
import urllib.request

URL = ("https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download"
       "?rid=bf0fee92-9980-418c-a095-2eacf2eb49f6")
COLS = ["fetch_time", "mday", "sno", "sna", "sarea", "tot", "sbi", "sbi_2_0", "sbi_2_0E",
        "bemp", "act", "lat", "lng"]


def fetch():
    req = urllib.request.Request(URL, headers={"User-Agent": "taichung-youbike-research"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8-sig"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/status")
    ap.add_argument("--interval", type=int, default=300, help="秒")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    seen = set()  # (sno, mday) 去重
    while True:
        now = dt.datetime.now()
        try:
            rows = fetch()
            day_file = os.path.join(a.out, now.strftime("%Y%m%d") + ".csv")
            new = not os.path.exists(day_file)
            n = 0
            with open(day_file, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(COLS)
                for s in rows:
                    key = (s["sno"], s["mday"])
                    if key in seen:
                        continue
                    seen.add(key)
                    d = (s.get("sbi_detail") or ",").split(",")
                    w.writerow([now.isoformat(timespec="seconds"), s["mday"], s["sno"],
                                s["sna"].replace("YouBike2.0_", ""), s["sarea"], s["tot"], s["sbi"],
                                d[0], d[1] if len(d) > 1 else "", s["bemp"], s["act"], s["lat"], s["lng"]])
                    n += 1
            print(f"{now:%F %T} 抓到 {len(rows)} 站, 新增 {n} 列 -> {day_file}")
            if len(seen) > 500000:
                seen.clear()
        except Exception as e:  # 網路錯誤不中斷
            print(f"{now:%F %T} 失敗: {e}")
        if a.once:
            break
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
