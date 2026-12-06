"""空間迴歸：k 最近鄰權重、LM 檢定、空間誤差模型（SEM）與空間落後模型（SLM）。

專案沒有裝 PySAL（spreg），這裡用 numpy／scipy 自己實作：
- 權重：k 最近鄰、列標準化（和 location_analysis.morans_i 相同）。
- LM 檢定：LM-error、LM-lag 與穩健版（Anselin et al. 1996）。
- SEM：y = Xβ + u，u = λWu + ε；SLM：y = ρWy + Xβ + ε。最大概似（集中概似），
  ln|I − λW| 用 W 的特徵值計算（站數約 900，直接算即可）。
- SEM 的 β 標準誤：給定 λ 時的 σ²((X − λWX)'(X − λWX))⁻¹（ML 下 β 與 λ 的資訊矩陣分塊獨立）。
  λ 的顯著性用概似比檢定（對 OLS，自由度 1）。
"""
from __future__ import annotations

import numpy as np
from scipy import optimize, stats
from scipy.spatial import cKDTree


def knn_weights(xy: np.ndarray, k: int = 8) -> np.ndarray:
    """k 最近鄰、列標準化的稠密權重矩陣（n × n）。"""
    n = len(xy)
    _, idx = cKDTree(xy).query(xy, k=k + 1)
    W = np.zeros((n, n))
    rows = np.repeat(np.arange(n), k)
    W[rows, idx[:, 1:].ravel()] = 1.0 / k
    return W


def _ols(y, X):
    b = np.linalg.lstsq(X, y, rcond=None)[0]
    e = y - X @ b
    return b, e


def _gauss_llf(sse: float, n: int, logdet: float = 0.0) -> float:
    return -n / 2 * (np.log(2 * np.pi) + np.log(sse / n) + 1) + logdet


def lm_tests(y: np.ndarray, X: np.ndarray, W: np.ndarray) -> dict:
    """OLS 殘差的 LM-error、LM-lag 與穩健版，回傳統計量與 p 值（卡方，自由度 1）。"""
    n = len(y)
    b, e = _ols(y, X)
    s2 = e @ e / n
    T = np.trace(W.T @ W + W @ W)
    WXb = W @ (X @ b)
    MWXb = WXb - X @ np.linalg.lstsq(X, WXb, rcond=None)[0]
    D = (WXb @ MWXb + T * s2) / s2
    a_err, a_lag = e @ W @ e / s2, e @ W @ y / s2
    out = {"LM-error": a_err ** 2 / T, "LM-lag": a_lag ** 2 / D,
           "穩健 LM-error": (a_err - T / D * a_lag) ** 2 / (T - T ** 2 / D),
           "穩健 LM-lag": (a_lag - a_err) ** 2 / (D - T)}
    return {k: (v, float(stats.chi2.sf(v, 1))) for k, v in out.items()}


class Logdet:
    def __init__(self, W: np.ndarray):
        self.ev = np.linalg.eigvals(W)
        self.lo = 1 / self.ev.real.min() + 1e-6
        self.hi = 1 - 1e-6

    def __call__(self, r: float) -> float:
        return float(np.sum(np.log(1 - r * self.ev)).real)


def fit_sem(y: np.ndarray, X: np.ndarray, W: np.ndarray, logdet: Logdet | None = None) -> dict:
    """空間誤差模型（ML）。回傳 beta、se、p、lam、llf、aic、resid（濾掉空間誤差後的 ε）、lr_p（λ = 0 的概似比檢定）。"""
    n, k = X.shape
    ld = logdet or Logdet(W)
    Wy, WX = W @ y, W @ X

    def nll(lam):
        ys, Xs = y - lam * Wy, X - lam * WX
        _, u = _ols(ys, Xs)
        return -_gauss_llf(u @ u, n, ld(lam))

    lam = optimize.minimize_scalar(nll, bounds=(ld.lo, ld.hi), method="bounded").x
    ys, Xs = y - lam * Wy, X - lam * WX
    b, u = _ols(ys, Xs)
    s2 = u @ u / n
    se = np.sqrt(np.diag(s2 * np.linalg.inv(Xs.T @ Xs)))
    llf = -nll(lam)
    _, e0 = _ols(y, X)
    llf_ols = _gauss_llf(e0 @ e0, n)
    return {"beta": b, "se": se, "p": 2 * stats.norm.sf(np.abs(b / se)), "lam": lam, "llf": llf,
            "aic": -2 * llf + 2 * (k + 2), "aic_ols": -2 * llf_ols + 2 * (k + 1), "resid": u,
            "lr_p": float(stats.chi2.sf(2 * (llf - llf_ols), 1))}


def fit_slm(y: np.ndarray, X: np.ndarray, W: np.ndarray, logdet: Logdet | None = None) -> dict:
    """空間落後模型（ML），只用來比較 AIC 與 ρ。"""
    n, k = X.shape
    ld = logdet or Logdet(W)
    Wy = W @ y

    def nll(r):
        _, u = _ols(y - r * Wy, X)
        return -_gauss_llf(u @ u, n, ld(r))

    rho = optimize.minimize_scalar(nll, bounds=(ld.lo, ld.hi), method="bounded").x
    b, _ = _ols(y - rho * Wy, X)
    llf = -nll(rho)
    return {"beta": b, "rho": rho, "llf": llf, "aic": -2 * llf + 2 * (k + 2)}
