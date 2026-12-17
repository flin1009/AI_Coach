"""共用 HTTP 請求重試輔助模組（支援對單一 requests 函式的暫時性錯誤退避重試）"""

import time
import requests

_RETRY_STATUSES = {429, 500, 502, 503, 504}


def request_with_retry(request_fn, url, retries=2, backoff_seconds=0.4, **kwargs):
    """對外部 HTTP 請求執行有限次數退避重試；保留注入的 request_fn 以便單元測試模擬。"""
    last_exc = None
    for attempt in range(retries + 1):
        try:
            resp = request_fn(url, **kwargs)
            status = getattr(resp, "status_code", None)
            if status in _RETRY_STATUSES and attempt < retries:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(backoff_seconds * (2 ** attempt))
                continue
            raise
    if last_exc is not None:
        raise last_exc
