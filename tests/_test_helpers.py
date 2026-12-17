"""Shared bootstrap and stub setup for AI Coach unit tests."""

import os
import sys
import types
from unittest.mock import MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

if "google" not in sys.modules:
    google_pkg = types.ModuleType("google")
    google_pkg.__path__ = []
    sys.modules["google"] = google_pkg
if "google.genai" not in sys.modules:
    genai_mod = types.ModuleType("google.genai")
    genai_mod.Client = MagicMock()
    sys.modules["google.genai"] = genai_mod
    sys.modules["google"].genai = genai_mod
