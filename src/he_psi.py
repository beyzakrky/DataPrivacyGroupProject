"""Homomorphic-encryption tabanlı PSI (APSI / PyAPSI, Microsoft SEAL).

Not: `apsi` paketinin tekerlekleri yalnızca Linux + Python<=3.10 için var.
Windows'ta WSL (Ubuntu) içinde Python 3.10 venv ile çalıştırın (bkz. README_HE.md).

Roller: Şirket B = APSI sunucusu (veritabanı), Şirket A = istemci (sorgu).
Protokol: OPRF turu -> şifreli sorgu -> şifreli yanıt. Sunucu istemcinin
öğelerini görmez; istemci yalnızca kesişimi öğrenir.
"""
import json
import time

from apsi import LabeledClient, UnlabeledClient, UnlabeledServer  # noqa: F401
from apsi.utils import set_log_level, set_thread_count


MAX_QUERY_BATCH = 10000  # APSI daha büyük şifreli sorguyu reddediyor ("too large an encrypted query")


def make_params(n_items: int, n_queries: int | None = None) -> str:
    """Boyuta göre APSI/SEAL parametre JSON'u üretir.

    shortcut: table_size sorgu sayısına göre ayarlı sabit SEAL parametreleri
    (poly 8192, 3 hash); çok farklı boyutlarda max_items_per_bin elle ayarlanmalı.
    """
    n_queries = min(n_queries or n_items, MAX_QUERY_BATCH)
    felts = 5
    per_bundle = 8192 // felts  # 1638
    # Cuckoo yerleşimi için ~1.3x sorgu, bundle katına yuvarla
    bundles = max(1, -(-int(n_queries * 1.3) // per_bundle))
    table_size = bundles * per_bundle
    # Sunucu: n_items * 3 hash / table_size ortalama; güvenli üst sınır
    avg = n_items * 3 / table_size
    max_bin = int(max(avg * 2.5, 92))  # query_powers (<=46) ve APSI örnek parametreleri 92 ister
    return json.dumps({
        "table_params": {"hash_func_count": 3, "table_size": table_size,
                         "max_items_per_bin": max_bin},
        "item_params": {"felts_per_item": felts},
        "query_params": {"ps_low_degree": 0,
                         "query_powers": [1, 3, 4, 5, 8, 14, 20, 26, 32, 38, 41, 42, 43, 45, 46]},
        "seal_params": {"plain_modulus_bits": 22, "poly_modulus_degree": 8192,
                        "coeff_modulus_bits": [56, 56, 56, 50]},
    })


def run_psi_he(items_a: list[str], items_b: list[str], threads: int = 4,
               params: str | None = None, stats: dict | None = None) -> int:
    """A (istemci) ile B (sunucu) arasında APSI çalıştırır, kesişim sayısını döndürür.

    stats verilirse faz süreleri (sn) ve iletişim boyutları (bayt) doldurulur.
    """
    set_log_level("ERROR")
    set_thread_count(threads)
    params = params or make_params(len(items_b), len(items_a))
    st = stats if stats is not None else {}

    t = time.perf_counter()
    server = UnlabeledServer()
    server.init_db(params)
    server.add_items(items_b)
    st["server_setup_sec"] = time.perf_counter() - t

    client = UnlabeledClient(params)
    for k in ("client_query_sec", "server_eval_sec", "client_extract_sec",
              "comm_up_bytes", "comm_down_bytes"):
        st[k] = 0
    count = 0
    # Büyük sorgu kümeleri MAX_QUERY_BATCH'lik parçalarla sorgulanır; sonuçlar toplanır
    for i in range(0, len(items_a), MAX_QUERY_BATCH):
        batch = items_a[i:i + MAX_QUERY_BATCH]
        t = time.perf_counter()
        oprf_req = client.oprf_request(batch)
        oprf_resp = server.handle_oprf_request(oprf_req)
        query = client.build_query(oprf_resp)
        st["client_query_sec"] += time.perf_counter() - t
        t = time.perf_counter()
        response = server.handle_query(query)
        st["server_eval_sec"] += time.perf_counter() - t
        t = time.perf_counter()
        count += len(client.extract_result(response))
        st["client_extract_sec"] += time.perf_counter() - t
        st["comm_up_bytes"] += len(oprf_req) + len(query)
        st["comm_down_bytes"] += len(oprf_resp) + len(response)
    return count
