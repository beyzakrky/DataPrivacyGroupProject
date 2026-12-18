"""Company A (coordinator) ve Company B (server) icin FastAPI PSI arka ucu.

Ayni uygulama iki ayri portta calistirilir:
- Sirket A (koordinator): uvicorn api:app --app-dir src --port 8000
- Sirket B (sunucu):      uvicorn api:app --app-dir src --port 8001

Ham veriler (e-posta/telefon) ag uzerinden asla gonderilmez; A yalnizca sirketA,
B yalnizca sirketB dosyalarini okur.
"""
from __future__ import annotations

import base64
import binascii
import os
import threading
import time
from pathlib import Path
from typing import Annotated, Any, Callable, Literal

import httpx
import pandas as pd
from fastapi import Body, FastAPI, HTTPException, Response
from pydantic import BeforeValidator, BaseModel

from ecdh_psi import ECDHParty

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_DIR = BASE_DIR / "data" / "psi_inputs"
GROUND_TRUTH_PATH = BASE_DIR / "results" / "preprocessing" / "ground_truth.csv"
ECDH_RESULTS_PATH = BASE_DIR / "results" / "psi_benchmarks.csv"
HE_RESULTS_PATH = BASE_DIR / "results" / "he_psi_benchmarks.csv"

AlgorithmType = Literal["ecdh", "he"]
SizeType = Literal[1000, 10000, 100000]
# URL parametresi metin gelir; Literal[int] metni kabul etmez
SizeQuery = Annotated[SizeType, BeforeValidator(int)]
FeatureType = Literal["email", "phone", "combined"]

GROUND_TRUTH_COL: dict[FeatureType, str] = {
    "email": "Email Matches",
    "phone": "Phone Matches",
    "combined": "Combined Matches",
}

HTTP_TIMEOUT = httpx.Timeout(300.0, connect=10.0)
HE_THREADS = 4

app = FastAPI(title="PSI Backend (ECDH & HE)")

# HE sunucu onbellegi: (size, feature) -> {"lock": Lock, "server": UnlabeledServer | None, "params": str | None}
_he_cache_lock = threading.Lock()
_he_servers: dict[tuple[int, str], dict[str, Any]] = {}


class PSIRunRequest(BaseModel):
    algorithm: AlgorithmType
    size: SizeType
    feature: FeatureType


class ECDHExchangeRequest(BaseModel):
    size: SizeType
    feature: FeatureType
    masked_points: list[str]


class HEInitRequest(BaseModel):
    size: SizeType
    feature: FeatureType
    n_queries: int


def _get_b_url() -> str:
    return os.environ.get("B_URL", "http://127.0.0.1:8001").rstrip("/")


def _load_items(company: Literal["A", "B"], size: SizeType, feature: FeatureType) -> list[str]:
    path = INPUT_DIR / f"n{size}_sirket{company}_{feature}.txt"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Veri dosyasi bulunamadi: {path.name}")
    with path.open("r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def _get_expected_count(size: SizeType, feature: FeatureType) -> int:
    if not GROUND_TRUTH_PATH.exists():
        raise HTTPException(status_code=500, detail="ground_truth.csv bulunamadi.")
    df = pd.read_csv(GROUND_TRUTH_PATH)
    rows = df[df["Dataset Size"] == size]
    if rows.empty:
        raise HTTPException(status_code=404, detail=f"ground_truth.csv icinde size={size} yok.")
    return int(rows.iloc[0][GROUND_TRUTH_COL[feature]])


def _import_apsi():
    try:
        from apsi import UnlabeledClient, UnlabeledServer
        from apsi.utils import set_log_level, set_thread_count
        from he_psi import MAX_QUERY_BATCH, make_params
    except ImportError as exc:
        raise HTTPException(
            status_code=501,
            detail=(
                "APSI kutuphanesi bu ortamda kurulu degil. "
                "HE tabanli PSI yalnizca Linux/WSL ortaminda calistirilabilir."
            ),
        ) from exc
    return UnlabeledClient, UnlabeledServer, set_log_level, set_thread_count, make_params, MAX_QUERY_BATCH


def _post_to_b(client: httpx.Client, path: str, **kwargs: Any) -> httpx.Response:
    url = f"{_get_b_url()}{path}"
    try:
        resp = client.post(url, **kwargs)
    except httpx.RequestError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Sirket B servisine ulasilamadi ({url}): {exc}",
        ) from exc
    if resp.status_code >= 400:
        detail: Any
        try:
            detail = resp.json().get("detail", resp.text)
        except ValueError:
            detail = resp.text
        raise HTTPException(status_code=resp.status_code, detail=detail)
    return resp


def _b64_encode(points: list[bytes]) -> list[str]:
    return [base64.b64encode(p).decode("ascii") for p in points]


def _b64_decode(points: list[str]) -> list[bytes]:
    try:
        return [base64.b64decode(p, validate=True) for p in points]
    except (binascii.Error, ValueError, TypeError) as exc:
        raise HTTPException(status_code=400, detail="Gecersiz base64 nokta verisi.") from exc


def _get_he_slot(size: SizeType, feature: FeatureType) -> dict[str, Any]:
    key = (size, feature)
    with _he_cache_lock:
        slot = _he_servers.get(key)
        if slot is None:
            slot = {"lock": threading.Lock(), "server": None, "params": None}
            _he_servers[key] = slot
        return slot


# --- Sirket A (Koordinator) algoritma isleyicileri ---

def _run_ecdh(size: SizeType, feature: FeatureType) -> tuple[int, int, int]:
    items_a = _load_items("A", size, feature)
    party_a = ECDHParty("Sirket_A")
    a_masked = party_a.mask_raw_items(items_a)

    payload = {
        "size": size,
        "feature": feature,
        "masked_points": _b64_encode(a_masked),
    }
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        resp = _post_to_b(client, "/ecdh/exchange", json=payload)

    data = resp.json()
    b_masked = _b64_decode(data["b_masked"])
    ab_masked = _b64_decode(data["ab_masked"])

    ba_masked = party_a.double_mask_points(b_masked)
    intersection_count = len(set(ab_masked).intersection(set(ba_masked)))

    comm_up = len(resp.request.content)
    comm_down = len(resp.content)
    return intersection_count, comm_up, comm_down


def _run_he(size: SizeType, feature: FeatureType) -> tuple[int, int, int]:
    UnlabeledClient, _, set_log_level, set_thread_count, _, MAX_QUERY_BATCH = _import_apsi()
    set_log_level("ERROR")
    set_thread_count(HE_THREADS)

    items_a = _load_items("A", size, feature)
    comm_up = 0
    comm_down = 0
    count = 0

    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        init_resp = _post_to_b(
            client,
            "/he/init",
            json={"size": size, "feature": feature, "n_queries": len(items_a)},
        )
        params = init_resp.json()["params"]
        he_client = UnlabeledClient(params)

        query_params = {"size": size, "feature": feature}
        octet_headers = {"Content-Type": "application/octet-stream"}

        for i in range(0, len(items_a), MAX_QUERY_BATCH):
            batch = items_a[i : i + MAX_QUERY_BATCH]
            oprf_req = he_client.oprf_request(batch)
            oprf_http = _post_to_b(
                client,
                "/he/oprf",
                params=query_params,
                content=oprf_req,
                headers=octet_headers,
            )
            oprf_resp = oprf_http.content

            query = he_client.build_query(oprf_resp)
            query_http = _post_to_b(
                client,
                "/he/query",
                params=query_params,
                content=query,
                headers=octet_headers,
            )
            query_resp = query_http.content

            count += len(he_client.extract_result(query_resp))
            comm_up += len(oprf_req) + len(query)
            comm_down += len(oprf_resp) + len(query_resp)

    return count, comm_up, comm_down


ALGORITHMS: dict[AlgorithmType, Callable[[SizeType, FeatureType], tuple[int, int, int]]] = {
    "ecdh": _run_ecdh,
    "he": _run_he,
}


# --- Ortak ve Koordinator (Sirket A) uclari ---

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/results")
def get_results() -> dict[str, list[dict[str, Any]]]:
    def read_csv(path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        return pd.read_csv(path).to_dict(orient="records")

    return {
        "ecdh": read_csv(ECDH_RESULTS_PATH),
        "he": read_csv(HE_RESULTS_PATH),
    }


@app.post("/psi/run")
def run_psi(req: PSIRunRequest) -> dict[str, Any]:
    handler = ALGORITHMS[req.algorithm]
    t0 = time.perf_counter()
    intersection_count, comm_up, comm_down = handler(req.size, req.feature)
    elapsed = time.perf_counter() - t0
    expected_count = _get_expected_count(req.size, req.feature)
    return {
        "algorithm": req.algorithm,
        "size": req.size,
        "feature": req.feature,
        "intersection_count": intersection_count,
        "expected_count": expected_count,
        "correct": intersection_count == expected_count,
        "execution_time_sec": round(elapsed, 4),
        "comm_up_bytes": comm_up,
        "comm_down_bytes": comm_down,
    }


# --- Sirket B (Sunucu) uclari ---

@app.post("/ecdh/exchange")
def ecdh_exchange(req: ECDHExchangeRequest) -> dict[str, list[str]]:
    a_points = _b64_decode(req.masked_points)
    party_b = ECDHParty("Sirket_B")
    try:
        ab_masked = party_b.double_mask_points(a_points)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Gecersiz X25519 noktasi: {exc}") from exc

    items_b = _load_items("B", req.size, req.feature)
    b_masked = party_b.mask_raw_items(items_b)
    return {
        "b_masked": _b64_encode(b_masked),
        "ab_masked": _b64_encode(ab_masked),
    }


@app.post("/he/init")
def he_init(req: HEInitRequest) -> dict[str, str]:
    _, UnlabeledServer, set_log_level, set_thread_count, make_params, _ = _import_apsi()
    set_log_level("ERROR")
    set_thread_count(HE_THREADS)

    items_b = _load_items("B", req.size, req.feature)
    params = make_params(len(items_b), req.n_queries)

    slot = _get_he_slot(req.size, req.feature)
    with slot["lock"]:
        if slot["server"] is None or slot["params"] != params:
            server = UnlabeledServer()
            server.init_db(params)
            server.add_items(items_b)
            slot["server"] = server
            slot["params"] = params
        return {"params": slot["params"]}


@app.post("/he/oprf")
def he_oprf(
    size: SizeQuery,
    feature: FeatureType,
    body: bytes = Body(..., media_type="application/octet-stream"),
) -> Response:
    _import_apsi()
    slot = _get_he_slot(size, feature)
    with slot["lock"]:
        server = slot["server"]
        if server is None:
            raise HTTPException(
                status_code=400,
                detail="HE sunucusu baslatilmadi. Once /he/init cagrilmalidir.",
            )
        resp_bytes = server.handle_oprf_request(body)
    return Response(content=resp_bytes, media_type="application/octet-stream")


@app.post("/he/query")
def he_query(
    size: SizeQuery,
    feature: FeatureType,
    body: bytes = Body(..., media_type="application/octet-stream"),
) -> Response:
    _import_apsi()
    slot = _get_he_slot(size, feature)
    with slot["lock"]:
        server = slot["server"]
        if server is None:
            raise HTTPException(
                status_code=400,
                detail="HE sunucusu baslatilmadi. Once /he/init cagrilmalidir.",
            )
        resp_bytes = server.handle_query(body)
    return Response(content=resp_bytes, media_type="application/octet-stream")
