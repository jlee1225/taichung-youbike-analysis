"""報告圖表共用樣式（matplotlib）。色票取自 dataviz 參考色盤（已通過色覺辨識驗證）。"""
from __future__ import annotations

import logging

import matplotlib as mpl
import matplotlib.pyplot as plt

from youbike.status import ROOT

FIG_DIR = ROOT / "reports" / "figures"

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
TEXT_2 = "#52514e"
MUTED = "#8a8985"
GRID = "#e6e5e1"
# 類別色：固定順序使用，不要循環
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"]
# 狀態色（保留給狀態，不當系列色）
STATUS = {"good": "#1baf7a", "warning": "#eda100", "serious": "#eb6834", "critical": "#e34948"}
SEQ_BLUE = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
DIVERGING = {"neg": "#e34948", "mid": "#f0efec", "pos": "#2a78d6"}


def setup() -> None:
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # PingFang 無 bold 字重的警告
    mpl.rcParams.update({
        "font.sans-serif": ["PingFang TC", "Heiti TC", "STHeiti", "Arial Unicode MS", "DejaVu Sans"],
        "font.family": "sans-serif",
        "axes.unicode_minus": False,
        "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
        "axes.edgecolor": GRID, "axes.labelcolor": TEXT_2, "axes.titlecolor": TEXT,
        "axes.titlesize": 12, "axes.titleweight": "bold", "axes.labelsize": 10,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
        "xtick.color": TEXT_2, "ytick.color": TEXT_2, "xtick.labelsize": 9, "ytick.labelsize": 9,
        "lines.linewidth": 2, "legend.frameon": False, "legend.fontsize": 9,
        "figure.dpi": 110, "savefig.dpi": 200, "savefig.bbox": "tight",
    })


def save(fig, name: str) -> str:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    path = FIG_DIR / name
    fig.savefig(path)
    plt.close(fig)
    return str(path.relative_to(ROOT))


# ---------- 投影片（16:9，大字） ----------
SLIDE_DIR = ROOT / "reports" / "slides" / "figures"
SLIDE_BG = "#ffffff"
# 站點分類色（整份簡報固定）：缺車兩級是同一色相的序列；正常是退到背景的中性灰（刻意低彩度）。
# 已用 dataviz validate_palette.js 檢查（白底，相鄰配對 CVD ΔE ≥ 17、一般視覺 ΔE ≥ 18）；對比 < 3:1 的色塊都附數字標籤。
SEV = {"嚴重缺車": "#c4461b", "輕度缺車": "#f28c5a", "正常": "#dcdbd5", "閒置柱": "#1baf7a"}
WEEKDAY, HOLIDAY = "#184f95", "#6da7ec"


def setup_slides() -> None:
    setup()
    mpl.rcParams.update({
        "figure.facecolor": SLIDE_BG, "axes.facecolor": SLIDE_BG, "savefig.facecolor": SLIDE_BG,
        "font.size": 16, "axes.titlesize": 17, "axes.labelsize": 15, "xtick.labelsize": 14, "ytick.labelsize": 14,
        "legend.fontsize": 14, "lines.linewidth": 2.6, "grid.linewidth": 0.8, "axes.linewidth": 1.0,
        "savefig.dpi": 200, "savefig.pad_inches": 0.15, "axes.axisbelow": True,
    })


def save_slide(fig, name: str) -> str:
    SLIDE_DIR.mkdir(parents=True, exist_ok=True)
    path = SLIDE_DIR / name
    fig.savefig(path)
    plt.close(fig)
    return str(path.relative_to(ROOT))
