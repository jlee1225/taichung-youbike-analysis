"""平日／假日判斷：行政院人事行政總處「政府行政機關辦公日曆表」（data.gov.tw 14718）。

原始檔 data/raw/gov_calendar_{民國年}.csv，欄位：西元日期, 星期, 是否放假（2=放假, 0=上班）, 備註。
114 年檔為 Big5、115 年檔為 UTF-8 BOM，讀檔時自動判斷。補班日（週六上班）算平日。
"""
from __future__ import annotations

import io
from functools import lru_cache

import pandas as pd

from youbike.status import ROOT

CAL_FILES = sorted((ROOT / "data" / "raw").glob("gov_calendar_*.csv"))


def _read(path) -> pd.DataFrame:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp950"):
        try:
            return pd.read_csv(io.StringIO(raw.decode(enc)), dtype=str)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"無法判斷編碼：{path}")


@lru_cache(maxsize=1)
def load_calendar() -> pd.DataFrame:
    """date (datetime.date), is_holiday (bool), day_type（平日／假日）, note。"""
    cal = pd.concat([_read(p) for p in CAL_FILES], ignore_index=True)
    out = pd.DataFrame({
        "date": pd.to_datetime(cal["西元日期"], format="%Y%m%d").dt.date,
        "is_holiday": cal["是否放假"].str.strip().eq("2"),
        "note": cal["備註"].fillna("").str.strip(),
    }).drop_duplicates("date").sort_values("date").reset_index(drop=True)
    out["day_type"] = out["is_holiday"].map({True: "假日", False: "平日"})
    return out


def day_type(dates) -> pd.Series:
    """把日期序列對應成 平日／假日；行事曆沒涵蓋的日期用週末判斷。"""
    s = pd.Series(pd.to_datetime(pd.Series(dates)).dt.date)
    m = s.map(load_calendar().set_index("date")["day_type"])
    fallback = pd.to_datetime(s).dt.dayofweek.ge(5).map({True: "假日", False: "平日"})
    return m.fillna(fallback)
