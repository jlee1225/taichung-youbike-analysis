"""依序執行整個分析流程（下載以外的所有步驟）。

用法:
    python scripts/run_pipeline.py            # 全部
    python scripts/run_pipeline.py --from classify_stations   # 從某一步開始

前置：TDX 密集期資料已下載（scripts/fetch_tdx_history.py --start 2026-08-31 --end 2026-11-30）。
"""
import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STEPS = [
    ("analyze_snapshot", ["scripts/analyze_snapshot.py", "data/raw/youbike_realtime_20261119_0930.json", "data/raw", "data/processed"]),
    ("data_quality", ["scripts/data_quality.py"]),
    ("compute_metrics", ["scripts/compute_metrics.py"]),
    ("validate_metrics", ["scripts/validate_metrics.py"]),
    ("capture_ratio", ["scripts/capture_ratio.py"]),
    ("classify_stations", ["scripts/classify_stations.py"]),
    ("spatial_analysis", ["scripts/spatial_analysis.py"]),
    ("temporal_clusters", ["scripts/temporal_clusters.py"]),
    ("location_analysis", ["scripts/location_analysis.py"]),
    ("make_map", ["scripts/make_map.py"]),
    ("sparse_trend", ["scripts/sparse_trend.py"]),   # 稀疏期下載完才完整；可之後單獨重跑
    ("make_slide_figures", ["scripts/make_slide_figures.py"]),   # 簡報用圖（reports/slides/figures/）
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="start", choices=[s for s, _ in STEPS])
    a = ap.parse_args()
    names = [s for s, _ in STEPS]
    i0 = names.index(a.start) if a.start else 0
    for name, cmd in STEPS[i0:]:
        t = time.time()
        print(f"▶ {name}", flush=True)
        r = subprocess.run([sys.executable, *cmd], cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stdout[-2000:], r.stderr[-3000:], sep="\n")
            sys.exit(f"✗ {name} 失敗")
        print(f"  ✓ {time.time() - t:.0f}s", flush=True)


if __name__ == "__main__":
    main()
