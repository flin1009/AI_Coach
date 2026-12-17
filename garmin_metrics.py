"""Garmin 活動與每日生理恢復指標擷取模組"""

import datetime
import sys

from utils import get_local_now

_ORIG_GET_LOCAL_NOW = get_local_now


def _get_now():
    """優先尊重直接修補本模組的 mock，其次兼容對 garmin_service facade 的 patch.object"""
    if get_local_now is not _ORIG_GET_LOCAL_NOW:
        return get_local_now()
    facade = sys.modules.get("garmin_service")
    if facade is not None and "get_local_now" in facade.__dict__:
        return facade.__dict__["get_local_now"]()
    return get_local_now()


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
        end_date = _get_now().date()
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
        end_dt = (reference_now or _get_now()).date()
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
        tdate = target_date or _get_now().date().isoformat()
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
        tw_today = _get_now().date()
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
