"""src/api.py icin uc-uca test betigi (plain asserts).

Calistirma:
    python src/test_api.py
"""
from __future__ import annotations

import importlib.util
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

SRC_DIR = Path(__file__).resolve().parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_ready(url: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{url}/health", timeout=1.0)
            if r.status_code == 200:
                return
        except httpx.RequestError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Servis zamaninda acilmadi: {url}")


def _start_server(port: int, extra_env: dict[str, str] | None = None) -> subprocess.Popen:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api:app",
            "--app-dir",
            str(SRC_DIR),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
    )


def _stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def main() -> None:
    port_b = _free_port()
    port_a = _free_port()
    while port_a == port_b:
        port_a = _free_port()

    url_b = f"http://127.0.0.1:{port_b}"
    url_a = f"http://127.0.0.1:{port_a}"

    proc_b = _start_server(port_b)
    proc_a = _start_server(port_a, {"B_URL": url_b})

    try:
        _wait_ready(url_b)
        _wait_ready(url_a)
        print(f"Servisler hazir: A={url_a}, B={url_b}")

        with httpx.Client(timeout=120.0) as client:
            # 1. /health
            r = client.get(f"{url_a}/health")
            assert r.status_code == 200 and r.json()["status"] == "ok", r.text

            # 2. ECDH n=1000 tum ozellikler
            for feat in ("email", "phone", "combined"):
                r = client.post(
                    f"{url_a}/psi/run",
                    json={"algorithm": "ecdh", "size": 1000, "feature": feat},
                )
                assert r.status_code == 200, f"ECDH {feat} failed: {r.status_code} {r.text}"
                body = r.json()
                assert body["algorithm"] == "ecdh"
                assert body["size"] == 1000
                assert body["feature"] == feat
                assert body["correct"] is True, body
                assert body["intersection_count"] == body["expected_count"] == 300, body
                assert body["comm_up_bytes"] > 0 and body["comm_down_bytes"] > 0, body
                assert body["execution_time_sec"] >= 0
                print(
                    f"[PASS] ECDH n=1000 {feat}: count={body['intersection_count']}, "
                    f"time={body['execution_time_sec']}s, "
                    f"up={body['comm_up_bytes']}B, down={body['comm_down_bytes']}B"
                )

            # 3. /results
            r = client.get(f"{url_a}/results")
            assert r.status_code == 200, r.text
            res = r.json()
            assert "ecdh" in res and "he" in res
            assert len(res["ecdh"]) == 9 and len(res["he"]) == 9, res
            print(f"[PASS] /results: ecdh={len(res['ecdh'])} satir, he={len(res['he'])} satir")

            # 4. Gecersiz size -> 422
            r = client.post(
                f"{url_a}/psi/run",
                json={"algorithm": "ecdh", "size": 500, "feature": "email"},
            )
            assert r.status_code == 422, f"Expected 422, got {r.status_code}: {r.text}"
            print("[PASS] Gecersiz size -> 422")

            # 5. Bozuk ECDH noktasi -> 400
            r = client.post(
                f"{url_b}/ecdh/exchange",
                json={"size": 1000, "feature": "email", "masked_points": ["!!!not-base64!!!"]},
            )
            assert r.status_code == 400, f"Expected 400, got {r.status_code}: {r.text}"
            r = client.post(
                f"{url_b}/ecdh/exchange",
                json={"size": 1000, "feature": "email", "masked_points": ["AAAA"]},
            )
            assert r.status_code == 400, f"Expected 400 for short point, got {r.status_code}: {r.text}"
            print("[PASS] Bozuk ECDH noktalari -> 400")

            # 6. HE testi: apsi varsa correct==True, yoksa 501
            has_apsi = importlib.util.find_spec("apsi") is not None
            r = client.post(
                f"{url_a}/psi/run",
                json={"algorithm": "he", "size": 1000, "feature": "email"},
            )
            if has_apsi:
                assert r.status_code == 200, f"HE failed: {r.status_code} {r.text}"
                body = r.json()
                assert body["algorithm"] == "he"
                assert body["correct"] is True, body
                assert body["intersection_count"] == body["expected_count"] == 300, body
                assert body["comm_up_bytes"] > 0 and body["comm_down_bytes"] > 0, body
                print(
                    f"[PASS] HE n=1000 email: count={body['intersection_count']}, "
                    f"time={body['execution_time_sec']}s, "
                    f"up={body['comm_up_bytes']}B, down={body['comm_down_bytes']}B"
                )
            else:
                assert r.status_code == 501, f"Expected 501 without apsi, got {r.status_code}: {r.text}"
                print(f"[PASS] HE (apsi yok) -> 501: {r.json()['detail']}")

        print("Tum testler basariyla gecti.")
    finally:
        _stop_server(proc_a)
        _stop_server(proc_b)


if __name__ == "__main__":
    main()
