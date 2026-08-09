# PartJobs 🚀 — Autonomous Job Discovery & Curation Engine

An automated software system that monitors regional German and student job portals, extracts part-time and mini-job listings, evaluates them against a student candidate profile using local heuristics and Gemini Flash AI, and presents eligible opportunities on a local dark-mode dashboard.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.0+-000000?style=flat&logo=flask&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-Stealth-45ba4b?style=flat&logo=playwright&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?style=flat&logo=sqlite&logoColor=white)

---

## 🌟 Key Features

- **Multi-Portal Scraping (5 Regional Sources)**:
  - **Jooble**: REST API integration
  - **Stellenwerk Erlangen-Nürnberg**: University job portal for FAU students
  - **inFranken Jobs**: Franconian regional job portal
  - **Putzperle**: Cleaning & household marketplace
  - **Talent.com**: Playwright stealth browser scraper with anti-detection measures
- **Dual-Layer Intelligent Filtering Pipeline**:
  - **Layer 1 (Pre-Filter)**: Fast regex heuristics rejecting full-time roles, high German requirements (C1/C2), and senior experience rules locally. Saves ~40% API cost.
  - **Layer 2 (LLM Filter)**: Gemini AI batch scoring evaluating candidates against `profile.json` on eligibility and feasibility.
- **Externalized Candidate Profile (`profile.json`)**: Profile details, coursework, skills, language levels, and commute constraints dynamically injected per run.
- **Local Dark-Mode Dashboard**: Flask SPA with glassmorphism UI, real-time stats, filtering by source/status/score, and direct application links (`🔗 View & Apply`).
- **Scheduling**: Built-in twice-daily execution support (`scheduler.py` or Windows Task Scheduler).

---

## 🛠️ Architecture

```
PartJobs/
├── config.py             # Central configuration & search parameters
├── profile.json          # Externalized user profile & dealbreakers
├── main.py               # Pipeline orchestrator
├── scheduler.py          # Twice-daily execution scheduler
├── requirements.txt      # Dependencies
├── .env.example          # Environment variable template
├── scrapers/             # Scraper modules
│   ├── base.py           # Base scraper interface & RawJob dataclass
│   ├── jooble.py         # Jooble REST API scraper
│   ├── stellenwerk.py    # Stellenwerk FAU scraper
│   ├── franken_jobs.py   # inFranken regional scraper
│   ├── putzperle.py      # Putzperle cleaning marketplace scraper
│   └── talent.py         # Talent.com stealth Playwright scraper
├── pipeline/             # Processing stages
│   ├── normalizer.py     # Schema unification & SHA256 job ID generation
│   ├── deduplicator.py   # SQLite duplicate prevention
│   ├── pre_filter.py     # Regex heuristic filter
│   └── llm_filter.py     # Batched Gemini LLM scoring
├── database/             # Storage layer
│   └── models.py         # SQLite schema & query helpers
└── dashboard/            # Local Web UI
    ├── app.py            # Flask server & REST API
    ├── templates/        # HTML templates (index.html)
    └── static/           # CSS design system (style.css)
```

---

## 🚀 Quick Start

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/Nikhil-Shaji/partjobs.git
cd partjobs

python -m pip install -r requirements.txt
python -m playwright install chromium
```

### 2. Configure Environment & Profile

Copy `.env.example` to `.env` and fill in your API keys:

```bash
cp .env.example .env
```

Edit `.env`:
```env
GEMINI_API_KEY=your_gemini_api_key
JOOBLE_API_KEY=your_jooble_api_key
```

Edit `profile.json` with your education, skills, language proficiency, and target locations.

### 3. Run the Scraper Pipeline

```bash
python main.py
```

### 4. Launch Dashboard

```bash
python dashboard/app.py
```

Open **http://127.0.0.1:5000** in your browser.

---

## 📜 License

MIT License
