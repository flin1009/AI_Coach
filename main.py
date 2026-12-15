import datetime
import os
import sys
import time
from config import (
    ACTIVITIES_COUNT,
    DEFAULT_LAT,
    DEFAULT_LON,
    GARMIN_API_KEY_EXPIRES_AT,
    GARMIN_API_KEY_REMIND_DAYS,
    GARMIN_PERSONAL_API_KEY,
    RUNNER_NAME,
    RUNNER_BIRTH_YEAR,
    RUNNER_PB,
    ZONE2_MAX_HR,
    LOCAL_SAVE_DIR
)
from utils import (
    get_local_now,
    format_pace,
    format_duration,
    format_hr_zones,
    clean_ai_text,
    format_activity_summary,
    format_laps_table,
    select_yesterday_activity,
    calculate_weekly_stats,
    calculate_rolling_mileage,
    calculate_acwr,
    format_recovery_metrics,
    calculate_vdot_paces,
    format_vdot_paces,
    calculate_aerobic_decoupling,
    format_aerobic_decoupling,
    format_upcoming_races,
    format_yesterday_races,
    format_recent_races,
    format_yesterday_race_context,
    format_api_key_expiry_reminder,
    format_hr_zone_profile,
    format_vo2max_trend,
    format_interval_splits,
    calculate_form_fatigue,
    format_form_fatigue,
    format_te_label,
    calculate_ep_eph,
    format_ep_eph,
    calculate_eph_baseline,
    format_eph_baseline,
    format_runner_notes,
    format_previous_advice,
    format_cloud_history_summary,
    evaluate_recovery_alerts,
    format_recovery_alerts,
    calculate_weekly_digest,
    format_weekly_digest
)
from edge_service import (
    fetch_edge_bootstrap,
    push_edge_ingest
)
from weather_service import (
    get_open_meteo_weather,
    get_today_weather_forecast,
    format_today_forecast
)
from notifier import send_telegram, send_telegram_photo
from garmin_service import (
    get_garmin_client,
    fetch_recent_activities,
    fetch_extended_activities,
    fetch_activity_detail,
    fetch_activity_fit_session,
    fetch_activity_splits,
    fetch_activity_hr_zones,
    fetch_hr_zone_profile,
    fetch_vo2max_trend,
    fetch_fitness_age,
    fetch_daily_recovery_metrics,
    fetch_upcoming_races,
    get_configured_races_raw
)
from ai_service import (
    get_genai_client,
    detect_candidate_models,
    generate_coach_advice,
    generate_rest_day_advice
)
from chart_service import generate_all_telemetry_charts

def _format_ai_section(section_title, ai_advice, used_model, best_model):
    """組裝 AI 教練建議區塊，並在標題下方備註實際使用的 AI 模型"""
    display_used = used_model.replace("models/", "") if used_model else "unknown"
    display_best = best_model.replace("models/", "") if best_model else "unknown"
    if used_model and used_model != best_model and used_model != "fallback-rule-engine":
        model_note = f"(🤖 使用模型：{display_used}，由 {display_best} 容錯切換)"
    else:
        model_note = f"(🤖 使用模型：{display_used})"
    return f"\n\n{section_title}\n{model_note}\n{ai_advice}"


def _append_api_key_reminder(message_text, reference_now=None):
    """若 Garmin Personal API Key 即將或已經到期，在 Telegram 訊息尾端附加提醒"""
    reminder = format_api_key_expiry_reminder(
        GARMIN_PERSONAL_API_KEY,
        GARMIN_API_KEY_EXPIRES_AT,
        remind_days=GARMIN_API_KEY_REMIND_DAYS,
        reference_now=reference_now,
    )
    if reminder:
        return f"{message_text}\n\n{'-' * 30}\n{reminder}"
    return message_text


def _format_minutes_compact(seconds):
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


def _format_acwr_lines(acwr_data, mileage_data):
    """組裝 ACWR 負荷與 7/28 日跑量監控區塊"""
    return [
        "📈 【ACWR 急性與慢性負荷監控 (截至昨日，近28日)】",
        f"  - ACWR 比值: {acwr_data['acwr']} ({acwr_data['status_desc']})",
        f"  - 急性負荷 (近7日): {acwr_data['acute_load']} | 慢性負荷 (28日週均): {acwr_data['chronic_load']}",
        f"  - 跑量統計: 近7日 {mileage_data['run_km_7d']:.2f} km ({mileage_data['run_count_7d']} 趟) | 近28日週均 {mileage_data['run_km_28d_weekly_avg']:.2f} km",
        "-" * 30,
    ]


def _build_edge_ingest_payload(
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
            "primary_dist_km": round(float(primary_act["distance"]) / 1000.0, 2) if (primary_act and primary_act.get("distance")) else None,
            "primary_ep": ep_eph_data.get("ep") if isinstance(ep_eph_data, dict) else None,
            "primary_eph": ep_eph_data.get("eph_total") if isinstance(ep_eph_data, dict) else None,
        },
        "races": get_configured_races_raw(),
        "candidate_models": clean_models,
        "ai_full_text": cleaned_full_text,
        "ai_advice": cleaned_advice,
        "ai_advice_summary": cleaned_advice[:600],
        "zones_text": hr_zone_profile_str or "",
        "eph_baseline_text": eph_baseline_str or "",
    }


def _build_shared_context_blocks(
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
        lines.extend(_format_acwr_lines(acwr_data, mileage_data))
        if weekly_digest_str:
            lines.extend([weekly_digest_str, "-" * 30])
        return lines

    return _assemble(False), _assemble(True)


def run_main_task():
    # 1. 初始化 AI 客戶端與模型
    ai_client = get_genai_client()
    candidate_models = detect_candidate_models(ai_client)
    best_model = candidate_models[0]

    try:
        # 2. 初始化 Garmin 客戶端並取得活動
        client_garmin = get_garmin_client()
        activities = fetch_recent_activities(client_garmin, ACTIVITIES_COUNT)
        
        if not activities:
            print("📭 沒有找到近期活動")
            return

        # 3. 取得長週期活動 (28天) 與今日生理指標 (優雅降級)
        local_now = get_local_now()
        edge_boot = fetch_edge_bootstrap() or {}
        edge_overrides = edge_boot.get("overrides") if isinstance(edge_boot.get("overrides"), dict) else {}
        effective_pb = edge_overrides.get("runner_pb") or RUNNER_PB

        extended_activities = fetch_extended_activities(client_garmin, count=35)
        long_window_acts = extended_activities if extended_activities else activities
        acwr_data = calculate_acwr(long_window_acts, reference_now=local_now)
        mileage_data = calculate_rolling_mileage(long_window_acts, reference_now=local_now)
        print(f"📈 ACWR 負荷比計算: {acwr_data['acwr']} ({acwr_data['status_desc']}) | 急性: {acwr_data['acute_load']} | 慢性: {acwr_data['chronic_load']} | 7日跑量: {mileage_data['run_km_7d']:.2f}km")

        # 計算丹尼爾 VDOT 跑力與五大訓練靶心配速
        vdot_data = calculate_vdot_paces(effective_pb)
        vdot_str = format_vdot_paces(vdot_data)
        print(f"🎯 丹尼爾 VDOT 跑力計算: VDOT {vdot_data['vdot']} | E: {vdot_data['e_pace_fast']}~{vdot_data['e_pace_slow']} | M: {vdot_data['m_pace']} | T: {vdot_data['t_pace']}")

        hr_zone_profile = fetch_hr_zone_profile(client_garmin, sport="RUNNING")
        hr_zone_profile_str = format_hr_zone_profile(hr_zone_profile)
        effective_z2_max = (
            hr_zone_profile.get("zone2_max_hr")
            if isinstance(hr_zone_profile, dict) and hr_zone_profile.get("zone2_max_hr")
            else ZONE2_MAX_HR
        )

        vo2_trend = fetch_vo2max_trend(client_garmin, days=28, reference_now=local_now)
        vo2_trend_str = format_vo2max_trend(vo2_trend)
        fitness_age_data = fetch_fitness_age(client_garmin, target_date=local_now.date().isoformat())
        fitness_age_suffix = (
            f" | 體能年齡 {fitness_age_data['fitness_age']}歲"
            if isinstance(fitness_age_data, dict) and fitness_age_data.get("fitness_age") is not None
            else ""
        )

        recovery_metrics = fetch_daily_recovery_metrics(client_garmin)
        tg_recovery_str = format_recovery_metrics(recovery_metrics, compact=True)
        ai_recovery_str = format_recovery_metrics(recovery_metrics, compact=False)
        if ai_recovery_str:
            print(f"🩺 成功取得今日生理恢復數據: RHR={recovery_metrics.get('resting_hr')}bpm, HRV={recovery_metrics.get('hrv_last_night')}ms")
        else:
            print("ℹ️ 今日無生理恢復數據 (手錶未同步或未配戴入睡)，優雅略過此區塊。")

        # 4. 取得未來目標賽事 (近三個月/90天)、昨日賽事 (D-1) 與近7日剛完賽賽事 (D-2~D-7)
        extra_edge_races = edge_boot.get("races") if isinstance(edge_boot.get("races"), list) else None
        deleted_edge_races = edge_boot.get("deleted_races") if isinstance(edge_boot.get("deleted_races"), list) else None
        race_kwargs = {}
        if extra_edge_races:
            race_kwargs["extra_races"] = extra_edge_races
        if deleted_edge_races:
            race_kwargs["deleted_races"] = deleted_edge_races
        if race_kwargs:
            all_races = fetch_upcoming_races(client_garmin, months_ahead=3, days_back=7, **race_kwargs)
        else:
            all_races = fetch_upcoming_races(client_garmin, months_ahead=3, days_back=7)
        yesterday_races = [r for r in all_races if r.get("days_left", 0) == -1]
        recent_races = [r for r in all_races if -7 <= r.get("days_left", 0) <= -2]
        upcoming_races = [r for r in all_races if r.get("days_left", 0) >= 0]
        races_str = format_upcoming_races(upcoming_races)
        yesterday_races_str = format_yesterday_races(yesterday_races)
        recent_races_str = format_recent_races(recent_races)
        if yesterday_races:
            print(f"🏁 偵測到昨日目標賽事日: {', '.join(r['title'] for r in yesterday_races)}")
        if recent_races:
            print(f"🏁 偵測到近7日剛完賽賽事: {', '.join(r['title'] for r in recent_races)}")
        if races_str:
            print(f"🏆 成功取得近期目標賽事: {len(upcoming_races)} 場")
        else:
            print("ℹ️ 近期三個月內未排定目標賽事。")

        # 5. 計算本地時間基準 (今日報告日 vs 昨日分析標的日) 並取得今日時段氣象預報
        today_date = local_now.date()
        yesterday_date = today_date - datetime.timedelta(days=1)
        weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
        today_label = f"{today_date.isoformat()} ({weekday_names[today_date.weekday()]})"
        yesterday_label = f"{yesterday_date.isoformat()} ({weekday_names[yesterday_date.weekday()]})"

        today_forecast = get_today_weather_forecast(DEFAULT_LAT, DEFAULT_LON)
        today_forecast_str = format_today_forecast(today_forecast)
        if today_forecast_str:
            today_forecast_str = today_forecast_str.replace(
                "🌤️ 【今日訓練時段氣象預報】",
                f"🌤️ 【今日訓練時段氣象預報 ({today_label})】",
            )

        activity_pool = list(activities) + list(extended_activities or [])
        primary_act, other_yesterday_acts, history_acts, diff_hours = select_yesterday_activity(
            activity_pool, reference_now=local_now
        )
        display_history = history_acts[:ACTIVITIES_COUNT]
        eph_baseline = calculate_eph_baseline(history_acts, days=28, reference_now=local_now)
        eph_baseline_str = format_eph_baseline(eph_baseline)
        runner_notes_str = format_runner_notes(edge_boot.get("notes"))
        prev_advice_str = format_previous_advice(edge_boot.get("previous_advice"))
        cloud_history_str = format_cloud_history_summary(edge_boot.get("history_summary"))
        recent_edge_metrics = edge_boot.get("recent_metrics") if isinstance(edge_boot.get("recent_metrics"), list) else []
        alert_str = format_recovery_alerts(
            evaluate_recovery_alerts(
                acwr_data,
                recovery_metrics,
                recent_metrics=recent_edge_metrics,
                today_date_str=local_now.date().isoformat(),
            )
        )
        weekly_digest_str = ""
        if local_now.weekday() == 0:
            weekly_digest_str = format_weekly_digest(
                calculate_weekly_digest(activity_pool, recent_metrics=recent_edge_metrics, reference_now=local_now)
            )
        ai_extra_blocks = [b for b in (eph_baseline_str, cloud_history_str, runner_notes_str, prev_advice_str) if b] or None
        advice_kwargs = {}
        if hr_zone_profile and hr_zone_profile.get("zone2_max_hr"):
            advice_kwargs["zone2_max_hr"] = effective_z2_max
        if edge_overrides.get("runner_pb"):
            advice_kwargs["runner_pb"] = effective_pb

        display_best = best_model.replace("models/", "") if best_model else "unknown"
        vo2_bg_suffix = ""
        if isinstance(vo2_trend, dict) and vo2_trend.get("latest") is not None:
            d_str = f" ({vo2_trend['delta']:+.1f})" if vo2_trend.get("count", 1) >= 2 else ""
            vo2_bg_suffix = f" | VO2Max {vo2_trend['latest']:.1f}{d_str}"
        bg_line = f"背景：{RUNNER_BIRTH_YEAR}年生 | PB {effective_pb} | Z2 ≤{effective_z2_max}bpm{vo2_bg_suffix}{fitness_age_suffix}"

        # 若昨日 (D-1) 無任何運動紀錄，自動切換為【昨日休整與今日恢復日報】模式
        if primary_act is None:
            print(f"🌿 昨日 ({yesterday_label}) 無運動紀錄 (前次訓練距今約 {diff_hours:.1f} 小時)，切換為【昨日休整與今日恢復日報】模式...")
            days_ago = int(diff_hours // 24)
            hours_ago = int(diff_hours % 24)
            time_ago_str = f"{days_ago} 天 {hours_ago} 小時前" if days_ago > 0 else f"{hours_ago} 小時前"
            
            stats = calculate_weekly_stats(display_history)

            rest_title_tpl = f"🌿 【{RUNNER_NAME} 昨日休整與今日恢復日報 - {{model}}】"
            tg_report, ai_report = _build_shared_context_blocks(
                title_str=rest_title_tpl.format(model=display_best),
                today_label=today_label,
                yesterday_label=yesterday_label,
                bg_line=bg_line,
                status_line=f"狀態：昨日 {yesterday_label} 無運動紀錄（前次訓練於 {time_ago_str}）",
                vdot_str=vdot_str,
                vo2_trend_str=vo2_trend_str,
                hr_zone_profile_str=hr_zone_profile_str,
                yesterday_races_str=yesterday_races_str,
                recent_races_str=recent_races_str,
                races_str=races_str,
                tg_recovery_str=tg_recovery_str,
                ai_recovery_str=ai_recovery_str,
                today_forecast_str=today_forecast_str,
                acwr_data=acwr_data,
                mileage_data=mileage_data,
                ai_extra_blocks=ai_extra_blocks,
                alert_block=alert_str,
                weekly_digest_str=weekly_digest_str,
            )

            stats_block = [
                f"📊 【近期累積運動統計 (截至昨日，近 {stats['total_activities']} 筆)】",
                f"  - 累積總跑量: {stats['total_run_km']:.2f} km | 耗時: {stats['total_run_duration']} | 總負荷: {stats['total_load']}",
                f"  - 訓練次數: {stats['run_count']} 次跑步 / {stats['cross_count']} 次交叉訓練",
                "-" * 30,
                f"📋 【近期訓練歷程明細 (截至昨日 {yesterday_label})】",
            ]
            for act in display_history:
                stats_block.append(f"  - {format_activity_summary(act)}")
            stats_block.append("=" * 30)

            tg_report.extend(stats_block)
            ai_report.extend(stats_block)

            tg_full_text = "\n".join(tg_report)
            ai_full_text = "\n".join(ai_report)
            print("🤖 正在諮詢 Gemini AI 休整與超補償建議...")
            ai_advice, used_model = generate_rest_day_advice(
                ai_client, candidate_models, ai_full_text, **advice_kwargs
            )
            
            display_used = used_model.replace("models/", "") if used_model else "unknown"
            if display_used != display_best:
                tg_full_text = tg_full_text.replace(rest_title_tpl.format(model=display_best), rest_title_tpl.format(model=display_used))
            
            final_message = _append_api_key_reminder(
                clean_ai_text(
                    tg_full_text + _format_ai_section("🤖 【Gemini 休整與超補償指引】", ai_advice, used_model, best_model)
                ),
                reference_now=local_now,
            )
            
            send_telegram(final_message)

            # 生成並推播休整圖表 (各圖表獨立分開，大字體高清晰)
            print("📊 正在產出休整與 ACWR 負荷圖表...")
            charts = generate_all_telemetry_charts(
                None, None, acwr_data, None, output_dir=LOCAL_SAVE_DIR, date_label=f"截至昨日 {yesterday_date.isoformat()}"
            )
            for c_path, c_caption in charts:
                send_telegram_photo(c_path, caption=c_caption)
                time.sleep(0.5)

            push_edge_ingest(
                _build_edge_ingest_payload(
                    today_date_str=today_date.isoformat(),
                    vo2_trend=vo2_trend,
                    fitness_age_data=fitness_age_data,
                    recovery_metrics=recovery_metrics,
                    acwr_data=acwr_data,
                    mileage_data=mileage_data,
                    ai_full_text=ai_full_text,
                    ai_advice=ai_advice,
                    hr_zone_profile_str=hr_zone_profile_str,
                    eph_baseline_str=eph_baseline_str,
                    candidate_models=candidate_models,
                )
            )
            print(f"✅ 今日休整任務完成：{get_local_now()}")
            return

        # 4. 組裝報表抬頭 (昨日活動分析 + 今日訓練計畫模式)
        # 補齊昨日主要活動的完整 summaryDTO（含 GAP、NP、Stamina、流汗量等）
        act_detail = fetch_activity_detail(client_garmin, primary_act["activityId"])
        if isinstance(act_detail, dict) and act_detail:
            merged_summary = dict(primary_act.get("summaryDTO") or {})
            if isinstance(act_detail.get("summaryDTO"), dict):
                merged_summary.update(act_detail["summaryDTO"])
            if merged_summary:
                primary_act = dict(primary_act)
                primary_act["summaryDTO"] = merged_summary
            if act_detail.get("eventTypeDTO") and not primary_act.get("eventTypeDTO"):
                primary_act = dict(primary_act)
                primary_act["eventTypeDTO"] = act_detail["eventTypeDTO"]

        active_title_tpl = f"📊 【{RUNNER_NAME} 每日訓練分析報表 - {{model}}】"
        tg_report, ai_report = _build_shared_context_blocks(
            title_str=active_title_tpl.format(model=display_best),
            today_label=today_label,
            yesterday_label=yesterday_label,
            bg_line=bg_line,
            status_line=None,
            vdot_str=vdot_str,
            vo2_trend_str=vo2_trend_str,
            hr_zone_profile_str=hr_zone_profile_str,
            yesterday_races_str=None,
            recent_races_str=recent_races_str,
            races_str=races_str,
            tg_recovery_str=tg_recovery_str,
            ai_recovery_str=ai_recovery_str,
            today_forecast_str=today_forecast_str,
            acwr_data=acwr_data,
            mileage_data=mileage_data,
            ai_extra_blocks=ai_extra_blocks,
            alert_block=alert_str,
            weekly_digest_str=weekly_digest_str,
        )

        # 5. 近期訓練脈絡 (截至昨日之歷程簡要列表) 與昨日賽事判定
        is_yesterday_race, yesterday_race_note = format_yesterday_race_context(primary_act, yesterday_races)
        history_block = [f"📋 【近期訓練歷程 (截至昨日，近 {len(display_history)} 筆摘要)】"]
        for act in display_history:
            is_primary = act is primary_act or (
                act.get("activityId") is not None and act.get("activityId") == primary_act.get("activityId")
            )
            if is_primary:
                tag = " [昨日主分析 | 正式賽事]" if is_yesterday_race else " [昨日主分析]"
            else:
                tag = ""
            history_block.append(f"  - {format_activity_summary(act)}{tag}")
        history_block.append("-" * 30)
        tg_report.extend(history_block)
        ai_report.extend(history_block)

        # 5. 昨日主要活動深度解剖
        latest_act = primary_act
        a_id = latest_act["activityId"]
        s_dto = latest_act.get('summaryDTO', {})
        
        entry = f"🏃 【昨日活動深度數據 ({yesterday_label})】"
        if yesterday_race_note:
            entry += f"\n{yesterday_race_note}"
        if latest_act.get("activityName"):
            entry += f"\n🏷️ 名稱: {latest_act.get('activityName')}"
        entry += f"\n📍 地點: {latest_act.get('locationName', 'Unknown')}"
        entry += f"\n📅 日期: {latest_act.get('startTimeLocal')}"
        entry += f"\n類型: {latest_act.get('activityType', {}).get('typeKey')} | 距離: {latest_act.get('distance', 0)/1000:.2f}km | 卡路里: {int(latest_act.get('calories', 0))} kcal"
        moving_sec = float(latest_act.get('movingDuration', 0) or 0)
        dur_sec = float(latest_act.get('duration', 0) or 0)
        elapsed_sec = float(s_dto.get('elapsedDuration') or latest_act.get('elapsedDuration') or dur_sec)
        time_line = f"\n時間: 移動 {_format_minutes_compact(moving_sec)} / 總計 {_format_minutes_compact(dur_sec)}"
        pause_sec = max(0.0, elapsed_sec - moving_sec)
        if pause_sec >= 30:
            time_line += f" (停等 {_format_minutes_compact(pause_sec)})"
        entry += time_line
        pace_line = f"\n配速: 平均 {format_pace(latest_act.get('averageSpeed',0))} | 最佳 {format_pace(latest_act.get('maxSpeed',0))}"
        gap_speed = s_dto.get('avgGradeAdjustedSpeed') or latest_act.get('avgGradeAdjustedSpeed')
        if gap_speed:
            pace_line += f" | 等效平地(GAP) {format_pace(gap_speed)}"
        entry += pace_line
        entry += f"\n心率: 平均 {latest_act.get('averageHR',0)} | 最大 {latest_act.get('maxHR',0)} bpm"
        
        # 跑步功率 (Power / NP)
        avg_p = s_dto.get('avgPower') or s_dto.get('averagePower') or latest_act.get('avgPower')
        max_p = s_dto.get('maxPower') or latest_act.get('maxPower')
        norm_p = s_dto.get('normalizedPower') or latest_act.get('normPower')
        if avg_p:
            p_str = f"\n功率: 平均 {int(avg_p)}W"
            if norm_p:
                p_str += f" | NP {int(norm_p)}W"
            if max_p:
                p_str += f" | 最大 {int(max_p)}W"
            entry += p_str
        
        # 步頻 (Cadence)
        avg_cad = s_dto.get('averageRunCadence') or latest_act.get('averageRunCadence')
        max_cad = s_dto.get('maxRunCadence') or latest_act.get('maxRunCadence')
        if avg_cad:
            c_str = f"\n步頻: 平均 {int(avg_cad)}spm"
            if max_cad:
                c_str += f" | 最大 {int(max_cad)}spm"
            entry += c_str
        
        # 進階跑步動態 (Running Dynamics)
        stride = s_dto.get('strideLength') or latest_act.get('strideLength')
        vo = s_dto.get('verticalOscillation') or latest_act.get('verticalOscillation')
        vr = s_dto.get('verticalRatio') or latest_act.get('verticalRatio')
        gct = s_dto.get('groundContactTime') or latest_act.get('groundContactTime')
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

        # 海拔數據
        gain_el = s_dto.get('elevationGain') or latest_act.get('elevationGain') or 0
        loss_el = s_dto.get('elevationLoss') or latest_act.get('elevationLoss') or 0
        min_el = s_dto.get('minElevation') if s_dto.get('minElevation') is not None else latest_act.get('minElevation')
        max_el = s_dto.get('maxElevation') if s_dto.get('maxElevation') is not None else latest_act.get('maxElevation')
        elev_line = f"\n海拔: 總上升 {int(gain_el)}m | 總下降 {int(loss_el)}m"
        if min_el is not None and max_el is not None:
            elev_line += f" (海拔範圍 {int(round(min_el))}~{int(round(max_el))}m)"
        entry += elev_line
        
        # 訓練效果與負荷
        te_aerobic = latest_act.get('aerobicTrainingEffect', 0)
        te_anaerobic = latest_act.get('anaerobicTrainingEffect', 0)
        te_label = s_dto.get('trainingEffectLabel') or latest_act.get('trainingEffectLabel')
        act_load = s_dto.get('activityTrainingLoad') or latest_act.get('activityTrainingLoad')
        vo2_val = s_dto.get('vO2MaxValue') or latest_act.get('vO2MaxValue')
        
        te_str = f"\nTE: 有氧 {te_aerobic:.1f} / 無氧 {te_anaerobic:.1f}"
        if te_label:
            te_str += f" | 主效益: {format_te_label(te_label)}"
        if act_load:
            te_str += f" | 負荷: {int(act_load)}"
        # 手機端精簡版不重複顯示單筆 VO2Max（已合併至上方背景行）與英文代碼，完整保留給 AI 上下文
        te_msg = s_dto.get('aerobicTrainingEffectMessage') or latest_act.get('aerobicTrainingEffectMessage')
        ai_te_extra = ""
        if te_label:
            ai_te_extra += f" [{te_label}]"
        if te_msg:
            ai_te_extra += f" ({te_msg})"
        if vo2_val:
            ai_te_extra += f" | 活動VO2Max: {int(vo2_val)}"
        entry += te_str

        # 體力與生理耗損 (Stamina / Body Battery / 流汗失水)
        loss_parts = []
        begin_stam = s_dto.get('beginPotentialStamina')
        end_stam = s_dto.get('endPotentialStamina')
        min_stam = s_dto.get('minAvailableStamina')
        if begin_stam is not None and end_stam is not None:
            stam_str = f"體力 {int(begin_stam)}%→{int(end_stam)}%"
            if min_stam is not None:
                stam_str += f" (最低 {int(min_stam)}%)"
            loss_parts.append(stam_str)
        diff_bb = s_dto.get('differenceBodyBattery')
        if diff_bb is not None:
            loss_parts.append(f"電量 {int(diff_bb):+d}%")
        water_ml = s_dto.get('waterEstimated') or latest_act.get('waterEstimated')
        if water_ml:
            loss_parts.append(f"流汗失水 {int(water_ml)}mL")
        if loss_parts:
            entry += f"\n耗損: {' | '.join(loss_parts)}"

        # 心率區間分佈 (HR in Zones)
        hr_zones = fetch_activity_hr_zones(client_garmin, a_id)
        hz_str = format_hr_zones(hr_zones)
        if hz_str:
            entry += f"\n心率區間: {hz_str}"

        # 氣象數據 (Open-Meteo)
        start_lat = s_dto.get('startLatitude') or latest_act.get('startLatitude')
        start_lon = s_dto.get('startLongitude') or latest_act.get('startLongitude')
        start_time = latest_act.get('startTimeLocal') or ''
        
        is_indoor = (start_lat is None or start_lon is None)
        query_lat = DEFAULT_LAT if is_indoor else start_lat
        query_lon = DEFAULT_LON if is_indoor else start_lon

        om_weather_str = "無數據"
        om = get_open_meteo_weather(query_lat, query_lon, start_time)
        if om:
            om_parts = []
            if om.get("temperature") is not None:
                om_parts.append(f"氣溫 {om['temperature']}°C")
            if om.get("humidity") is not None:
                om_parts.append(f"濕度 {om['humidity']}%")
            if om.get("apparent_temperature") is not None:
                om_parts.append(f"體感 {om['apparent_temperature']}°C")
            if om.get("wind_speed") is not None:
                om_parts.append(f"風速 {om['wind_speed']}km/h")
            if om.get("weather_desc"):
                om_parts.append(f"({om['weather_desc']})")
            if om_parts:
                om_weather_str = " | ".join(om_parts)
                if is_indoor:
                    om_weather_str += " (室外測站備援)"

        entry += f"\n🌤️ 環境氣象: {om_weather_str}"

        if other_yesterday_acts:
            other_summaries = "; ".join(format_activity_summary(a) for a in other_yesterday_acts)
            entry += f"\n➕ 昨日其他紀錄: {other_summaries}"
    
        # 分圈細節 (純文字排版) 與 前後半程有氧解耦率 / 跑姿退化對比
        laps = fetch_activity_splits(client_garmin, a_id)
        fit_sess = fetch_activity_fit_session(client_garmin, a_id)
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

            # 計算有氧解耦率 (Decoupling %)
            decoupling_data = calculate_aerobic_decoupling(laps)
            if decoupling_data:
                decoupling_str = format_aerobic_decoupling(decoupling_data)
                entry += f"\n{decoupling_str}"
                print(f"💓 有氧解耦率計算完成: {decoupling_data['decoupling_pct']}% ({decoupling_data['status_desc']})")

            form_fatigue = calculate_form_fatigue(laps)
            form_str = format_form_fatigue(form_fatigue)
            if form_str:
                entry += f"\n{form_str}"
        
        tg_report.append(entry)
        tg_report.append("=" * 30)

        ai_entry = entry.replace(te_str, te_str + ai_te_extra, 1) if ai_te_extra else entry
        if ai_laps_str and ai_laps_str != tg_laps_str:
            ai_entry = ai_entry.replace(tg_laps_str, ai_laps_str, 1)
        ai_report.append(ai_entry)
        ai_report.append("=" * 30)

        tg_full_text = "\n".join(tg_report)
        ai_full_text = "\n".join(ai_report)

        # 6. 諮詢 AI 教練
        print("🤖 正在諮詢 Gemini AI 教練...")
        ai_advice, used_model = generate_coach_advice(
            ai_client, candidate_models, ai_full_text, **advice_kwargs
        )
        
        # 若實際使用模型發生降級，同步更新報表抬頭
        display_used = used_model.replace("models/", "") if used_model else "unknown"
        if display_used != display_best:
            tg_full_text = tg_full_text.replace(active_title_tpl.format(model=display_best), active_title_tpl.format(model=display_used))
        
        # 7. 組裝並過濾 LaTeX 語法後推播
        final_message = _append_api_key_reminder(
            clean_ai_text(
                tg_full_text + _format_ai_section("🤖 【Gemini AI 教練建議】", ai_advice, used_model, best_model)
            ),
            reference_now=local_now,
        )
        
        send_telegram(final_message)

        # 8. 生成並推播視覺化遙測圖表 (各圖表獨立分開，大字體高清晰)
        print("📊 正在產出專業運動遙測獨立圖表...")
        charts = generate_all_telemetry_charts(
            latest_act,
            laps,
            acwr_data,
            hr_zones,
            decoupling_data=decoupling_data,
            output_dir=LOCAL_SAVE_DIR,
            date_label=f"昨日 {yesterday_date.isoformat()}",
        )
        for c_path, c_caption in charts:
            send_telegram_photo(c_path, caption=c_caption)
            time.sleep(0.5)

        push_edge_ingest(
            _build_edge_ingest_payload(
                today_date_str=today_date.isoformat(),
                vo2_trend=vo2_trend,
                fitness_age_data=fitness_age_data,
                recovery_metrics=recovery_metrics,
                acwr_data=acwr_data,
                mileage_data=mileage_data,
                ai_full_text=ai_full_text,
                ai_advice=ai_advice,
                hr_zone_profile_str=hr_zone_profile_str,
                eph_baseline_str=eph_baseline_str,
                primary_act=latest_act,
                ep_eph_data=ep_eph_data,
                candidate_models=candidate_models,
            )
        )
        print(f"✅ 任務完成：{get_local_now()}")

    except Exception as e:
        print(f"❌ 腳本執行錯誤: {str(e)}")
        send_telegram(_append_api_key_reminder(f"❌ Garmin 報表執行錯誤: {str(e)}"))
        sys.exit(1)

if __name__ == "__main__":
    run_main_task()
