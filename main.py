import concurrent.futures
import datetime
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
    LOCAL_SAVE_DIR,
)
from utils import (
    get_local_now,
    clean_ai_text,
    format_activity_summary,
    select_yesterday_activity,
    calculate_weekly_stats,
    calculate_rolling_mileage,
    calculate_acwr,
    format_recovery_metrics,
    calculate_vdot_paces,
    format_vdot_paces,
    format_upcoming_races,
    format_yesterday_races,
    format_recent_races,
    format_hr_zone_profile,
    format_vo2max_trend,
    calculate_eph_baseline,
    format_eph_baseline,
    format_runner_notes,
    format_previous_advice,
    format_cloud_history_summary,
    evaluate_recovery_alerts,
    format_recovery_alerts,
    calculate_weekly_digest,
    format_weekly_digest,
)
from edge_service import (
    fetch_edge_bootstrap,
    push_edge_ingest,
)
from weather_service import (
    get_open_meteo_weather,
    get_today_weather_forecast,
    format_today_forecast,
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
    get_configured_races_raw,
)
from ai_service import (
    get_genai_client,
    detect_candidate_models,
    generate_coach_advice,
    generate_rest_day_advice,
)
from chart_service import generate_all_telemetry_charts
from report_builder import (
    append_api_key_reminder,
    build_active_activity_report,
    build_edge_ingest_payload,
    build_rest_stats_block,
    build_shared_context_blocks,
    calculate_day_run_km,
    format_acwr_lines as _format_acwr_lines,
    format_ai_section as _format_ai_section,
    format_minutes_compact as _format_minutes_compact,
)

# 向下相容別名（供測試或外部腳本匯入）
_build_shared_context_blocks = build_shared_context_blocks


def _append_api_key_reminder(message_text, reference_now=None):
    return append_api_key_reminder(
        message_text,
        reference_now=reference_now,
        personal_api_key=GARMIN_PERSONAL_API_KEY,
        expires_at=GARMIN_API_KEY_EXPIRES_AT,
        remind_days=GARMIN_API_KEY_REMIND_DAYS,
    )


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
    day_run_km=None,
    alerts=None,
):
    return build_edge_ingest_payload(
        today_date_str=today_date_str,
        vo2_trend=vo2_trend,
        fitness_age_data=fitness_age_data,
        recovery_metrics=recovery_metrics,
        acwr_data=acwr_data,
        mileage_data=mileage_data,
        ai_full_text=ai_full_text,
        ai_advice=ai_advice,
        hr_zone_profile_str=hr_zone_profile_str,
        eph_baseline_str=eph_baseline_str,
        primary_act=primary_act,
        ep_eph_data=ep_eph_data,
        candidate_models=candidate_models,
        configured_races=get_configured_races_raw(),
        day_run_km=day_run_km,
        alerts=alerts,
    )


def _run_safe(fn, *args, default=None, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Exception as exc:
        print(f"⚠️ 並行任務執行異常 ({getattr(fn, '__name__', 'task')}): {exc}")
        return default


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

        # 3. 並行取得 Edge Bootstrap、28 天活動、心率設定、VO2Max/體能年齡、恢復指標與今日預報
        local_now = get_local_now()
        today_iso = local_now.date().isoformat()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            fut_boot = pool.submit(_run_safe, fetch_edge_bootstrap, default={})
            fut_ext = pool.submit(_run_safe, fetch_extended_activities, client_garmin, count=35, default=[])
            fut_hrp = pool.submit(_run_safe, fetch_hr_zone_profile, client_garmin, sport="RUNNING", default=None)
            fut_vo2 = pool.submit(_run_safe, fetch_vo2max_trend, client_garmin, days=28, reference_now=local_now, default=None)
            fut_age = pool.submit(_run_safe, fetch_fitness_age, client_garmin, target_date=today_iso, default=None)
            fut_rec = pool.submit(_run_safe, fetch_daily_recovery_metrics, client_garmin, default=None)
            fut_wfc = pool.submit(_run_safe, get_today_weather_forecast, DEFAULT_LAT, DEFAULT_LON, default=None)

            edge_boot = fut_boot.result() or {}
            extended_activities = fut_ext.result() or []
            hr_zone_profile = fut_hrp.result()
            vo2_trend = fut_vo2.result()
            fitness_age_data = fut_age.result()
            recovery_metrics = fut_rec.result()
            today_forecast = fut_wfc.result()

        edge_overrides = edge_boot.get("overrides") if isinstance(edge_boot.get("overrides"), dict) else {}
        effective_pb = edge_overrides.get("runner_pb") or RUNNER_PB

        long_window_acts = extended_activities if extended_activities else activities
        acwr_data = calculate_acwr(long_window_acts, reference_now=local_now)
        mileage_data = calculate_rolling_mileage(long_window_acts, reference_now=local_now)
        print(f"📈 ACWR 負荷比計算: {acwr_data['acwr']} ({acwr_data['status_desc']}) | 急性: {acwr_data['acute_load']} | 慢性: {acwr_data['chronic_load']} | 7日跑量: {mileage_data['run_km_7d']:.2f}km")

        vdot_data = calculate_vdot_paces(effective_pb)
        vdot_str = format_vdot_paces(vdot_data)
        print(f"🎯 丹尼爾 VDOT 跑力計算: VDOT {vdot_data['vdot']} | E: {vdot_data['e_pace_fast']}~{vdot_data['e_pace_slow']} | M: {vdot_data['m_pace']} | T: {vdot_data['t_pace']}")

        hr_zone_profile_str = format_hr_zone_profile(hr_zone_profile)
        effective_z2_max = (
            hr_zone_profile.get("zone2_max_hr")
            if isinstance(hr_zone_profile, dict) and hr_zone_profile.get("zone2_max_hr")
            else ZONE2_MAX_HR
        )
        vo2_trend_str = format_vo2max_trend(vo2_trend)
        fitness_age_suffix = (
            f" | 體能年齡 {fitness_age_data['fitness_age']}歲"
            if isinstance(fitness_age_data, dict) and fitness_age_data.get("fitness_age") is not None
            else ""
        )

        tg_recovery_str = format_recovery_metrics(recovery_metrics, compact=True)
        ai_recovery_str = format_recovery_metrics(recovery_metrics, compact=False)
        if ai_recovery_str:
            print(f"🩺 成功取得今日生理恢復數據: RHR={recovery_metrics.get('resting_hr')}bpm, HRV={recovery_metrics.get('hrv_last_night')}ms")
        else:
            print("ℹ️ 今日無生理恢復數據 (手錶未同步或未配戴入睡)，優雅略過此區塊。")

        # 4. 取得未來目標賽事、昨日賽事與近 7 日完賽賽事
        extra_edge_races = edge_boot.get("races") if isinstance(edge_boot.get("races"), list) else None
        deleted_edge_races = edge_boot.get("deleted_races") if isinstance(edge_boot.get("deleted_races"), list) else None
        race_kwargs = {}
        if extra_edge_races:
            race_kwargs["extra_races"] = extra_edge_races
        if deleted_edge_races:
            race_kwargs["deleted_races"] = deleted_edge_races
        all_races = fetch_upcoming_races(client_garmin, months_ahead=3, days_back=7, **race_kwargs)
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

        # 5. 時間基準、預報與昨日主活動挑選
        today_date = local_now.date()
        yesterday_date = today_date - datetime.timedelta(days=1)
        weekday_names = ["週一", "週二", "週三", "週四", "週五", "週六", "週日"]
        today_label = f"{today_date.isoformat()} ({weekday_names[today_date.weekday()]})"
        yesterday_label = f"{yesterday_date.isoformat()} ({weekday_names[yesterday_date.weekday()]})"

        today_forecast_str = format_today_forecast(today_forecast)
        if today_forecast_str:
            today_forecast_str = today_forecast_str.replace(
                "🌤️ 【今日訓練時段氣象預報】",
                f"🌤️ 【今日訓練時段氣象預報 ({today_label})】",
            )

        activity_pool = list(activities) + list(extended_activities or [])
        day_run_km = calculate_day_run_km(activity_pool, yesterday_date.isoformat())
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
        recovery_alerts = evaluate_recovery_alerts(
            acwr_data,
            recovery_metrics,
            recent_metrics=recent_edge_metrics,
            today_date_str=today_iso,
        )
        alert_str = format_recovery_alerts(recovery_alerts)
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

        # 6A. 休整日分支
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
            stats_block = build_rest_stats_block(stats, display_history, yesterday_label)
            tg_full_text = "\n".join(tg_report + stats_block)
            ai_full_text = "\n".join(ai_report + stats_block)

            print("🤖 正在諮詢 Gemini AI 休整與超補償建議...")
            ai_advice, used_model = generate_rest_day_advice(ai_client, candidate_models, ai_full_text, **advice_kwargs)
            display_used = used_model.replace("models/", "") if used_model else "unknown"
            if display_used != display_best:
                tg_full_text = tg_full_text.replace(rest_title_tpl.format(model=display_best), rest_title_tpl.format(model=display_used))

            final_message = _append_api_key_reminder(
                clean_ai_text(tg_full_text + _format_ai_section("🤖 【Gemini 休整與超補償指引】", ai_advice, used_model, best_model)),
                reference_now=local_now,
            )
            send_telegram(final_message)

            print("📊 正在產出休整與 ACWR 負荷圖表...")
            charts = generate_all_telemetry_charts(
                None, None, acwr_data, None, output_dir=LOCAL_SAVE_DIR, date_label=f"截至昨日 {yesterday_date.isoformat()}"
            )
            for c_path, c_caption in charts:
                send_telegram_photo(c_path, caption=c_caption)
                time.sleep(0.5)

            push_edge_ingest(
                _build_edge_ingest_payload(
                    today_date_str=today_iso,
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
                    day_run_km=day_run_km,
                    alerts=recovery_alerts,
                )
            )
            print(f"✅ 今日休整任務完成：{get_local_now()}")
            return

        # 6B. 昨日主活動分析分支（並行補齊活動詳情、心率區間、分圈、氣象與 FIT 體感）
        a_id = primary_act["activityId"]
        raw_s_dto = primary_act.get("summaryDTO") or {}
        prelim_lat = raw_s_dto.get("startLatitude") or primary_act.get("startLatitude")
        prelim_lon = raw_s_dto.get("startLongitude") or primary_act.get("startLongitude")
        prelim_indoor = prelim_lat is None or prelim_lon is None
        prelim_time = primary_act.get("startTimeLocal") or ""

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            fut_det = pool.submit(_run_safe, fetch_activity_detail, client_garmin, a_id, default={})
            fut_hrz = pool.submit(_run_safe, fetch_activity_hr_zones, client_garmin, a_id, default=None)
            fut_laps = pool.submit(_run_safe, fetch_activity_splits, client_garmin, a_id, default=[])
            fut_om = pool.submit(
                _run_safe,
                get_open_meteo_weather,
                DEFAULT_LAT if prelim_indoor else prelim_lat,
                DEFAULT_LON if prelim_indoor else prelim_lon,
                prelim_time,
                default=None,
            )
            act_detail = fut_det.result() or {}
            hr_zones = fut_hrz.result()
            laps = fut_laps.result() or []
            om_weather = fut_om.result()

        fit_sess = _run_safe(fetch_activity_fit_session, client_garmin, a_id, default={})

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

        s_dto = primary_act.get("summaryDTO") or {}
        final_lat = s_dto.get("startLatitude") or primary_act.get("startLatitude")
        final_lon = s_dto.get("startLongitude") or primary_act.get("startLongitude")
        is_indoor = final_lat is None or final_lon is None
        if om_weather is None and not is_indoor and prelim_indoor:
            om_weather = _run_safe(get_open_meteo_weather, final_lat, final_lon, prelim_time, default=None)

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

        entry, ai_entry, is_yesterday_race, ep_eph_data, decoupling_data = build_active_activity_report(
            latest_act=primary_act,
            act_detail=act_detail,
            yesterday_label=yesterday_label,
            yesterday_races=yesterday_races,
            other_yesterday_acts=other_yesterday_acts,
            om_weather=om_weather,
            is_indoor=is_indoor,
            hr_zones=hr_zones,
            laps=laps,
            fit_sess=fit_sess,
        )

        history_block = [f"📋 【近期訓練歷程 (截至昨日，近 {len(display_history)} 筆摘要)】"]
        for act in display_history:
            is_primary = act is primary_act or (
                act.get("activityId") is not None and act.get("activityId") == primary_act.get("activityId")
            )
            tag = (" [昨日主分析 | 正式賽事]" if is_yesterday_race else " [昨日主分析]") if is_primary else ""
            history_block.append(f"  - {format_activity_summary(act)}{tag}")
        history_block.append("-" * 30)

        tg_full_text = "\n".join(tg_report + history_block + [entry, "=" * 30])
        ai_full_text = "\n".join(ai_report + history_block + [ai_entry, "=" * 30])

        print("🤖 正在諮詢 Gemini AI 教練...")
        ai_advice, used_model = generate_coach_advice(ai_client, candidate_models, ai_full_text, **advice_kwargs)

        display_used = used_model.replace("models/", "") if used_model else "unknown"
        if display_used != display_best:
            tg_full_text = tg_full_text.replace(active_title_tpl.format(model=display_best), active_title_tpl.format(model=display_used))

        final_message = _append_api_key_reminder(
            clean_ai_text(tg_full_text + _format_ai_section("🤖 【Gemini AI 教練建議】", ai_advice, used_model, best_model)),
            reference_now=local_now,
        )
        send_telegram(final_message)

        print("📊 正在產出專業運動遙測獨立圖表...")
        charts = generate_all_telemetry_charts(
            primary_act,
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
                today_date_str=today_iso,
                vo2_trend=vo2_trend,
                fitness_age_data=fitness_age_data,
                recovery_metrics=recovery_metrics,
                acwr_data=acwr_data,
                mileage_data=mileage_data,
                ai_full_text=ai_full_text,
                ai_advice=ai_advice,
                hr_zone_profile_str=hr_zone_profile_str,
                eph_baseline_str=eph_baseline_str,
                primary_act=primary_act,
                ep_eph_data=ep_eph_data,
                candidate_models=candidate_models,
                day_run_km=day_run_km,
                alerts=recovery_alerts,
            )
        )
        print(f"✅ 任務完成：{get_local_now()}")

    except Exception as e:
        print(f"❌ 腳本執行錯誤: {e}")
        send_telegram(f"❌ Garmin 報表執行錯誤: {e}")
        sys.exit(1)


if __name__ == "__main__":
    run_main_task()
