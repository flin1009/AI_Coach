import datetime
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import requests

import _test_helpers  # noqa: F401
import ai_service
import chart_service
import http_client
import notifier
import weather_service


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
            # Notice gemini-1.5-flash and gemini-helium are intentionally absent
        ]

        candidates = ai_service.detect_candidate_models(mock_client)
        self.assertEqual(candidates[0], "models/gemini-4-hydrogen")
        self.assertEqual(candidates[1], "models/gemini-3.0-flash")
        self.assertNotIn("models/gemini-helium", candidates)
        self.assertNotIn("models/gemini-4-hydrogen-lite", candidates)
        self.assertNotIn("models/gemini-3.0-flash-image", candidates)
        self.assertNotIn("models/gemini-1.5-flash", candidates)
        self.assertIn("models/gemini-2.5-flash", candidates)

    def test_detect_candidate_models_prefers_explicit_helium_order(self):
        mock_client = MagicMock()
        mock_client.models.list.return_value = [
            self._make_model("models/gemini-3.0-flash"),
            self._make_model("models/gemini-4-hydrogen"),
            self._make_model("models/gemini-helium"),
            self._make_model("models/gemini-2.5-flash"),
        ]

        candidates = ai_service.detect_candidate_models(mock_client)
        self.assertEqual(
            candidates,
            [
                "models/gemini-helium",
                "models/gemini-4-hydrogen",
                "models/gemini-3.0-flash",
                "models/gemini-2.5-flash",
            ],
        )

    def test_detect_candidate_models_skips_helium_without_generate_content(self):
        mock_client = MagicMock()
        mock_client.models.list.return_value = [
            self._make_model("models/gemini-helium", actions=("embedContent",)),
            self._make_model("models/gemini-4-hydrogen"),
            self._make_model("models/gemini-2.5-flash"),
        ]

        candidates = ai_service.detect_candidate_models(mock_client)
        self.assertNotIn("models/gemini-helium", candidates)
        self.assertEqual(candidates[0], "models/gemini-4-hydrogen")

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

    def test_http_client_retries_transient_503_and_exception(self):
        fail_resp = MagicMock(status_code=503)
        ok_resp = MagicMock(status_code=200)
        fn = MagicMock(side_effect=[requests.Timeout("t"), fail_resp, ok_resp])
        with patch.object(http_client.time, "sleep"):
            res = http_client.request_with_retry(fn, "https://example.com", retries=2, backoff_seconds=0.1)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(fn.call_count, 3)


if __name__ == '__main__':
    unittest.main(verbosity=2)
