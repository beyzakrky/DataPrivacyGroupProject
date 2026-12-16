import os
import time
import psutil
import pandas as pd
from ecdh_psi import run_psi_ca_protocol

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INPUT_DIR = os.path.join(BASE_DIR, "data", "psi_inputs")
GROUND_TRUTH_PATH = os.path.join(BASE_DIR, "results", "preprocessing", "ground_truth.csv")
OUTPUT_CSV = os.path.join(BASE_DIR, "results", "psi_benchmarks.csv")


def load_lines(filepath: str) -> list[str]:
    with open(filepath, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def run_benchmarks():
    sizes = [1000, 10000, 100000]
    features = ["email", "phone", "combined"]
    process = psutil.Process(os.getpid())
    results = []

    print("X25519 ECDH PSI-CA Protokol Testleri ve Performans Ölçümleri Başlıyor...\n")

    for n in sizes:
        for feat in features:
            file_a = os.path.join(INPUT_DIR, f"n{n}_sirketA_{feat}.txt")
            file_b = os.path.join(INPUT_DIR, f"n{n}_sirketB_{feat}.txt")

            if not (os.path.exists(file_a) and os.path.exists(file_b)):
                print(f"[ATLANDI] Dosya bulunamadı: n={n}, feature={feat}")
                continue

            items_a = load_lines(file_a)
            items_b = load_lines(file_b)

            mem_before = process.memory_info().rss / (1024 * 1024)
            start_time = time.perf_counter()

            psi_cardinality = run_psi_ca_protocol(items_a, items_b)

            elapsed_time = time.perf_counter() - start_time
            mem_after = process.memory_info().rss / (1024 * 1024)
            mem_used_mb = max(0.0, mem_after - mem_before)

            print(
                f"Veri Boyutu (N): {n:<7} | Özellik: {feat:<8} | "
                f"Ortak Müşteri: {psi_cardinality:<6} | "
                f"Süre: {elapsed_time:.4f} sn | Ek Bellek (RSS): {mem_used_mb:.2f} MB (Toplam: {mem_after:.2f} MB)"
            )

            results.append({
                "dataset_size": n,
                "feature_type": feat,
                "psi_intersection_count": psi_cardinality,
                "execution_time_sec": round(elapsed_time, 4),
                "delta_memory_mb": round(mem_used_mb, 4),
                "total_rss_memory_mb": round(mem_after, 4)
            })

    df_results = pd.DataFrame(results)
    df_results.to_csv(OUTPUT_CSV, index=False)
    print(f"\nTüm sonuçlar başarıyla kaydedildi: {OUTPUT_CSV}")


if __name__ == "__main__":
    run_benchmarks()