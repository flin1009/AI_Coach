import base64
import datetime
import io
import json
import os
import tempfile
import unittest
import zipfile
from unittest.mock import MagicMock, patch

import _test_helpers  # noqa: F401
import garmin_service
import utils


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

    def test_parse_and_fetch_races_with_target_time(self):
        parsed = garmin_service._parse_races_payload("2026-12-20|Taipei Marathon|42.2|3:30:00")
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0]["target_time"], "3:30:00")

        fake_now = datetime.datetime(2026, 12, 16, 4, 0, 0)
        with patch.object(garmin_service, "get_local_now", return_value=fake_now), \
             patch.object(garmin_service, "RACES_CONFIG_PATH", "__nonexistent_races__.json"), \
             patch.object(garmin_service, "TARGET_RACES", "2026-12-20|Taipei Marathon|42.2"):
            races = garmin_service.fetch_upcoming_races(
                None,
                months_ahead=1,
                extra_races=[{"date": "2026-12-20", "title": "Taipei Marathon", "target_time": "3:30:00"}],
            )
        self.assertEqual(len(races), 1)
        self.assertEqual(races[0]["target_time"], "3:30:00")


if __name__ == '__main__':
    unittest.main(verbosity=2)
