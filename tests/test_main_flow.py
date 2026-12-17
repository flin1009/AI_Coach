import contextlib
import datetime
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import _test_helpers  # noqa: F401
import ai_service
import chart_service
import edge_service
import garmin_service
import main
import notifier
import utils
import weather_service


class TestMainFlow(unittest.TestCase):
    def test_run_main_task_active_day_with_primary_and_other_activity(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        activities = [
            {
                "activityId": 2,
                "startTimeLocal": "2026-11-15 21:15:00",
                "activityType": {"typeKey": "walking"},
                "distance": 1200,
                "duration": 900,
                "calories": 60,
            },
            {
                "activityId": 1,
                "startTimeLocal": "2026-11-15 20:00:00",
                "activityType": {"typeKey": "running"},
                "locationName": "Taipei",
                "distance": 10000,
                "duration": 3000,
                "movingDuration": 2980,
                "averageSpeed": 3.33,
                "maxSpeed": 3.8,
                "averageHR": 145,
                "maxHR": 162,
                "calories": 650,
                "aerobicTrainingEffect": 3.2,
                "anaerobicTrainingEffect": 0.4,
                "startLatitude": 25.03,
                "startLongitude": 121.56,
            },
        ]
        laps = [{"distance": 1000, "duration": 300, "averageSpeed": 3.33, "averageHR": 144 + i} for i in range(4)]

        sent_texts = []
        sent_photos = []

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=activities), \
             patch.object(main, "fetch_extended_activities", return_value=activities), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=[]), \
             patch.object(main, "get_today_weather_forecast", return_value=[{"label": "清晨 (06:00)", "temperature": 20, "weather_desc": "晴"}]), \
             patch.object(main, "fetch_activity_hr_zones", return_value=[{"zoneNumber": 2, "secsInZone": 2400}]), \
             patch.object(main, "get_open_meteo_weather", return_value={"temperature": 21, "humidity": 75, "apparent_temperature": 21, "wind_speed": 10, "weather_desc": "晴"}), \
             patch.object(main, "fetch_activity_splits", return_value=laps), \
             patch.object(main, "generate_coach_advice", return_value=(r"教練建議 $\rightarrow$ 執行 Zone 2", "models/gemini-4-hydrogen")), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append), \
             patch.object(main, "send_telegram_photo", side_effect=lambda p, caption=None: sent_photos.append((p, caption))), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        self.assertEqual(len(sent_texts), 1)
        msg = sent_texts[0]
        self.assertIn("報告日期：2026-11-16 (週一) | 分析標的：昨日 2026-11-15 (週日)", msg)
        self.assertIn("昨日活動深度數據 (2026-11-15 (週日))", msg)
        self.assertIn("Taipei", msg)
        self.assertIn("昨日其他紀錄", msg)
        self.assertIn("跑量統計: 近7日 10.00 km (1 趟) | 近28日週均 2.50 km", msg)
        self.assertIn("L01: 1.00km |", msg)
        self.assertIn("前半程 vs 後半程配速:", msg)
        self.assertIn("今日訓練時段氣象預報 (2026-11-16 (週一))", msg)
        self.assertIn("風速 10km/h", msg)
        self.assertIn("教練建議 → 執行 Zone 2", msg)
        self.assertIn("(🤖 使用模型：gemini-4-hydrogen)", msg)
        chunks = notifier.split_telegram_text(msg)
        self.assertEqual(len(chunks), 2)
        self.assertIn("(🤖 使用模型：gemini-4-hydrogen)", chunks[1])
        self.assertEqual(len(sent_photos), 3)
        self.assertIn("昨日 2026-11-15", sent_photos[0][1])

    def test_run_main_task_rest_day(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        activities = [
            {
                "activityId": 1,
                "startTimeLocal": "2026-11-14 18:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 10000,
                "duration": 3000,
            }
        ]
        sent_texts = []
        sent_photos = []

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen", "models/gemini-2.5-flash"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=activities), \
             patch.object(main, "fetch_extended_activities", return_value=activities), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=[]), \
             patch.object(main, "get_today_weather_forecast", return_value=None), \
             patch.object(main, "generate_rest_day_advice", return_value=("今日休整超補償", "models/gemini-2.5-flash")), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append), \
             patch.object(main, "send_telegram_photo", side_effect=lambda p, caption=None: sent_photos.append((p, caption))), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        self.assertEqual(len(sent_texts), 1)
        self.assertIn("昨日休整與今日恢復日報", sent_texts[0])
        self.assertIn("報告日期：2026-11-16 (週一) | 分析標的：昨日 2026-11-15 (週日)", sent_texts[0])
        self.assertIn("今日休整超補償", sent_texts[0])
        self.assertIn("(🤖 使用模型：gemini-2.5-flash，由 gemini-4-hydrogen 容錯切換)", sent_texts[0])
        self.assertEqual(len(sent_photos), 1)

    def test_run_main_task_day_after_race_carries_yesterday_race_context(self):
        fake_now = datetime.datetime(2026, 11, 22, 4, 0, 0)
        activities = [
            {
                "activityId": 777,
                "activityName": "2026 Mother Marathon",
                "startTimeLocal": "2026-11-21 06:00:00",
                "activityType": {"typeKey": "running"},
                "locationName": "Beigang",
                "distance": 42195,
                "duration": 13500,
                "movingDuration": 13450,
                "averageSpeed": 3.12,
                "maxSpeed": 3.6,
                "averageHR": 162,
                "maxHR": 178,
                "calories": 2800,
                "aerobicTrainingEffect": 5.0,
                "anaerobicTrainingEffect": 0.8,
            }
        ]
        races = [
            {
                "id": 555,
                "title": "2026 Mother Marathon 北港媽祖盃全國馬拉松",
                "date": "2026-11-21",
                "days_left": -1,
                "distance_km": 42.2,
            },
            {
                "id": 556,
                "title": "2026 Taipei Marathon",
                "date": "2026-12-20",
                "days_left": 28,
                "distance_km": 42.2,
            },
        ]
        captured_prompts = []
        sent_texts = []

        def fake_coach(client, models, report_text):
            captured_prompts.append(report_text)
            return ("訓練型態判定：正式賽事（2026 Mother Marathon）", "models/gemini-4-hydrogen")

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=activities), \
             patch.object(main, "fetch_extended_activities", return_value=activities), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=races) as mock_races, \
             patch.object(main, "get_today_weather_forecast", return_value=None), \
             patch.object(main, "fetch_activity_hr_zones", return_value=None), \
             patch.object(main, "get_open_meteo_weather", return_value=None), \
             patch.object(main, "fetch_activity_splits", return_value=[]), \
             patch.object(main, "generate_coach_advice", side_effect=fake_coach), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append), \
             patch.object(main, "send_telegram_photo"), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        mock_races.assert_called_once_with(unittest.mock.ANY, months_ahead=3, days_back=7)
        self.assertEqual(len(captured_prompts), 1)
        report_sent_to_ai = captured_prompts[0]
        self.assertIn("[昨日主分析 | 正式賽事]", report_sent_to_ai)
        self.assertIn("🏁 賽事關聯: 昨日為 Garmin 排定目標賽事日 (Race Day) — 2026 Mother Marathon 北港媽祖盃全國馬拉松 (42.2km)", report_sent_to_ai)
        self.assertIn("🏷️ 名稱: 2026 Mother Marathon", report_sent_to_ai)
        self.assertIn("2026 Taipei Marathon", report_sent_to_ai)
        # 昨日已完賽賽事不應出現在「未來目標賽事」清單中
        upcoming_section = report_sent_to_ai.split("🏆 【未來目標賽事")[1].split("-" * 30)[0]
        self.assertNotIn("2026 Mother Marathon", upcoming_section)

    def test_run_main_task_post_race_rest_day_carries_recent_race_context(self):
        fake_now = datetime.datetime(2026, 11, 23, 4, 0, 0)
        activities = [
            {
                "activityId": 777,
                "startTimeLocal": "2026-11-21 06:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 42195,
                "duration": 13500,
            }
        ]
        races = [
            {
                "id": 555,
                "title": "2026 Mother Marathon 北港媽祖盃全國馬拉松",
                "date": "2026-11-21",
                "days_left": -2,
                "distance_km": 42.2,
            }
        ]
        captured_prompts = []

        def fake_rest_coach(client, models, report_text):
            captured_prompts.append(report_text)
            return ("建議今日持續休整恢復", "models/gemini-4-hydrogen")

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=activities), \
             patch.object(main, "fetch_extended_activities", return_value=activities), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=races), \
             patch.object(main, "get_today_weather_forecast", return_value=None), \
             patch.object(main, "generate_rest_day_advice", side_effect=fake_rest_coach), \
             patch.object(main, "send_telegram"), \
             patch.object(main, "send_telegram_photo"), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        self.assertEqual(len(captured_prompts), 1)
        self.assertIn("🏁 【近期剛完賽目標賽事 (近7日內，賽後恢復期參考)】", captured_prompts[0])
        self.assertIn("2 天前完賽", captured_prompts[0])
        self.assertIn("2026 Mother Marathon 北港媽祖盃全國馬拉松", captured_prompts[0])

    def test_run_main_task_uses_extended_activities_when_recent_window_is_crowded(self):
        fake_now = datetime.datetime(2026, 11, 16, 8, 0, 0)
        recent_only_today = [
            {"activityId": 99, "startTimeLocal": "2026-11-16 06:00:00", "activityType": {"typeKey": "running"}, "distance": 5000, "duration": 1500}
        ]
        extended = recent_only_today + [
            {"activityId": 50, "startTimeLocal": "2026-11-15 17:00:00", "activityType": {"typeKey": "running"}, "distance": 12000, "duration": 3600}
        ]
        sent_texts = []

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=recent_only_today), \
             patch.object(main, "fetch_extended_activities", return_value=extended), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=[]), \
             patch.object(main, "get_today_weather_forecast", return_value=None), \
             patch.object(main, "fetch_activity_hr_zones", return_value=None), \
             patch.object(main, "get_open_meteo_weather", return_value=None), \
             patch.object(main, "fetch_activity_splits", return_value=[]), \
             patch.object(main, "generate_coach_advice", return_value=("昨日 12km 表現良好", "models/gemini-4-hydrogen")), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append), \
             patch.object(main, "send_telegram_photo"), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        self.assertEqual(len(sent_texts), 1)
        self.assertIn("12.00km", sent_texts[0])
        self.assertIn("昨日 12km 表現良好", sent_texts[0])

    def test_run_main_task_exits_nonzero_on_fatal_error(self):
        sent_texts = []
        with patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", side_effect=RuntimeError("Auth failed")), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append):
            with self.assertRaises(SystemExit) as ctx:
                main.run_main_task()

        self.assertEqual(ctx.exception.code, 1)
        self.assertEqual(len(sent_texts), 1)
        self.assertIn("❌ Garmin 報表執行錯誤: Auth failed", sent_texts[0])

    def test_run_main_task_appends_api_key_expiry_reminder_to_telegram(self):
        fake_now = datetime.datetime(2027, 11, 20, 4, 0, 0)
        activities = [
            {
                "activityId": 1,
                "startTimeLocal": "2027-11-18 18:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 10000,
                "duration": 3000,
            }
        ]
        sent_texts = []

        with tempfile.TemporaryDirectory() as tmpdir, \
             patch.object(main, "LOCAL_SAVE_DIR", tmpdir), \
             patch.object(main, "GARMIN_PERSONAL_API_KEY", "pk_live_123"), \
             patch.object(main, "GARMIN_API_KEY_EXPIRES_AT", "2027-12-14"), \
             patch.object(main, "GARMIN_API_KEY_REMIND_DAYS", 30), \
             patch.object(main, "get_local_now", return_value=fake_now), \
             patch.object(utils, "get_local_now", return_value=fake_now), \
             patch.object(main, "get_genai_client", return_value=MagicMock()), \
             patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]), \
             patch.object(main, "get_garmin_client", return_value=MagicMock()), \
             patch.object(main, "fetch_recent_activities", return_value=activities), \
             patch.object(main, "fetch_extended_activities", return_value=activities), \
             patch.object(main, "fetch_daily_recovery_metrics", return_value=None), \
             patch.object(main, "fetch_upcoming_races", return_value=[]), \
             patch.object(main, "get_today_weather_forecast", return_value=None), \
             patch.object(main, "generate_rest_day_advice", return_value=("今日休整超補償", "models/gemini-4-hydrogen")), \
             patch.object(main, "send_telegram", side_effect=sent_texts.append), \
             patch.object(main, "send_telegram_photo"), \
             patch.object(main.time, "sleep"):
            main.run_main_task()

        self.assertEqual(len(sent_texts), 1)
        self.assertIn("Garmin API Key 到期提醒", sent_texts[0])
        self.assertIn("2027-12-14", sent_texts[0])
        self.assertIn("剩餘 24 天", sent_texts[0])

    def test_run_main_task_includes_gap_np_stamina_water_and_hr_zone_profile(self):
        fake_now = datetime.datetime(2026, 12, 14, 4, 0, 0)
        activities = [
            {
                "activityId": 25378664540,
                "startTimeLocal": "2026-12-13 05:14:42",
                "activityType": {"typeKey": "running"},
                "distance": 42366.69,
                "duration": 18285.0,
                "movingDuration": 16612.0,
                "averageSpeed": 2.317,
                "maxSpeed": 3.275,
                "averageHR": 143,
                "maxHR": 168,
                "avgPower": 216,
                "maxPower": 373,
                "elevationGain": 262.0,
                "calories": 3129,
            }
        ]
        detail = {
            "summaryDTO": {
                "elapsedDuration": 18485.0,
                "minElevation": 48.0,
                "maxElevation": 187.0,
                "avgGradeAdjustedSpeed": 2.5,
                "normalizedPower": 241,
                "beginPotentialStamina": 98,
                "endPotentialStamina": 12,
                "minAvailableStamina": 10,
                "differenceBodyBattery": -28,
                "waterEstimated": 4286,
                "trainingEffectLabel": "LACTATE_THRESHOLD",
                "aerobicTrainingEffectMessage": "OVERREACHING_14",
            },
            "splitSummaries": [
                {"splitType": "INTERVAL_ACTIVE", "noOfSplits": 4, "distance": 4000, "averageSpeed": 4.0, "averageHR": 166},
                {"splitType": "INTERVAL_REST", "noOfSplits": 4, "distance": 800, "averageSpeed": 2.0, "averageHR": 130},
            ],
        }
        zone_profile = {
            "sport": "DEFAULT",
            "training_method": "HR_RESERVE",
            "lthr": 162,
            "max_hr": 180,
            "zone2_max_hr": 125,
            "zones": [(1, 93, 107), (2, 108, 125), (3, 126, 146), (4, 147, 161), (5, 162, 180)],
        }
        sent_texts = []
        captured_z2 = []
        captured_ai_inputs = []

        def fake_coach(client, models, report_text, zone2_max_hr=None):
            captured_z2.append(zone2_max_hr)
            captured_ai_inputs.append(report_text)
            return ("完整馬拉松深度分析", "models/gemini-4-hydrogen")

        with tempfile.TemporaryDirectory() as tmpdir, contextlib.ExitStack() as stack:
            for ctx in (
                patch.object(main, "LOCAL_SAVE_DIR", tmpdir),
                patch.object(main, "GARMIN_PERSONAL_API_KEY", None),
                patch.object(main, "get_local_now", return_value=fake_now),
                patch.object(utils, "get_local_now", return_value=fake_now),
                patch.object(main, "get_genai_client", return_value=MagicMock()),
                patch.object(main, "detect_candidate_models", return_value=["models/gemini-4-hydrogen"]),
                patch.object(main, "get_garmin_client", return_value=MagicMock()),
                patch.object(main, "fetch_recent_activities", return_value=activities),
                patch.object(main, "fetch_extended_activities", return_value=activities),
                patch.object(main, "fetch_activity_detail", return_value=detail),
                patch.object(main, "fetch_hr_zone_profile", return_value=zone_profile),
                patch.object(main, "fetch_daily_recovery_metrics", return_value=None),
                patch.object(main, "fetch_upcoming_races", return_value=[]),
                patch.object(main, "get_today_weather_forecast", return_value=None),
                patch.object(main, "fetch_activity_hr_zones", return_value=None),
                patch.object(main, "get_open_meteo_weather", return_value=None),
                patch.object(main, "fetch_activity_splits", return_value=[]),
                patch.object(main, "generate_coach_advice", side_effect=fake_coach),
                patch.object(main, "send_telegram", side_effect=sent_texts.append),
                patch.object(main, "send_telegram_photo"),
                patch.object(main.time, "sleep"),
            ):
                stack.enter_context(ctx)
            main.run_main_task()

        self.assertEqual(captured_z2, [125])
        msg = sent_texts[0]
        ai_input = captured_ai_inputs[0]
        # Telegram 手機版精簡乾淨：不含 models/ 前綴、靜態 HR 區間表或原始英文 Enum
        self.assertIn("每日訓練分析報表 - gemini-4-hydrogen】", msg)
        self.assertNotIn("手錶跑步心率區間", msg)
        self.assertNotIn("OVERREACHING_14", msg)
        self.assertIn("[昨日主分析]", msg)
        self.assertIn("等效平地(GAP) 6:40", msg)
        self.assertIn("NP 241W", msg)
        self.assertIn("體力 98%→12% (最低 10%)", msg)
        self.assertIn("電量 -28%", msg)
        self.assertIn("流汗失水 4286mL", msg)
        self.assertIn("海拔範圍 48~187m", msg)
        self.assertIn("移動 4h37m / 總計 5h05m (停等 31.2m)", msg)
        self.assertIn("主效益: 乳酸閾值", msg)
        self.assertNotIn("LACTATE_THRESHOLD", msg)
        self.assertIn("⛰️ 爬升效率: EP 45.0 | EPH 8.8 (移動 9.8)", msg)
        self.assertNotIn("近28日越野/爬坡 EPH 基準", msg)
        self.assertIn("主課表/Active: 4段 | 4.00km", msg)
        # AI 完整上下文保留詳細手錶心率區間與負荷代碼供判讀
        self.assertIn("手錶跑步心率區間 (HR_RESERVE | LTHR 162 | Max 180 bpm)", ai_input)
        self.assertIn("⛰️ 【近28日越野/爬坡 EPH 基準", ai_input)
        self.assertIn("OVERREACHING_14", ai_input)
        self.assertIn("LACTATE_THRESHOLD", ai_input)

    def test_edge_service_bootstrap_dedup_notes_and_ingest(self):
        # 未設定 URL/Secret 時優雅跳過，不發網路請求
        with patch.object(edge_service.requests, "get") as mock_get, patch.object(edge_service.requests, "post") as mock_post:
            self.assertEqual(edge_service.fetch_edge_bootstrap("", ""), {})
            self.assertFalse(edge_service.push_edge_ingest({"a": 1}, "", ""))
            mock_get.assert_not_called()
            mock_post.assert_not_called()

        # 正常設定時帶入 X-Coach-Secret Header
        mock_get_resp = MagicMock()
        mock_get_resp.status_code = 200
        mock_get_resp.json.return_value = {"races": [], "notes": [], "overrides": {"runner_pb": "3:40"}}
        mock_post_resp = MagicMock()
        mock_post_resp.status_code = 200
        with patch.object(edge_service.requests, "get", return_value=mock_get_resp) as mget, patch.object(
            edge_service.requests, "post", return_value=mock_post_resp
        ) as mpost:
            boot = edge_service.fetch_edge_bootstrap("https://edge.example.workers.dev/", "sec-1")
            self.assertEqual(boot["overrides"]["runner_pb"], "3:40")
            mget.assert_called_once()
            self.assertTrue(edge_service.push_edge_ingest({"daily_metrics": {"date": "2026-12-14"}}, "https://edge.example.workers.dev", "sec-1"))
            mpost.assert_called_once()

        # 驗證 extra_races 與 TARGET_RACES 去重並合併 elevation_gain_m
        fake_now = datetime.datetime(2026, 12, 14, 8, 0, 0)
        with patch.object(garmin_service, "get_local_now", return_value=fake_now), patch.object(
            garmin_service, "TARGET_RACES", "2027-01-10|Kaohsiung Fubon Marathon|42.2"
        ), patch.object(garmin_service, "RACES_CONFIG_PATH", "__nonexistent_races__.json"):
            merged = garmin_service.fetch_upcoming_races(
                None,
                months_ahead=3,
                extra_races=[
                    {"date": "2027-01-10", "title": "Kaohsiung Fubon Marathon", "distance_km": 42.2, "elevation_gain_m": 120},
                    {"date": "2027-02-14", "title": "山徑百K模擬賽", "distance_km": 50.0, "elevation_gain_m": 2200},
                ],
            )
            self.assertEqual(len(merged), 2)
            self.assertEqual(merged[0]["elevation_gain_m"], 120.0)
            formatted_races = utils.format_upcoming_races(merged)
            self.assertIn("+2200m (EP 72.0)", formatted_races)

            filtered = garmin_service.fetch_upcoming_races(
                None,
                months_ahead=3,
                extra_races=merged,
                deleted_races=[{"date": "2027-01-10", "title": "Kaohsiung Fubon Marathon"}],
            )
            self.assertEqual([r["title"] for r in filtered], ["山徑百K模擬賽"])

        payload = main._build_edge_ingest_payload(
            today_date_str="2026-12-14",
            vo2_trend=None,
            fitness_age_data=None,
            recovery_metrics=None,
            acwr_data={"acwr": 1.1},
            mileage_data={"run_km_7d": 30.0, "run_km_28d_weekly_avg": 25.0},
            ai_full_text="## ctx A$\\to$B",
            ai_advice="**adv** 1$\\rightarrow$2",
            hr_zone_profile_str="",
            eph_baseline_str="",
            candidate_models=["models/gemini-4-hydrogen", "models/gemini-3.0-flash"],
        )
        self.assertEqual(payload["candidate_models"], ["gemini-4-hydrogen", "gemini-3.0-flash"])
        self.assertEqual(payload["ai_advice"], "adv 1→2")
        self.assertEqual(payload["ai_advice_summary"], "adv 1→2")
        self.assertEqual(payload["ai_full_text"], "ctx A→B")

        # 驗證主觀筆記格式化
        notes_str = utils.format_runner_notes([
            {"note_date": "2026-12-14", "until_date": "2026-12-14", "note_type": "note", "content": "左小腿微痠"},
            {"note_date": "2026-12-16", "until_date": "2026-12-18", "note_type": "blackout", "content": "台北出差"},
        ])
        self.assertIn("[體感筆記] 2026-12-14: 左小腿微痠", notes_str)
        self.assertIn("[行程/鎖休] 2026-12-16~2026-12-18: 台北出差", notes_str)

        # 驗證雲端跨週期體能基準格式化（少於 2 日略過，>=2 日輸出完整摘要）
        self.assertEqual(utils.format_cloud_history_summary({"days_recorded": 1, "avg_hrv_90d": 50}), "")
        hist_str = utils.format_cloud_history_summary({
            "days_recorded": 45,
            "first_date": "2026-11-01",
            "last_date": "2026-12-14",
            "min_vo2max_90d": 49.0,
            "peak_vo2max_90d": 51.4,
            "avg_hrv_90d": 52.3,
            "avg_rhr_90d": 51.0,
            "peak_run_km_7d": 68.5,
            "peak_acwr_90d": 1.24,
            "avg_eph_90d": 9.3,
            "peak_ep_90d": 72.0,
        })
        self.assertIn("D1 近 45 日歸檔：2026-11-01~2026-12-14", hist_str)
        self.assertIn("VO2Max 49.0~51.4", hist_str)
        self.assertIn("山路均 9.3 EPH", hist_str)

        # 驗證 runner_pb 覆寫會同步注入 ai_service Prompt
        mock_ai_client = MagicMock()
        captured_pb_prompts = []
        mock_ai_resp = MagicMock()
        mock_ai_resp.text = "Advice"
        mock_ai_client.models.generate_content.side_effect = (
            lambda model, contents: (captured_pb_prompts.append(contents), mock_ai_resp)[1]
        )
        ai_service.generate_coach_advice(mock_ai_client, ["models/m1"], "report", zone2_max_hr=125, runner_pb="3:38")
        ai_service.generate_rest_day_advice(mock_ai_client, ["models/m1"], "report", zone2_max_hr=125, runner_pb="3:38")
        self.assertIn("全馬 PB 3:38", captured_pb_prompts[0])
        self.assertIn("全馬 PB 3:38", captured_pb_prompts[1])

    def test_code_review_edge_cases_weather_chart_decoupling_models_and_running_type(self):
        # 1. Open-Meteo 陣列缺漏或為 None 時不應拋出 IndexError
        today_str = utils.get_local_now().date().isoformat()
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {
            "hourly": {
                "time": [f"{today_str}T06:00", f"{today_str}T16:00"],
                "temperature_2m": None,
                "relative_humidity_2m": [80],  # 短陣列，idx=1 應安全回傳 None
                "apparent_temperature": [20.0, 25.0],
                "wind_speed_10m": [5.0, 8.0],
                "weather_code": [0, 3],
            }
        }
        with patch.object(weather_service.requests, "get", return_value=mock_resp):
            slots = weather_service.get_today_weather_forecast(25.03, 121.56)
            om = weather_service.get_open_meteo_weather(25.03, 121.56, f"{today_str} 16:00:00")
        self.assertIsNotNone(slots)
        self.assertIsNone(slots[1]["humidity"])
        self.assertIsNone(om["temperature"])

        # 2. 分圈圖表含 0 / None 心率時可安全繪圖不報錯
        with tempfile.TemporaryDirectory() as tmpdir:
            chart_path = os.path.join(tmpdir, "laps_zero_hr.png")
            ok = chart_service.generate_laps_trend_chart(
                [
                    {"distance": 1000, "duration": 300, "averageSpeed": 3.33, "averageHR": 145},
                    {"distance": 500, "duration": 180, "averageSpeed": 2.77, "averageHR": 0},
                    {"distance": 1000, "duration": 305, "averageSpeed": 3.28, "averageHR": None},
                ],
                save_path=chart_path,
            )
            self.assertTrue(ok)
            self.assertTrue(os.path.exists(chart_path))

        # 3. 解耦率在僅單半程有功率時統一退回速度版 EF，避免跨單位失真
        mixed_pwr_laps = [
            {"distance": 1000, "duration": 300, "averageHR": 140, "avgPower": 250},
            {"distance": 1000, "duration": 300, "averageHR": 140, "avgPower": 250},
            {"distance": 1000, "duration": 300, "averageHR": 140, "avgPower": 0},
            {"distance": 1000, "duration": 300, "averageHR": 140, "avgPower": 0},
        ]
        dec = utils.calculate_aerobic_decoupling(mixed_pwr_laps)
        self.assertIsNotNone(dec)
        self.assertFalse(dec["is_power"])
        self.assertEqual(dec["decoupling_pct"], 0.0)

        # 4. detect_candidate_models 僅從 gemini- 前綴抽取版號，避免日期代號誤排序
        def _mk(name):
            m = MagicMock()
            m.name = name
            m.supported_actions = ["generateContent"]
            return m

        mock_ai = MagicMock()
        mock_ai.models.list.return_value = [
            _mk("models/gemini-4-hydrogen"),
            _mk("models/gemini-exp-1206-flash"),
            _mk("models/gemini-2.5-flash"),
        ]
        cands = ai_service.detect_candidate_models(mock_ai)
        self.assertEqual(cands[0], "models/gemini-4-hydrogen")

        # 5. virtual_run / treadmill 等跑步衍生類型皆應顯示配速
        vr_summary = utils.format_activity_summary({
            "startTimeLocal": "2026-12-14 06:00:00",
            "activityType": {"typeKey": "virtual_run"},
            "distance": 10000,
            "duration": 3000,
            "averageSpeed": 3.333,
        })
        self.assertIn("跑步 (virtual_run)", vr_summary)
        self.assertIn("配速", vr_summary)

    def test_phase4b_smart_alerts_and_formatting(self):
        # 無異常時不應輸出警示區塊
        normal_alerts = utils.evaluate_recovery_alerts(
            {"acwr": 1.05},
            {"spo2_avg": 97.0, "spo2_min": 94, "body_battery_wake": 80, "hrv_status": "BALANCED", "hrv_last_night": 60, "hrv_baseline_low": 45},
            recent_metrics=[{"date": "2026-12-13", "hrv": 60, "hrv_status": "BALANCED"}],
            today_date_str="2026-12-14",
        )
        self.assertEqual(normal_alerts, [])
        self.assertEqual(utils.format_recovery_alerts(normal_alerts), "")

        # 觸發 ACWR >= 1.35、低血氧、低起床電量，以及跨今日 + 歷史 2 筆連續 LOW HRV (排除同日重複列並於正常日中止)
        alerts = utils.evaluate_recovery_alerts(
            {"acwr": 1.42},
            {"spo2_avg": 91.5, "spo2_min": 88, "body_battery_wake": 28, "hrv_status": "LOW", "hrv_last_night": 34, "hrv_baseline_low": 42},
            recent_metrics=[
                {"date": "2026-12-14", "hrv": 34, "hrv_status": "LOW"},
                {"date": "2026-12-13", "hrv": 38, "hrv_status": "BALANCED"},
                {"date": "2026-12-12", "hrv": 40, "hrv_status": "LOW"},
                {"date": "2026-12-11", "hrv": 58, "hrv_status": "BALANCED"},
                {"date": "2026-12-10", "hrv": 30, "hrv_status": "LOW"},
            ],
            today_date_str="2026-12-14",
        )
        self.assertEqual(len(alerts), 4)
        formatted = utils.format_recovery_alerts(alerts)
        self.assertIn("🚨 【異常恢復預警 (Smart Alert)】", formatted)
        self.assertIn("ACWR 達 1.42", formatted)
        self.assertIn("夜間血氧偏低", formatted)
        self.assertIn("起床身體電量僅 28%", formatted)
        self.assertIn("HRV 已連續 3 日偏低", formatted)

    def test_phase4b_weekly_digest_and_formatting(self):
        ref_now = datetime.datetime(2026, 12, 14, 6, 0, 0)  # 週一
        activities = [
            # 本日 (不計入 D-7~D-1)
            {"activityId": 99, "startTimeLocal": "2026-12-14 05:10:00", "activityType": {"typeKey": "running"}, "distance": 5000, "duration": 1500, "elevationGain": 20, "activityTrainingLoad": 50},
            # D-7 ~ D-1: 25 km 跑 + 1 次交叉訓練；重複 ID 應只算一次
            {"activityId": 1, "startTimeLocal": "2026-12-13 06:00:00", "activityType": {"typeKey": "running"}, "distance": 15000, "duration": 5400, "elevationGain": 220, "activityTrainingLoad": 180},
            {"activityId": 1, "startTimeLocal": "2026-12-13 06:00:00", "activityType": {"typeKey": "running"}, "distance": 15000, "duration": 5400, "elevationGain": 220, "activityTrainingLoad": 180},
            {"activityId": 2, "startTimeLocal": "2026-12-10 19:00:00", "activityType": {"typeKey": "trail_running"}, "distance": 10000, "duration": 4200, "elevationGain": 310, "activityTrainingLoad": 140},
            {"activityId": 3, "startTimeLocal": "2026-12-09 20:00:00", "activityType": {"typeKey": "indoor_cycling"}, "distance": 12000, "duration": 2400, "elevationGain": 0, "activityTrainingLoad": 20},
            # D-14 ~ D-8: 20 km 跑 (+25% WoW)
            {"activityId": 4, "startTimeLocal": "2026-12-04 06:00:00", "activityType": {"typeKey": "running"}, "distance": 20000, "duration": 7200, "elevationGain": 100, "activityTrainingLoad": 200},
        ]
        recent_metrics = [
            {"date": "2026-12-14", "hrv": 99, "rhr": 40, "sleep_score": 99, "body_battery_wake": 99},  # 本日 (應排除)
            {"date": "2026-12-13", "hrv": 52, "rhr": 50, "sleep_score": 82, "body_battery_wake": 78},
            {"date": "2026-12-12", "hrv": 56, "rhr": 48, "sleep_score": 86, "body_battery_wake": 84},
            {"date": "2026-12-06", "hrv": 10, "rhr": 70, "sleep_score": 10, "body_battery_wake": 10},  # 超過7日 (應排除)
        ]
        digest = utils.calculate_weekly_digest(activities, recent_metrics=recent_metrics, reference_now=ref_now)
        self.assertIsNotNone(digest)
        self.assertEqual(digest["start_date"], "2026-12-07")
        self.assertEqual(digest["end_date"], "2026-12-13")
        self.assertEqual(digest["run_km"], 25.0)
        self.assertEqual(digest["prev_run_km"], 20.0)
        self.assertEqual(digest["wow_pct"], 25.0)
        self.assertEqual(digest["run_count"], 2)
        self.assertEqual(digest["cross_count"], 1)
        self.assertEqual(digest["elev_gain_m"], 530)
        self.assertEqual(digest["total_load"], 340)
        self.assertEqual(digest["avg_hrv"], 54.0)
        self.assertEqual(digest["avg_rhr"], 49.0)
        self.assertEqual(digest["avg_sleep_score"], 84.0)
        self.assertEqual(digest["avg_bb_wake"], 81.0)

        text = utils.format_weekly_digest(digest)
        self.assertIn("📅 【上週訓練週報總結 (2026-12-07 ~ 2026-12-13)】", text)
        self.assertIn("週跑量 25.00 km (較前週 +25% ⚠️ 增幅>10%)", text)
        self.assertIn("均 HRV 54ms | 均 RHR 49bpm | 均睡分 84 | 均起床電量 81%", text)
        self.assertEqual(utils.format_weekly_digest(None), "")

    def test_phase4b_edge_ingest_payload_body_battery_and_stress(self):
        payload = main._build_edge_ingest_payload(
            today_date_str="2026-12-14",
            vo2_trend={"latest": 51.0},
            fitness_age_data={"fitness_age": 40.1},
            recovery_metrics={
                "resting_hr": 52,
                "hrv_last_night": 54,
                "hrv_status": "BALANCED",
                "sleep_score": 76,
                "sleep_seconds": 25200,
                "spo2_avg": 96.0,
                "body_battery_wake": 74,
                "stress_avg": 32,
            },
            acwr_data={"acwr": 1.02},
            mileage_data={"run_km_7d": 42.0, "run_km_28d_weekly_avg": 40.0},
            ai_full_text="報告內容",
            ai_advice="建議內容",
            hr_zone_profile_str="",
            eph_baseline_str="",
        )
        dm = payload["daily_metrics"]
        self.assertEqual(dm["body_battery_wake"], 74)
        self.assertEqual(dm["stress_avg"], 32)

    def test_phase4b_monday_weekly_and_alert_in_main_flow(self):
        monday_now = datetime.datetime(2026, 12, 14, 6, 0, 0)
        acts = [
            {
                "activityId": 2001,
                "activityName": "週日長距離",
                "startTimeLocal": "2026-12-13 06:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 15000.0,
                "duration": 5400.0,
                "movingDuration": 5350.0,
                "averageSpeed": 2.78,
                "maxSpeed": 3.2,
                "averageHR": 144.0,
                "maxHR": 162.0,
                "calories": 950.0,
                "elevationGain": 120.0,
                "elevationLoss": 115.0,
                "activityTrainingLoad": 190.0,
            },
            {
                "activityId": 2000,
                "activityName": "前週跑步",
                "startTimeLocal": "2026-12-05 06:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 10000.0,
                "duration": 3600.0,
                "averageSpeed": 2.78,
                "averageHR": 140.0,
                "activityTrainingLoad": 110.0,
            },
        ]

        mock_garmin = MagicMock()
        edge_boot = {
            "overrides": {},
            "notes": [],
            "history_summary": "",
            "recent_metrics": [
                {"date": "2026-12-13", "hrv": 35, "hrv_status": "LOW", "rhr": 53, "sleep_score": 68, "body_battery_wake": 40},
                {"date": "2026-12-12", "hrv": 34, "hrv_status": "LOW", "rhr": 54, "sleep_score": 66, "body_battery_wake": 38},
            ],
        }
        rec_metrics = {
            "resting_hr": 54,
            "rhr_7d_avg": 51,
            "hrv_last_night": 32,
            "hrv_status": "LOW",
            "hrv_baseline_low": 44,
            "body_battery_wake": 29,
            "stress_avg": 48,
            "sleep_seconds": 21600,
            "sleep_score": 64,
            "spo2_avg": 92.0,
            "spo2_min": 89,
        }
        laps = [
            {"distance": 5000, "duration": 1800, "averageSpeed": 2.78, "averageHR": 140, "elevationGain": 40},
            {"distance": 5000, "duration": 1800, "averageSpeed": 2.78, "averageHR": 145, "elevationGain": 40},
            {"distance": 5000, "duration": 1800, "averageSpeed": 2.78, "averageHR": 147, "elevationGain": 40},
        ]
        sent_texts = []

        from contextlib import ExitStack
        with ExitStack() as stack:
            tmpdir = stack.enter_context(tempfile.TemporaryDirectory())
            patches = [
                patch.object(main, "LOCAL_SAVE_DIR", tmpdir),
                patch.object(main, "get_local_now", return_value=monday_now),
                patch.object(utils, "get_local_now", return_value=monday_now),
                patch.object(main, "get_garmin_client", return_value=mock_garmin),
                patch.object(main, "fetch_recent_activities", return_value=acts),
                patch.object(main, "fetch_extended_activities", return_value=acts),
                patch.object(main, "fetch_daily_recovery_metrics", return_value=rec_metrics),
                patch.object(main, "fetch_vo2max_trend", return_value={"latest": 51.0, "first": 50.9, "delta": 0.1, "latest_date": "2026-12-13", "count": 2}),
                patch.object(main, "fetch_hr_zone_profile", return_value=None),
                patch.object(main, "fetch_fitness_age", return_value={"fitness_age": 40.5}),
                patch.object(main, "fetch_edge_bootstrap", return_value=edge_boot),
                patch.object(main, "fetch_upcoming_races", return_value=[]),
                patch.object(main, "get_today_weather_forecast", return_value=[]),
                patch.object(main, "fetch_activity_detail", return_value=None),
                patch.object(main, "fetch_activity_fit_session", return_value=None),
                patch.object(main, "fetch_activity_splits", return_value=laps),
                patch.object(main, "fetch_activity_hr_zones", return_value=[]),
                patch.object(main, "get_open_meteo_weather", return_value=None),
                patch.object(main, "get_genai_client", return_value=MagicMock()),
                patch.object(main, "detect_candidate_models", return_value=["models/gemini-2.5-flash"]),
                patch.object(main, "generate_coach_advice", return_value=("請減量休息", "models/gemini-2.5-flash")),
                patch.object(main, "generate_all_telemetry_charts", return_value=[]),
                patch.object(main, "send_telegram_photo"),
                patch.object(main, "send_telegram", side_effect=sent_texts.append),
                patch.object(main.time, "sleep"),
            ]
            for p in patches:
                stack.enter_context(p)
            mock_ingest = stack.enter_context(patch.object(main, "push_edge_ingest", return_value=True))
            main.run_main_task()

        combined_tg = "\n".join(sent_texts)
        self.assertIn("🚨 【異常恢復預警 (Smart Alert)】", combined_tg)
        self.assertIn("起床身體電量僅 29%", combined_tg)
        self.assertIn("HRV 已連續 3 日偏低", combined_tg)
        self.assertIn("📅 【上週訓練週報總結 (2026-12-07 ~ 2026-12-13)】", combined_tg)
        self.assertIn("較前週 +50% ⚠️ 增幅>10%", combined_tg)

        mock_ingest.assert_called_once()
        ingested = mock_ingest.call_args.args[0]
        self.assertEqual(ingested["daily_metrics"]["body_battery_wake"], 29)
        self.assertEqual(ingested["daily_metrics"]["stress_avg"], 48)
        self.assertTrue(len(ingested["alerts"]) >= 1)
        self.assertIn("day_run_km", ingested["daily_metrics"])

    def test_calculate_day_run_km_dedups_and_sums_multi_run_day(self):
        day_acts = [
            {"activityId": 1, "startTimeLocal": "2026-12-13 06:00:00", "activityType": {"typeKey": "running"}, "distance": 10200},
            {"activityId": 1, "startTimeLocal": "2026-12-13 06:00:00", "activityType": {"typeKey": "running"}, "distance": 10200},
            {"activityId": 2, "startTimeLocal": "2026-12-13 19:00:00", "activityType": {"typeKey": "treadmill_running"}, "distance": 5100},
            {"activityId": 3, "startTimeLocal": "2026-12-13 20:00:00", "activityType": {"typeKey": "cycling"}, "distance": 20000},
        ]
        self.assertEqual(main.calculate_day_run_km(day_acts, "2026-12-13"), 15.3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
