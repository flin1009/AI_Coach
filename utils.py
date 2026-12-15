import re
import datetime
import math
from config import TZ_OFFSET_HOURS


def get_local_now():
    """取得設定時區 (預設 UTC+8 台灣時間) 的目前本地時間 (naive datetime，與 Garmin startTimeLocal 對齊)"""
    local_tz = datetime.timezone(datetime.timedelta(hours=TZ_OFFSET_HOURS))
    return datetime.datetime.now(local_tz).replace(tzinfo=None)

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
    else:
        h = total_sec // 3600
        m = (total_sec % 3600) // 60
        s = total_sec % 60
        return f"{h}:{m:02d}:{s:02d}"

def format_hr_zones(hr_zones_raw):
    """解析並格式化心率區間分佈 (Zone 1 ~ Zone 5)"""
    if not hr_zones_raw:
        return None
    items = hr_zones_raw if isinstance(hr_zones_raw, list) else hr_zones_raw.get("values", [])
    if not items:
        return None
    total_secs = sum(z.get("secsInZone", z.get("timeInZone", 0)) for z in items)
    if total_secs <= 0:
        return None
    parts = []
    for z in items:
        z_num = z.get("zoneNumber", z.get("zone"))
        secs = z.get("secsInZone", z.get("timeInZone", 0))
        if z_num is not None and secs > 0:
            pct = (secs / total_secs) * 100
            m = int(secs // 60)
            parts.append(f"Z{z_num}: {m}m({pct:.0f}%)")
    return " | ".join(parts) if parts else None

def clean_ai_text(text):
    """清理 AI 回覆中的 LaTeX 語法與外露的 Markdown 標記，確保 Telegram 純文字版面整潔"""
    if not text:
        return text
    text = re.sub(r'\$?\\rightarrow\$?', '→', text)
    text = re.sub(r'\$?\\to\$?', '→', text)
    text = re.sub(r'\$?\\leftarrow\$?', '←', text)
    text = re.sub(r'\$?\\sim\$?', '~', text)
    # 清理 Telegram 純文字模式下會外露的 Markdown 語法（保留單星號數學式與底線識別符）
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'(?m)^(\s*)\*\s+', r'\1• ', text)
    text = re.sub(r'(?m)^#{1,6}\s+', '', text)
    return text

def _is_running_type(type_key):
    """判斷活動類型是否為跑步（涵蓋戶外路跑、越野、跑步機與虛擬跑）"""
    tk = (type_key or "").lower()
    return "running" in tk or "treadmill" in tk or tk == "virtual_run" or tk.endswith("_run")


def format_activity_summary(a):
    """將一筆活動格式化為簡潔的一行摘要 (適用於歷史訓練脈絡清單)"""
    start_time = a.get("startTimeLocal", "")
    date_str = start_time[5:16] if len(start_time) >= 16 else start_time
    
    type_key = a.get("activityType", {}).get("typeKey", "workout").lower()
    if _is_running_type(type_key):
        type_name = "跑步"
    elif "cycling" in type_key or "bike" in type_key:
        type_name = "自行車"
    elif "swimming" in type_key or "pool" in type_key:
        type_name = "游泳"
    elif "strength" in type_key or "fitness" in type_key:
        type_name = "肌力/重訓"
    elif "walking" in type_key or "hiking" in type_key:
        type_name = "健行/步行"
    else:
        type_name = type_key

    s_dto = a.get("summaryDTO", {})
    dist = a.get("distance", 0) or 0
    duration = a.get("duration", 0) or 0
    avg_speed = a.get("averageSpeed", 0) or 0
    avg_hr = a.get("averageHR", 0)
    load = s_dto.get("activityTrainingLoad") or a.get("activityTrainingLoad")
    cals = a.get("calories", 0)

    parts = [f"{date_str}: {type_name} ({type_key})"]
    if dist > 0:
        parts.append(f"{dist/1000:.2f}km")
    if _is_running_type(type_key) and avg_speed > 0:
        parts.append(f"配速 {format_pace(avg_speed)}")
    elif duration > 0:
        parts.append(f"時間 {format_duration(duration)}")
    
    if avg_hr:
        parts.append(f"心率 {int(avg_hr)}bpm")
    if load:
        parts.append(f"負荷 {int(load)}")
    elif cals:
        parts.append(f"卡路里 {int(cals)}kcal")

    return " | ".join(parts)
 
def _format_lap_distance(dist_meters):
    """格式化單圈距離（>=1km 顯示 km，不足 1km 顯示公尺）"""
    dist_m = float(dist_meters or 0)
    if dist_m >= 1000:
        return f"{dist_m / 1000.0:.2f}km"
    return f"{int(round(dist_m))}m"


def _format_5km_segments(laps, include_eph=False):
    """將超過 20 圈的長距離活動彙整為每 5km 區段摘要，避免全馬/百K超馬撐爆 Telegram 訊息"""
    segments = []
    cur_laps = []
    cur_dist = 0.0
    seg_start_km = 0.0

    for lap in laps:
        d = float(lap.get("distance") or 0)
        cur_laps.append(lap)
        cur_dist += d
        if cur_dist >= 5000.0:
            segments.append((seg_start_km, cur_dist, cur_laps))
            seg_start_km += cur_dist / 1000.0
            cur_laps = []
            cur_dist = 0.0
    if cur_laps:
        segments.append((seg_start_km, cur_dist, cur_laps))

    lines = [f"[分圈區段摘要 (每5km彙整，共 {len(laps)} 圈)]"]
    for start_km, seg_dist, seg_laps in segments:
        seg_dur = sum(float(l.get("duration") or 0) for l in seg_laps)
        avg_spd = (seg_dist / seg_dur) if seg_dur > 0 else 0.0
        hr_num = sum(float(l.get("averageHR") or 0) * float(l.get("duration") or 0) for l in seg_laps if l.get("averageHR"))
        hr_den = sum(float(l.get("duration") or 0) for l in seg_laps if l.get("averageHR"))
        avg_hr = int(round(hr_num / hr_den)) if hr_den > 0 else 0
        cad_num = sum(float(l.get("averageRunCadence") or 0) * float(l.get("duration") or 0) for l in seg_laps if l.get("averageRunCadence"))
        cad_den = sum(float(l.get("duration") or 0) for l in seg_laps if l.get("averageRunCadence"))
        avg_cad = int(round(cad_num / cad_den)) if cad_den > 0 else 0
        elev_raw = sum(float(l.get("elevationGain") or 0) for l in seg_laps)
        elev_gain = int(round(elev_raw))
        end_km = start_km + seg_dist / 1000.0
        eph_suffix = ""
        if include_eph and seg_dur > 0:
            seg_ep = (seg_dist / 1000.0) + (elev_raw / 100.0)
            seg_eph = seg_ep / (seg_dur / 3600.0)
            eph_suffix = f" | {seg_eph:.1f} EPH"
        lines.append(
            f"  - {start_km:.1f}~{end_km:.1f}km: {_format_lap_distance(seg_dist)} | {format_pace(avg_spd)} | {avg_hr}bpm | +{elev_gain}m | {avg_cad}spm | {format_duration(seg_dur)}{eph_suffix}"
        )
    return "\n".join(lines)


def format_laps_table(laps, group_5km_above=20, include_eph=False):
    """格式化分圈細節清單（<=20 圈逐圈條列；>20 圈改為每 5km 區段彙整）"""
    if not laps:
        return ""
    if group_5km_above and len(laps) > group_5km_above:
        return _format_5km_segments(laps, include_eph=include_eph)

    lines = ["[分圈細節 (距離 | 配速 | 心率 | 海拔上升 | 步頻 | 總時間)]"]
    for lap in laps:
        l_idx = lap.get("lapIndex", 0)
        l_dist = _format_lap_distance(lap.get("distance", 0))
        l_pace = format_pace(lap.get("averageSpeed", 0))
        l_hr = int(lap.get("averageHR", 0))
        l_elev = int(lap.get("elevationGain", 0))
        l_cad = int(lap.get("averageRunCadence", 0))
        l_time = format_duration(lap.get("duration", 0))
        lines.append(f"  - L{l_idx+1:02d}: {l_dist} | {l_pace} | {l_hr}bpm | {l_elev}m | {l_cad}spm | {l_time}")
    return "\n".join(lines)

def check_activity_recency(start_time_str, max_hours=26):
    """檢查最新活動是否在指定小時內 (預設 26 小時，適用於每日固定清晨排程判讀前晚訓練)，並回傳 (is_recent, diff_hours)"""
    if not start_time_str:
        return False, 999.0
    try:
        clean_time = start_time_str.replace("T", " ")[:19]
        act_dt = datetime.datetime.strptime(clean_time, "%Y-%m-%d %H:%M:%S")
        now = get_local_now()
        diff_hours = (now - act_dt).total_seconds() / 3600.0
        return diff_hours <= max_hours, diff_hours
    except Exception:
        return True, 0.0


def select_yesterday_activity(activities, reference_now=None):
    """鎖定「昨日 (UTC+8 日曆日)」的運動活動，確保每日排程報表穩定分析前一天數據。
    - 會自動忽略「今日 (00:00 之後)」尚未輪到明日分析的活動，避免 GitHub Actions 排程延遲時誤抓今日晨跑或重複分析。
    回傳 (primary_act, other_yesterday_acts, history_up_to_yesterday, diff_hours_since_latest)：
    - primary_act: 昨日主要活動 (優先選取距離最長的跑步課表，若無跑步則選耗時最長者)；若昨日無活動則為 None。
    - other_yesterday_acts: 昨日其他同日活動 (例如收操步行、肌力訓練)。
    - history_up_to_yesterday: 截至昨日的歷史活動清單 (不含今日活動)。
    - diff_hours_since_latest: 最近一筆歷史活動距今小時數。
    """
    if not activities:
        return None, [], [], 999.0

    local_now = reference_now or get_local_now()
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
            # 略過今日 (尚未輪到明日報表分析)
            continue

        diff_hours = (local_now - act_dt).total_seconds() / 3600.0
        history_up_to_yesterday.append((act, diff_hours))
        if act_date == yesterday_date:
            yesterday_items.append((act, diff_hours))

    # 依時間由新到舊排序 (diff_hours 由小到大)，確保對 API 回傳順序無依賴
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
        "total_activities": len(activities)
    }

def _iter_historical_window(activities, reference_now=None):
    """走訪截至昨日 (D-1 23:59:59) 之活動，回傳 (act, in_7d, in_28d)（依 activityId 去重）"""
    now = reference_now or get_local_now()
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
    """計算 ACWR (急性與慢性負荷比, Acute:Chronic Workload Ratio)
    - 嚴格以設定時區「截至昨日為止」的完整日曆天計算：
      - Acute Load (急性負荷): 過去 7 個完整日曆天 (D-7 ~ D-1) 的累積訓練負荷
      - Chronic Load (慢性負荷): 過去 28 個完整日曆天 (D-28 ~ D-1, 4 週) 的週平均負荷
    - 比值評估：
      < 0.8: 低負荷 / 減量恢復期 (Under-training)
      0.8 ~ 1.3: 最佳適應甜點區 (Sweet Spot, 受傷風險最低)
      1.31 ~ 1.49: 疲勞警戒期 (Caution)
      >= 1.50: 受傷高危險區 (Danger Zone)
    """
    if not activities:
        return {
            "acwr": 0.0,
            "acute_load": 0,
            "chronic_load": 0,
            "status_desc": "無運動數據",
            "status_zone": "none"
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
            
    # 28 天 (4 週) 之週平均負荷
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
        "status_zone": status_zone
    }

def _format_sleep_duration(seconds):
    """將睡眠秒數格式化為 Xh Ym"""
    if not seconds or seconds <= 0:
        return None
    total_mins = int(round(seconds / 60.0))
    hrs = total_mins // 60
    mins = total_mins % 60
    return f"{hrs}h {mins:02d}m" if hrs > 0 else f"{mins}m"


def format_hr_zone_profile(zone_profile):
    """格式化手錶跑步心率區間 (Z1~Z5) 與乳酸閾值 LTHR"""
    if not zone_profile or not zone_profile.get("zones"):
        return ""
    meta_parts = []
    if zone_profile.get("training_method"):
        meta_parts.append(str(zone_profile["training_method"]))
    if zone_profile.get("lthr"):
        meta_parts.append(f"LTHR {int(zone_profile['lthr'])}")
    if zone_profile.get("max_hr"):
        meta_parts.append(f"Max {int(zone_profile['max_hr'])} bpm")
    header_suffix = f" ({' | '.join(meta_parts)})" if meta_parts else ""

    zone_parts = []
    for z_num, low, high in zone_profile["zones"]:
        if high is not None:
            zone_parts.append(f"Z{z_num}: {low}~{high}")
        else:
            zone_parts.append(f"Z{z_num}: {low}+")
    return f"💓 【手錶跑步心率區間{header_suffix}】\n  - {' | '.join(zone_parts)} bpm"


def format_recovery_metrics(recovery, compact=False):
    """將生理恢復數據格式化為文字（compact=True 為手機精簡版：僅保留高信號指標與異常血氧警示）"""
    if not recovery:
        return ""
    lines = ["🩺 【身體準備度 (恢復與睡眠)】" if compact else "🩺 【今日自律神經與生理恢復狀態】"]
    parts_1 = []
    if recovery.get("resting_hr"):
        if compact and recovery.get("resting_hr_7d_avg"):
            rhr_str = f"RHR {recovery['resting_hr']} (7d {recovery['resting_hr_7d_avg']})"
        elif compact:
            rhr_str = f"RHR {recovery['resting_hr']}bpm"
        else:
            rhr_str = f"靜止心率: {recovery['resting_hr']} bpm"
            if recovery.get("resting_hr_7d_avg"):
                rhr_str += f" (7日均值 {recovery['resting_hr_7d_avg']} bpm)"
        parts_1.append(rhr_str)

    bb_parts = []
    if recovery.get("body_battery_wake") is not None:
        bb_parts.append(f"起床 {recovery['body_battery_wake']}%")
    if not compact:
        if recovery.get("body_battery_sleep") is not None:
            bb_parts.append(f"睡眠充電 +{recovery['body_battery_sleep']}")
        elif recovery.get("body_battery_charged") is not None:
            bb_parts.append(f"充電 +{recovery['body_battery_charged']}")
    if recovery.get("body_battery") is not None:
        bb_parts.append(f"目前 {recovery['body_battery']}%" if bb_parts else f"{recovery['body_battery']}%")
    if bb_parts:
        label_bb = "電量" if compact else "身體電量:"
        parts_1.append(f"{label_bb} {' / '.join(bb_parts)}")

    if recovery.get("stress_avg") is not None:
        if compact:
            parts_1.append(f"壓力 {int(recovery['stress_avg'])}")
        else:
            st_str = f"壓力均值: {int(recovery['stress_avg'])}"
            st_sub = []
            if recovery.get("stress_rest_pct") is not None:
                st_sub.append(f"休息 {recovery['stress_rest_pct']:.0f}%")
            if recovery.get("stress_high_pct") is not None:
                st_sub.append(f"高壓 {recovery['stress_high_pct']:.0f}%")
            if st_sub:
                st_str += f" ({' | '.join(st_sub)})"
            parts_1.append(st_str)

    if parts_1:
        lines.append(f"  - {' | '.join(parts_1)}")

    parts_2 = []
    if recovery.get("hrv_last_night"):
        hrv_str = f"HRV {recovery['hrv_last_night']}ms" if compact else f"夜間 HRV: {recovery['hrv_last_night']} ms"
        extra = []
        if not compact and recovery.get("hrv_weekly_avg"):
            extra.append(f"7日均值 {recovery['hrv_weekly_avg']} ms")
        if recovery.get("hrv_baseline_low") and recovery.get("hrv_baseline_high"):
            prefix = "基準" if compact else "個人基準"
            extra.append(f"{prefix} {recovery['hrv_baseline_low']}~{recovery['hrv_baseline_high']}" + ("" if compact else " ms"))
        if not compact and recovery.get("hrv_5min_high"):
            extra.append(f"最高5m {recovery['hrv_5min_high']} ms")
        if recovery.get("hrv_status"):
            st_map = {"BALANCED": "均衡", "UNBALANCED": "失衡", "LOW": "偏低", "POOR": "不佳"}
            st_zh = st_map.get(recovery["hrv_status"], recovery["hrv_status"])
            extra.append(st_zh if compact else f"狀態: {st_zh}")
        if recovery.get("hrv_trend_desc"):
            extra.append(recovery["hrv_trend_desc"])
        if extra:
            hrv_str += f" ({' | '.join(extra)})"
        parts_2.append(hrv_str)

    if parts_2:
        lines.append(f"  - {' | '.join(parts_2)}")

    sleep_total = _format_sleep_duration(recovery.get("sleep_seconds"))
    if sleep_total or recovery.get("sleep_score") is not None:
        sleep_sub = []
        if recovery.get("sleep_score") is not None:
            sleep_sub.append(f"分數 {int(recovery['sleep_score'])}")
        deep_str = _format_sleep_duration(recovery.get("sleep_deep_seconds"))
        rem_str = _format_sleep_duration(recovery.get("sleep_rem_seconds"))
        if compact:
            stage_parts = []
            if deep_str:
                stage_parts.append(f"深睡 {deep_str}")
            if rem_str:
                stage_parts.append(f"REM {rem_str}")
            if stage_parts:
                sleep_sub.append(" + ".join(stage_parts))
        else:
            if deep_str:
                sleep_sub.append(f"深睡 {deep_str}")
            if rem_str:
                sleep_sub.append(f"REM {rem_str}")
            if recovery.get("sleep_avg_hr") is not None:
                sleep_sub.append(f"睡眠心率 {int(round(recovery['sleep_avg_hr']))}bpm")
            if recovery.get("sleep_stress") is not None:
                sleep_sub.append(f"睡眠壓力 {int(round(recovery['sleep_stress']))}")
            if recovery.get("sleep_respiration") is not None:
                sleep_sub.append(f"呼吸 {recovery['sleep_respiration']:.0f}/m")
            if recovery.get("sleep_feedback"):
                sleep_sub.append(f"評價 {recovery['sleep_feedback']}")
        sleep_main = f"睡眠 {sleep_total}" if (compact and sleep_total) else (f"昨夜睡眠: {sleep_total}" if sleep_total else "昨夜睡眠")
        if sleep_sub:
            sleep_main += f" ({' | '.join(sleep_sub)})"
        lines.append(f"  - {sleep_main}")

    spo2_avg = recovery.get("spo2_avg")
    spo2_min = recovery.get("spo2_min")
    if compact:
        # 手機端僅在血氧偏低時顯示異常警示，平時正常值不佔版面
        if (spo2_avg is not None and spo2_avg < 93) or (spo2_min is not None and spo2_min < 90):
            parts_warn = []
            if spo2_avg is not None:
                parts_warn.append(f"均 {spo2_avg:.0f}%")
            if spo2_min is not None:
                parts_warn.append(f"最低 {int(spo2_min)}%")
            lines.append(f"  - ⚠️ 血氧偏低警示: {' | '.join(parts_warn)}")
    else:
        parts_3 = []
        if spo2_avg is not None:
            spo2_str = f"血氧 SpO2: 均 {spo2_avg:.0f}%"
            if spo2_min is not None:
                spo2_str += f" (最低 {int(spo2_min)}%)"
            parts_3.append(spo2_str)
        if recovery.get("daily_steps") is not None:
            act_str = f"日常步數: {int(recovery['daily_steps']):,}"
            sub = []
            if recovery.get("active_minutes") is not None:
                sub.append(f"活動 {recovery['active_minutes']}m")
            if recovery.get("sedentary_minutes") is not None:
                sub.append(f"久坐 {recovery['sedentary_minutes']}m")
            if sub:
                act_str += f" ({' | '.join(sub)})"
            parts_3.append(act_str)
        if parts_3:
            lines.append(f"  - {' | '.join(parts_3)}")

    return "\n".join(lines) if len(lines) > 1 else ""


def format_vo2max_trend(vo2_data):
    """格式化近 28 天精確 VO2 Max 趨勢"""
    if not vo2_data or vo2_data.get("latest") is None:
        return ""
    latest = vo2_data["latest"]
    ldate = vo2_data.get("latest_date", "")
    delta = vo2_data.get("delta", 0.0)
    count = vo2_data.get("count", 1)
    if count >= 2:
        return (
            f"🫁 【VO2 Max 跑力趨勢 (近28日, {count} 次量測)】\n"
            f"  - 最新精確值: {latest:.1f} ({ldate}) | 28日變化: {delta:+.1f} (起點 {vo2_data['first']:.1f})"
        )
    return f"🫁 【VO2 Max 跑力】\n  - 最新精確值: {latest:.1f} ({ldate})"

# --- 丹尼爾博士 VDOT 跑力與靶心配速系統 (Jack Daniels' Running Formula) ---

def parse_marathon_pb(pb_str):
    """解析馬拉松成績字串 (支援 H:MM 與 H:MM:SS) 為總分鐘數"""
    if not pb_str:
        return 225.0
    try:
        parts = [int(p) for p in pb_str.strip().split(":")]
        if len(parts) == 2:
            return parts[0] * 60.0 + parts[1]
        elif len(parts) == 3:
            return parts[0] * 60.0 + parts[1] + parts[2] / 60.0
    except Exception:
        pass
    return 225.0

def calculate_vdot(distance_m, time_minutes):
    """依據 Daniels & Gilbert (1979) 攝氧量阻力公式計算 VDOT 跑力值"""
    if time_minutes <= 0 or distance_m <= 0:
        return 40.0
    v = distance_m / time_minutes  # m/min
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
    v = (-b + math.sqrt(discriminant)) / (2 * a)  # m/min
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
        "e_pace_fast": vdot_to_pace(vdot, 0.74),  # 有氧輕鬆跑上限 (~74% VDOT)
        "e_pace_slow": vdot_to_pace(vdot, 0.65),  # 有氧輕鬆跑下限 (~65% VDOT)
        "m_pace": vdot_to_pace(vdot, 0.80),       # 馬拉松配速 (~80% VDOT)
        "t_pace": vdot_to_pace(vdot, 0.88),       # 乳酸閾值/節奏 (~88% VDOT)
        "i_pace": vdot_to_pace(vdot, 0.98),       # 最大攝氧量間歇 (~98% VDOT)
        "r_pace": vdot_to_pace(vdot, 1.08),       # 重複衝刺/神經速度 (~108% VDOT)
    }

def format_vdot_paces(vdot_data):
    """格式化 VDOT 靶心配速為精簡單行摘要"""
    if not vdot_data:
        return ""
    return (
        f"🎯 【VDOT {vdot_data['vdot']} 靶心配速】"
        f"E {vdot_data['e_pace_fast']}~{vdot_data['e_pace_slow']} | "
        f"M {vdot_data['m_pace']} | "
        f"T {vdot_data['t_pace']} | "
        f"I {vdot_data['i_pace']} | "
        f"R {vdot_data['r_pace']}"
    )

# --- 前後半程有氧解耦率 (Aerobic Decoupling / Decoupling %) ---

def calculate_aerobic_decoupling(laps):
    """計算前半程 vs 後半程之有氧解耦率 (Decoupling %)
    - 採用 Joe Friel 效率因子 EF (Efficiency Factor) 公式：
      有功率時: EF = 平均功率 (W) / 平均心率 (bpm)
      無功率時: EF = 配速速度 (m/min) / 平均心率 (bpm)
    - Decoupling % = ((EF_前半 - EF_後半) / EF_前半) * 100%
    - 評級標準：
      < 3.0%: 極度穩定 (Elite Aerobic Base, 幾無心率漂移)
      3.0% ~ 5.0%: 最佳適應 (Well-Trained, 心率配速穩定平衡)
      5.1% ~ 8.0%: 輕度漂移 (Moderate Drift, 需留意補水散熱)
      > 8.0%: 顯著解耦 (High Drift, 體能超載或嚴重脫水)
    """
    if not laps or len(laps) < 2:
        return None

    total_dist = sum(lap.get("distance", 0) for lap in laps)
    total_dur = sum(lap.get("duration", 0) for lap in laps)

    # 至少 3 公里且總耗時大於 15 分鐘，數據方具統計學診斷意義
    if total_dist < 3000 and total_dur < 900:
        return None

    half_dist = total_dist / 2.0
    accum_dist = 0.0

    first_half_laps = []
    second_half_laps = []

    for lap in laps:
        d = lap.get("distance", 0)
        if accum_dist + d / 2.0 <= half_dist:
            first_half_laps.append(lap)
        else:
            second_half_laps.append(lap)
        accum_dist += d

    if not first_half_laps or not second_half_laps:
        mid = len(laps) // 2
        first_half_laps = laps[:mid]
        second_half_laps = laps[mid:]

    def get_half_ef(half_laps, use_power):
        total_d = sum(l.get("distance", 0) for l in half_laps)
        total_t = sum(l.get("duration", 0) for l in half_laps)
        if total_t <= 0 or total_d <= 0:
            return None, 0, 0, False, 0

        avg_speed = total_d / total_t  # m/s
        total_hr_dur = sum(l.get("averageHR", 0) * l.get("duration", 0) for l in half_laps if l.get("averageHR"))
        hr_dur_weight = sum(l.get("duration", 0) for l in half_laps if l.get("averageHR"))
        avg_hr = (total_hr_dur / hr_dur_weight) if hr_dur_weight > 0 else 0

        if use_power:
            p_dur = sum(l.get("avgPower", 0) * l.get("duration", 0) for l in half_laps if l.get("avgPower"))
            p_weight = sum(l.get("duration", 0) for l in half_laps if l.get("avgPower"))
            avg_p = (p_dur / p_weight) if p_weight > 0 else 0
            ef = avg_p / avg_hr if avg_hr > 0 else 0
            return ef, avg_p, avg_hr, True, avg_speed
        else:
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

    # 檢驗是否為穩態課表 (排除間歇/法特萊克等配速變異度極大的課表誤判)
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
        "status_zone": status_zone
    }

def format_aerobic_decoupling(decoupling_data):
    """將有氧解耦率與前後半程配速分配格式化為易讀報告文字"""
    if not decoupling_data:
        return ""
    d_pct = decoupling_data["decoupling_pct"]
    sign = "+" if d_pct > 0 else ""
    lines = ["💓 【有氧解耦率 (Aerobic Decoupling / 前後半程心率漂移)】"]

    spd1 = decoupling_data.get("speed1") or (0 if decoupling_data.get("is_power") else decoupling_data.get("val1"))
    spd2 = decoupling_data.get("speed2") or (0 if decoupling_data.get("is_power") else decoupling_data.get("val2"))
    if spd1 and spd1 > 0 and spd2 and spd2 > 0:
        sec1 = int(round(1000.0 / spd1))
        sec2 = int(round(1000.0 / spd2))
        p1 = f"{sec1 // 60}:{sec1 % 60:02d}"
        p2 = f"{sec2 // 60}:{sec2 % 60:02d}"
        diff_sec = sec2 - sec1
        if diff_sec < 0:
            split_desc = f"負分段快 {abs(diff_sec)} 秒/km (Negative Split)"
        elif diff_sec > 0:
            split_desc = f"後半程掉速 +{diff_sec} 秒/km (Positive Split)"
        else:
            split_desc = "前後半程配速一致 (Even Split)"
        lines.append(f"  - 前半程 vs 後半程配速: {p1} → {p2} ({split_desc})")

    lines.append(f"  - 前半程 vs 後半程心率: {decoupling_data['hr1']} bpm → {decoupling_data['hr2']} bpm")
    lines.append(f"  - 解耦漂移率: {sign}{d_pct}% ({decoupling_data['status_desc']})")
    return "\n".join(lines)


def format_interval_splits(split_summaries):
    """將 Garmin activity detail 的 splitSummaries 格式化為間歇/結構分段摘要（忽略 RWD_* 跑走偵測雜訊）"""
    if not isinstance(split_summaries, list) or not split_summaries:
        return ""
    type_labels = {
        "INTERVAL_ACTIVE": "主課表/Active",
        "INTERVAL_REST": "休息/Rest",
        "INTERVAL_RECOVERY": "恢復/Recovery",
        "INTERVAL_WARMUP": "暖身/Warmup",
        "INTERVAL_COOLDOWN": "緩和/Cooldown",
    }
    meaningful = [
        s for s in split_summaries
        if isinstance(s, dict)
        and str(s.get("splitType") or "").upper() in type_labels
        and (s.get("distance") or s.get("duration"))
    ]
    if len(meaningful) <= 1 and not any(int(s.get("noOfSplits") or 1) > 1 for s in meaningful):
        return ""

    lines = ["⚡ 【結構分段摘要 (Garmin Split Summaries)】"]
    for s in meaningful:
        stype = str(s.get("splitType") or "SPLIT").upper()
        label = type_labels.get(stype, stype)
        cnt = int(s.get("noOfSplits") or 1)
        dist_km = float(s.get("distance") or 0) / 1000.0
        spd = float(s.get("averageSpeed") or 0)
        hr = s.get("averageHR")
        pwr = s.get("averagePower")
        parts = [f"{cnt}段", f"{dist_km:.2f}km"]
        if spd > 0:
            parts.append(f"配速 {format_pace(spd)}")
        if hr:
            parts.append(f"心率 {int(round(hr))}bpm")
        if pwr:
            parts.append(f"功率 {int(round(pwr))}W")
        lines.append(f"  - {label}: {' | '.join(parts)}")
    return "\n".join(lines) if len(lines) > 1 else ""


def calculate_form_fatigue(laps):
    """從分圈資料比較前半程 vs 後半程之跑姿退化（觸地時間 GCT、左右腳平衡、步頻）"""
    if not laps or len(laps) < 4:
        return None
    total_dist = sum(float(l.get("distance") or 0) for l in laps)
    total_dur = sum(float(l.get("duration") or 0) for l in laps)
    if total_dist < 3000 and total_dur < 900:
        return None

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


def format_te_label(te_label):
    """將 Garmin 英文訓練主效益代碼轉為易讀中文名稱"""
    if not te_label:
        return ""
    key = str(te_label).strip().upper()
    mapping = {
        "RECOVERY": "恢復",
        "AEROBIC_BASE": "有氧基礎",
        "TEMPO": "節奏耐力",
        "LACTATE_THRESHOLD": "乳酸閾值",
        "VO2MAX": "最大攝氧量",
        "ANAEROBIC_CAPACITY": "無氧耐力",
        "SPEED": "無氧速度",
        "NO_BENEFIT": "無明顯效益",
    }
    return mapping.get(key, str(te_label))


def format_form_fatigue(form_data):
    """格式化前半程 vs 後半程跑姿退化摘要"""
    if not form_data:
        return ""
    parts = []
    if "gct1" in form_data:
        parts.append(f"觸地時間 {form_data['gct1']}→{form_data['gct2']}ms ({form_data['gct_delta']:+d}ms)")
    if "bal1" in form_data:
        parts.append(f"左腳平衡 {form_data['bal1']}%→{form_data['bal2']}% ({form_data['bal_delta']:+.1f}%)")
    if "cad1" in form_data:
        parts.append(f"步頻 {form_data['cad1']}→{form_data['cad2']}spm ({form_data['cad_delta']:+d})")
    return f"🦵 【前後半程跑姿退化對比】: {' | '.join(parts)}" if parts else ""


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


def format_ep_eph(ep_data):
    """格式化單場爬升效率 (EP / EPH)"""
    if not ep_data:
        return ""
    ep = ep_data["ep"]
    et = ep_data.get("eph_total")
    em = ep_data.get("eph_moving")
    if et is not None and em is not None and abs(em - et) >= 0.2:
        eph_str = f"EPH {et:.1f} (移動 {em:.1f})"
    elif et is not None:
        eph_str = f"EPH {et:.1f}"
    elif em is not None:
        eph_str = f"EPH {em:.1f}"
    else:
        eph_str = ""
    return f"⛰️ 爬升效率: EP {ep:.1f} | {eph_str}" if eph_str else f"⛰️ 爬升效率: EP {ep:.1f}"


def calculate_eph_baseline(activities, days=28, reference_now=None):
    """統計近 N 日內符合越野/顯著爬升條件之跑步平均 EPH 基準（僅供 AI 評估參考）"""
    if not activities:
        return None
    ref_date = (reference_now or get_local_now()).date()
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


def format_eph_baseline(baseline):
    """格式化近 28 日越野/爬坡 EPH 基準摘要"""
    if not baseline:
        return ""
    if baseline["count"] == 1:
        return f"⛰️ 【近28日越野/爬坡 EPH 基準 (1 場)】: 均 {baseline['avg_eph']:.1f} EPH (單場 EP {baseline['max_ep']:.1f})"
    return (
        f"⛰️ 【近28日越野/爬坡 EPH 基準 ({baseline['count']} 場)】: "
        f"均 {baseline['avg_eph']:.1f} EPH (區間 {baseline['min_eph']:.1f}~{baseline['max_eph']:.1f} | 最高單場 EP {baseline['max_ep']:.1f})"
    )

def _format_race_label(race):
    """格式化單場賽事名稱與距離摘要"""
    dist = race.get("distance_km")
    dist_str = f" ({dist}km)" if dist else ""
    return f"{race['title']}{dist_str}"


def format_yesterday_race_context(activity, yesterday_races):
    """判斷昨日活動是否為正式賽事，並回傳 (is_race, 說明文字)"""
    event_dto = (activity or {}).get("eventTypeDTO") or {}
    event_type = str(event_dto.get("typeKey") or "").lower()
    is_event_race = event_type == "race"

    if yesterday_races:
        race_names = "；".join(_format_race_label(r) for r in yesterday_races)
        suffix = " [活動事件類型: race]" if is_event_race else ""
        return True, f"🏁 賽事關聯: 昨日為 Garmin 排定目標賽事日 (Race Day) — {race_names}{suffix}"

    if is_event_race:
        return True, "🏁 賽事標記: 活動事件類型為正式賽事 (eventType: race)"

    return False, ""


def _format_race_line(race, status_label):
    """格式化單列賽事清單項目"""
    dist = race.get("distance_km")
    dist_str = f" | {dist}km" if dist else ""
    gain = race.get("elevation_gain_m")
    gain_str = ""
    if gain is not None and float(gain) > 0:
        gain_m = int(round(float(gain)))
        if dist:
            ep = float(dist) + float(gain) / 100.0
            gain_str = f" | +{gain_m}m (EP {ep:.1f})"
        else:
            gain_str = f" | +{gain_m}m"
    return f"  - 🚩 {race['date']} ({status_label}) {race['title']}{dist_str}{gain_str}"


def format_runner_notes(notes):
    """將從 Cloudflare D1 同步的跑者近期主觀體感筆記或出差/休跑行程格式化供 AI 參考"""
    if not isinstance(notes, list) or not notes:
        return ""
    lines = ["📝 【跑者近期主觀筆記與行程限制】"]
    for item in notes:
        if not isinstance(item, dict) or not item.get("content"):
            continue
        nd = item.get("note_date") or ""
        ud = item.get("until_date")
        date_span = f"{nd}~{ud}" if ud and ud != nd else nd
        ntype = "行程/鎖休" if item.get("note_type") == "blackout" else "體感筆記"
        lines.append(f"  - [{ntype}] {date_span}: {item['content']}")
    return "\n".join(lines) if len(lines) > 1 else ""


def format_cloud_history_summary(history_summary):
    """將 Cloudflare D1 近 90 日跨週期遙測基準格式化供 AI 進行跨賽季與減量期對比（僅當累積至少 2 筆紀錄時輸出）"""
    if not isinstance(history_summary, dict):
        return ""
    days_cnt = history_summary.get("days_recorded") or 0
    try:
        days_cnt = int(days_cnt)
    except (TypeError, ValueError):
        return ""
    if days_cnt < 2:
        return ""

    first_date = history_summary.get("first_date") or "?"
    last_date = history_summary.get("last_date") or "?"
    parts = []
    if history_summary.get("min_vo2max_90d") is not None and history_summary.get("peak_vo2max_90d") is not None:
        parts.append(f"VO2Max {float(history_summary['min_vo2max_90d']):.1f}~{float(history_summary['peak_vo2max_90d']):.1f}")
    if history_summary.get("avg_hrv_90d") is not None:
        parts.append(f"均 HRV {float(history_summary['avg_hrv_90d']):.0f}ms")
    if history_summary.get("avg_rhr_90d") is not None:
        parts.append(f"均 RHR {float(history_summary['avg_rhr_90d']):.0f}bpm")
    if history_summary.get("peak_run_km_7d") is not None:
        parts.append(f"峰值週跑量 {float(history_summary['peak_run_km_7d']):.1f}km")
    if history_summary.get("peak_acwr_90d") is not None:
        parts.append(f"峰值 ACWR {float(history_summary['peak_acwr_90d']):.2f}")
    if history_summary.get("avg_eph_90d") is not None:
        parts.append(f"山路均 {float(history_summary['avg_eph_90d']):.1f} EPH")
    if history_summary.get("peak_ep_90d") is not None:
        parts.append(f"最高單場 EP {float(history_summary['peak_ep_90d']):.1f}")

    if not parts:
        return ""
    return f"🗄️ 【雲端跨週期體能基準 (D1 近 {days_cnt} 日歸檔：{first_date}~{last_date})】: {' | '.join(parts)}"


def format_yesterday_races(yesterday_races):
    """格式化昨日原定/完賽目標賽事區塊（適用於休整日或無跑步紀錄時仍保留賽事脈絡）"""
    if not yesterday_races:
        return ""
    lines = ["🏁 【昨日目標賽事日 (D-1 Race Day)】"]
    lines.extend(_format_race_line(r, "昨日賽事日") for r in yesterday_races)
    return "\n".join(lines)


def format_recent_races(recent_races):
    """格式化近 7 日內已完賽之目標賽事（D-2 ~ D-7 賽後恢復期脈絡）"""
    if not recent_races:
        return ""
    lines = ["🏁 【近期剛完賽目標賽事 (近7日內，賽後恢復期參考)】"]
    for r in sorted(recent_races, key=lambda item: item["date"], reverse=True):
        days_ago = abs(r.get("days_left", 0))
        lines.append(_format_race_line(r, f"{days_ago} 天前完賽"))
    return "\n".join(lines)


def format_upcoming_races(races):
    """格式化未來三個月內之目標賽事清單與倒數（僅包含今日與未來賽事）"""
    future_races = [r for r in (races or []) if r.get("days_left", 0) >= 0]
    if not future_races:
        return ""
    lines = ["🏆 【未來目標賽事 (近三個月倒數)】"]
    for r in future_races:
        days = r.get("days_left", 0)
        weeks = days // 7
        if days == 0:
            time_str = "🔥 今天比賽日 (Race Day!)"
        elif days == 1:
            time_str = "⚡ 明天比賽日 (Tomorrow!)"
        elif days < 14:
            time_str = f"倒數 {days} 天"
        else:
            time_str = f"倒數 {days} 天 (約 {weeks} 週)"
        lines.append(_format_race_line(r, time_str))
    return "\n".join(lines)


def format_api_key_expiry_reminder(api_key, expires_at_str, remind_days=30, reference_now=None):
    """檢查 Garmin Personal API Key 到期日，於到期前 remind_days 天內回傳 Telegram 提醒文字"""
    if not api_key or not expires_at_str:
        return ""
    try:
        expiry_date = datetime.date.fromisoformat(str(expires_at_str).strip()[:10])
    except Exception:
        return ""

    today = (reference_now or get_local_now()).date()
    days_left = (expiry_date - today).days
    if days_left > remind_days:
        return ""

    if days_left > 0:
        return (
            "🔑 【Garmin API Key 到期提醒】\n"
            f"您的 GARMIN_PERSONAL_API_KEY 將於 {expiry_date.isoformat()} 到期（剩餘 {days_left} 天），"
            "請記得至 Garmin Connect Web 重新產生金鑰並更新 GitHub Secrets。"
        )
    if days_left == 0:
        return (
            "⚠️ 【Garmin API Key 今日到期】\n"
            f"您的 GARMIN_PERSONAL_API_KEY 將於今日 ({expiry_date.isoformat()}) 到期，"
            "請盡速至 Garmin Connect Web 重新產生金鑰並更新 GitHub Secrets。"
        )
    return (
        "🚨 【Garmin API Key 已過期提醒】\n"
        f"您的 GARMIN_PERSONAL_API_KEY 已於 {expiry_date.isoformat()} 到期（已過 {abs(days_left)} 天），"
        "請盡速至 Garmin Connect Web 重新產生金鑰並更新 GitHub Secrets。"
    )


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

    # 評估 HRV 連降/偏低天數（結合今日即時狀態與 D1 歷史歸檔）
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


def format_recovery_alerts(alerts):
    """將異常恢復預警清單格式化為報表置頂警示區塊"""
    if not alerts:
        return ""
    lines = ["🚨 【異常恢復預警 (Smart Alert)】"]
    lines.extend(f"  - ⚠️ {msg}" for msg in alerts)
    return "\n".join(lines)


def calculate_weekly_digest(activities, recent_metrics=None, reference_now=None):
    """統計上週 (D-7~D-1) 與前週 (D-14~D-8) 跑量增減幅、爬升與恢復均值（供每週一週報）"""
    now = reference_now or get_local_now()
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


def format_weekly_digest(digest):
    """將上週訓練與恢復週報格式化為簡明區塊"""
    if not isinstance(digest, dict):
        return ""
    wow_str = ""
    if digest.get("wow_pct") is not None:
        pct = digest["wow_pct"]
        warn = " ⚠️ 增幅>10%" if pct > 10 else ""
        wow_str = f" (較前週 {pct:+.0f}%{warn})"

    elev_str = f" | 爬升 +{digest['elev_gain_m']}m" if digest.get("elev_gain_m", 0) > 0 else ""
    lines = [
        f"📅 【上週訓練週報總結 ({digest['start_date']} ~ {digest['end_date']})】",
        f"  - 週跑量 {digest['run_km']:.2f} km{wow_str} | {digest['run_count']} 跑/{digest['cross_count']} 交叉 | 總時 {digest['total_duration_str']}{elev_str} | 負荷 {digest['total_load']}",
    ]
    rec_parts = []
    if digest.get("avg_hrv") is not None:
        rec_parts.append(f"均 HRV {int(digest['avg_hrv'])}ms")
    if digest.get("avg_rhr") is not None:
        rec_parts.append(f"均 RHR {int(digest['avg_rhr'])}bpm")
    if digest.get("avg_sleep_score") is not None:
        rec_parts.append(f"均睡分 {int(digest['avg_sleep_score'])}")
    if digest.get("avg_bb_wake") is not None:
        rec_parts.append(f"均起床電量 {int(digest['avg_bb_wake'])}%")
    if rec_parts:
        lines.append(f"  - 7日恢復均值: {' | '.join(rec_parts)}")
    return "\n".join(lines)



