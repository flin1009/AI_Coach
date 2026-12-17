"""目標賽事設定解析、整合與排序模組"""

import datetime
import json
import os
import sys

from config import CURRENT_DIR, TARGET_RACES
from garmin_auth import GarminPersonalApiClient
from utils import get_local_now

RACES_CONFIG_PATH = os.path.join(CURRENT_DIR, "races.json")

_ORIG_GLOBALS = {
    "TARGET_RACES": TARGET_RACES,
    "RACES_CONFIG_PATH": RACES_CONFIG_PATH,
    "get_local_now": get_local_now,
    "GarminPersonalApiClient": GarminPersonalApiClient,
}


def _resolve(name, local_val):
    """優先尊重直接修補本模組的 mock，其次兼容對 garmin_service facade 的 patch.object"""
    if local_val is not _ORIG_GLOBALS[name]:
        return local_val
    facade = sys.modules.get("garmin_service")
    if facade is not None and name in facade.__dict__:
        return facade.__dict__[name]
    return local_val


def _parse_races_payload(raw_text):
    """解析目標賽事字串（支援 JSON 陣列/物件，或精簡純文字 `YYYY-MM-DD|賽事名稱|距離km|目標時間`）"""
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
    # 支援換行或分號分隔多筆賽事：YYYY-MM-DD|賽事名稱|距離km(選填)|目標時間(選填)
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
        if len(parts) >= 4 and parts[3]:
            item["target_time"] = parts[3]
        items.append(item)
    return items


def _load_configured_races():
    """從 TARGET_RACES 環境變數與專案根目錄 races.json 讀取手動設定之目標賽事"""
    raw_items = []
    target_races = _resolve("TARGET_RACES", TARGET_RACES)
    if target_races:
        try:
            raw_items.extend(_parse_races_payload(target_races))
        except Exception as e:
            print(f"⚠️ 解析 TARGET_RACES 環境變數失敗: {e}")

    races_config_path = _resolve("RACES_CONFIG_PATH", RACES_CONFIG_PATH)
    if os.path.exists(races_config_path):
        try:
            with open(races_config_path, "r", encoding="utf-8") as f:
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
    - 計算倒數天數 (days_left；昨日為 -1，今日為 0) 與賽事距離 (公里)、目標成績
    - 優雅降級：若 API 連線失敗或無資料，安全回傳空清單 []
    """
    try:
        now_fn = _resolve("get_local_now", get_local_now)
        today = now_fn().date()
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

            raw_target = item.get("target_time") or item.get("targetTime")
            target_time = str(raw_target).strip() if raw_target else None
            if not target_time:
                target_time = None

            if norm_key in seen_date_titles:
                existing = seen_date_titles[norm_key]
                if existing.get("distance_km") is None and dist_km is not None:
                    existing["distance_km"] = dist_km
                if existing.get("elevation_gain_m") is None and gain_m is not None:
                    existing["elevation_gain_m"] = gain_m
                if not existing.get("target_time") and target_time:
                    existing["target_time"] = target_time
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
                "target_time": target_time,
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
        personal_cls = _resolve("GarminPersonalApiClient", GarminPersonalApiClient)
        if client is not None and not isinstance(client, personal_cls) and hasattr(client, "get_scheduled_workouts"):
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
