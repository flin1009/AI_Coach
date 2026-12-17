import requests

from config import COACH_EDGE_URL, COACH_INGEST_SECRET
from http_client import request_with_retry


def fetch_edge_bootstrap(edge_url=None, secret=None, timeout=8):
    """向 Cloudflare Edge Worker 取得動態賽事、跑者筆記與 PB 覆蓋設定（未設定或失敗時優雅降級回傳 {}）"""
    url = (edge_url if edge_url is not None else COACH_EDGE_URL) or ""
    sec = (secret if secret is not None else COACH_INGEST_SECRET) or ""
    url = url.strip().rstrip("/")
    if not url or not sec:
        return {}

    try:
        resp = request_with_retry(
            requests.get,
            f"{url}/api/bootstrap",
            headers={"X-Coach-Secret": sec},
            timeout=timeout,
        )
        if resp.status_code != 200:
            print(f"⚠️ Edge Bootstrap 失敗 (HTTP {resp.status_code})，改用本機設定。")
            return {}
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception as e:
        print(f"⚠️ Edge Bootstrap 連線異常 (優雅略過): {e}")
        return {}


def push_edge_ingest(payload, edge_url=None, secret=None, timeout=10):
    """將今日濃縮遙測指標、AI 建議上下文與賽事同步寫入 Cloudflare D1 / KV（未設定時優雅略過）"""
    url = (edge_url if edge_url is not None else COACH_EDGE_URL) or ""
    sec = (secret if secret is not None else COACH_INGEST_SECRET) or ""
    url = url.strip().rstrip("/")
    if not url or not sec:
        return False

    try:
        resp = request_with_retry(
            requests.post,
            f"{url}/api/ingest",
            headers={"X-Coach-Secret": sec, "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
        if resp.status_code != 200:
            print(f"⚠️ Edge Ingest 失敗 (HTTP {resp.status_code})")
            return False
        return True
    except Exception as e:
        print(f"⚠️ Edge Ingest 同步異常 (不影響推播): {e}")
        return False
