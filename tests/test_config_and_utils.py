import datetime
import importlib
import os
import unittest
from unittest.mock import patch

import _test_helpers  # noqa: F401
import config
import format_utils
import utils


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

    def test_format_race_line_with_target_time(self):
        line = format_utils._format_race_line(
            {
                "date": "2026-12-20",
                "title": "Taipei Marathon",
                "distance_km": 42.2,
                "target_time": "3:30:00",
            },
            "倒數 4 天",
        )
        self.assertIn("目標 3:30:00", line)
        self.assertIn("均速 4:59/km", line)

        plain_line = format_utils._format_race_line(
            {"date": "2026-12-20", "title": "Fun Run", "target_time": "45:00"},
            "倒數 4 天",
        )
        self.assertIn("目標 45:00", plain_line)
        self.assertNotIn("均速", plain_line)

        is_race, ctx_note = utils.format_yesterday_race_context(
            {"eventTypeDTO": {"typeKey": "race"}},
            [{"title": "Taipei Marathon", "distance_km": 42.2, "target_time": "3:30:00"}],
        )
        self.assertTrue(is_race)
        self.assertIn("目標 3:30:00 / 均速 4:59/km", ctx_note)


if __name__ == '__main__':
    unittest.main(verbosity=2)
