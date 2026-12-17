"""HE tabanlı (APSI) PSI performans ölçümü -> results/he_psi_benchmarks.csv

Kullanım (WSL/Linux, apsi kurulu venv):  python src/benchmark_he_psi.py [boyut ...]
Örn: python src/benchmark_he_psi.py 1000 10000
"""
import os
import sys
import threading
import time

import pandas as pd
import psutil

from he_psi import run_psi_he

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_DIR = os.path.join(BASE_DIR, "data", "psi_inputs")
OUTPUT_CSV = os.path.join(BASE_DIR, "results", "he_psi_benchmarks.csv")


def load_lines(path: str) -> list[str]:
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


class PeakRSS:
    """Arka planda RSS örnekler; C++ (SEAL) bellek tepe değerini yakalar."""

    def __init__(self):
        self.p = psutil.Process(os.getpid())
        self.peak = 0
        self._stop = threading.Event()

    def __enter__(self):
        self.base = self.p.memory_info().rss
        self.peak = self.base
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self.p.memory_info().rss)
            time.sleep(0.02)

    def __exit__(self, *a):
        self._stop.set()
        self._t.join()
        self.peak = max(self.peak, self.p.memory_info().rss)


def main(sizes: list[int]):
    results = []
    for n in sizes:
        for feat in ["email", "phone", "combined"]:
            a = load_lines(os.path.join(INPUT_DIR, f"n{n}_sirketA_{feat}.txt"))
            b = load_lines(os.path.join(INPUT_DIR, f"n{n}_sirketB_{feat}.txt"))
            expected = len(set(a) & set(b))  # düz metin referansı (doğrulama)

            st = {}
            with PeakRSS() as m:
                t0 = time.perf_counter()
                count = run_psi_he(a, b, stats=st)
                elapsed = time.perf_counter() - t0

            ok = count == expected
            print(f"N={n:<7} {feat:<8} HE={count:<6} beklenen={expected:<6} "
                  f"{'OK' if ok else 'HATA'} süre={elapsed:.2f}s "
                  f"yukarı={st['comm_up_bytes']/2**20:.1f}MB aşağı={st['comm_down_bytes']/2**20:.1f}MB "
                  f"tepe RSS={m.peak/2**20:.0f}MB", flush=True)
            results.append({
                "dataset_size": n, "feature_type": feat,
                "psi_intersection_count": count, "expected_count": expected, "correct": ok,
                "execution_time_sec": round(elapsed, 4),
                "server_setup_sec": round(st["server_setup_sec"], 4),
                "client_query_sec": round(st["client_query_sec"], 4),
                "server_eval_sec": round(st["server_eval_sec"], 4),
                "client_extract_sec": round(st["client_extract_sec"], 4),
                "comm_up_mb": round(st["comm_up_bytes"] / 2**20, 4),
                "comm_down_mb": round(st["comm_down_bytes"] / 2**20, 4),
                "delta_memory_mb": round((m.peak - m.base) / 2**20, 4),
                "total_rss_memory_mb": round(m.peak / 2**20, 4),
            })
            pd.DataFrame(results).to_csv(OUTPUT_CSV, index=False)  # kısmi sonuç kaybolmasın
    print(f"Kaydedildi: {OUTPUT_CSV}")


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [1000, 10000, 100000])
