"""日報文案區塊組裝與 Edge Worker 上傳載荷建構模組"""

from config import (
    GARMIN_API_KEY_EXPIRES_AT,
    GARMIN_API_KEY_REMIND_DAYS,
    GARMIN_PERSONAL_API_KEY,
)
from utils import (
    _is_running_type,
    calculate_aerobic_decoupling,
    calculate_ep_eph,
    calculate_form_fatigue,
    clean_ai_text,
    format_activity_summary,
    format_aerobic_decoupling,
    format_api_key_expiry_reminder,
    format_ep_eph,
    format_form_fatigue,
    format_hr_zones,
    format_interval_splits,
    format_laps_table,
    format_pace,
    format_te_label,
    format_yesterday_race_context,
)


def format_ai_section(section_title, ai_advice, used_model, best_model):
    """組裝 AI 教練建議區塊，並在標題下方備註實際使用的 AI 模型"""
    display_used = used_model.replace("models/", "") if used_model else "unknown"
    display_best = best_model.replace("models/", "") if best_model else "unknown"
    if used_model and used_model != best_model and used_model != "fallback-rule-engine":
        model_note = f"(🤖 使用模型：{display_used}，由 {display_best} 容錯切換)"
    else:
        model_note = f"(🤖 使用模型：{display_used})"
    return f"\n\n{section_title}\n{model_note}\n{ai_advice}"


def append_api_key_reminder(
    message_text,
    reference_now=None,
    personal_api_key=GARMIN_PERSONAL_API_KEY,
    expires_at=GARMIN_API_KEY_EXPIRES_AT,
    remind_days=GARMIN_API_KEY_REMIND_DAYS,
):
    """若 Garmin Personal API Key 即將或已經到期，在 Telegram 訊息尾端附加提醒"""
    reminder = format_api_key_expiry_reminder(
        personal_api_key,
        expires_at,
        remind_days=remind_days,
        reference_now=reference_now,
    )
    if reminder:
        return f"{message_text}\n\n{'-' * 30}\n{reminder}"
    return message_text


def format_minutes_compact(seconds):
    """秒數轉易讀分鐘或時分（<60m 顯示 XX.Xm，>=60m 顯示 XhXXm）"""
    sec = max(0.0, float(seconds or 0))
    if sec >= 3600:
        h = int(sec // 3600)
        m = int(round((sec % 3600) / 60.0))
        if m == 60:
            h += 1
            m = 0
        return f"{h}h{m:02d}m"
    return f"{sec / 60.0:.1f}m"


def format_acwr_lines(acwr_data, mileage_data):
    """組裝 ACWR 負荷與 7/28 日跑量監控區塊"""
    return [
        "📈 【ACWR 急性與慢性負荷監控 (截至昨日，近28日)】",
        f"  - ACWR 比值: {acwr_data['acwr']} ({acwr_data['status_desc']})",
        f"  - 急性負荷 (近7日): {acwr_data['acute_load']} | 慢性負荷 (28日週均): {acwr_data['chronic_load']}",
        f"  - 跑量統計: 近7日 {mileage_data['run_km_7d']:.2f} km ({mileage_data['run_count_7d']} 趟) | 近28日週均 {mileage_data['run_km_28d_weekly_avg']:.2f} km",
        "-" * 30,
    ]


def calculate_day_run_km(activities, target_date_str):
    """計算指定日期（去重後）所有跑步類型活動之累積距離 (km)，解決單日多跑漏計問題"""
    if not target_date_str:
        return 0.0
    total_m = 0.0
    seen_keys = set()
    for act in activities or []:
        if not isinstance(act, dict):
            continue
        start_local = str(act.get("startTimeLocal") or "")
        if not start_local.startswith(target_date_str):
            continue
        act_id = act.get("activityId")
        dedup_key = ("id", act_id) if act_id is not None else ("fallback", start_local, act.get("activityName"))
        if dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)
        type_key = str((act.get("activityType") or {}).get("typeKey") or "").lower()
        if _is_running_type(type_key):
            total_m += float(act.get("distance") or 0)
    return round(total_m / 1000.0, 2)


def build_edge_ingest_payload(
    today_date_str,
    vo2_trend,
    fitness_age_data,
    recovery_metrics,
    acwr_data,
    mileage_data,
    ai_full_text,
    ai_advice,
    hr_zone_profile_str,
    eph_baseline_str,
    primary_act=None,
    ep_eph_data=None,
    candidate_models=None,
    configured_races=None,
    day_run_km=None,
    alerts=None,
):
    """組裝送往 Cloudflare D1 / KV 的每日精簡指標與 AI 上下文"""
    sleep_sec = (recovery_metrics or {}).get("sleep_seconds")
    clean_models = [
        str(m).replace("models/", "")
        for m in (candidate_models or [])
        if m and str(m).strip()
    ]
    cleaned_advice = clean_ai_text(ai_advice) if ai_advice else ""
    cleaned_full_text = clean_ai_text(ai_full_text) if ai_full_text else ""
    primary_dist_km = (
        round(float(primary_act["distance"]) / 1000.0, 2)
        if (primary_act and primary_act.get("distance"))
        else None
    )
    return {
        "daily_metrics": {
            "date": today_date_str,
            "vo2max": vo2_trend.get("latest") if isinstance(vo2_trend, dict) else None,
            "fitness_age": fitness_age_data.get("fitness_age") if isinstance(fitness_age_data, dict) else None,
            "rhr": (recovery_metrics or {}).get("resting_hr"),
            "hrv": (recovery_metrics or {}).get("hrv_last_night"),
            "hrv_status": (recovery_metrics or {}).get("hrv_status"),
            "sleep_score": (recovery_metrics or {}).get("sleep_score"),
            "sleep_hours": round(float(sleep_sec) / 3600.0, 2) if sleep_sec else None,
            "spo2_avg": (recovery_metrics or {}).get("spo2_avg"),
            "body_battery_wake": (recovery_metrics or {}).get("body_battery_wake"),
            "stress_avg": (recovery_metrics or {}).get("stress_avg"),
            "acwr": acwr_data.get("acwr") if isinstance(acwr_data, dict) else None,
            "run_km_7d": mileage_data.get("run_km_7d") if isinstance(mileage_data, dict) else None,
            "run_km_28d_avg": mileage_data.get("run_km_28d_weekly_avg") if isinstance(mileage_data, dict) else None,
            "primary_title": (primary_act or {}).get("activityName"),
            "primary_dist_km": primary_dist_km,
            "day_run_km": day_run_km if day_run_km is not None else primary_dist_km,
            "primary_ep": ep_eph_data.get("ep") if isinstance(ep_eph_data, dict) else None,
            "primary_eph": ep_eph_data.get("eph_total") if isinstance(ep_eph_data, dict) else None,
        },
        "races": configured_races if configured_races is not None else [],
        "candidate_models": clean_models,
        "alerts": [str(a) for a in (alerts or []) if a],
        "ai_full_text": cleaned_full_text,
        "ai_advice": cleaned_advice,
        "ai_advice_summary": cleaned_advice[:600],
        "zones_text": hr_zone_profile_str or "",
        "eph_baseline_text": eph_baseline_str or "",
    }


def build_shared_context_blocks(
    title_str,
    today_label,
    yesterday_label,
    bg_line,
    status_line,
    vdot_str,
    vo2_trend_str,
    hr_zone_profile_str,
    yesterday_races_str,
    recent_races_str,
    races_str,
    tg_recovery_str,
    ai_recovery_str,
    today_forecast_str,
    acwr_data,
    mileage_data,
    ai_extra_blocks=None,
    alert_block=None,
    weekly_digest_str=None,
):
    """分別組裝「Telegram 手機精簡版」與「Gemini AI 完整上下文版」的共用前段區塊"""
    header = [title_str, f"📅 報告日期：{today_label} | 分析標的：昨日 {yesterday_label}", bg_line]
    if status_line:
        header.append(status_line)
    header.append("=" * 30)

    def _assemble(include_ai_extras):
        lines = list(header)
        if alert_block:
            lines.extend([alert_block, "-" * 30])
        if vdot_str:
            lines.extend([vdot_str, "-" * 30])
        if include_ai_extras and vo2_trend_str:
            lines.extend([vo2_trend_str, "-" * 30])
        if include_ai_extras and hr_zone_profile_str:
            lines.extend([hr_zone_profile_str, "-" * 30])
        if include_ai_extras and ai_extra_blocks:
            for extra_blk in ai_extra_blocks:
                if extra_blk:
                    lines.extend([extra_blk, "-" * 30])
        for race_blk in (yesterday_races_str, recent_races_str, races_str):
            if race_blk:
                lines.extend([race_blk, "-" * 30])
        rec_blk = ai_recovery_str if include_ai_extras else tg_recovery_str
        if rec_blk:
            lines.extend([rec_blk, "-" * 30])
        if today_forecast_str:
            lines.extend([today_forecast_str, "-" * 30])
        lines.extend(format_acwr_lines(acwr_data, mileage_data))
        if weekly_digest_str:
            lines.extend([weekly_digest_str, "-" * 30])
        return lines

    return _assemble(False), _assemble(True)


def build_rest_stats_block(stats, display_history, yesterday_label):
    """組裝休整日模式之近期累積統計與訓練歷程清單"""
    block = [
        f"📊 【近期累積運動統計 (截至昨日，近 {stats['total_activities']} 筆)】",
        f"  - 累積總跑量: {stats['total_run_km']:.2f} km | 耗時: {stats['total_run_duration']} | 總負荷: {stats['total_load']}",
        f"  - 訓練次數: {stats['run_count']} 次跑步 / {stats['cross_count']} 次交叉訓練",
        "-" * 30,
        f"📋 【近期訓練歷程明細 (截至昨日 {yesterday_label})】",
    ]
    for act in display_history:
        block.append(f"  - {format_activity_summary(act)}")
    block.append("=" * 30)
    return block


def build_active_activity_report(
    latest_act,
    act_detail,
    yesterday_label,
    yesterday_races,
    other_yesterday_acts,
    om_weather,
    is_indoor,
    hr_zones,
    laps,
    fit_sess,
):
    """組裝昨日主活動深度解剖（回傳 tg_entry, ai_entry, is_yesterday_race, ep_eph_data, decoupling_data）"""
    is_yesterday_race, yesterday_race_note = format_yesterday_race_context(latest_act, yesterday_races)
    s_dto = latest_act.get("summaryDTO", {})

    entry = f"🏃 【昨日活動深度數據 ({yesterday_label})】"
    if yesterday_race_note:
        entry += f"\n{yesterday_race_note}"
    if latest_act.get("activityName"):
        entry += f"\n🏷️ 名稱: {latest_act.get('activityName')}"
    entry += f"\n📍 地點: {latest_act.get('locationName', 'Unknown')}"
    entry += f"\n📅 日期: {latest_act.get('startTimeLocal')}"
    entry += (
        f"\n類型: {latest_act.get('activityType', {}).get('typeKey')}"
        f" | 距離: {latest_act.get('distance', 0) / 1000:.2f}km"
        f" | 卡路里: {int(latest_act.get('calories', 0))} kcal"
    )

    moving_sec = float(latest_act.get("movingDuration", 0) or 0)
    dur_sec = float(latest_act.get("duration", 0) or 0)
    elapsed_sec = float(s_dto.get("elapsedDuration") or latest_act.get("elapsedDuration") or dur_sec)
    time_line = f"\n時間: 移動 {format_minutes_compact(moving_sec)} / 總計 {format_minutes_compact(dur_sec)}"
    pause_sec = max(0.0, elapsed_sec - moving_sec)
    if pause_sec >= 30:
        time_line += f" (停等 {format_minutes_compact(pause_sec)})"
    entry += time_line

    pace_line = f"\n配速: 平均 {format_pace(latest_act.get('averageSpeed', 0))} | 最佳 {format_pace(latest_act.get('maxSpeed', 0))}"
    gap_speed = s_dto.get("avgGradeAdjustedSpeed") or latest_act.get("avgGradeAdjustedSpeed")
    if gap_speed:
        pace_line += f" | 等效平地(GAP) {format_pace(gap_speed)}"
    entry += pace_line
    entry += f"\n心率: 平均 {latest_act.get('averageHR', 0)} | 最大 {latest_act.get('maxHR', 0)} bpm"

    avg_p = s_dto.get("avgPower") or s_dto.get("averagePower") or latest_act.get("avgPower")
    max_p = s_dto.get("maxPower") or latest_act.get("maxPower")
    norm_p = s_dto.get("normalizedPower") or latest_act.get("normPower")
    if avg_p:
        p_str = f"\n功率: 平均 {int(avg_p)}W"
        if norm_p:
            p_str += f" | NP {int(norm_p)}W"
        if max_p:
            p_str += f" | 最大 {int(max_p)}W"
        entry += p_str

    avg_cad = s_dto.get("averageRunCadence") or latest_act.get("averageRunCadence")
    max_cad = s_dto.get("maxRunCadence") or latest_act.get("maxRunCadence")
    if avg_cad:
        c_str = f"\n步頻: 平均 {int(avg_cad)}spm"
        if max_cad:
            c_str += f" | 最大 {int(max_cad)}spm"
        entry += c_str

    stride = s_dto.get("strideLength") or latest_act.get("strideLength")
    vo = s_dto.get("verticalOscillation") or latest_act.get("verticalOscillation")
    vr = s_dto.get("verticalRatio") or latest_act.get("verticalRatio")
    gct = s_dto.get("groundContactTime") or latest_act.get("groundContactTime")
    dyn_parts = []
    if stride:
        s_val = stride / 100 if stride > 20 else stride
        dyn_parts.append(f"步幅 {s_val:.2f}m")
    if vo:
        vo_val = vo / 10 if vo > 20 else vo
        dyn_parts.append(f"垂直振幅 {vo_val:.1f}cm")
    if vr:
        dyn_parts.append(f"步幅比 {vr:.1f}%")
    if gct:
        dyn_parts.append(f"觸地時間 {int(gct)}ms")
    if dyn_parts:
        entry += f"\n動態: {' | '.join(dyn_parts)}"

    gain_el = s_dto.get("elevationGain") or latest_act.get("elevationGain") or 0
    loss_el = s_dto.get("elevationLoss") or latest_act.get("elevationLoss") or 0
    min_el = s_dto.get("minElevation") if s_dto.get("minElevation") is not None else latest_act.get("minElevation")
    max_el = s_dto.get("maxElevation") if s_dto.get("maxElevation") is not None else latest_act.get("maxElevation")
    elev_line = f"\n海拔: 總上升 {int(gain_el)}m | 總下降 {int(loss_el)}m"
    if min_el is not None and max_el is not None:
        elev_line += f" (海拔範圍 {int(round(min_el))}~{int(round(max_el))}m)"
    entry += elev_line

    te_aerobic = latest_act.get("aerobicTrainingEffect", 0)
    te_anaerobic = latest_act.get("anaerobicTrainingEffect", 0)
    te_label = s_dto.get("trainingEffectLabel") or latest_act.get("trainingEffectLabel")
    act_load = s_dto.get("activityTrainingLoad") or latest_act.get("activityTrainingLoad")
    vo2_val = s_dto.get("vO2MaxValue") or latest_act.get("vO2MaxValue")

    te_str = f"\nTE: 有氧 {te_aerobic:.1f} / 無氧 {te_anaerobic:.1f}"
    if te_label:
        te_str += f" | 主效益: {format_te_label(te_label)}"
    if act_load:
        te_str += f" | 負荷: {int(act_load)}"
    te_msg = s_dto.get("aerobicTrainingEffectMessage") or latest_act.get("aerobicTrainingEffectMessage")
    ai_te_extra = ""
    if te_label:
        ai_te_extra += f" [{te_label}]"
    if te_msg:
        ai_te_extra += f" ({te_msg})"
    if vo2_val:
        ai_te_extra += f" | 活動VO2Max: {int(vo2_val)}"
    entry += te_str

    loss_parts = []
    begin_stam = s_dto.get("beginPotentialStamina")
    end_stam = s_dto.get("endPotentialStamina")
    min_stam = s_dto.get("minAvailableStamina")
    if begin_stam is not None and end_stam is not None:
        stam_str = f"體力 {int(begin_stam)}%→{int(end_stam)}%"
        if min_stam is not None:
            stam_str += f" (最低 {int(min_stam)}%)"
        loss_parts.append(stam_str)
    diff_bb = s_dto.get("differenceBodyBattery")
    if diff_bb is not None:
        loss_parts.append(f"電量 {int(diff_bb):+d}%")
    water_ml = s_dto.get("waterEstimated") or latest_act.get("waterEstimated")
    if water_ml:
        loss_parts.append(f"流汗失水 {int(water_ml)}mL")
    if loss_parts:
        entry += f"\n耗損: {' | '.join(loss_parts)}"

    hz_str = format_hr_zones(hr_zones)
    if hz_str:
        entry += f"\n心率區間: {hz_str}"

    om_weather_str = "無數據"
    if om_weather:
        om_parts = []
        if om_weather.get("temperature") is not None:
            om_parts.append(f"氣溫 {om_weather['temperature']}°C")
        if om_weather.get("humidity") is not None:
            om_parts.append(f"濕度 {om_weather['humidity']}%")
        if om_weather.get("apparent_temperature") is not None:
            om_parts.append(f"體感 {om_weather['apparent_temperature']}°C")
        if om_weather.get("wind_speed") is not None:
            om_parts.append(f"風速 {om_weather['wind_speed']}km/h")
        if om_weather.get("weather_desc"):
            om_parts.append(f"({om_weather['weather_desc']})")
        if om_parts:
            om_weather_str = " | ".join(om_parts)
            if is_indoor:
                om_weather_str += " (室外測站備援)"
    entry += f"\n🌤️ 環境氣象: {om_weather_str}"

    if other_yesterday_acts:
        other_summaries = "; ".join(format_activity_summary(a) for a in other_yesterday_acts)
        entry += f"\n➕ 昨日其他紀錄: {other_summaries}"

    if isinstance(fit_sess, dict) and (fit_sess.get("workout_rpe") is not None or fit_sess.get("workout_feel") is not None):
        rpe_parts = []
        if fit_sess.get("workout_rpe") is not None:
            rpe_parts.append(f"RPE {fit_sess['workout_rpe']:.0f}/10")
        if fit_sess.get("workout_feel") is not None:
            rpe_parts.append(f"體感 {fit_sess['workout_feel']}")
        entry += f"\n自評: {' | '.join(rpe_parts)}"

    interval_str = format_interval_splits((act_detail or {}).get("splitSummaries") if isinstance(act_detail, dict) else None)
    if interval_str:
        entry += f"\n{interval_str}"

    ep_eph_data = calculate_ep_eph(latest_act, detail=act_detail)
    ep_eph_str = format_ep_eph(ep_eph_data)
    if ep_eph_str:
        entry += f"\n{ep_eph_str}"

    decoupling_data = None
    tg_laps_str = ""
    ai_laps_str = ""
    if laps:
        tg_laps_str = format_laps_table(laps)
        ai_laps_str = format_laps_table(laps, include_eph=bool(ep_eph_data))
        entry += f"\n{tg_laps_str}"

        decoupling_data = calculate_aerobic_decoupling(laps)
        if decoupling_data:
            decoupling_str = format_aerobic_decoupling(decoupling_data)
            entry += f"\n{decoupling_str}"
            print(f"💓 有氧解耦率計算完成: {decoupling_data['decoupling_pct']}% ({decoupling_data['status_desc']})")

        form_fatigue = calculate_form_fatigue(laps)
        form_str = format_form_fatigue(form_fatigue)
        if form_str:
            entry += f"\n{form_str}"

    ai_entry = entry.replace(te_str, te_str + ai_te_extra, 1) if ai_te_extra else entry
    if ai_laps_str and ai_laps_str != tg_laps_str:
        ai_entry = ai_entry.replace(tg_laps_str, ai_laps_str, 1)
    return entry, ai_entry, is_yesterday_race, ep_eph_data, decoupling_data
