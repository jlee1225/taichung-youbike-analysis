"""時間型態分群（Phase 4）：平日 06–23 時的每小時淨流量曲線做 KMeans。

- 特徵：每站每小時平均淨流量（全部 Δ，含調度，不扣大跳動），除以該站曲線的 L2 範數 → 只比「形狀」不比「量」。
- 活動量太低的站曲線多半是雜訊，不參與分群，另標「低活動」。
- k 用 silhouette 與重抽穩定度（bootstrap_ari）比較後選 4，再依群中心形狀命名（規則見 name_cluster）。
- 學校型的驗證：專案沒有學校座標，用站名含國高中（SCHOOL_NAME）當代理指標。
淨流量 > 0 代表還車多於借車（車子流入），< 0 代表借車多（車子流出）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import adjusted_rand_score, silhouette_score

HOURS = list(range(6, 24))
MIN_DAILY_ACTIVITY = 20   # 平日每日活動量下限 < 20 → 低活動，不分群
AM, PM = [6, 7, 8, 9], [16, 17, 18, 19]
# 站名含國中、高中、高職等字 → 學校站（代理指標；國小、大學不算：國小學生少自己騎車，大學沒有固定放學時間）
SCHOOL_NAME = r"國中|高中|中學|高工|高商|家商|高農|附中|一中|女中|中女"
N_BOOT = 50


def profile_matrix(prof: pd.DataFrame, day_type: str = "平日", value: str = "net_flow_per_day") -> pd.DataFrame:
    """station_hourly_profile → 站 × 小時 矩陣。"""
    p = prof[prof["day_type"] == day_type].pivot_table(index="station_id", columns="hour", values=value)
    return p.reindex(columns=HOURS).fillna(0)


def normalize(mat: pd.DataFrame) -> pd.DataFrame:
    norm = np.sqrt((mat ** 2).sum(axis=1)).replace(0, np.nan)
    return mat.div(norm, axis=0).fillna(0)


def bootstrap_ari(X: np.ndarray, k: int, labels: np.ndarray, n_boot: int = N_BOOT, seed: int = 0) -> np.ndarray:
    """重抽穩定度：站點有放回重抽 n_boot 次，各自分群後預測全部站，和全樣本結果比 ARI（1 = 完全一致）。"""
    rng = np.random.default_rng(seed + k)
    out = []
    for b in range(n_boot):
        idx = rng.choice(len(X), len(X), replace=True)
        kb = KMeans(n_clusters=k, n_init=10, random_state=b).fit(X[idx])
        out.append(adjusted_rand_score(labels, kb.predict(X)))
    return np.array(out)


def choose_k(X: np.ndarray, ks=range(3, 9), seed=0) -> pd.DataFrame:
    rows = []
    for k in ks:
        km = KMeans(n_clusters=k, n_init=20, random_state=seed).fit(X)
        ari = bootstrap_ari(X, k, km.labels_)
        rows.append({"k": k, "silhouette": silhouette_score(X, km.labels_), "inertia": km.inertia_,
                     "重抽穩定度 ARI 中位": np.median(ari), "ARI P10": np.quantile(ari, 0.1)})
    return pd.DataFrame(rows)


def fit(X: np.ndarray, k: int, seed=0) -> KMeans:
    return KMeans(n_clusters=k, n_init=50, random_state=seed).fit(X)


def name_cluster(center: pd.Series) -> str:
    """依群中心（標準化淨流量曲線）命名。

    早上窗 06–09、傍晚窗 16–19 的淨流量合計：
    - 早進晚出：傍晚流出高峰在 16 時 → 學校型（台灣中小學約 16 時放學），否則 → 就業型
    - 早出晚進 → 住宅型
    - 只有早上明顯流出 → 住宅型（早出為主）；只有早上明顯流入 → 目的地型（早進為主）
    - 只有傍晚明顯流出／流入 → 傍晚流出型／傍晚流入型
    - 都不明顯 → 平穩型
    名稱後附早上與傍晚的高峰時刻，方便人工確認。
    """
    am, pm = center[AM].sum(), center[PM].sum()
    am_pk = center[AM].abs().idxmax()
    pm_pk = center[PM].abs().idxmax()
    t = 0.25
    if am > t and pm < -t:
        base = "學校型" if pm_pk == 16 else "就業型"
        return f"{base}（{am_pk} 時進、{pm_pk} 時出）"
    if am < -t and pm > t:
        return f"住宅型（{am_pk} 時出、{pm_pk} 時進）"
    if am < -t:
        return f"住宅型（早出為主，{am_pk} 時）"
    if am > t:
        return f"目的地型（早進為主，{am_pk} 時）"
    if pm < -t:
        return f"傍晚流出型（{pm_pk} 時）"
    if pm > t:
        return f"傍晚流入型（{pm_pk} 時）"
    return "平穩型"
