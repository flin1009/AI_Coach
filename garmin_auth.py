"""Garmin 認證、Personal API Client 與 .FIT 檔案解碼模組"""

import base64
import datetime
import io
import json
import os
import sys
import threading
import zipfile
import requests

try:
    from garminconnect import Garmin
except ImportError:
    Garmin = None

try:
    from garmin_fit_sdk import Decoder as FitDecoder, Stream as FitStream
except ImportError:
    FitDecoder = None
    FitStream = None

from config import (
    GARMIN_EMAIL,
    GARMIN_PERSONAL_API_KEY,
    GARMIN_PWD,
    GARMIN_TOKENS,
)

PERSONAL_API_BASE_URL = "https://personal.connectapi.garmin.com"
PERSONAL_TOKEN_URL = f"{PERSONAL_API_BASE_URL}/personalapitoken-service/personal-api/personal-api-key/token"

_PERSONAL_ACTIVITY_FIELD_ALIASES = (
    ("averageRunCadence", "averageRunningCadenceInStepsPerMinute"),
    ("maxRunCadence", "maxRunningCadenceInStepsPerMinute"),
    ("strideLength", "avgStrideLength"),
    ("verticalOscillation", "avgVerticalOscillation"),
    ("verticalRatio", "avgVerticalRatio"),
    ("groundContactTime", "avgGroundContactTime"),
)

_ORIG_GLOBALS = {
    "GARMIN_EMAIL": GARMIN_EMAIL,
    "GARMIN_PERSONAL_API_KEY": GARMIN_PERSONAL_API_KEY,
    "GARMIN_PWD": GARMIN_PWD,
    "GARMIN_TOKENS": GARMIN_TOKENS,
    "Garmin": Garmin,
    "FitDecoder": FitDecoder,
    "FitStream": FitStream,
    "requests": requests,
}


def _resolve(name, local_val):
    """優先尊重直接修補本模組的 mock，其次兼容對 garmin_service facade 的 patch.object"""
    if local_val is not _ORIG_GLOBALS[name]:
        return local_val
    facade = sys.modules.get("garmin_service")
    if facade is not None and name in facade.__dict__:
        return facade.__dict__[name]
    return local_val


def _normalize_tokenstore(raw_token):
    """將 GARMINTOKENS 正規化為 garminconnect 可識別的 JSON 字串或路徑（兼容 raw JSON 與 Base64）"""
    if not raw_token:
        return None
    token = raw_token.strip()
    if not token:
        return None
    if token.startswith("{"):
        return token
    if os.path.exists(os.path.expanduser(token)):
        return token
    try:
        decoded = base64.b64decode(token, validate=True).decode("utf-8").strip()
        if decoded.startswith("{"):
            json.loads(decoded)
            return decoded
    except Exception:
        pass
    return token


def _extract_bearer_token(resp):
    """從 Personal API token 端點回應解析 Bearer Token（相容純文字 JWT 與 JSON）"""
    content_type = resp.headers.get("Content-Type", "")
    text = (resp.text or "").strip()
    if "application/json" in content_type or text.startswith("{"):
        data = resp.json()
        return (
            data.get("access_token")
            or data.get("token")
            or data.get("accessToken")
            or data.get("jwt")
        )
    return text.strip('"')


def _normalize_personal_activity(activity):
    """將 Personal API 活動摘要欄位正規化為現有報表邏輯相容的鍵名"""
    if not isinstance(activity, dict):
        return activity
    normalized = dict(activity)
    for target_key, source_key in _PERSONAL_ACTIVITY_FIELD_ALIASES:
        if normalized.get(target_key) is None and source_key in normalized:
            normalized[target_key] = normalized[source_key]
    return normalized


def _extract_fit_bytes(raw_bytes):
    """若下載檔為 ZIP 壓縮包則解壓出第一份 .fit 檔，否則直接回傳原始位元組"""
    if raw_bytes[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            fit_names = [n for n in zf.namelist() if n.lower().endswith(".fit")]
            if not fit_names:
                raise ValueError("下載的活動壓縮檔內找不到 .fit 檔案")
            return zf.read(fit_names[0])
    return raw_bytes


def _parse_fit_laps(messages):
    """從 FIT 解碼訊息萃取分圈清單 (對齊 Garmin lapDTOs 欄位格式)"""
    lap_mesgs = messages.get("lap_mesgs") or []
    session_mesgs = messages.get("session_mesgs") or []
    sport = str((session_mesgs[0].get("sport") if session_mesgs else "") or "").lower()

    laps = []
    for idx, lap in enumerate(lap_mesgs):
        dist = float(lap.get("total_distance") or 0)
        dur = float(lap.get("total_timer_time") or lap.get("total_elapsed_time") or 0)
        avg_speed = lap.get("enhanced_avg_speed")
        if avg_speed is None:
            avg_speed = lap.get("avg_speed")
        if avg_speed is None:
            avg_speed = (dist / dur) if dur > 0 else 0

        # FIT 跑步步頻以單腳 RPM 儲存，需加上小數步頻並乘以 2 換算為雙腳 SPM
        raw_run_cad = lap.get("avg_running_cadence")
        frac_cad = float(lap.get("avg_fractional_cadence") or 0)
        if raw_run_cad is not None:
            avg_cad = (float(raw_run_cad) + frac_cad) * 2.0
        elif lap.get("avg_cadence") is not None:
            raw_cad = float(lap["avg_cadence"]) + frac_cad
            lap_sport = str(lap.get("sport") or sport).lower()
            avg_cad = raw_cad * 2.0 if ("running" in lap_sport and raw_cad <= 120) else raw_cad
        else:
            avg_cad = 0

        raw_gct = lap.get("avg_stance_time")
        raw_bal = lap.get("avg_stance_time_balance")
        if raw_bal is not None:
            raw_bal = float(raw_bal)
            if raw_bal > 100:
                raw_bal /= 100.0

        laps.append({
            "lapIndex": idx,
            "distance": dist,
            "duration": dur,
            "averageSpeed": float(avg_speed or 0),
            "averageHR": float(lap.get("avg_heart_rate") or 0),
            "elevationGain": float(lap.get("total_ascent") or 0),
            "elevationLoss": float(lap.get("total_descent") or 0),
            "averageRunCadence": float(avg_cad),
            "avgPower": float(lap.get("avg_power") or 0),
            "groundContactTime": float(raw_gct) if raw_gct is not None else None,
            "stanceTimeBalance": raw_bal,
        })
    return laps


def _extract_hr_zones_from_fit(messages, zone_config=None):
    """從 FIT time_in_zone_mesgs 或 record_mesgs 計算 Z1~Z5 心率區間秒數"""
    tiz_mesgs = messages.get("time_in_zone_mesgs") or []
    target_entry = None
    for entry in tiz_mesgs:
        if entry.get("time_in_hr_zone"):
            if str(entry.get("reference_mesg", "")).lower() == "session":
                target_entry = entry
                break
            target_entry = entry

    if target_entry:
        raw_zones = [float(v or 0) for v in target_entry["time_in_hr_zone"]]
        # Garmin 手錶 6~7 欄陣列通常以 index 0 記錄「低於 Zone 1」熱身/休息時間
        if len(raw_zones) >= 6:
            z_secs = list(raw_zones[1:6])
            if len(raw_zones) > 6:
                z_secs[4] += sum(raw_zones[6:])
        else:
            z_secs = (raw_zones + [0.0] * 5)[:5]
        if sum(z_secs) > 0:
            return [{"zoneNumber": i + 1, "secsInZone": s} for i, s in enumerate(z_secs)]

    # 備援：若無 time_in_zone_mesgs，結合個人心率區間設定與逐秒 record_mesgs 累加
    records = messages.get("record_mesgs") or []
    if not records or not zone_config:
        return None

    floors = [
        zone_config.get("zone1Floor"),
        zone_config.get("zone2Floor"),
        zone_config.get("zone3Floor"),
        zone_config.get("zone4Floor"),
        zone_config.get("zone5Floor"),
    ]
    if any(f is None for f in floors):
        return None

    z_secs = [0.0] * 5
    prev_ts = None
    for rec in records:
        ts = rec.get("timestamp")
        hr = rec.get("heart_rate")
        if isinstance(ts, datetime.datetime) and prev_ts is not None and hr is not None:
            dt = (ts - prev_ts).total_seconds()
            if 0 < dt <= 15:
                if hr >= floors[4]:
                    z_secs[4] += dt
                elif hr >= floors[3]:
                    z_secs[3] += dt
                elif hr >= floors[2]:
                    z_secs[2] += dt
                elif hr >= floors[1]:
                    z_secs[1] += dt
                elif hr >= floors[0]:
                    z_secs[0] += dt
        if isinstance(ts, datetime.datetime):
            prev_ts = ts

    if sum(z_secs) <= 0:
        return None
    return [{"zoneNumber": i + 1, "secsInZone": s} for i, s in enumerate(z_secs)]


class GarminPersonalApiClient:
    """Garmin Connect Official Personal API 客戶端（支援 ApiKey 換發 Bearer Token 與 .FIT 解析）"""

    def __init__(self, api_key, session=None):
        self.api_key = api_key.strip()
        req_mod = _resolve("requests", requests)
        self.session = session or req_mod.Session()
        self._fit_cache = {}
        self._fit_lock = threading.Lock()
        self._hr_zones_cache = None

    def authenticate(self):
        """使用 Personal API Key 換發短期 Bearer Token (效期最長 24 小時)"""
        resp = self.session.post(
            PERSONAL_TOKEN_URL,
            headers={"Authorization": f"ApiKey {self.api_key}"},
            timeout=20,
        )
        resp.raise_for_status()
        bearer = _extract_bearer_token(resp)
        if not bearer:
            raise ValueError("無法從 Garmin Personal API 回應解析 Bearer Token")
        self.session.headers["Authorization"] = f"Bearer {bearer}"
        return bearer

    def _request(self, method, path, params=None, **kwargs):
        url = f"{PERSONAL_API_BASE_URL}{path}"
        resp = self.session.request(method, url, params=params, timeout=kwargs.pop("timeout", 20), **kwargs)
        if resp.status_code == 401:
            self.authenticate()
            resp = self.session.request(method, url, params=params, timeout=20, **kwargs)
        return resp

    def _get_json(self, path, params=None):
        resp = self._request("GET", path, params=params)
        if resp.status_code == 204:
            return None
        resp.raise_for_status()
        return resp.json()

    def get_activities(self, start=0, limit=10):
        data = self._get_json(
            "/activitylist-service/activities/search/activities",
            params={"start": start, "limit": limit},
        )
        if not isinstance(data, list):
            return []
        return [_normalize_personal_activity(a) for a in data]

    def get_activities_by_date(self, start_date, end_date):
        all_acts = []
        start = 0
        page_size = 100
        while True:
            batch = self._get_json(
                "/activitylist-service/activities/search/activities",
                params={"startDate": start_date, "endDate": end_date, "start": start, "limit": page_size},
            )
            if not isinstance(batch, list) or not batch:
                break
            all_acts.extend(_normalize_personal_activity(a) for a in batch)
            if len(batch) < page_size:
                break
            start += page_size
        return all_acts

    def get_activity(self, activity_id):
        return self._get_json(f"/activity-service/activity/{activity_id}") or {}

    def _get_fit_messages(self, activity_id):
        with self._fit_lock:
            if activity_id in self._fit_cache:
                return self._fit_cache[activity_id]
            fit_decoder = _resolve("FitDecoder", FitDecoder)
            fit_stream = _resolve("FitStream", FitStream)
            if fit_decoder is None or fit_stream is None:
                raise ImportError("尚未安裝 garmin-fit-sdk，無法解析活動 .FIT 檔案")

            resp = self._request("GET", f"/download-service/files/activity/{activity_id}", timeout=30)
            resp.raise_for_status()
            fit_bytes = _extract_fit_bytes(resp.content)
            stream = fit_stream.from_byte_array(bytearray(fit_bytes))
            messages, errors = fit_decoder(stream).read()
            if errors and not messages:
                raise ValueError(f"FIT 解析失敗: {errors}")
            self._fit_cache[activity_id] = messages
            return messages

    def _get_hr_zone_config(self, sport="RUNNING"):
        if self._hr_zones_cache is None:
            data = self._get_json("/biometric-service/heartRateZones/v2")
            self._hr_zones_cache = data if isinstance(data, list) else []
        target_sport = str(sport or "").upper()
        for entry in self._hr_zones_cache:
            if str(entry.get("sport", "")).upper() == target_sport:
                return entry
        for entry in self._hr_zones_cache:
            if str(entry.get("sport", "")).upper() == "DEFAULT":
                return entry
        return self._hr_zones_cache[0] if self._hr_zones_cache else None

    def get_activity_splits(self, activity_id):
        messages = self._get_fit_messages(activity_id)
        return {"lapDTOs": _parse_fit_laps(messages)}

    def get_activity_fit_session(self, activity_id):
        """從已快取的 .FIT 訊息讀取 session 層級體感 (RPE / Feel) 與額外統計"""
        messages = self._get_fit_messages(activity_id)
        session_mesgs = messages.get("session_mesgs") or []
        if not session_mesgs:
            return {}
        sess = session_mesgs[0]
        rpe = sess.get("workout_rpe")
        if rpe is not None:
            rpe = float(rpe)
            if rpe > 10:
                rpe /= 10.0
        return {
            "workout_rpe": rpe,
            "workout_feel": sess.get("workout_feel"),
        }

    def get_activity_hr_in_timezones(self, activity_id):
        messages = self._get_fit_messages(activity_id)
        session_mesgs = messages.get("session_mesgs") or []
        sport = (session_mesgs[0].get("sport") if session_mesgs else None) or "RUNNING"
        zone_config = None
        if not messages.get("time_in_zone_mesgs"):
            try:
                zone_config = self._get_hr_zone_config(sport)
            except Exception:
                zone_config = None
        res = _extract_hr_zones_from_fit(messages, zone_config=zone_config)
        if res is not None:
            return res
        # 若有 time_in_zone_mesgs 但無法解析，或需 fallback 嘗試逐秒計算
        if zone_config is None:
            try:
                zone_config = self._get_hr_zone_config(sport)
                return _extract_hr_zones_from_fit({"record_mesgs": messages.get("record_mesgs")}, zone_config=zone_config)
            except Exception:
                return None
        return None

    def get_user_summary(self, target_date):
        return self._get_json("/usersummary-service/usersummary/daily", params={"calendarDate": target_date}) or {}

    def get_hrv_data(self, target_date):
        data = self._get_json(f"/hrv-service/hrv/{target_date}")
        if not data:
            try:
                end_dt = datetime.date.fromisoformat(str(target_date)[:10])
                start_dt = end_dt - datetime.timedelta(days=1)
                daily = self._get_json(f"/hrv-service/hrv/daily/{start_dt.isoformat()}/{end_dt.isoformat()}")
                summaries = daily.get("hrvSummaries") if isinstance(daily, dict) else None
                if isinstance(summaries, list) and summaries:
                    summaries_sorted = sorted(summaries, key=lambda x: str(x.get("calendarDate", "")))
                    return {"hrvSummary": summaries_sorted[-1]}
            except Exception:
                pass
            return {}
        if "hrvSummary" in data:
            return data
        return {"hrvSummary": data}

    def get_hrv_history(self, start_date, end_date):
        """取得指定日期區間的每日 HRV 摘要清單"""
        daily = self._get_json(f"/hrv-service/hrv/daily/{start_date}/{end_date}")
        summaries = daily.get("hrvSummaries") if isinstance(daily, dict) else None
        if not isinstance(summaries, list):
            return []
        return sorted(summaries, key=lambda x: str(x.get("calendarDate", "")))

    def get_vo2max_history(self, start_date, end_date):
        """取得指定日期區間的 VO2 Max 精確趨勢 (/metrics-service/metrics/maxmet/daily)"""
        data = self._get_json(f"/metrics-service/metrics/maxmet/daily/{start_date}/{end_date}")
        return data if isinstance(data, list) else []

    def get_fitness_age(self, target_date):
        """取得體能年齡資訊 (/fitnessage-service/fitnessage/v2)"""
        return self._get_json(f"/fitnessage-service/fitnessage/v2/{target_date}") or {}

    def get_sleep_data(self, target_date):
        """取得目標日（或前一夜）睡眠摘要，支援 dailySleepSummariesByDate 與 dailySleep 端點"""
        try:
            end_dt = datetime.date.fromisoformat(str(target_date)[:10])
            start_dt = end_dt - datetime.timedelta(days=1)
            raw_summaries = self._get_json(
                "/sleep-service/sleep/dailySleepSummariesByDate",
                params={"startDate": start_dt.isoformat(), "endDate": end_dt.isoformat()},
            )
            if isinstance(raw_summaries, dict):
                summaries = (
                    raw_summaries.get("dailySleepSummaries")
                    or raw_summaries.get("sleepSummaries")
                    or raw_summaries.get("data")
                    or []
                )
            else:
                summaries = raw_summaries
            if isinstance(summaries, list) and summaries:
                valid = [
                    s for s in summaries
                    if isinstance(s, dict) and (s.get("sleepTimeSeconds") or s.get("deepSleepSeconds") or s.get("sleepScores"))
                ]
                if valid:
                    valid.sort(key=lambda x: str(x.get("calendarDate", "")))
                    return {"dailySleepDTO": valid[-1]}
        except Exception:
            pass

        for param_key in ("calendarDate", "date"):
            try:
                single = self._get_json("/sleep-service/sleep/dailySleep", params={param_key: target_date})
                if isinstance(single, dict) and single:
                    return single if "dailySleepDTO" in single else {"dailySleepDTO": single}
            except Exception:
                continue
        return {}

    def get_hr_zone_profile(self, sport="RUNNING"):
        """取得個人手錶心率區間設定（含 Z1~Z5 邊界、LTHR 與 MaxHR）"""
        cfg = self._get_hr_zone_config(sport)
        if not isinstance(cfg, dict):
            return None
        z1 = cfg.get("zone1Floor")
        z2 = cfg.get("zone2Floor")
        z3 = cfg.get("zone3Floor")
        z4 = cfg.get("zone4Floor")
        z5 = cfg.get("zone5Floor")
        max_hr = cfg.get("maxHeartRateUsed")
        if any(v is None for v in (z1, z2, z3, z4, z5)):
            return None
        zones = [
            (1, int(z1), int(z2) - 1),
            (2, int(z2), int(z3) - 1),
            (3, int(z3), int(z4) - 1),
            (4, int(z4), int(z5) - 1),
            (5, int(z5), int(max_hr) if max_hr else None),
        ]
        return {
            "sport": cfg.get("sport", sport),
            "training_method": cfg.get("trainingMethod"),
            "resting_hr": cfg.get("restingHeartRateUsed"),
            "lthr": cfg.get("lactateThresholdHeartRateUsed"),
            "max_hr": max_hr,
            "zone2_max_hr": int(z3) - 1,
            "zones": zones,
        }

    def get_scheduled_workouts(self, year, month):
        # Personal API v1.0 不提供行事曆端點，回傳空架構維持介面相容
        return {"calendarItems": []}


def get_garmin_client():
    """初始化並回傳 Garmin 客戶端（優先使用官方 Personal API Key，其次退回傳統 Token/帳密）"""
    personal_key = _resolve("GARMIN_PERSONAL_API_KEY", GARMIN_PERSONAL_API_KEY)
    if personal_key:
        print("[Garmin] 偵測到 GARMIN_PERSONAL_API_KEY，使用官方 Personal API 連線認證...")
        client = GarminPersonalApiClient(personal_key)
        client.authenticate()
        print("[Garmin] Personal API 認證成功！")
        return client

    email = _resolve("GARMIN_EMAIL", GARMIN_EMAIL)
    pwd = _resolve("GARMIN_PWD", GARMIN_PWD)
    raw_tokens = _resolve("GARMIN_TOKENS", GARMIN_TOKENS)
    tokenstore = _normalize_tokenstore(raw_tokens)
    has_credentials = bool(email and pwd)

    if not tokenstore and not has_credentials:
        raise ValueError("找不到 GARMIN_PERSONAL_API_KEY、GARMINTOKENS 或 GARMIN_EMAIL / GARMIN_PWD 環境變數")

    garmin_cls = _resolve("Garmin", Garmin)
    if garmin_cls is None:
        raise ImportError("未設定 GARMIN_PERSONAL_API_KEY，且環境未安裝 garminconnect 套件")

    if tokenstore:
        print("[Garmin] 偵測到 GARMINTOKENS，優先嘗試透過 OAuth Token 連線登入...")
        try:
            client = garmin_cls(email, pwd)
            client.login(tokenstore)
            print("[Garmin] 登入成功！")
            return client
        except Exception as token_err:
            if not has_credentials:
                raise
            print(f"⚠️ [Garmin] OAuth Token 登入失敗 ({token_err})，自動降級為帳號密碼登入...")
            prev_env_token = os.environ.pop("GARMINTOKENS", None)
            try:
                client = garmin_cls(email, pwd)
                client.login()
                print("[Garmin] 帳號密碼備援登入成功！")
                return client
            finally:
                if prev_env_token is not None:
                    os.environ["GARMINTOKENS"] = prev_env_token

    print("[Garmin] 正在透過帳號密碼連線 Garmin 登入...")
    client = garmin_cls(email, pwd)
    client.login()
    print("[Garmin] 登入成功！")
    return client
