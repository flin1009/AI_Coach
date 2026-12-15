import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import utils


class TestSharedVectorsAndAdherence(unittest.TestCase):
    def test_shared_vdot_and_clean_ai_text_vectors(self):
        vec_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shared_vectors.json")
        with open(vec_path, "r", encoding="utf-8") as f:
            vectors = json.load(f)

        for case in vectors["vdot_cases"]:
            res = utils.calculate_vdot_paces(case["pb"])
            self.assertEqual(res["vdot"], case["vdot"], msg=f"PB={case['pb']}")
            self.assertEqual(res["e_pace_fast"], case["e_fast"], msg=f"PB={case['pb']}")
            self.assertEqual(res["e_pace_slow"], case["e_slow"], msg=f"PB={case['pb']}")
            self.assertEqual(res["m_pace"], case["m"], msg=f"PB={case['pb']}")
            self.assertEqual(res["t_pace"], case["t"], msg=f"PB={case['pb']}")
            self.assertEqual(res["i_pace"], case["i"], msg=f"PB={case['pb']}")
            self.assertEqual(res["r_pace"], case["r"], msg=f"PB={case['pb']}")

        for case in vectors["clean_ai_text_cases"]:
            self.assertEqual(utils.clean_ai_text(case["input"]), case["expected"])

    def test_format_previous_advice(self):
        self.assertEqual(utils.format_previous_advice(None), "")
        self.assertEqual(utils.format_previous_advice({"date": "2026-12-14", "summary": ""}), "")
        formatted = utils.format_previous_advice({
            "date": "2026-12-14",
            "summary": "1. 今日決策：進行 E 8km 輕鬆跑 (5:44~6:21/km)",
        })
        self.assertIn("2026-12-14", formatted)
        self.assertIn("E 8km", formatted)


if __name__ == "__main__":
    unittest.main()
