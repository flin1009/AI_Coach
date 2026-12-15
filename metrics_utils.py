"""Core sports-science calculations, activity windowing, and recovery alerts."""

import datetime
import math
import sys

from config import TZ_OFFSET_HOURS


def get_local_now():
    """取得設定時區 (預設 UTC+8 台灣時間) 的目前本地時間 (naive datetime，與 Garmin startTimeLocal 對齊)"""
    local_tz = datetime.timezone(datetime.timedelta(hours=TZ_OFFSET_HOURS))
    return datetime.datetime.now(local_tz).replace(tzinfo=None)


def _resolve_now():
    utils_mod = sys.modules.get("utils")
    if utils_mod is not None and hasattr(utils_mod, "get_local_now"):
        return utils_mod.get_local_now()
    return get_local_now()


def format_pace(speed_mps):
    """將公尺/秒轉換為每公里配速 (分:秒)"""
    if speed_mps <= 0:
        return "N/A"
    pace_sec = 1000 / speed_mps
    return f"{int(pace_sec // 60)}:{int(pace_sec % 60):02d}"


def format_duration(seconds):
    """將秒數格式化為 時:分:秒 或 分:秒"""
    if seconds is None:
        return "0:00"
    total_sec = int(seconds)
    if total_sec < 3600:
        return f"{total_sec // 60}:{total_sec % 60:02d}"
    h = total_sec // 3600
    m = (total_sec % 3600) // 60
    s = total_sec % 60
    return f"{h}:{m:02d}:{s:02d}"


def _is_running_type(type_key):
    """判斷活動類型是否為跑步（涵蓋戶外路跑、越野、跑步機與虛擬跑）"""
    tk = (type_key or "").lower()
    return "running" in tk or "treadmill" in tk or tk == "virtual_run" or tk.endswith("_run")


def check_activity_recency(start_time_str, max_hours=26):
    """檢查最新活動是否在指定小時內 (預設 26 小時，適用於每日固定清晨排程判讀前晚訓練)，並回傳 (is_recent, diff_hours)"""
    if not start_time_str:
        return False, 999.0
    try:
        clean_time = start_time_str.replace("T", " ")[:19]
        act_dt = datetime.datetime.strptime(clean_time, "%Y-%m-%d %H:%M:%S")
        now = _resolve_now()
        diff_hours = (now - act_dt).total_seconds() / 3600.0
        return diff_hours <= max_hours, diff_hours
    except Exception:
        return True, 0.0


def select_yesterday_activity(activities, reference_now=None):
    """鎖定「昨日 (UTC+8 日曆日)」的運動活動，確保每日排程報表穩定分析前一天數據。"""
    if not activities:
        return None, [], [], 999.0

    local_now = reference_now or _resolve_now()
    today_date = local_now.date()
    yesterday_date = today_date - datetime.timedelta(days=1)

    history_up_to_yesterday = []
    yesterday_items = []
    seen_ids = set()

    for act in activities:
        act_id = act.get("activityId")
        if act_id is not None:
            if act_id in seen_ids:
                continue
            seen_ids.add(act_id)

        start_time_str = act.get("startTimeLocal", "")
        if not start_time_str or len(start_time_str) < 10:
            continue
        try:
            clean_time = start_time_str.replace("T", " ")[:19]
            act_dt = datetime.datetime.strptime(clean_time, "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue

        act_date = act_dt.date()
        if act_date > yesterday_date:
            continue

        diff_hours = (local_now - act_dt).total_seconds() / 3600.0
        history_up_to_yesterday.append((act, diff_hours))
        if act_date == yesterday_date:
            yesterday_items.append((act, diff_hours))

    history_up_to_yesterday.sort(key=lambda item: item[1])
    history_acts = [a for a, _ in history_up_to_yesterday]
    latest_diff = history_up_to_yesterday[0][1] if history_up_to_yesterday else 999.0

    if not yesterday_items:
        return None, [], history_acts, latest_diff

    running_items = [(a, d) for a, d in yesterday_items if _is_running_type(a.get("activityType", {}).get("typeKey", ""))]
    if running_items:
        primary_act, primary_diff = max(running_items, key=lambda item: float(item[0].get("distance", 0) or 0))
    else:
        primary_act, primary_diff = max(yesterday_items, key=lambda item: float(item[0].get("duration", 0) or 0))

    other_yesterday = [a for a, _ in yesterday_items if a is not primary_act]
    return primary_act, other_yesterday, history_acts, primary_diff


def calculate_weekly_stats(activities):
    """統計近期活動的累積總跑量、總負荷與運動次數分佈"""
    total_run_dist_m = 0.0
    total_run_sec = 0.0
    total_load = 0.0
    run_count = 0
    cross_count = 0

    for a in activities:
        type_key = a.get("activityType", {}).get("typeKey", "").lower()
        s_dto = a.get("summaryDTO", {})
        dist = a.get("distance", 0) or 0
        dur = a.get("duration", 0) or 0
        load = s_dto.get("activityTrainingLoad") or a.get("activityTrainingLoad") or 0
        total_load += float(load)

        if _is_running_type(type_key):
            run_count += 1
            total_run_dist_m += float(dist)
            total_run_sec += float(dur)
        else:
            cross_count += 1

    return {
        "total_run_km": total_run_dist_m / 1000.0,
        "total_run_duration": format_duration(total_run_sec),
        "total_load": int(total_load),
        "run_count": run_count,
        "cross_count": cross_count,
        "total_activities": len(activities),
    }


def _iter_historical_window(activities, reference_now=None):
    """走訪截至昨日 (D-1 23:59:59) 之活動，回傳 (act, in_7d, in_28d)（依 activityId 去重）"""
    now = reference_now or _resolve_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    acute_cutoff = today_start - datetime.timedelta(days=7)
    chronic_cutoff = today_start - datetime.timedelta(days=28)
    seen_ids = set()

    for a in activities or []:
        act_id = a.get("activityId")
        if act_id is not None:
            if act_id in seen_ids:
                continue
            seen_ids.add(act_id)

        start_time_str = a.get("startTimeLocal", "")
        if not start_time_str:
            continue
        try:
            clean_time = start_time_str.replace("T", " ")[:19]
            act_dt = datetime.datetime.strptime(clean_time, "%Y-%m-%d %H:%M:%S")
        except Exception:
            continue

        if act_dt >= today_start:
            continue

        yield a, (act_dt >= acute_cutoff), (act_dt >= chronic_cutoff)


def calculate_rolling_mileage(activities, reference_now=None):
    """計算截至昨日之近 7 日累積跑量與近 28 日週均跑量（僅計入跑步/跑步機活動）"""
    dist_7d_m = 0.0
    dist_28d_m = 0.0
    count_7d = 0

    for a, in_7d, in_28d in _iter_historical_window(activities, reference_now=reference_now):
        type_key = a.get("activityType", {}).get("typeKey", "").lower()
        if not _is_running_type(type_key):
            continue
        dist = float(a.get("distance", 0) or 0)
        if in_7d:
            dist_7d_m += dist
            count_7d += 1
        if in_28d:
            dist_28d_m += dist

    return {
        "run_km_7d": round(dist_7d_m / 1000.0, 2),
        "run_count_7d": count_7d,
        "run_km_28d_weekly_avg": round((dist_28d_m / 1000.0) / 4.0, 2),
        "run_km_28d_total": round(dist_28d_m / 1000.0, 2),
    }


def calculate_acwr(activities, reference_now=None):
    """計算 ACWR (急性與慢性負荷比, Acute:Chronic Workload Ratio)"""
    if not activities:
        return {
            "acwr": 0.0,
            "acute_load": 0,
            "chronic_load": 0,
            "status_desc": "無運動數據",
            "status_zone": "none",
        }

    acute_load = 0.0
    chronic_load_total = 0.0

    for a, in_7d, in_28d in _iter_historical_window(activities, reference_now=reference_now):
        s_dto = a.get("summaryDTO", {})
        load = float(s_dto.get("activityTrainingLoad") or a.get("activityTrainingLoad") or 0)
        if in_7d:
            acute_load += load
        if in_28d:
            chronic_load_total += load

    chronic_load_weekly_avg = chronic_load_total / 4.0

    if chronic_load_weekly_avg <= 0:
        if acute_load > 0:
            acwr = 1.0
            status_desc = "初期建立 (基準累積中)"
            status_zone = "building"
        else:
            acwr = 0.0
            status_desc = "休整期 (無負荷)"
            status_zone = "rest"
    else:
        acwr = acute_load / chronic_load_weekly_avg
        if acwr < 0.8:
            status_desc = "低負荷 / 減量恢復期"
            status_zone = "under"
        elif acwr <= 1.3:
            status_desc = "最佳適應甜點區 (Sweet Spot)"
            status_zone = "optimal"
        elif acwr < 1.5:
            status_desc = "疲勞警戒期 (Caution)"
            status_zone = "caution"
        else:
            status_desc = "高受傷風險危險區 (Danger Zone)"
            status_zone = "danger"

    return {
        "acwr": round(acwr, 2),
        "acute_load": int(acute_load),
        "chronic_load": int(chronic_load_weekly_avg),
        "status_desc": status_desc,
        "status_zone": status_zone,
    }


def parse_marathon_pb(pb_str):
    """解析馬拉松成績字串 (支援 H:MM 與 H:MM:SS) 為總分鐘數"""
    if not pb_str:
        return 225.0
    try:
        parts = [int(p) for p in pb_str.strip().split(":")]
        if len(parts) == 2:
            return parts[0] * 60.0 + parts[1]
        if len(parts) == 3:
            return parts[0] * 60.0 + parts[1] + parts[2] / 60.0
    except Exception:
        pass
    return 225.0


def calculate_vdot(distance_m, time_minutes):
    """依據 Daniels & Gilbert (1979) 攝氧量阻力公式計算 VDOT 跑力值"""
    if time_minutes <= 0 or distance_m <= 0:
        return 40.0
    v = distance_m / time_minutes
    vo2 = -4.60 + 0.182258 * v + 0.000104 * (v ** 2)
    p = 0.8 + 0.1894393 * math.exp(-0.012778 * time_minutes) + 0.2989558 * math.exp(-0.1932605 * time_minutes)
    return vo2 / p


def vdot_to_pace(vdot, intensity_fraction):
    """依指定 VDOT 強度百分比反解配速 (分:秒/km)"""
    target_vo2 = vdot * intensity_fraction
    a = 0.000104
    b = 0.182258
    c = -(4.60 + target_vo2)
    discriminant = b ** 2 - 4 * a * c
    if discriminant < 0:
        return "N/A"
    v = (-b + math.sqrt(discriminant)) / (2 * a)
    if v <= 0:
        return "N/A"
    sec_per_km = 60000.0 / v
    m = int(sec_per_km // 60)
    s = int(round(sec_per_km % 60))
    if s == 60:
        m += 1
        s = 0
    return f"{m}:{s:02d}"


def calculate_vdot_paces(pb_str):
    """計算跑者全馬 PB 之 VDOT 跑力及五大丹尼爾訓練靶心配速 (E/M/T/I/R)"""
    time_min = parse_marathon_pb(pb_str)
    vdot = calculate_vdot(42195, time_min)
    return {
        "vdot": round(vdot, 1),
        "e_pace_fast": vdot_to_pace(vdot, 0.74),
        "e_pace_slow": vdot_to_pace(vdot, 0.65),
        "m_pace": vdot_to_pace(vdot, 0.80),
        "t_pace": vdot_to_pace(vdot, 0.88),
        "i_pace": vdot_to_pace(vdot, 0.98),
        "r_pace": vdot_to_pace(vdot, 1.08),
    }


def _split_laps_by_distance(laps):
    total_dist = sum(float(l.get("distance") or 0) for l in laps)
    half_dist = total_dist / 2.0
    accum = 0.0
    first_half, second_half = [], []
    for lap in laps:
        d = float(lap.get("distance") or 0)
        if accum + d / 2.0 <= half_dist:
            first_half.append(lap)
        else:
            second_half.append(lap)
        accum += d
    if not first_half or not second_half:
        mid = len(laps) // 2
        first_half, second_half = laps[:mid], laps[mid:]
    return first_half, second_half


def calculate_aerobic_decoupling(laps):
    """計算前半程 vs 後半程之有氧解耦率 (Decoupling %)"""
    if not laps or len(laps) < 2:
        return None

    total_dist = sum(lap.get("distance", 0) for lap in laps)
    total_dur = sum(lap.get("duration", 0) for lap in laps)
    if total_dist < 3000 and total_dur < 900:
        return None

    first_half_laps, second_half_laps = _split_laps_by_distance(laps)

    def get_half_ef(half_laps, use_power):
        total_d = sum(l.get("distance", 0) for l in half_laps)
        total_t = sum(l.get("duration", 0) for l in half_laps)
        if total_t <= 0 or total_d <= 0:
            return None, 0, 0, False, 0

        avg_speed = total_d / total_t
        total_hr_dur = sum(l.get("averageHR", 0) * l.get("duration", 0) for l in half_laps if l.get("averageHR"))
        hr_dur_weight = sum(l.get("duration", 0) for l in half_laps if l.get("averageHR"))
        avg_hr = (total_hr_dur / hr_dur_weight) if hr_dur_weight > 0 else 0

        if use_power:
            p_dur = sum(l.get("avgPower", 0) * l.get("duration", 0) for l in half_laps if l.get("avgPower"))
            p_weight = sum(l.get("duration", 0) for l in half_laps if l.get("avgPower"))
            avg_p = (p_dur / p_weight) if p_weight > 0 else 0
            ef = avg_p / avg_hr if avg_hr > 0 else 0
            return ef, avg_p, avg_hr, True, avg_speed
        speed_mpm = avg_speed * 60.0
        ef = speed_mpm / avg_hr if avg_hr > 0 else 0
        return ef, avg_speed, avg_hr, False, avg_speed

    both_have_power = (
        any((l.get("avgPower") or 0) > 0 for l in first_half_laps)
        and any((l.get("avgPower") or 0) > 0 for l in second_half_laps)
    )
    ef1, val1, hr1, is_pwr, spd1 = get_half_ef(first_half_laps, both_have_power)
    ef2, val2, hr2, _, spd2 = get_half_ef(second_half_laps, both_have_power)

    if not ef1 or not ef2 or ef1 <= 0:
        return None

    decoupling_pct = ((ef1 - ef2) / ef1) * 100.0

    qualifying_speeds = [
        l.get("distance", 0) / l.get("duration", 1)
        for l in laps
        if (l.get("distance", 0) or 0) >= 200 and (l.get("duration", 0) or 0) >= 30
    ]
    is_steady_state = True
    if len(qualifying_speeds) >= 3:
        mean_spd = sum(qualifying_speeds) / len(qualifying_speeds)
        if mean_spd > 0:
            variance = sum((s - mean_spd) ** 2 for s in qualifying_speeds) / len(qualifying_speeds)
            cv = math.sqrt(variance) / mean_spd
            if cv > 0.15:
                is_steady_state = False

    if decoupling_pct < 3.0:
        status_desc = "極度穩定 (Elite Aerobic Base, 幾無心率漂移)"
        status_zone = "excellent"
    elif decoupling_pct <= 5.0:
        status_desc = "最佳適應 (Well-Trained, 心率配速穩定平衡)"
        status_zone = "optimal"
    elif decoupling_pct <= 8.0:
        status_desc = "輕度漂移 (Moderate Drift, 需留意補水散熱)"
        status_zone = "warning"
    else:
        status_desc = "顯著解耦 (High Drift, 體能超載或嚴重脫水)"
        status_zone = "danger"

    if not is_steady_state:
        status_desc += " [非穩態/間歇課表僅供參考]"

    return {
        "decoupling_pct": round(decoupling_pct, 1),
        "ef1": round(ef1, 2),
        "ef2": round(ef2, 2),
        "hr1": int(round(hr1)),
        "hr2": int(round(hr2)),
        "val1": round(val1, 1),
        "val2": round(val2, 1),
        "speed1": round(spd1, 3),
        "speed2": round(spd2, 3),
        "is_power": is_pwr,
        "is_steady_state": is_steady_state,
        "split_lap_x": len(first_half_laps) + 0.5,
        "status_desc": status_desc,
        "status_zone": status_zone,
    }


def calculate_form_fatigue(laps):
    """從分圈資料比較前半程 vs 後半程之跑姿退化（觸地時間 GCT、左右腳平衡、步頻）"""
    if not laps or len(laps) < 4:
        return None
    total_dist = sum(float(l.get("distance") or 0) for l in laps)
    total_dur = sum(float(l.get("duration") or 0) for l in laps)
    if total_dist < 3000 and total_dur < 900:
        return None

    first_half, second_half = _split_laps_by_distance(laps)

    def _weighted_avg(half_laps, key):
        num = 0.0
        den = 0.0
        for l in half_laps:
            v = l.get(key)
            w = float(l.get("duration") or 0)
            if v is not None and v > 0 and w > 0:
                num += float(v) * w
                den += w
        return (num / den) if den > 0 else None

    gct1, gct2 = _weighted_avg(first_half, "groundContactTime"), _weighted_avg(second_half, "groundContactTime")
    bal1, bal2 = _weighted_avg(first_half, "stanceTimeBalance"), _weighted_avg(second_half, "stanceTimeBalance")
    cad1, cad2 = _weighted_avg(first_half, "averageRunCadence"), _weighted_avg(second_half, "averageRunCadence")

    if gct1 is None and bal1 is None and cad1 is None:
        return None

    res = {}
    if gct1 is not None and gct2 is not None:
        g1, g2 = int(round(gct1)), int(round(gct2))
        res["gct1"] = g1
        res["gct2"] = g2
        res["gct_delta"] = g2 - g1
    if bal1 is not None and bal2 is not None:
        b1, b2 = round(bal1, 1), round(bal2, 1)
        res["bal1"] = b1
        res["bal2"] = b2
        res["bal_delta"] = round(b2 - b1, 1)
    if cad1 is not None and cad2 is not None:
        c1, c2 = int(round(cad1)), int(round(cad2))
        res["cad1"] = c1
        res["cad2"] = c2
        res["cad_delta"] = c2 - c1
    return res if res else None


def calculate_ep_eph(activity, detail=None):
    """僅針對越野跑或具顯著爬升跑步活動計算 EP (Effort Point) 與 EPH（平路回傳 None 避免噪訊）"""
    if not isinstance(activity, dict):
        return None
    type_key = str((activity.get("activityType") or {}).get("typeKey") or "").lower()
    if "run" not in type_key or "treadmill" in type_key:
        return None

    dist_km = float(activity.get("distance") or 0) / 1000.0
    if dist_km <= 0:
        return None

    s_dto = (detail or {}).get("summaryDTO") or {} if isinstance(detail, dict) else {}
    gain_val = s_dto.get("elevationGain") if s_dto.get("elevationGain") is not None else activity.get("elevationGain")
    gain_m = max(0.0, float(gain_val or 0))

    is_trail = "trail" in type_key
    is_hilly = gain_m >= 200.0 or (dist_km >= 5.0 and (gain_m / dist_km) >= 10.0)
    if not (is_trail or is_hilly):
        return None

    dur_sec = float(activity.get("duration") or 0)
    moving_sec = float(activity.get("movingDuration") or 0)
    elapsed_sec = float(s_dto.get("elapsedDuration") or activity.get("elapsedDuration") or dur_sec)
    total_sec = elapsed_sec if elapsed_sec > 0 else dur_sec
    if total_sec <= 0 and moving_sec <= 0:
        return None

    ep = round(dist_km + gain_m / 100.0, 1)
    eph_total = round(ep / (total_sec / 3600.0), 1) if total_sec > 0 else None
    eph_moving = round(ep / (moving_sec / 3600.0), 1) if moving_sec > 0 else None
    return {
        "ep": ep,
        "eph_total": eph_total,
        "eph_moving": eph_moving,
        "is_trail": is_trail,
    }


def calculate_eph_baseline(activities, days=28, reference_now=None):
    """統計近 N 日內符合越野/顯著爬升條件之跑步平均 EPH 基準（僅供 AI 評估參考）"""
    if not activities:
        return None
    ref_date = (reference_now or _resolve_now()).date()
    cutoff = ref_date - datetime.timedelta(days=days)

    entries = []
    for act in activities:
        t_str = str(act.get("startTimeLocal") or "")[:10]
        if not t_str:
            continue
        try:
            d = datetime.date.fromisoformat(t_str)
        except ValueError:
            continue
        if d < cutoff or d >= ref_date:
            continue
        res = calculate_ep_eph(act)
        if res and res.get("eph_total") is not None:
            entries.append(res)

    if not entries:
        return None
    ephs = [e["eph_total"] for e in entries]
    eps = [e["ep"] for e in entries]
    return {
        "count": len(entries),
        "avg_eph": round(sum(ephs) / len(ephs), 1),
        "min_eph": round(min(ephs), 1),
        "max_eph": round(max(ephs), 1),
        "max_ep": round(max(eps), 1),
    }


def evaluate_recovery_alerts(acwr_data, recovery_metrics, recent_metrics=None, today_date_str=None):
    """偵測即時高負荷／血氧／低電量與 D1 連續多日 HRV 偏低警訊，僅命中時回傳條列文字"""
    alerts = []
    if isinstance(acwr_data, dict):
        acwr_val = acwr_data.get("acwr")
        if acwr_val is not None and float(acwr_val) >= 1.35:
            alerts.append(f"ACWR 達 {float(acwr_val):.2f}（高負荷警戒，建議減量 20% 或改輕鬆跑）")

    rec = recovery_metrics if isinstance(recovery_metrics, dict) else {}
    spo2_avg = rec.get("spo2_avg")
    spo2_min = rec.get("spo2_min")
    if (spo2_avg is not None and float(spo2_avg) < 93) or (spo2_min is not None and float(spo2_min) < 90):
        parts = []
        if spo2_avg is not None:
            parts.append(f"均 {float(spo2_avg):.0f}%")
        if spo2_min is not None:
            parts.append(f"最低 {int(spo2_min)}%")
        alerts.append(f"夜間血氧偏低（{' / '.join(parts)}），留意睡眠品質與補水")

    bb_wake = rec.get("body_battery_wake")
    if bb_wake is not None and int(bb_wake) < 35:
        alerts.append(f"起床身體電量僅 {int(bb_wake)}%（未充分回充，宜降強度）")

    low_base = rec.get("hrv_baseline_low")
    today_low = False
    if rec:
        st = str(rec.get("hrv_status") or "").upper()
        hrv_val = rec.get("hrv_last_night")
        today_low = st in ("LOW", "POOR") or (low_base is not None and hrv_val is not None and float(hrv_val) < float(low_base))

    hrv_streak = 1 if today_low else 0
    if today_low and isinstance(recent_metrics, list) and recent_metrics:
        sorted_hist = sorted(
            [r for r in recent_metrics if isinstance(r, dict) and r.get("date")],
            key=lambda x: str(x["date"]),
            reverse=True,
        )
        for row in sorted_hist:
            if today_date_str and str(row.get("date"))[:10] == str(today_date_str)[:10]:
                continue
            rst = str(row.get("hrv_status") or "").upper()
            rhrv = row.get("hrv")
            is_low = rst in ("LOW", "POOR") or (low_base is not None and rhrv is not None and float(rhrv) < float(low_base))
            if is_low:
                hrv_streak += 1
            else:
                break

    if hrv_streak >= 3:
        alerts.append(f"HRV 已連續 {hrv_streak} 日偏低，自律神經呈現累積疲勞訊號")

    return alerts


def calculate_weekly_digest(activities, recent_metrics=None, reference_now=None):
    """統計上週 (D-7~D-1) 與前週 (D-14~D-8) 跑量增減幅、爬升與恢復均值（供每週一週報）"""
    now = reference_now or _resolve_now()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    cut_7 = today_start - datetime.timedelta(days=7)
    cut_14 = today_start - datetime.timedelta(days=14)

    def _empty_bucket():
        return {"run_m": 0.0, "run_cnt": 0, "cross_cnt": 0, "dur_s": 0.0, "gain_m": 0.0, "load": 0.0}

    cur = _empty_bucket()
    prev = _empty_bucket()
    seen_ids = set()

    for a in activities or []:
        if not isinstance(a, dict):
            continue
        act_id = a.get("activityId")
        if act_id is not None:
            if act_id in seen_ids:
                continue
            seen_ids.add(act_id)
        t_str = str(a.get("startTimeLocal") or "").replace("T", " ")[:19]
        if not t_str:
            continue
        try:
            act_dt = datetime.datetime.strptime(t_str, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if act_dt >= today_start or act_dt < cut_14:
            continue

        bucket = cur if act_dt >= cut_7 else prev
        tk = str((a.get("activityType") or {}).get("typeKey") or "").lower()
        s_dto = a.get("summaryDTO") or {}
        dur = float(a.get("duration") or 0)
        dist = float(a.get("distance") or 0)
        gain = float(s_dto.get("elevationGain") if s_dto.get("elevationGain") is not None else (a.get("elevationGain") or 0))
        load = float(s_dto.get("activityTrainingLoad") or a.get("activityTrainingLoad") or 0)

        bucket["dur_s"] += dur
        bucket["load"] += load
        if _is_running_type(tk):
            bucket["run_cnt"] += 1
            bucket["run_m"] += dist
            bucket["gain_m"] += max(0.0, gain)
        else:
            bucket["cross_cnt"] += 1

    if cur["run_cnt"] == 0 and cur["cross_cnt"] == 0 and prev["run_cnt"] == 0:
        return None

    cur_km = round(cur["run_m"] / 1000.0, 2)
    prev_km = round(prev["run_m"] / 1000.0, 2)
    wow_pct = round(((cur_km - prev_km) / prev_km) * 100.0, 1) if prev_km > 0 else None
    start_date = cut_7.date().isoformat()
    end_date = (today_start - datetime.timedelta(days=1)).date().isoformat()

    def _avg_metric(key, digits=0):
        vals = []
        for r in (recent_metrics or []):
            if not isinstance(r, dict) or r.get(key) is None:
                continue
            r_date = str(r.get("date") or "")[:10]
            if r_date and not (start_date <= r_date <= end_date):
                continue
            vals.append(float(r[key]))
        return round(sum(vals) / len(vals), digits) if vals else None

    return {
        "start_date": start_date,
        "end_date": end_date,
        "run_km": cur_km,
        "prev_run_km": prev_km,
        "wow_pct": wow_pct,
        "run_count": cur["run_cnt"],
        "cross_count": cur["cross_cnt"],
        "total_duration_str": format_duration(cur["dur_s"]),
        "elev_gain_m": int(round(cur["gain_m"])),
        "total_load": int(round(cur["load"])),
        "avg_hrv": _avg_metric("hrv", 0),
        "avg_rhr": _avg_metric("rhr", 0),
        "avg_sleep_score": _avg_metric("sleep_score", 0),
        "avg_bb_wake": _avg_metric("body_battery_wake", 0),
    }
