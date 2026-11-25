"""Reuse the existing cloud client without importing the companion service."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'connect'))
from automower import API, Client, ApiError, NoRedirect, identifier  # noqa: E402,F401
