import os
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./finance.db")
APP_SECRET = os.getenv("APP_SECRET", "")
TZ = os.getenv("TZ", "America/New_York")
SYNC_HOUR = int(os.getenv("SYNC_HOUR", "6"))
SYNC_MINUTE = int(os.getenv("SYNC_MINUTE", "0"))
SYNC_ENABLED = os.getenv("SYNC_ENABLED", "true").lower() == "true"
# How far back the very first SimpleFIN sync reaches. The Bridge limits how much
# history one request may return, so keep this modest.
INITIAL_SYNC_DAYS = int(os.getenv("INITIAL_SYNC_DAYS", "90"))
# Each daily sync re-reads this many days before the last sync, to pick up
# late-posting and pending -> posted changes.
SYNC_OVERLAP_DAYS = int(os.getenv("SYNC_OVERLAP_DAYS", "14"))
STATIC_DIR = Path(os.getenv("STATIC_DIR", str(Path(__file__).resolve().parent.parent / "static")))
PERSON_A = os.getenv("PERSON_A", "Person A")
PERSON_B = os.getenv("PERSON_B", "Person B")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
# Local AI (optional). These are only defaults; they can be changed in Settings.
DEMO_MODE = os.getenv("DEMO_MODE", "false").lower() == "true"  # fill an empty database with made-up example data
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "")
