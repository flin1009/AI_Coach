import base64
import datetime
import io
import json
import os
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
    CURRENT_DIR,
    GARMIN_EMAIL,
    GARMIN_PERSONAL_API_KEY,
    GARMIN_PWD,
    GARMIN_TOKENS,
    TARGET_RACES,
)
from utils import get_local_now

PERSONAL_API_BASE_URL = "https://personal.connectapi.garmin.com"
PERSONAL_TOKEN_URL = f"{PERSONAL_API_BASE_URL}/personalapitoken-service/personal-api/personal-api-key/token"
RACES_CONFIG_PATH = os.path.join(CURRENT_DIR, "races.json")

_PERSONAL_ACTIVITY_FIELD_ALIASES = (
    ("averageRunCadence", "averageRunningCadenceInStepsPerMinute"),
    ("maxRunCadence", "maxRunningCadenceInStepsPerMinute"),
    ("strideLength", "avgStrideLength"),
    ("verticalOscillation", "avgVerticalOscillation"),
    ("verticalRatio", "avgVerticalRatio"),
    ("groundContactTime", "avgGroundContactTime"),
)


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
        self.session = session or requests.Session()
        self._fit_cache = {}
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
        if activity_id in self._fit_cache:
            return self._fit_cache[activity_id]
        if FitDecoder is None or FitStream is None:
            raise ImportError("尚未安裝 garmin-fit-sdk，無法解析活動 .FIT 檔案")

        resp = self._request("GET", f"/download-service/files/activity/{activity_id}", timeout=30)
        resp.raise_for_status()
        fit_bytes = _extract_fit_bytes(resp.content)
        stream = FitStream.from_byte_array(bytearray(fit_bytes))
        messages, errors = FitDecoder(stream).read()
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
    if GARMIN_PERSONAL_API_KEY:
        print("[Garmin] 偵測到 GARMIN_PERSONAL_API_KEY，使用官方 Personal API 連線認證...")
        client = GarminPersonalApiClient(GARMIN_PERSONAL_API_KEY)
        client.authenticate()
        print("[Garmin] Personal API 認證成功！")
        return client

    tokenstore = _normalize_tokenstore(GARMIN_TOKENS)
    has_credentials = bool(GARMIN_EMAIL and GARMIN_PWD)

    if not tokenstore and not has_credentials:
        raise ValueError("找不到 GARMIN_PERSONAL_API_KEY、GARMINTOKENS 或 GARMIN_EMAIL / GARMIN_PWD 環境變數")

    if Garmin is None:
        raise ImportError("未設定 GARMIN_PERSONAL_API_KEY，且環境未安裝 garminconnect 套件")

    if tokenstore:
        print("[Garmin] 偵測到 GARMINTOKENS，優先嘗試透過 OAuth Token 連線登入...")
        try:
            client = Garmin(GARMIN_EMAIL, GARMIN_PWD)
            client.login(tokenstore)
            print("[Garmin] 登入成功！")
            return client
        except Exception as token_err:
            if not has_credentials:
                raise
            print(f"⚠️ [Garmin] OAuth Token 登入失敗 ({token_err})，自動降級為帳號密碼登入...")
            prev_env_token = os.environ.pop("GARMINTOKENS", None)
            try:
                client = Garmin(GARMIN_EMAIL, GARMIN_PWD)
                client.login()
                print("[Garmin] 帳號密碼備援登入成功！")
                return client
            finally:
                if prev_env_token is not None:
                    os.environ["GARMINTOKENS"] = prev_env_token

    print("[Garmin] 正在透過帳號密碼連線 Garmin 登入...")
    client = Garmin(GARMIN_EMAIL, GARMIN_PWD)
    client.login()
    print("[Garmin] 登入成功！")
    return client


def fetch_recent_activities(client, count=7):
    """取得近期運動活動"""
    try:
        return client.get_activities(0, count)
    except Exception as e:
        print(f"❌ 取得 Garmin 活動失敗: {e}")
        return []


def fetch_extended_activities(client, count=35, days=28):
    """取得過去指定天數 (預設 28 天) 的長週期活動數據，供 ACWR 模型完整計算。
    優先使用日期區間查詢避免高頻交叉訓練截斷 28 天視窗，失敗時優雅降級為筆數查詢。
    """
    try:
        end_date = get_local_now().date()
        start_date = end_date - datetime.timedelta(days=days)
        by_date = client.get_activities_by_date(start_date.isoformat(), end_date.isoformat())
        if isinstance(by_date, list):
            return by_date
    except Exception as e:
        print(f"⚠️ 日期區間查詢長週期活動失敗 (改用筆數查詢): {e}")

    try:
        return client.get_activities(0, count)
    except Exception as e:
        print(f"⚠️ 取得長週期活動失敗 (將以近期活動估算): {e}")
        return []


def fetch_activity_detail(client, activity_id):
    """取得單筆活動完整詳情（包含 summaryDTO 中的 GAP、NP、Stamina、流汗量等深層指標）"""
    if not client or not hasattr(client, "get_activity"):
        return {}
    try:
        detail = client.get_activity(activity_id)
        return detail if isinstance(detail, dict) else {}
    except Exception as e:
        print(f"⚠️ 取得單筆活動詳情失敗: {e}")
        return {}


def fetch_hr_zone_profile(client, sport="RUNNING"):
    """取得個人手錶心率區間與乳酸閾值設定（無支援時優雅回傳 None）"""
    if not client or not hasattr(client, "get_hr_zone_profile"):
        return None
    try:
        profile = client.get_hr_zone_profile(sport)
        if isinstance(profile, dict) and profile.get("zones"):
            return profile
        return None
    except Exception as e:
        print(f"⚠️ 取得個人心率區間設定失敗: {e}")
        return None


def fetch_activity_fit_session(client, activity_id):
    """取得已快取 .FIT 檔內的 session 體感指標 (RPE / Feel)"""
    if not client or not hasattr(client, "get_activity_fit_session"):
        return {}
    try:
        res = client.get_activity_fit_session(activity_id)
        return res if isinstance(res, dict) else {}
    except Exception:
        return {}


def fetch_vo2max_trend(client, days=28, reference_now=None):
    """取得近 28 天精確 VO2 Max 趨勢 (vo2MaxPreciseValue)"""
    if not client or not hasattr(client, "get_vo2max_history"):
        return None
    try:
        end_dt = (reference_now or get_local_now()).date()
        start_dt = end_dt - datetime.timedelta(days=days)
        raw = client.get_vo2max_history(start_dt.isoformat(), end_dt.isoformat())
        points = []
        for item in raw or []:
            if not isinstance(item, dict):
                continue
            gen = item.get("generic")
            if not isinstance(gen, dict):
                continue
            val = gen.get("vo2MaxPreciseValue") or gen.get("vo2MaxValue")
            cdate = gen.get("calendarDate")
            if val is not None and cdate:
                points.append((str(cdate)[:10], float(val)))
        if not points:
            return None
        points.sort(key=lambda x: x[0])
        latest_date, latest_val = points[-1]
        first_val = points[0][1]
        delta = round(latest_val - first_val, 1) if len(points) >= 2 else 0.0
        return {
            "latest": round(latest_val, 1),
            "latest_date": latest_date,
            "first": round(first_val, 1),
            "delta": delta,
            "count": len(points),
        }
    except Exception as e:
        print(f"⚠️ 取得 VO2 Max 趨勢失敗: {e}")
        return None


def fetch_fitness_age(client, target_date=None):
    """取得體能年齡與實際年齡對比（無支援或異常時優雅回傳 None）"""
    if not client or not hasattr(client, "get_fitness_age"):
        return None
    try:
        tdate = target_date or get_local_now().date().isoformat()
        data = client.get_fitness_age(tdate)
        if not isinstance(data, dict) or data.get("fitnessAge") is None:
            return None
        return {
            "fitness_age": round(float(data["fitnessAge"]), 1),
            "chronological_age": int(data["chronologicalAge"]) if data.get("chronologicalAge") else None,
        }
    except Exception:
        return None


def fetch_activity_splits(client, activity_id):
    """取得活動分圈數據"""
    try:
        splits = client.get_activity_splits(activity_id)
        return splits.get("lapDTOs", []) if splits else []
    except Exception as e:
        print(f"⚠️ 取得活動分圈數據失敗: {e}")
        return []


def fetch_activity_hr_zones(client, activity_id):
    """取得活動心率區間分佈原始數據"""
    try:
        return client.get_activity_hr_in_timezones(activity_id)
    except Exception as e:
        print(f"⚠️ 取得活動心率區間失敗: {e}")
        return None


def _extract_sleep_score(sleep_dto):
    """從多種 Garmin sleepScores 結構萃取綜合睡眠分數"""
    scores = sleep_dto.get("sleepScores")
    if not isinstance(scores, dict):
        return sleep_dto.get("sleepScore")
    overall = scores.get("overall")
    if isinstance(overall, dict) and overall.get("value") is not None:
        return overall.get("value")
    if overall is not None and not isinstance(overall, dict):
        return overall
    return scores.get("overallScore")


def _compute_hrv_trend(hrv_summaries):
    """從近 7 天 HRV 摘要計算趨勢方向與連升/連降天數"""
    vals = [
        (str(s.get("calendarDate", ""))[:10], float(s["lastNightAvg"]))
        for s in (hrv_summaries or [])
        if isinstance(s, dict) and s.get("lastNightAvg") is not None
    ]
    if len(vals) < 2:
        return None
    vals.sort(key=lambda x: x[0])
    first_v = vals[0][1]
    last_v = vals[-1][1]
    diff = last_v - first_v

    # 計算最近連續趨勢方向
    streak = 0
    direction = 0
    for i in range(len(vals) - 1, 0, -1):
        step = vals[i][1] - vals[i - 1][1]
        if step == 0:
            break
        cur_dir = 1 if step > 0 else -1
        if direction == 0:
            direction = cur_dir
            streak = 1
        elif cur_dir == direction:
            streak += 1
        else:
            break

    if streak >= 2 and direction > 0:
        label = f"連升 {streak} 天"
    elif streak >= 2 and direction < 0:
        label = f"連降 {streak} 天"
    elif diff >= 3:
        label = "回升趨勢"
    elif diff <= -3:
        label = "緩步下滑"
    else:
        label = "平穩波動"
    return f"近{len(vals)}日 {int(round(first_v))}→{int(round(last_v))} ms ({label})"


def fetch_daily_recovery_metrics(client, target_date=None):
    """嘗試取得今日/昨夜之生理恢復數據 (HRV、靜止心率、身體電量、壓力、睡眠、血氧與日常活動)
    優雅降級：若無數據或 API 拋出異常，一律安全回傳 None，絕不影響主任務。
    """
    if not target_date:
        tw_today = get_local_now().date()
        target_date = tw_today.isoformat()

    try:
        base_date = datetime.date.fromisoformat(str(target_date)[:10])
        summary = {}
        hrv_data = {}
        hrv_history = []
        sleep_data = {}
        try:
            summary = client.get_user_summary(target_date) or {}
        except Exception:
            pass

        if hasattr(client, "get_hrv_history"):
            try:
                start_7d = (base_date - datetime.timedelta(days=7)).isoformat()
                raw_hrv_hist = client.get_hrv_history(start_7d, target_date)
                hrv_history = raw_hrv_hist if isinstance(raw_hrv_hist, list) else []
            except Exception:
                hrv_history = []

        if hrv_history:
            yest_str = (base_date - datetime.timedelta(days=1)).isoformat()
            latest_hrv_date = str(hrv_history[-1].get("calendarDate", ""))[:10]
            if not latest_hrv_date or latest_hrv_date >= yest_str:
                hrv_data = {"hrvSummary": hrv_history[-1]}
        else:
            try:
                hrv_data = client.get_hrv_data(target_date) or {}
            except Exception:
                pass

        if hasattr(client, "get_sleep_data"):
            try:
                sleep_data = client.get_sleep_data(target_date) or {}
            except Exception:
                pass

        # 若今日數據尚早未完全同步，嘗試檢索昨日摘要作為備援
        if not summary.get("restingHeartRate"):
            try:
                yest = (base_date - datetime.timedelta(days=1)).isoformat()
                yest_summary = client.get_user_summary(yest) or {}
                for field in (
                    "restingHeartRate",
                    "lastSevenDaysAvgRestingHeartRate",
                    "bodyBatteryMostRecentValue",
                    "bodyBatteryHighestValue",
                    "bodyBatteryAtWakeTime",
                    "bodyBatteryDuringSleep",
                    "bodyBatteryChargedValue",
                    "bodyBatteryDrainedValue",
                    "averageStressLevel",
                    "restStressPercentage",
                    "highStressPercentage",
                    "totalSteps",
                    "dailyStepGoal",
                    "activeSeconds",
                    "highlyActiveSeconds",
                    "sedentarySeconds",
                    "averageSpo2",
                    "lowestSpo2",
                    "sleepingSeconds",
                ):
                    if summary.get(field) is None and yest_summary.get(field) is not None:
                        summary[field] = yest_summary.get(field)
            except Exception:
                pass

        resting_hr = summary.get("restingHeartRate")
        resting_hr_7d_avg = summary.get("lastSevenDaysAvgRestingHeartRate")
        body_batt = summary.get("bodyBatteryMostRecentValue") or summary.get("bodyBatteryHighestValue")
        body_batt_wake = summary.get("bodyBatteryAtWakeTime")
        body_batt_sleep = summary.get("bodyBatteryDuringSleep")
        body_batt_charged = summary.get("bodyBatteryChargedValue")
        body_batt_drained = summary.get("bodyBatteryDrainedValue")
        stress_avg = summary.get("averageStressLevel")
        stress_rest_pct = summary.get("restStressPercentage")
        stress_high_pct = summary.get("highStressPercentage")
        daily_steps = summary.get("totalSteps")
        active_secs = (summary.get("activeSeconds") or 0) + (summary.get("highlyActiveSeconds") or 0)
        sedentary_secs = summary.get("sedentarySeconds")

        hrv_summary = hrv_data.get("hrvSummary") or {}
        hrv_last_night = hrv_summary.get("lastNightAvg")
        hrv_weekly_avg = hrv_summary.get("weeklyAvg")
        hrv_status = hrv_summary.get("status")
        hrv_5min_high = hrv_summary.get("lastNight5MinHigh")
        hrv_baseline = hrv_summary.get("baseline") or {}
        hrv_baseline_low = hrv_baseline.get("balancedLow")
        hrv_baseline_high = hrv_baseline.get("balancedUpper")
        hrv_trend_desc = _compute_hrv_trend(hrv_history)

        sleep_dto = sleep_data.get("dailySleepDTO") if isinstance(sleep_data, dict) else {}
        if not isinstance(sleep_dto, dict):
            sleep_dto = {}
        sleep_seconds = sleep_dto.get("sleepTimeSeconds") or summary.get("sleepingSeconds")
        sleep_deep_seconds = sleep_dto.get("deepSleepSeconds")
        sleep_rem_seconds = sleep_dto.get("remSleepSeconds")
        sleep_light_seconds = sleep_dto.get("lightSleepSeconds")
        sleep_score = _extract_sleep_score(sleep_dto) if sleep_dto else None
        sleep_avg_hr = sleep_dto.get("avgHeartRate")
        sleep_stress = sleep_dto.get("avgSleepStress")
        sleep_respiration = sleep_dto.get("averageRespirationValue")
        sleep_feedback = sleep_dto.get("sleepScoreFeedback")
        spo2_avg = sleep_dto.get("averageSpO2Value") or summary.get("averageSpo2")
        spo2_min = sleep_dto.get("lowestSpO2Value") or summary.get("lowestSpo2")

        # 若所有指標皆為空，代表手錶未同步或未配戴入睡，回傳 None
        if not any([resting_hr, body_batt, body_batt_wake, hrv_last_night, hrv_weekly_avg, sleep_seconds]):
            return None

        return {
            "resting_hr": resting_hr,
            "resting_hr_7d_avg": resting_hr_7d_avg,
            "body_battery": body_batt,
            "body_battery_wake": body_batt_wake,
            "body_battery_sleep": body_batt_sleep,
            "body_battery_charged": body_batt_charged,
            "body_battery_drained": body_batt_drained,
            "stress_avg": stress_avg,
            "stress_rest_pct": stress_rest_pct,
            "stress_high_pct": stress_high_pct,
            "daily_steps": daily_steps,
            "active_minutes": int(round(active_secs / 60.0)) if active_secs > 0 else None,
            "sedentary_minutes": int(round(sedentary_secs / 60.0)) if sedentary_secs else None,
            "spo2_avg": spo2_avg,
            "spo2_min": spo2_min,
            "hrv_last_night": hrv_last_night,
            "hrv_weekly_avg": hrv_weekly_avg,
            "hrv_status": hrv_status,
            "hrv_5min_high": hrv_5min_high,
            "hrv_baseline_low": hrv_baseline_low,
            "hrv_baseline_high": hrv_baseline_high,
            "hrv_trend_desc": hrv_trend_desc,
            "sleep_seconds": sleep_seconds,
            "sleep_deep_seconds": sleep_deep_seconds,
            "sleep_rem_seconds": sleep_rem_seconds,
            "sleep_light_seconds": sleep_light_seconds,
            "sleep_score": sleep_score,
            "sleep_avg_hr": sleep_avg_hr,
            "sleep_stress": sleep_stress,
            "sleep_respiration": sleep_respiration,
            "sleep_feedback": sleep_feedback,
        }
    except Exception:
        return None


def _parse_races_payload(raw_text):
    """解析目標賽事字串（支援 JSON 陣列/物件，或精簡純文字 `YYYY-MM-DD|賽事名稱|距離km`）"""
    if not raw_text:
        return []
    text = raw_text.strip()
    if not text:
        return []

    if text.startswith("[") or text.startswith("{"):
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed.get("races") or []
        return parsed if isinstance(parsed, list) else []

    items = []
    # 支援換行或分號分隔多筆賽事：YYYY-MM-DD|賽事名稱|距離km(選填)
    for chunk in text.replace(";", "\n").splitlines():
        line = chunk.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 2:
            continue
        item = {"date": parts[0], "title": parts[1]}
        if len(parts) >= 3 and parts[2]:
            try:
                item["distance_km"] = float(parts[2].lower().replace("km", "").strip())
            except ValueError:
                pass
        items.append(item)
    return items


def _load_configured_races():
    """從 TARGET_RACES 環境變數與專案根目錄 races.json 讀取手動設定之目標賽事"""
    raw_items = []
    if TARGET_RACES:
        try:
            raw_items.extend(_parse_races_payload(TARGET_RACES))
        except Exception as e:
            print(f"⚠️ 解析 TARGET_RACES 環境變數失敗: {e}")

    if os.path.exists(RACES_CONFIG_PATH):
        try:
            with open(RACES_CONFIG_PATH, "r", encoding="utf-8") as f:
                raw_items.extend(_parse_races_payload(f.read()))
        except Exception as e:
            print(f"⚠️ 讀取 races.json 失敗: {e}")

    return raw_items


def get_configured_races_raw():
    """公開回傳 TARGET_RACES 與 races.json 的原始賽事列表（供同步到 Cloudflare D1 防重複）"""
    return _load_configured_races()


def fetch_upcoming_races(client, months_ahead=3, days_back=0, extra_races=None, deleted_races=None):
    """取得未來指定月數內 (預設3個月/90天) 的目標賽事清單，並依日期去重排序
    - 優先讀取手動設定之目標賽事（TARGET_RACES 環境變數、races.json 與 extra_races 雲端賽事）
    - 若雲端回傳 deleted_races 軟刪除清單，將自動過濾該批已被使用者取消的賽事
    - 若使用舊版 garminconnect 客戶端，亦會合併 Garmin 行事曆上的目標賽事
    - 支援透過 days_back 回溯過去數日 (例如 days_back=1 供昨日活動關聯前一天賽事，包含跨月初情境)
    - 解決跨月日曆網格與多來源重複問題 (依據 item.id 與 (date, normalized_title) 雙重去重)
    - 嚴格過濾 (today - days_back) 至 (today + 90天) 內的賽事
    - 計算倒數天數 (days_left；昨日為 -1，今日為 0) 與賽事距離 (公里)
    - 優雅降級：若 API 連線失敗或無資料，安全回傳空清單 []
    """
    try:
        today = get_local_now().date()
        min_date = today - datetime.timedelta(days=days_back)
        max_date = today + datetime.timedelta(days=months_ahead * 30)

        seen_ids = set()
        seen_date_titles = {}
        races = []
        deleted_keys = {
            (str(d.get("date", ""))[:10], str(d.get("title", "")).strip().lower())
            for d in (deleted_races or [])
            if isinstance(d, dict) and d.get("date") and d.get("title")
        }

        def _append_race_item(item, require_event_type=False):
            if require_event_type:
                itype = str(item.get("itemType", "")).lower()
                if itype not in ["event", "race"] and "event" not in itype:
                    return

            date_str = item.get("date") or item.get("startDate")
            if not date_str:
                return
            try:
                clean_date_str = str(date_str)[:10]
                race_date = datetime.date.fromisoformat(clean_date_str)
            except Exception:
                return

            if not (min_date <= race_date <= max_date):
                return

            title = str(item.get("title") or item.get("eventTitle") or item.get("name") or "未命名賽事").strip()
            norm_key = (clean_date_str, title.lower())
            if norm_key in deleted_keys:
                return
            item_id = item.get("id") or item.get("eventId")

            dist_km = item.get("distance_km")
            if dist_km is not None:
                try:
                    dist_km = round(float(dist_km), 1)
                except Exception:
                    dist_km = None
            elif item.get("distance"):
                try:
                    dist_km = round(float(item["distance"]) / 1000.0, 1)
                except Exception:
                    dist_km = None

            gain_m = item.get("elevation_gain_m")
            if gain_m is not None:
                try:
                    gain_m = round(float(gain_m), 1)
                except Exception:
                    gain_m = None

            if norm_key in seen_date_titles:
                existing = seen_date_titles[norm_key]
                if existing.get("distance_km") is None and dist_km is not None:
                    existing["distance_km"] = dist_km
                if existing.get("elevation_gain_m") is None and gain_m is not None:
                    existing["elevation_gain_m"] = gain_m
                return

            if item_id is not None and item_id in seen_ids:
                return
            if item_id is not None:
                seen_ids.add(item_id)

            entry = {
                "id": item.get("id"),
                "title": title,
                "date": clean_date_str,
                "days_left": (race_date - today).days,
                "distance_km": dist_km,
                "elevation_gain_m": gain_m,
                "completion_target": item.get("completion_target") or item.get("completionTarget"),
            }
            seen_date_titles[norm_key] = entry
            races.append(entry)

        # 1. 優先讀取手動設定之目標賽事（TARGET_RACES / races.json / Cloudflare Edge 雲端賽事）
        for item in _load_configured_races():
            _append_race_item(item, require_event_type=False)
        for item in (extra_races or []):
            if isinstance(item, dict):
                _append_race_item(item, require_event_type=False)

        # 2. 若為舊版 garminconnect 客戶端，補抓 Garmin 行事曆賽事
        if client is not None and not isinstance(client, GarminPersonalApiClient) and hasattr(client, "get_scheduled_workouts"):
            target_months = []
            seen_months = set()

            def _add_month(y, m):
                if (y, m) not in seen_months:
                    seen_months.add((y, m))
                    target_months.append((y, m))

            cur_y, cur_m = min_date.year, min_date.month
            while (cur_y, cur_m) <= (today.year, today.month):
                _add_month(cur_y, cur_m)
                cur_m += 1
                if cur_m > 12:
                    cur_m = 1
                    cur_y += 1

            for offset in range(months_ahead + 1):
                m = today.month + offset
                y = today.year
                if m > 12:
                    y += (m - 1) // 12
                    m = ((m - 1) % 12) + 1
                _add_month(y, m)

            for y, m in target_months:
                try:
                    data = client.get_scheduled_workouts(y, m)
                    items = data.get("calendarItems", []) if isinstance(data, dict) else []
                    for item in items:
                        _append_race_item(item, require_event_type=True)
                except Exception as month_err:
                    print(f"⚠️ 讀取 {y}/{m} 行事曆失敗: {month_err}")
                    continue

        races.sort(key=lambda r: r["date"])
        return races
    except Exception as e:
        print(f"⚠️ 取得目標賽事發生異常: {e}")
        return []
