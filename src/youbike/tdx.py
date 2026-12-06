"""TDX 公共自行車歷史車位：下載、轉檔（CSV → 每日 parquet）。

TDX 歷史車位 CSV 欄位（2026-10-01 實測）：
    StationUID, StationID, ServiceStatus, ServiceType, AvailableRentBikes,
    AvailableReturnBikes, SrcUpdateTime, UpdateTime, GeneralBikes, ElectricBikes
- 每站約每分鐘一筆（1,414 筆／站／日），Dates=某日 回傳台灣時間 00:00–23:59。
- 沒有柱數欄位；柱數要另外從站點資料取得，或用 可借 + 可還 當有效柱數。
- 未壓縮約 285 MB／日，所以只留需要的欄位、轉 parquet。

輸出 parquet 欄位：
    station_id (int32)      = StationID（即台中 sno）
    ts (timestamp, +08:00)  = SrcUpdateTime（來源端更新時間）
    rent, return (int16)    = AvailableRentBikes, AvailableReturnBikes
    rent_general, rent_electric (int16) = GeneralBikes, ElectricBikes
    service_status (dictionary string)  = ServiceStatus（正常營運／停止營運…）
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pv
import pyarrow.parquet as pq

TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
HIS_URL = ("https://tdx.transportdata.tw/api/historical/v2/Historical/Bike/Availability/{city}"
           "?Dates={dates}&%24format=CSV")
TZ = "Asia/Taipei"

SCHEMA = pa.schema([
    ("station_id", pa.int32()),
    ("ts", pa.timestamp("s", tz=TZ)),
    ("rent", pa.int16()),
    ("return", pa.int16()),
    ("rent_general", pa.int16()),
    ("rent_electric", pa.int16()),
    ("service_status", pa.dictionary(pa.int8(), pa.string())),
])


def load_dotenv(path: str | os.PathLike = ".env") -> None:
    """讀專案根目錄 .env（KEY=VALUE），不覆蓋已存在的環境變數。"""
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


class TokenManager:
    """client_credentials token，過期前自動重取（TDX token 有效 24 小時，這裡 6 小時就換）。"""

    def __init__(self, client_id: str, client_secret: str, max_age_s: int = 6 * 3600):
        self.cid, self.secret, self.max_age = client_id, client_secret, max_age_s
        self._token, self._t = None, 0.0

    def get(self, force: bool = False) -> str:
        if force or self._token is None or time.time() - self._t > self.max_age:
            body = urllib.parse.urlencode({"grant_type": "client_credentials",
                                           "client_id": self.cid,
                                           "client_secret": self.secret}).encode()
            req = urllib.request.Request(TOKEN_URL, data=body,
                                         headers={"content-type": "application/x-www-form-urlencoded"})
            with urllib.request.urlopen(req, timeout=60) as r:
                self._token = json.loads(r.read())["access_token"]
            self._t = time.time()
        return self._token


def download_day_gz(day: dt.date, dest: Path, tokens: TokenManager, city: str = "Taichung",
                    timeout: int = 180) -> int:
    """下載單日 CSV（gzip 傳輸，原樣存成 .csv.gz）。先寫 .part 成功後才改名。回傳位元組數。"""
    url = HIS_URL.format(city=city, dates=day.isoformat())
    part = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tokens.get()}",
                                               "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "wb") as f:
            if r.headers.get("Content-Encoding", "").lower() != "gzip":
                raise RuntimeError(f"預期 gzip，實際 Content-Encoding={r.headers.get('Content-Encoding')}")
            while chunk := r.read(1 << 20):
                f.write(chunk)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    return dest.stat().st_size


def read_tdx_csv(path: str | os.PathLike) -> pa.Table:
    """讀 TDX 原始 CSV（.csv 或 .csv.gz），轉成 SCHEMA。依 station_id, ts 排序（壓縮率較好）。"""
    raw = pv.read_csv(path, convert_options=pv.ConvertOptions(
        include_columns=["StationID", "ServiceStatus", "AvailableRentBikes", "AvailableReturnBikes",
                         "SrcUpdateTime", "GeneralBikes", "ElectricBikes"],
        column_types={"StationID": pa.int32(), "AvailableRentBikes": pa.int16(),
                      "AvailableReturnBikes": pa.int16(), "GeneralBikes": pa.int16(),
                      "ElectricBikes": pa.int16(), "ServiceStatus": pa.string(),
                      "SrcUpdateTime": pa.timestamp("s", tz="UTC")}))
    tb = pa.table({
        "station_id": raw["StationID"],
        "ts": pc.cast(raw["SrcUpdateTime"], pa.timestamp("s", tz=TZ)),
        "rent": raw["AvailableRentBikes"],
        "return": raw["AvailableReturnBikes"],
        "rent_general": raw["GeneralBikes"],
        "rent_electric": raw["ElectricBikes"],
        "service_status": pc.dictionary_encode(raw["ServiceStatus"]).cast(SCHEMA.field("service_status").type),
    }, schema=SCHEMA)
    return tb.sort_by([("station_id", "ascending"), ("ts", "ascending")])


def local_date(tb: pa.Table) -> pa.Array:
    """每列的台灣日期字串 YYYY-MM-DD（ts 已是 +08:00）。"""
    return pc.strftime(tb["ts"], format="%Y-%m-%d")


def write_day_parquet(tb: pa.Table, dest: Path) -> None:
    part = dest.with_name(dest.name + ".part")
    pq.write_table(tb, part, compression="zstd")
    part.replace(dest)


def split_csv_to_days(csv_path: str | os.PathLike, out_dir: Path, overwrite: bool = False) -> dict[str, int]:
    """把多日的 TDX CSV 依台灣日期拆成 out_dir/YYYY-MM-DD.parquet。回傳 {日期: 列數}。"""
    tb = read_tdx_csv(csv_path)
    days = local_date(tb)
    out = {}
    for d in pc.unique(days).to_pylist():
        dest = out_dir / f"{d}.parquet"
        sub = tb.filter(pc.equal(days, d))
        if overwrite or not dest.exists():
            write_day_parquet(sub, dest)
        out[d] = sub.num_rows
    return out
