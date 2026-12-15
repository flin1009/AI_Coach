import base64
import contextlib
import datetime
import importlib
import io
import json
import os
import sys
import tempfile
import types
import unittest
import zipfile
from unittest.mock import MagicMock, patch

# Ensure project root is importable
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Provide lightweight stub for google.genai when running tests in environments without google-genai installed
if "google" not in sys.modules:
    google_pkg = types.ModuleType("google")
    google_pkg.__path__ = []
    sys.modules["google"] = google_pkg
if "google.genai" not in sys.modules:
    genai_mod = types.ModuleType("google.genai")
    genai_mod.Client = MagicMock()
    sys.modules["google.genai"] = genai_mod
    sys.modules["google"].genai = genai_mod

import config
import utils
import garmin_service
import weather_service
import edge_service
import ai_service
import notifier
import chart_service
import main


class TestConfig(unittest.TestCase):
    def test_empty_env_vars_fallback_to_defaults(self):
        env_overrides = {
            "RUNNER_NAME": "",
            "RUNNER_BIRTH_YEAR": "   ",
            "RUNNER_PB": "",
            "ZONE2_MAX_HR": "",
            "TZ_OFFSET_HOURS": "",
            "ACTIVITIES_COUNT": "",
            "DEFAULT_LAT": "",
            "DEFAULT_LON": "",
        }
        with patch.dict(os.environ, env_overrides, clear=False):
            reloaded = importlib.reload(config)
            self.assertEqual(reloaded.RUNNER_NAME, "Runner")
            self.assertEqual(reloaded.RUNNER_BIRTH_YEAR, 1985)
            self.assertEqual(reloaded.RUNNER_PB, "3:45")
            self.assertEqual(reloaded.ZONE2_MAX_HR, 140)
            self.assertEqual(reloaded.TZ_OFFSET_HOURS, 8)
            self.assertEqual(reloaded.ACTIVITIES_COUNT, 7)
            self.assertAlmostEqual(reloaded.DEFAULT_LAT, 25.03)
            self.assertAlmostEqual(reloaded.DEFAULT_LON, 121.56)

        importlib.reload(config)

    def test_zero_string_env_var_is_preserved(self):
        with patch.dict(os.environ, {"TZ_OFFSET_HOURS": "0"}, clear=False):
            reloaded = importlib.reload(config)
            self.assertEqual(reloaded.TZ_OFFSET_HOURS, 0)
        importlib.reload(config)


class TestUtils(unittest.TestCase):
    def test_check_activity_recency_uses_local_now(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        with patch.object(utils, "get_local_now", return_value=fake_now):
            is_recent, diff = utils.check_activity_recency("2026-11-15 20:00:00", max_hours=26)
            self.assertTrue(is_recent)
            self.assertAlmostEqual(diff, 8.0)

            is_recent_old, diff_old = utils.check_activity_recency("2026-11-15 01:00:00", max_hours=26)
            self.assertFalse(is_recent_old)
            self.assertAlmostEqual(diff_old, 27.0)

    def test_select_yesterday_activity_prefers_main_run_and_ignores_today(self):
        # 即使排程延遲至 08:00 才跑且跑者今日 06:00 已晨跑，仍應精準鎖定「昨日」的主跑步課表
        fake_now = datetime.datetime(2026, 11, 16, 8, 0, 0)
        activities = [
            {
                "activityId": 3,
                "startTimeLocal": "2026-11-16 06:00:00",
                "activityType": {"typeKey": "running"},
                "distance": 5000,
                "duration": 1500,
            },
            {
                "activityId": 2,
                "startTimeLocal": "2026-11-15 21:15:00",
                "activityType": {"typeKey": "walking"},
                "distance": 1200,
                "duration": 900,
            },
            {
                "activityId": 1,
                "startTimeLocal": "2026-11-15 05:30:00",
                "activityType": {"typeKey": "running"},
                "distance": 15000,
                "duration": 4500,
            },
        ]
        primary, others, history, diff = utils.select_yesterday_activity(activities, reference_now=fake_now)
        self.assertEqual(primary["activityId"], 1)
        self.assertEqual(len(others), 1)
        self.assertEqual(others[0]["activityId"], 2)
        self.assertEqual([a["activityId"] for a in history], [2, 1])
        self.assertAlmostEqual(diff, 26.5)

    def test_select_yesterday_activity_rest_day(self):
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
        primary, others, history, diff = utils.select_yesterday_activity(activities, reference_now=fake_now)
        self.assertIsNone(primary)
        self.assertEqual(others, [])
        self.assertEqual(len(history), 1)
        self.assertAlmostEqual(diff, 34.0)

    def test_select_yesterday_activity_dedups_and_sorts_newest_first(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        activities = [
            {"activityId": 1, "startTimeLocal": "2026-11-12 18:00:00", "activityType": {"typeKey": "running"}, "distance": 5000, "duration": 1500},
            {"activityId": 2, "startTimeLocal": "2026-11-14 18:00:00", "activityType": {"typeKey": "running"}, "distance": 8000, "duration": 2400},
            {"activityId": 2, "startTimeLocal": "2026-11-14 18:00:00", "activityType": {"typeKey": "running"}, "distance": 8000, "duration": 2400},
        ]
        primary, _, history, diff = utils.select_yesterday_activity(activities, reference_now=fake_now)
        self.assertIsNone(primary)
        self.assertEqual([a["activityId"] for a in history], [2, 1])
        self.assertAlmostEqual(diff, 34.0)

    def test_calculate_acwr_zones_and_excludes_today(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        activities = [
            # 今日 (D) 活動不應計入「截至昨日」的 ACWR
            {"startTimeLocal": "2026-11-16 01:00:00", "activityTrainingLoad": 500},
        ]
        # 28 days of baseline load up to yesterday: 120 in recent 7 days + 300 prior
        for day_offset in [2, 5, 10, 17, 24]:
            dt = fake_now - datetime.timedelta(days=day_offset)
            load = 60 if day_offset < 7 else 100
            activities.append({
                "startTimeLocal": dt.strftime("%Y-%m-%d %H:%M:%S"),
                "activityTrainingLoad": load,
            })
        res = utils.calculate_acwr(activities, reference_now=fake_now)
        self.assertEqual(res["acute_load"], 120)
        self.assertEqual(res["chronic_load"], 105)  # (120 + 300) / 4 = 105
        self.assertEqual(res["status_zone"], "optimal")

    def test_calculate_rolling_mileage_and_laps_distance_formatting(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        activities = [
            {"activityId": 99, "startTimeLocal": "2026-11-16 01:00:00", "activityType": {"typeKey": "running"}, "distance": 50000},
            {"activityId": 1, "startTimeLocal": "2026-11-14 18:00:00", "activityType": {"typeKey": "running"}, "distance": 10000},
            {"activityId": 1, "startTimeLocal": "2026-11-14 18:00:00", "activityType": {"typeKey": "running"}, "distance": 10000},
            {"activityId": 2, "startTimeLocal": "2026-11-11 18:00:00", "activityType": {"typeKey": "walking"}, "distance": 8000},
            {"activityId": 3, "startTimeLocal": "2026-10-25 06:00:00", "activityType": {"typeKey": "treadmill_running"}, "distance": 14000},
        ]
        m = utils.calculate_rolling_mileage(activities, reference_now=fake_now)
        self.assertAlmostEqual(m["run_km_7d"], 10.0)
        self.assertEqual(m["run_count_7d"], 1)
        self.assertAlmostEqual(m["run_km_28d_weekly_avg"], 6.0)  # (10 + 14) / 4

        laps_text = utils.format_laps_table([
            {"lapIndex": 0, "distance": 1000, "averageSpeed": 3.33, "averageHR": 145, "elevationGain": 2, "averageRunCadence": 176, "duration": 300},
            {"lapIndex": 1, "distance": 195, "averageSpeed": 3.50, "averageHR": 160, "elevationGain": 0, "averageRunCadence": 182, "duration": 56},
        ])
        self.assertIn("L01: 1.00km |", laps_text)
        self.assertIn("L02: 195m |", laps_text)

        # > 20 圈自動彙整為每 5km 區段，避免全馬/百K爆版
        marathon_laps = [
            {"lapIndex": i, "distance": 1000, "averageSpeed": 3.33, "averageHR": 150, "elevationGain": 5, "averageRunCadence": 176, "duration": 300}
            for i in range(42)
        ] + [{"lapIndex": 42, "distance": 195, "averageSpeed": 3.50, "averageHR": 162, "elevationGain": 0, "averageRunCadence": 180, "duration": 56}]
        grouped_text = utils.format_laps_table(marathon_laps)
        self.assertIn("每5km彙整，共 43 圈", grouped_text)
        self.assertIn("0.0~5.0km:", grouped_text)
        self.assertIn("5.0~10.0km:", grouped_text)
        self.assertNotIn("EPH", grouped_text)
        self.assertNotIn("L42:", grouped_text)

        grouped_ai = utils.format_laps_table(marathon_laps, include_eph=True)
        self.assertIn("EPH", grouped_ai)

    def test_format_recovery_metrics_compact_hides_normal_spo2_and_alerts_on_low(self):
        normal_rec = {
            "resting_hr": 52,
            "resting_hr_7d_avg": 51,
            "body_battery_wake": 84,
            "body_battery": 60,
            "stress_avg": 25,
            "hrv_last_night": 55,
            "hrv_5min_high": 80,
            "hrv_status": "BALANCED",
            "hrv_trend_desc": "連升 2 天",
            "sleep_seconds": 26100,
            "sleep_score": 85,
            "sleep_deep_seconds": 5400,
            "sleep_rem_seconds": 5400,
            "sleep_respiration": 14.0,
            "sleep_feedback": "POSITIVE_LONG_AND_DEEP",
            "spo2_avg": 96.0,
            "spo2_min": 91,
            "daily_steps": 9000,
        }
        compact_normal = utils.format_recovery_metrics(normal_rec, compact=True)
        self.assertIn("RHR 52 (7d 51)", compact_normal)
        self.assertIn("深睡 1h 30m + REM 1h 30m", compact_normal)
        self.assertNotIn("最高5m", compact_normal)
        self.assertNotIn("呼吸", compact_normal)
        self.assertNotIn("血氧", compact_normal)
        self.assertNotIn("日常步數", compact_normal)
        self.assertNotIn("POSITIVE_LONG_AND_DEEP", compact_normal)

        full_normal = utils.format_recovery_metrics(normal_rec, compact=False)
        self.assertIn("評價 POSITIVE_LONG_AND_DEEP", full_normal)

        low_spo2_rec = dict(normal_rec, spo2_avg=92.0, spo2_min=86)
        compact_warn = utils.format_recovery_metrics(low_spo2_rec, compact=True)
        self.assertIn("⚠️ 血氧偏低警示: 均 92% | 最低 86%", compact_warn)

    def test_calculate_vdot_paces(self):
        res = utils.calculate_vdot_paces("3:45")
        self.assertGreater(res["vdot"], 38.0)
        self.assertLess(res["vdot"], 45.0)
        self.assertNotEqual(res["m_pace"], "N/A")
        self.assertNotEqual(res["t_pace"], "N/A")

    def test_calculate_aerobic_decoupling_steady_and_interval(self):
        steady_laps = [
            {"distance": 1000, "duration": 330, "averageHR": 140} for _ in range(4)
        ] + [
            {"distance": 1000, "duration": 330, "averageHR": 147} for _ in range(4)
        ] + [
            {"distance": 200, "duration": 70, "averageHR": 145}
        ]
        res = utils.calculate_aerobic_decoupling(steady_laps)
        self.assertIsNotNone(res)
        self.assertTrue(res["is_steady_state"])
        self.assertAlmostEqual(res["split_lap_x"], 4.5)
        self.assertGreater(res["decoupling_pct"], 0)

        formatted_steady = utils.format_aerobic_decoupling(res)
        self.assertIn("前半程 vs 後半程配速: 5:30 → 5:31", formatted_steady)
        self.assertIn("Positive Split", formatted_steady)

        even_laps = [
            {"distance": 1000, "duration": 330, "averageHR": 140} for _ in range(4)
        ] + [
            {"distance": 1000, "duration": 330, "averageHR": 145} for _ in range(4)
        ]
        formatted_even = utils.format_aerobic_decoupling(utils.calculate_aerobic_decoupling(even_laps))
        self.assertIn("5:30 → 5:30", formatted_even)
        self.assertIn("Even Split", formatted_even)

        # 後半程加速 (Negative Split) + 功率欄位存在時仍須正確顯示配速變化
        neg_split_laps = [
            {"distance": 1000, "duration": 320, "averageHR": 145, "avgPower": 260} for _ in range(3)
        ] + [
            {"distance": 1000, "duration": 300, "averageHR": 152, "avgPower": 280} for _ in range(3)
        ]
        neg_res = utils.calculate_aerobic_decoupling(neg_split_laps)
        formatted_neg = utils.format_aerobic_decoupling(neg_res)
        self.assertIn("5:20 → 5:00", formatted_neg)
        self.assertIn("Negative Split", formatted_neg)

        interval_laps = [
            {"distance": 1000, "duration": 220, "averageHR": 172},  # 4.55 m/s
            {"distance": 400, "duration": 180, "averageHR": 135},   # 2.22 m/s
            {"distance": 1000, "duration": 220, "averageHR": 175},
            {"distance": 400, "duration": 180, "averageHR": 138},
            {"distance": 1000, "duration": 220, "averageHR": 178},
        ]
        interval_res = utils.calculate_aerobic_decoupling(interval_laps)
        self.assertIsNotNone(interval_res)
        self.assertFalse(interval_res["is_steady_state"])
        self.assertIn("非穩態/間歇課表僅供參考", interval_res["status_desc"])

    def test_clean_ai_text(self):
        self.assertEqual(utils.clean_ai_text(r"A $\rightarrow$ B \to C"), "A → B → C")
        self.assertEqual(
            utils.clean_ai_text("### 賽後復盤\n  * **訓練型態判定**：**正式賽事**\n負荷 2 * 3 與 snake_case"),
            "賽後復盤\n  • 訓練型態判定：正式賽事\n負荷 2 * 3 與 snake_case",
        )

    def test_format_upcoming_races_excludes_past_and_formats_yesterday_context(self):
        races = [
            {"title": "2026 Mother Marathon 北港媽祖盃全國馬拉松", "date": "2026-11-21", "days_left": -1, "distance_km": 42.2},
            {"title": "Taipei Marathon", "date": "2026-12-20", "days_left": 28, "distance_km": 42.2},
        ]
        upcoming_text = utils.format_upcoming_races(races)
        self.assertIn("Taipei Marathon", upcoming_text)
        self.assertNotIn("2026 Mother Marathon", upcoming_text)

        is_race, note = utils.format_yesterday_race_context({"eventTypeDTO": {"typeKey": "race"}}, [races[0]])
        self.assertTrue(is_race)
        self.assertIn("2026 Mother Marathon 北港媽祖盃全國馬拉松 (42.2km)", note)
        self.assertIn("[活動事件類型: race]", note)

        is_watch_race, watch_note = utils.format_yesterday_race_context({"eventTypeDTO": {"typeKey": "race"}}, [])
        self.assertTrue(is_watch_race)
        self.assertIn("eventType: race", watch_note)

        is_plain, plain_note = utils.format_yesterday_race_context({"eventTypeDTO": {"typeKey": "uncategorized"}}, [])
        self.assertFalse(is_plain)
        self.assertEqual(plain_note, "")

        recent_text = utils.format_recent_races([
            {"title": "2026 Mother Marathon", "date": "2026-11-21", "days_left": -2, "distance_km": 42.2}
        ])
        self.assertIn("近期剛完賽目標賽事", recent_text)
        self.assertIn("2 天前完賽", recent_text)


class TestGarminService(unittest.TestCase):
    def test_fetch_extended_activities_prefers_date_range_and_falls_back(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        mock_client = MagicMock()
        mock_client.get_activities_by_date.return_value = [{"activityId": 99}]

        with patch.object(garmin_service, "get_local_now", return_value=fake_now):
            res = garmin_service.fetch_extended_activities(mock_client, count=35, days=28)
            self.assertEqual(res, [{"activityId": 99}])
            mock_client.get_activities_by_date.assert_called_once_with("2026-10-19", "2026-11-16")

        mock_client.get_activities_by_date.side_effect = RuntimeError("API error")
        mock_client.get_activities.return_value = [{"activityId": 88}]
        with patch.object(garmin_service, "get_local_now", return_value=fake_now):
            res = garmin_service.fetch_extended_activities(mock_client, count=35, days=28)
            self.assertEqual(res, [{"activityId": 88}])
            mock_client.get_activities.assert_called_once_with(0, 35)

    def test_fetch_upcoming_races_dedup_and_local_today(self):
        fake_now = datetime.datetime(2026, 11, 16, 3, 55, 0)
        mock_client = MagicMock()
        # Same race returned across two monthly calendar fetches
        race_item = {
            "id": 12345,
            "itemType": "event",
            "date": "2026-11-16",
            "title": "Taipei Marathon",
            "distance": 42195,
        }
        mock_client.get_scheduled_workouts.return_value = {"calendarItems": [race_item]}

        with patch.object(garmin_service, "get_local_now", return_value=fake_now), \
             patch.object(garmin_service, "RACES_CONFIG_PATH", "__nonexistent_races__.json"), \
             patch.object(garmin_service, "TARGET_RACES", None):
            races = garmin_service.fetch_upcoming_races(mock_client, months_ahead=2)
            self.assertEqual(len(races), 1)
            self.assertEqual(races[0]["days_left"], 0)
            self.assertEqual(races[0]["distance_km"], 42.2)

    def test_fetch_upcoming_races_includes_yesterday_across_month_boundary(self):
        fake_now = datetime.datetime(2026, 12, 1, 4, 0, 0)
        mock_client = MagicMock()

        def fake_get_scheduled_workouts(year, month):
            if (year, month) == (2026, 11):
                return {
                    "calendarItems": [{
                        "id": 999,
                        "itemType": "event",
                        "date": "2026-11-30",
                        "title": "Month End Marathon",
                        "distance": 42195,
                    }]
                }
            return {"calendarItems": []}

        mock_client.get_scheduled_workouts.side_effect = fake_get_scheduled_workouts

        with patch.object(garmin_service, "get_local_now", return_value=fake_now), \
             patch.object(garmin_service, "RACES_CONFIG_PATH", "__nonexistent_races__.json"), \
             patch.object(garmin_service, "TARGET_RACES", None):
            races_default = garmin_service.fetch_upcoming_races(mock_client, months_ahead=1)
            self.assertEqual(races_default, [])

            races_with_yest = garmin_service.fetch_upcoming_races(mock_client, months_ahead=1, days_back=1)
            self.assertEqual(len(races_with_yest), 1)
            self.assertEqual(races_with_yest[0]["title"], "Month End Marathon")
            self.assertEqual(races_with_yest[0]["days_left"], -1)
            mock_client.get_scheduled_workouts.assert_any_call(2026, 11)

    def test_get_garmin_client_prefers_tokenstore_and_decodes_base64(self):
        raw_json = json.dumps({"di_token": "tok", "di_refresh_token": "ref", "di_client_id": "cid"})
        b64_token = base64.b64encode(raw_json.encode("utf-8")).decode("ascii")
        mock_instance = MagicMock()

        with patch.object(garmin_service, "GARMIN_PERSONAL_API_KEY", None), \
             patch.object(garmin_service, "GARMIN_EMAIL", None), \
             patch.object(garmin_service, "GARMIN_PWD", None), \
             patch.object(garmin_service, "GARMIN_TOKENS", b64_token), \
             patch.object(garmin_service, "Garmin", return_value=mock_instance) as mock_garmin:
            client = garmin_service.get_garmin_client()
            self.assertIs(client, mock_instance)
            mock_garmin.assert_called_once_with(None, None)
            mock_instance.login.assert_called_once_with(raw_json)

    def test_get_garmin_client_falls_back_to_credentials_when_token_fails(self):
        raw_json = '{"di_token": "bad"}'
        first_client = MagicMock()
        first_client.login.side_effect = RuntimeError("Expired token")
        second_client = MagicMock()

        def verify_env_cleared():
            self.assertNotIn("GARMINTOKENS", os.environ)
            return (None, None)

        second_client.login.side_effect = verify_env_cleared

        with patch.dict(os.environ, {"GARMINTOKENS": raw_json}, clear=False), \
             patch.object(garmin_service, "GARMIN_PERSONAL_API_KEY", None), \
             patch.object(garmin_service, "GARMIN_EMAIL", "runner@example.com"), \
             patch.object(garmin_service, "GARMIN_PWD", "secret"), \
             patch.object(garmin_service, "GARMIN_TOKENS", raw_json), \
             patch.object(garmin_service, "Garmin", side_effect=[first_client, second_client]) as mock_garmin:
            client = garmin_service.get_garmin_client()
            self.assertIs(client, second_client)
            self.assertEqual(mock_garmin.call_count, 2)
            first_client.login.assert_called_once_with(raw_json)
            second_client.login.assert_called_once_with()
            self.assertEqual(os.environ.get("GARMINTOKENS"), raw_json)

    def test_get_garmin_client_requires_token_or_credentials(self):
        with patch.object(garmin_service, "GARMIN_PERSONAL_API_KEY", None), \
             patch.object(garmin_service, "GARMIN_EMAIL", None), \
             patch.object(garmin_service, "GARMIN_PWD", None), \
             patch.object(garmin_service, "GARMIN_TOKENS", None):
            with self.assertRaises(ValueError):
                garmin_service.get_garmin_client()

    def test_get_garmin_client_prefers_personal_api_key(self):
        mock_token_resp = MagicMock()
        mock_token_resp.status_code = 200
        mock_token_resp.headers = {"Content-Type": "text/plain"}
        mock_token_resp.text = "jwt.bearer.token"

        mock_session = MagicMock()
        mock_session.headers = {}
        mock_session.post.return_value = mock_token_resp

        with patch.object(garmin_service, "GARMIN_PERSONAL_API_KEY", "pk_test_123"), \
             patch.object(garmin_service.requests, "Session", return_value=mock_session):
            client = garmin_service.get_garmin_client()
            self.assertIsInstance(client, garmin_service.GarminPersonalApiClient)
            mock_session.post.assert_called_once_with(
                garmin_service.PERSONAL_TOKEN_URL,
                headers={"Authorization": "ApiKey pk_test_123"},
                timeout=20,
            )
            self.assertEqual(mock_session.headers["Authorization"], "Bearer jwt.bearer.token")

    def test_personal_api_normalizes_activities_and_handles_204_hrv(self):
        mock_session = MagicMock()
        mock_session.headers = {"Authorization": "Bearer tok"}

        act_resp = MagicMock()
        act_resp.status_code = 200
        act_resp.json.return_value = [{
            "activityId": 101,
            "averageRunningCadenceInStepsPerMinute": 172.0,
            "maxRunningCadenceInStepsPerMinute": 186.0,
            "avgStrideLength": 105.5,
            "avgVerticalOscillation": 8.2,
            "avgVerticalRatio": 7.8,
            "avgGroundContactTime": 240.0,
        }]

        hrv_resp = MagicMock()
        hrv_resp.status_code = 204

        mock_session.request.side_effect = [act_resp, hrv_resp]
        client = garmin_service.GarminPersonalApiClient("pk", session=mock_session)

        acts = client.get_activities(0, 5)
        self.assertEqual(len(acts), 1)
        self.assertEqual(acts[0]["averageRunCadence"], 172.0)
        self.assertEqual(acts[0]["maxRunCadence"], 186.0)
        self.assertEqual(acts[0]["strideLength"], 105.5)
        self.assertEqual(acts[0]["verticalOscillation"], 8.2)
        self.assertEqual(acts[0]["verticalRatio"], 7.8)
        self.assertEqual(acts[0]["groundContactTime"], 240.0)

        hrv = client.get_hrv_data("2026-12-14")
        self.assertEqual(hrv, {})

    def test_personal_api_fit_splits_and_hr_zones_single_download_cache(self):
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("25378664540_ACTIVITY.fit", b"FAKE_FIT_BYTES")

        dl_resp = MagicMock()
        dl_resp.status_code = 200
        dl_resp.content = zip_buf.getvalue()

        mock_session = MagicMock()
        mock_session.headers = {"Authorization": "Bearer tok"}
        mock_session.request.return_value = dl_resp

        fake_messages = {
            "session_mesgs": [{"sport": "running"}],
            "lap_mesgs": [
                {
                    "total_distance": 1000.0,
                    "total_timer_time": 300.0,
                    "enhanced_avg_speed": 3.333,
                    "avg_heart_rate": 145,
                    "total_ascent": 12,
                    "avg_running_cadence": 85,
                    "avg_fractional_cadence": 0.5,
                    "avg_power": 240,
                }
            ],
            "time_in_zone_mesgs": [
                {
                    "reference_mesg": "session",
                    "time_in_hr_zone": [15.0, 120.0, 600.0, 300.0, 60.0, 5.0],
                }
            ],
        }
        mock_decoder = MagicMock()
        mock_decoder.read.return_value = (fake_messages, [])

        with patch.object(garmin_service, "FitStream") as mock_stream, \
             patch.object(garmin_service, "FitDecoder", return_value=mock_decoder):
            mock_stream.from_byte_array.return_value = MagicMock()
            client = garmin_service.GarminPersonalApiClient("pk", session=mock_session)

            splits = client.get_activity_splits(25378664540)
            zones = client.get_activity_hr_in_timezones(25378664540)

        # 下載只會執行一次並快取給 splits 與 hr_zones 共用
        mock_session.request.assert_called_once_with(
            "GET",
            f"{garmin_service.PERSONAL_API_BASE_URL}/download-service/files/activity/25378664540",
            params=None,
            timeout=30,
        )
        self.assertEqual(len(splits["lapDTOs"]), 1)
        self.assertEqual(splits["lapDTOs"][0]["averageRunCadence"], 171.0)
        self.assertEqual(splits["lapDTOs"][0]["avgPower"], 240.0)
        self.assertEqual(
            zones,
            [
                {"zoneNumber": 1, "secsInZone": 120.0},
                {"zoneNumber": 2, "secsInZone": 600.0},
                {"zoneNumber": 3, "secsInZone": 300.0},
                {"zoneNumber": 4, "secsInZone": 60.0},
                {"zoneNumber": 5, "secsInZone": 5.0},
            ],
        )

    def test_extract_hr_zones_from_fit_record_fallback(self):
        t0 = datetime.datetime(2026, 12, 13, 6, 0, 0)
        messages = {
            "record_mesgs": [
                {"timestamp": t0, "heart_rate": 110},
                {"timestamp": t0 + datetime.timedelta(seconds=5), "heart_rate": 115},   # Z2: 5s
                {"timestamp": t0 + datetime.timedelta(seconds=15), "heart_rate": 150},  # Z4: 10s
                {"timestamp": t0 + datetime.timedelta(seconds=20), "heart_rate": 170},  # Z5: 5s
            ]
        }
        zone_cfg = {
            "zone1Floor": 93,
            "zone2Floor": 108,
            "zone3Floor": 126,
            "zone4Floor": 147,
            "zone5Floor": 162,
        }
        zones = garmin_service._extract_hr_zones_from_fit(messages, zone_config=zone_cfg)
        self.assertEqual(zones[1]["secsInZone"], 5.0)
        self.assertEqual(zones[3]["secsInZone"], 10.0)
        self.assertEqual(zones[4]["secsInZone"], 5.0)

    def test_fetch_upcoming_races_reads_target_races_env_and_races_json(self):
        fake_now = datetime.datetime(2026, 12, 14, 4, 0, 0)
        client = garmin_service.GarminPersonalApiClient("pk")

        with tempfile.TemporaryDirectory() as tmpdir:
            races_file = os.path.join(tmpdir, "races.json")
            with open(races_file, "w", encoding="utf-8") as f:
                json.dump([
                    {"title": "2026 台北馬拉松", "date": "2026-12-20", "distance_km": 42.2},
                    {"title": "2026 舊賽事", "date": "2026-12-01", "distance_km": 21.1},
                ], f)

            env_races = "2026-12-13|昨日測試賽|10km; 2026-12-20|2026 台北馬拉松|42.2; 2027-01-10|新竹半馬|21.1"
            with patch.object(garmin_service, "get_local_now", return_value=fake_now), \
                 patch.object(garmin_service, "RACES_CONFIG_PATH", races_file), \
                 patch.object(garmin_service, "TARGET_RACES", env_races):
                races = garmin_service.fetch_upcoming_races(client, months_ahead=3, days_back=1)

        self.assertEqual([r["title"] for r in races], ["昨日測試賽", "2026 台北馬拉松", "新竹半馬"])
        self.assertEqual([r["days_left"] for r in races], [-1, 6, 27])
        self.assertEqual(races[0]["distance_km"], 10.0)

    def test_repo_races_json_is_valid_and_loadable(self):
        self.assertTrue(os.path.exists(garmin_service.RACES_CONFIG_PATH))
        with open(garmin_service.RACES_CONFIG_PATH, "r", encoding="utf-8") as f:
            parsed = garmin_service._parse_races_payload(f.read())
        self.assertIsInstance(parsed, list)
        self.assertGreater(len(parsed), 0)
        for item in parsed:
            self.assertIn("date", item)
            self.assertIn("title", item)
            datetime.date.fromisoformat(str(item["date"])[:10])
            self.assertTrue(str(item["title"]).strip())

    def test_format_api_key_expiry_reminder(self):
        self.assertEqual(
            utils.format_api_key_expiry_reminder(
                None, "2027-12-14", remind_days=30, reference_now=datetime.datetime(2027, 12, 1)
            ),
            "",
        )
        self.assertEqual(
            utils.format_api_key_expiry_reminder(
                "pk", "2027-12-14", remind_days=30, reference_now=datetime.datetime(2027, 11, 13)
            ),
            "",
        )
        msg_30 = utils.format_api_key_expiry_reminder(
            "pk", "2027-12-14", remind_days=30, reference_now=datetime.datetime(2027, 11, 14)
        )
        self.assertIn("2027-12-14", msg_30)
        self.assertIn("剩餘 30 天", msg_30)

        msg_0 = utils.format_api_key_expiry_reminder(
            "pk", "2027-12-14", remind_days=30, reference_now=datetime.datetime(2027, 12, 14)
        )
        self.assertIn("今日 (2027-12-14) 到期", msg_0)

        msg_past = utils.format_api_key_expiry_reminder(
            "pk", "2027-12-14", remind_days=30, reference_now=datetime.datetime(2027, 12, 16)
        )
        self.assertIn("已過 2 天", msg_past)

    def test_personal_api_hrv_daily_fallback_sleep_and_hr_zone_profile(self):
        mock_session = MagicMock()
        mock_session.headers = {"Authorization": "Bearer tok"}

        summary_resp = MagicMock()
        summary_resp.status_code = 200
        summary_resp.json.return_value = {
            "restingHeartRate": 54,
            "lastSevenDaysAvgRestingHeartRate": 52,
            "bodyBatteryMostRecentValue": 45,
            "bodyBatteryAtWakeTime": 78,
            "bodyBatteryDuringSleep": 42,
            "averageStressLevel": 31,
            "restStressPercentage": 55.0,
            "highStressPercentage": 5.0,
        }

        hrv_204 = MagicMock()
        hrv_204.status_code = 204
        hrv_daily = MagicMock()
        hrv_daily.status_code = 200
        hrv_daily.json.return_value = {
            "hrvSummaries": [{
                "calendarDate": "2026-12-13",
                "weeklyAvg": 49,
                "lastNightAvg": 54,
                "lastNight5MinHigh": 78,
                "status": "BALANCED",
                "baseline": {"balancedLow": 45, "balancedUpper": 65},
            }]
        }

        sleep_resp = MagicMock()
        sleep_resp.status_code = 200
        sleep_resp.json.return_value = [{
            "calendarDate": "2026-12-14",
            "sleepTimeSeconds": 26100,  # 7h 15m
            "deepSleepSeconds": 5520,   # 1h 32m
            "remSleepSeconds": 6300,    # 1h 45m
            "sleepScores": {"overall": {"value": 84}},
        }]

        zones_resp = MagicMock()
        zones_resp.status_code = 200
        zones_resp.json.return_value = [{
            "sport": "DEFAULT",
            "trainingMethod": "HR_RESERVE",
            "restingHeartRateUsed": 52,
            "lactateThresholdHeartRateUsed": 162,
            "maxHeartRateUsed": 180,
            "zone1Floor": 93,
            "zone2Floor": 108,
            "zone3Floor": 126,
            "zone4Floor": 147,
            "zone5Floor": 162,
        }]

        mock_session.request.side_effect = [summary_resp, hrv_204, hrv_204, hrv_daily, sleep_resp, zones_resp]
        client = garmin_service.GarminPersonalApiClient("pk", session=mock_session)

        recovery = garmin_service.fetch_daily_recovery_metrics(client, target_date="2026-12-14")
        self.assertIsNotNone(recovery)
        self.assertEqual(recovery["resting_hr_7d_avg"], 52)
        self.assertEqual(recovery["body_battery_wake"], 78)
        self.assertEqual(recovery["sleep_score"], 84)
        self.assertEqual(recovery["hrv_baseline_low"], 45)

        rec_str = utils.format_recovery_metrics(recovery)
        self.assertIn("7日均值 52 bpm", rec_str)
        self.assertIn("起床 78%", rec_str)
        self.assertIn("睡眠充電 +42", rec_str)
        self.assertIn("壓力均值: 31", rec_str)
        self.assertIn("個人基準 45~65 ms", rec_str)
        self.assertIn("昨夜睡眠: 7h 15m (分數 84 | 深睡 1h 32m | REM 1h 45m)", rec_str)

        zone_profile = garmin_service.fetch_hr_zone_profile(client, sport="RUNNING")
        self.assertEqual(zone_profile["zone2_max_hr"], 125)
        self.assertEqual(zone_profile["lthr"], 162)
        zone_str = utils.format_hr_zone_profile(zone_profile)
        self.assertIn("LTHR 162 | Max 180 bpm", zone_str)
        self.assertIn("Z2: 108~125", zone_str)

    def test_personal_api_vo2max_trend_fitness_age_hrv_7d_and_sleep_extras(self):
        mock_session = MagicMock()
        mock_session.headers = {"Authorization": "Bearer tok"}

        vo2_resp = MagicMock()
        vo2_resp.status_code = 200
        vo2_resp.json.return_value = [
            {"generic": {"calendarDate": "2026-11-20", "vo2MaxPreciseValue": 50.1}},
            {"generic": {"calendarDate": "2026-12-13", "vo2MaxPreciseValue": 50.8}},
        ]

        fitage_resp = MagicMock()
        fitage_resp.status_code = 200
        fitage_resp.json.return_value = {"chronologicalAge": 47, "fitnessAge": 40.14}

        sum_resp = MagicMock()
        sum_resp.status_code = 200
        sum_resp.json.return_value = {
            "restingHeartRate": 52,
            "totalSteps": 9850,
            "activeSeconds": 2400,
            "highlyActiveSeconds": 1800,
            "sedentarySeconds": 21600,
            "averageSpo2": 96.0,
            "lowestSpo2": 90,
        }

        hrv_7d_resp = MagicMock()
        hrv_7d_resp.status_code = 200
        hrv_7d_resp.json.return_value = {
            "hrvSummaries": [
                {"calendarDate": "2026-12-11", "lastNightAvg": 46, "weeklyAvg": 47, "status": "BALANCED"},
                {"calendarDate": "2026-12-12", "lastNightAvg": 50, "weeklyAvg": 48, "status": "BALANCED"},
                {"calendarDate": "2026-12-13", "lastNightAvg": 54, "weeklyAvg": 49, "status": "BALANCED"},
            ]
        }

        sleep_resp = MagicMock()
        sleep_resp.status_code = 200
        sleep_resp.json.return_value = [{
            "calendarDate": "2026-12-13",
            "sleepTimeSeconds": 25200,
            "deepSleepSeconds": 5400,
            "remSleepSeconds": 5400,
            "avgHeartRate": 55.0,
            "avgSleepStress": 18.0,
            "averageRespirationValue": 14.0,
            "averageSpO2Value": 95.0,
            "lowestSpO2Value": 89,
            "sleepScores": {"overall": {"value": 86}},
        }]

        mock_session.request.side_effect = [vo2_resp, fitage_resp, sum_resp, hrv_7d_resp, sleep_resp]
        client = garmin_service.GarminPersonalApiClient("pk", session=mock_session)

        vo2 = garmin_service.fetch_vo2max_trend(client, days=28, reference_now=datetime.datetime(2026, 12, 14))
        self.assertEqual(vo2["latest"], 50.8)
        self.assertEqual(vo2["delta"], 0.7)
        self.assertIn("28日變化: +0.7", utils.format_vo2max_trend(vo2))

        fage = garmin_service.fetch_fitness_age(client, target_date="2026-12-14")
        self.assertEqual(fage["fitness_age"], 40.1)

        rec = garmin_service.fetch_daily_recovery_metrics(client, target_date="2026-12-14")
        rec_str = utils.format_recovery_metrics(rec)
        self.assertIn("連升 2 天", rec_str)
        self.assertIn("睡眠心率 55bpm", rec_str)
        self.assertIn("睡眠壓力 18", rec_str)
        self.assertIn("呼吸 14/m", rec_str)
        self.assertIn("血氧 SpO2: 均 95% (最低 89%)", rec_str)
        self.assertIn("日常步數: 9,850 (活動 70m | 久坐 360m)", rec_str)

    def test_calculate_form_fatigue_interval_splits_and_fit_session(self):
        laps = [
            {"distance": 1000, "duration": 300, "groundContactTime": 250.0, "stanceTimeBalance": 50.0, "averageRunCadence": 176},
            {"distance": 1000, "duration": 300, "groundContactTime": 252.0, "stanceTimeBalance": 50.2, "averageRunCadence": 176},
            {"distance": 1000, "duration": 300, "groundContactTime": 265.0, "stanceTimeBalance": 51.4, "averageRunCadence": 172},
            {"distance": 1000, "duration": 300, "groundContactTime": 267.0, "stanceTimeBalance": 51.6, "averageRunCadence": 172},
        ]
        form = utils.calculate_form_fatigue(laps)
        self.assertIsNotNone(form)
        form_str = utils.format_form_fatigue(form)
        self.assertIn("觸地時間 251→266ms (+15ms)", form_str)
        self.assertIn("左腳平衡 50.1%→51.5% (+1.4%)", form_str)
        self.assertIn("步頻 176→172spm (-4)", form_str)

        # 四捨五入差值一致性檢查（260.4→262.8 顯示 260→263 時差值應為 +3ms 而非 +2ms）
        rounding_laps = [
            {"distance": 1000, "duration": 300, "groundContactTime": 260.4},
            {"distance": 1000, "duration": 300, "groundContactTime": 260.4},
            {"distance": 1000, "duration": 300, "groundContactTime": 262.8},
            {"distance": 1000, "duration": 300, "groundContactTime": 262.8},
        ]
        rounding_form = utils.calculate_form_fatigue(rounding_laps)
        self.assertEqual(rounding_form["gct_delta"], 3)
        self.assertIn("260→263ms (+3ms)", utils.format_form_fatigue(rounding_form))
        self.assertEqual(utils.format_te_label("LACTATE_THRESHOLD"), "乳酸閾值")
        dec_text = utils.format_aerobic_decoupling({
            "decoupling_pct": 16.2,
            "hr1": 134,
            "hr2": 151,
            "status_desc": "顯著解耦 [非穩態/間歇課表僅供參考]",
            "is_steady_state": False,
        })
        self.assertNotIn("備註:", dec_text)

        split_str = utils.format_interval_splits([
            {"splitType": "INTERVAL_ACTIVE", "noOfSplits": 6, "distance": 6000, "averageSpeed": 4.0, "averageHR": 168, "averagePower": 295},
            {"splitType": "INTERVAL_REST", "noOfSplits": 6, "distance": 1200, "averageSpeed": 2.0, "averageHR": 132},
        ])
        self.assertIn("主課表/Active: 6段 | 6.00km | 配速 4:10 | 心率 168bpm | 功率 295W", split_str)
        self.assertIn("休息/Rest: 6段 | 1.20km", split_str)

        # 一般馬拉松即使含 RWD_RUN / RWD_WALK / RWD_STAND 跑走偵測摘要，也不應誤印為間歇結構分段
        marathon_rwd_splits = [
            {"splitType": "INTERVAL_ACTIVE", "noOfSplits": 1, "distance": 42366, "averageSpeed": 2.31},
            {"splitType": "RWD_RUN", "noOfSplits": 15, "distance": 38000, "averageSpeed": 2.5},
            {"splitType": "RWD_WALK", "noOfSplits": 12, "distance": 4366, "averageSpeed": 1.2},
            {"splitType": "RWD_STAND", "noOfSplits": 8, "duration": 600},
        ]
        self.assertEqual(utils.format_interval_splits(marathon_rwd_splits), "")

        # 過期的 HRV (>=2 天前) 不應誤當作昨夜 HRV 回傳
        stale_client = MagicMock()
        stale_client.get_user_summary.return_value = {"restingHeartRate": 53}
        stale_client.get_hrv_history.return_value = [
            {"calendarDate": "2026-12-09", "lastNightAvg": 41, "weeklyAvg": 45, "status": "LOW"},
        ]
        stale_client.get_sleep_data.return_value = {}
        stale_rec = garmin_service.fetch_daily_recovery_metrics(stale_client, target_date="2026-12-14")
        self.assertIsNotNone(stale_rec)
        self.assertIsNone(stale_rec["hrv_last_night"])

        # 驗證 FIT session & lap 進階欄位解析
        fake_msgs = {
            "session_mesgs": [{"sport": "running", "workout_rpe": 70, "workout_feel": "good"}],
            "lap_mesgs": [{
                "total_distance": 1000,
                "total_timer_time": 300,
                "total_ascent": 10,
                "total_descent": 25,
                "avg_running_cadence": 88,
                "avg_stance_time": 255.0,
                "avg_stance_time_balance": 5020,
            }],
        }
        parsed_laps = garmin_service._parse_fit_laps(fake_msgs)
        self.assertEqual(parsed_laps[0]["elevationLoss"], 25.0)
        self.assertEqual(parsed_laps[0]["groundContactTime"], 255.0)
        self.assertAlmostEqual(parsed_laps[0]["stanceTimeBalance"], 50.2)

        client = garmin_service.GarminPersonalApiClient("pk")
        client._fit_cache[999] = fake_msgs
        sess = garmin_service.fetch_activity_fit_session(client, 999)
        self.assertEqual(sess, {"workout_rpe": 7.0, "workout_feel": "good"})

    def test_ep_eph_trail_hilly_and_baseline_filtering(self):
        # 平路慢跑不觸發 EP/EPH，避免製造噪訊
        flat_run = {
            "activityType": {"typeKey": "running"},
            "distance": 10000,
            "duration": 3600,
            "movingDuration": 3550,
            "elevationGain": 25,
            "startTimeLocal": "2026-12-10 06:00:00",
        }
        self.assertIsNone(utils.calculate_ep_eph(flat_run))

        # 越野跑或高爬升長距離觸發 EP/EPH
        trail_run = {
            "activityType": {"typeKey": "trail_running"},
            "distance": 20000,
            "duration": 12600,
            "movingDuration": 12000,
            "elevationGain": 800,
            "startTimeLocal": "2026-12-08 06:00:00",
        }
        trail_res = utils.calculate_ep_eph(trail_run)
        self.assertIsNotNone(trail_res)
        self.assertEqual(trail_res["ep"], 28.0)
        self.assertEqual(trail_res["eph_total"], 8.0)
        self.assertEqual(trail_res["eph_moving"], 8.4)
        self.assertIn("EP 28.0 | EPH 8.0 (移動 8.4)", utils.format_ep_eph(trail_res))

        hilly_mara = {
            "activityType": {"typeKey": "running"},
            "distance": 42370,
            "duration": 18288,
            "movingDuration": 16614,
            "elevationGain": 262,
            "startTimeLocal": "2026-12-13 05:14:42",
        }
        mara_res = utils.calculate_ep_eph(hilly_mara)
        self.assertEqual(mara_res["ep"], 45.0)
        self.assertEqual(mara_res["eph_total"], 8.9)
        self.assertEqual(mara_res["eph_moving"], 9.8)

        baseline = utils.calculate_eph_baseline(
            [flat_run, trail_run, hilly_mara],
            days=28,
            reference_now=datetime.datetime(2026, 12, 14, 4, 0, 0),
        )
        self.assertEqual(baseline["count"], 2)
        self.assertEqual(baseline["max_ep"], 45.0)
        self.assertIn("均 8.4 EPH (區間 8.0~8.9 | 最高單場 EP 45.0)", utils.format_eph_baseline(baseline))


class TestWeatherService(unittest.TestCase):
    def test_get_open_meteo_weather_no_false_fallback_on_missing_timestamp(self):
        mock_res = MagicMock()
        mock_res.status_code = 200
        mock_res.json.return_value = {
            "hourly": {
                "time": ["2026-11-16T23:00"],
                "temperature_2m": [20.0],
                "relative_humidity_2m": [80],
                "apparent_temperature": [21.0],
                "wind_speed_10m": [10.0],
                "weather_code": [0],
            }
        }
        with patch.object(weather_service.requests, "get", return_value=mock_res):
            res = weather_service.get_open_meteo_weather(25.03, 121.56, "2026-11-15 06:00:00")
            self.assertIsNone(res)

            res_hit = weather_service.get_open_meteo_weather(25.03, 121.56, "2026-11-16 23:15:00")
            self.assertIsNotNone(res_hit)
            self.assertEqual(res_hit["wind_speed"], 10.0)
            self.assertEqual(res_hit["weather_desc"], "晴")

    def test_get_today_weather_forecast(self):
        fake_now = datetime.datetime(2026, 11, 16, 4, 0, 0)
        mock_res = MagicMock()
        mock_res.status_code = 200
        mock_res.json.return_value = {
            "hourly": {
                "time": ["2026-11-16T06:00", "2026-11-16T16:00", "2026-11-16T20:00"],
                "temperature_2m": [19.5, 24.0, 21.0],
                "relative_humidity_2m": [75, 65, 78],
                "apparent_temperature": [19.0, 25.0, 21.5],
                "precipitation_probability": [10, 20, 60],
                "wind_speed_10m": [8.5, 12.0, 14.0],
                "weather_code": [1, 0, 61],
            }
        }
        with patch.object(weather_service, "get_local_now", return_value=fake_now), \
             patch.object(weather_service.requests, "get", return_value=mock_res):
            slots = weather_service.get_today_weather_forecast(25.03, 121.56)
            self.assertEqual(len(slots), 3)
            formatted = weather_service.format_today_forecast(slots)
            self.assertIn("清晨 (06:00)", formatted)
            self.assertIn("降雨 60%", formatted)
            self.assertIn("風速 14.0km/h", formatted)


class TestAIService(unittest.TestCase):
    def _make_model(self, name, actions=("generateContent",)):
        m = MagicMock()
        m.name = name
        m.supported_actions = list(actions)
        return m

    def test_detect_candidate_models_cross_gen_and_filters_unavailable_fallback(self):
        mock_client = MagicMock()
        mock_client.models.list.return_value = [
            self._make_model("models/gemini-4-hydrogen"),
            self._make_model("models/gemini-4-hydrogen-lite"),
            self._make_model("models/gemini-3.0-flash"),
            self._make_model("models/gemini-3.0-flash-image"),
            self._make_model("models/gemini-2.5-flash"),
            self._make_model("models/gemini-2.0-flash"),
            self._make_model("models/gemini-2.0-flash-lite"),
            self._make_model("models/gemini-flash-latest"),
            # Notice gemini-1.5-flash is intentionally absent (retired)
        ]

        candidates = ai_service.detect_candidate_models(mock_client)
        self.assertEqual(candidates[0], "models/gemini-4-hydrogen")
        self.assertEqual(candidates[1], "models/gemini-3.0-flash")
        self.assertNotIn("models/gemini-4-hydrogen-lite", candidates)
        self.assertNotIn("models/gemini-3.0-flash-image", candidates)
        self.assertNotIn("models/gemini-1.5-flash", candidates)
        self.assertIn("models/gemini-2.5-flash", candidates)

    def test_invoke_models_immediate_failover_on_404_and_retry_on_503(self):
        mock_client = MagicMock()
        calls = []

        def fake_generate(model, contents):
            calls.append(model)
            if model == "models/m1":
                raise RuntimeError("404 NOT_FOUND")
            if model == "models/m2":
                if calls.count("models/m2") == 1:
                    raise RuntimeError("503 UNAVAILABLE")
                resp = MagicMock()
                resp.text = "Advice OK"
                return resp
            raise RuntimeError("Unexpected")

        mock_client.models.generate_content.side_effect = fake_generate

        with patch.object(ai_service.time, "sleep") as mock_sleep:
            text, used = ai_service.generate_coach_advice(
                mock_client, ["models/m1", "models/m2", "models/m3"], "report"
            )
            self.assertEqual(text, "Advice OK")
            self.assertEqual(used, "models/m2")
            # m1 should be called only ONCE (immediate failover on 404), m2 TWICE (retry once on 503)
            self.assertEqual(calls, ["models/m1", "models/m2", "models/m2"])
            mock_sleep.assert_called_once_with(2)

    def test_none_client_returns_rule_engine_fallback_without_sleeping(self):
        text, used = ai_service.generate_rest_day_advice(None, ["models/m1"], "report")
        self.assertEqual(used, "fallback-rule-engine")
        self.assertIn("GEMINI_API_KEY", text)

    def test_generate_coach_advice_prompt_includes_race_guidance(self):
        mock_client = MagicMock()
        captured = []

        def fake_generate(model, contents):
            captured.append(contents)
            resp = MagicMock()
            resp.text = "Race Analysis"
            return resp

        mock_client.models.generate_content.side_effect = fake_generate
        ai_service.generate_coach_advice(mock_client, ["models/m1"], "🏁 賽事關聯: Test Marathon")
        self.assertEqual(len(captured), 1)
        self.assertIn("正式賽事 (Race Day)", captured[0])
        self.assertIn("🏁 賽事關聯", captured[0])
        self.assertIn("賽後恢復期", captured[0])

    def test_generate_rest_day_advice_prompt_includes_post_race_recovery(self):
        mock_client = MagicMock()
        captured = []

        def fake_generate(model, contents):
            captured.append(contents)
            resp = MagicMock()
            resp.text = "Post-Race Rest"
            return resp

        mock_client.models.generate_content.side_effect = fake_generate
        ai_service.generate_rest_day_advice(mock_client, ["models/m1"], "🏁 【近期剛完賽目標賽事】")
        self.assertEqual(len(captured), 1)
        self.assertIn("賽後漸進恢復期", captured[0])
        self.assertIn("嚴禁使用", captured[0])


class TestNotifier(unittest.TestCase):
    def test_split_telegram_text_preserves_lines(self):
        part1 = "📊 【報告數據】\n" + "\n".join(f"Line {i:03d}: " + ("A" * 40) for i in range(120))
        part2 = "🤖 【Gemini AI 教練建議】\n建議內容如下。"
        chunks = notifier.split_telegram_text(part1 + "\n\n" + part2, max_chars=4000)

        self.assertGreaterEqual(len(chunks), 3)
        self.assertTrue(chunks[-1].startswith("🤖 【Gemini AI 教練建議】"))
        for c in chunks:
            self.assertLessEqual(len(c), 4000)
        # Ensure no line in part1 was split mid-line
        rejoined_p1 = "\n".join(chunks[:-1])
        for i in range(120):
            self.assertIn(f"Line {i:03d}: " + ("A" * 40), rejoined_p1)


class TestChartService(unittest.TestCase):
    def test_generate_all_telemetry_charts(self):
        acwr_data = {"acwr": 1.15, "acute_load": 230, "chronic_load": 200, "status_zone": "optimal", "status_desc": "Sweet Spot"}
        hr_zones = [{"zoneNumber": i, "secsInZone": i * 120} for i in range(1, 6)]
        laps = [{"averageSpeed": 3.0 + i * 0.02, "averageHR": 140 + i, "distance": 1000, "duration": 330} for i in range(5)]
        decoupling = {"decoupling_pct": 2.1, "status_zone": "excellent", "status_desc": "Elite", "split_lap_x": 2.5}

        with tempfile.TemporaryDirectory() as tmpdir:
            charts = chart_service.generate_all_telemetry_charts(
                {"activityId": 1}, laps, acwr_data, hr_zones, decoupling_data=decoupling, output_dir=tmpdir
            )
            self.assertEqual(len(charts), 3)
            for path, caption in charts:
                self.assertTrue(os.path.exists(path))
                self.assertGreater(os.path.getsize(path), 1000)
                self.assertTrue(len(caption) > 0)

    def test_marathon_laps_chart_adaptive_ticks_and_outlier_ylim(self):
        ticks = chart_service._select_lap_ticks(list(range(1, 44)))
        self.assertLessEqual(len(ticks), 12)
        self.assertEqual(ticks[0], 1)
        self.assertEqual(ticks[-1], 43)

        # 42 圈約 5:00/km，最後第 43 圈是極慢速 16:40/km (1.0 m/s) 零頭圈
        marathon_laps = [
            {"averageSpeed": 3.33, "averageHR": 160, "distance": 1000, "duration": 300} for _ in range(42)
        ] + [{"averageSpeed": 1.0, "averageHR": 145, "distance": 195, "duration": 195}]
        ylim = chart_service._compute_pace_ylim([(1000 / l["averageSpeed"]) / 60 for l in marathon_laps])
        self.assertIsNotNone(ylim)
        self.assertLess(ylim[0], 7.0)  # 反轉軸下方不應被 16.7 min/km 拉扁

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = os.path.join(tmpdir, "marathon_laps.png")
            ok = chart_service.generate_laps_trend_chart(marathon_laps, save_path=out_path)
            self.assertTrue(ok)
            self.assertTrue(os.path.exists(out_path))
            self.assertGreater(os.path.getsize(out_path), 1000)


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


if __name__ == "__main__":
    unittest.main(verbosity=2)
