"""
PartJobs - Central Configuration

All tunable parameters for search queries, scheduling, scoring, and system behavior.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

PROFILE_PATH = BASE_DIR / "profile.json"
DATABASE_PATH = BASE_DIR / "database" / "jobs.db"
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "scraper.log"

# ─── API Keys ─────────────────────────────────────────────────────────────────
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
JOOBLE_API_KEY = os.getenv("JOOBLE_API_KEY", "")

# ─── Search Configuration (Bilingual) ────────────────────────────────────────
SEARCH_KEYWORDS = {
    "german": [
        "Minijob",
        "Teilzeit",
        "Werkstudent",
        "Studentische Aushilfe",
        "Aushilfe",
        "Nebenjob",
    ],
    "english": [
        "Part-time",
        "Working Student",
        "Student Assistant",
        "Mini Job",
    ],
}

TARGET_LOCATIONS = ["Nürnberg", "Erlangen", "Fürth"]

# Search radius in km (used by APIs that support it)
SEARCH_RADIUS_KM = 25

# ─── Scraper Settings ─────────────────────────────────────────────────────────
# Max pages to paginate per query per source
MAX_PAGES_PER_QUERY = 3

# Delay between HTTP requests (seconds) to avoid rate limiting
REQUEST_DELAY_SECONDS = 2.0

# Playwright timeout for browser-based scrapers (seconds)
PLAYWRIGHT_TIMEOUT_SECONDS = 120

# User agent for HTTP-based scrapers
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)

# ─── LLM Configuration ───────────────────────────────────────────────────────
LLM_MODEL = "gemini-2.0-flash"

# Number of jobs per batch sent to Gemini
LLM_BATCH_SIZE = 5

# Delay between Gemini API calls (seconds) — keeps within 15 RPM free tier
LLM_REQUEST_DELAY_SECONDS = 4.0

# ─── Scoring Thresholds ──────────────────────────────────────────────────────
# Weight for composite score: overall = w_elig * eligibility + w_feas * feasibility
ELIGIBILITY_WEIGHT = 0.6
FEASIBILITY_WEIGHT = 0.4

# Jobs with overall_score >= this are highlighted as "Recommended"
RECOMMENDED_THRESHOLD = 0.6

# ─── Scheduling ──────────────────────────────────────────────────────────────
SCAN_TIMES = ["08:00", "18:00"]

# ─── Dashboard ────────────────────────────────────────────────────────────────
DASHBOARD_HOST = "127.0.0.1"
DASHBOARD_PORT = 5000
DASHBOARD_AUTO_REFRESH_SECONDS = 60
