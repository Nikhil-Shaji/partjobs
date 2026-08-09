"""
PartJobs - Database Models & Helpers

SQLite schema management, query helpers, and data access layer.
"""

import sqlite3
import json
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager

# Anchor DB path to THIS file's location — always resolves to database/jobs.db
# regardless of which script is the entry point (main.py vs dashboard/app.py)
_DB_DIR = Path(__file__).resolve().parent
_DB_PATH = _DB_DIR / "jobs.db"


def get_db_path() -> Path:
    """Get the database file path, ensuring parent directory exists."""
    _DB_DIR.mkdir(parents=True, exist_ok=True)
    return _DB_PATH


@contextmanager
def get_connection():
    """Context manager for database connections with WAL mode and foreign keys."""
    conn = sqlite3.connect(str(get_db_path()), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize_database():
    """Create tables if they don't exist."""
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                company TEXT,
                location TEXT,
                description TEXT,
                url TEXT NOT NULL,
                posted_date TEXT,
                scraped_at TEXT NOT NULL,
                eligibility_score REAL,
                feasibility_score REAL,
                overall_score REAL,
                rejection_reason TEXT,
                llm_summary TEXT,
                status TEXT DEFAULT 'new',
                is_eligible INTEGER DEFAULT 1,
                pre_filter_rejected INTEGER DEFAULT 0,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS scrape_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                completed_at TEXT,
                sources_scraped TEXT,
                jobs_found INTEGER DEFAULT 0,
                jobs_new INTEGER DEFAULT 0,
                jobs_eligible INTEGER DEFAULT 0,
                jobs_pre_filtered INTEGER DEFAULT 0,
                status TEXT DEFAULT 'running'
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
            CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
            CREATE INDEX IF NOT EXISTS idx_jobs_is_eligible ON jobs(is_eligible);
            CREATE INDEX IF NOT EXISTS idx_jobs_overall_score ON jobs(overall_score);
            CREATE INDEX IF NOT EXISTS idx_jobs_scraped_at ON jobs(scraped_at);
        """)


def job_exists(job_id: str) -> bool:
    """Check if a job ID already exists in the database."""
    with get_connection() as conn:
        row = conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return row is not None


def insert_job(job: dict):
    """Insert a single job into the database."""
    with get_connection() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO jobs
            (id, source, title, company, location, description, url,
             posted_date, scraped_at, eligibility_score, feasibility_score,
             overall_score, rejection_reason, llm_summary, status,
             is_eligible, pre_filter_rejected)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            job["id"],
            job["source"],
            job["title"],
            job.get("company"),
            job.get("location"),
            job.get("description"),
            job["url"],
            job.get("posted_date"),
            job["scraped_at"],
            job.get("eligibility_score"),
            job.get("feasibility_score"),
            job.get("overall_score"),
            job.get("rejection_reason"),
            job.get("llm_summary"),
            job.get("status", "new"),
            job.get("is_eligible", 1),
            job.get("pre_filter_rejected", 0),
        ))


def insert_jobs_batch(jobs: list[dict]):
    """Insert multiple jobs in a single transaction."""
    with get_connection() as conn:
        conn.executemany("""
            INSERT OR IGNORE INTO jobs
            (id, source, title, company, location, description, url,
             posted_date, scraped_at, eligibility_score, feasibility_score,
             overall_score, rejection_reason, llm_summary, status,
             is_eligible, pre_filter_rejected)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            (
                j["id"], j["source"], j["title"], j.get("company"),
                j.get("location"), j.get("description"), j["url"],
                j.get("posted_date"), j["scraped_at"],
                j.get("eligibility_score"), j.get("feasibility_score"),
                j.get("overall_score"), j.get("rejection_reason"),
                j.get("llm_summary"), j.get("status", "new"),
                j.get("is_eligible", 1), j.get("pre_filter_rejected", 0),
            )
            for j in jobs
        ])


def update_job_llm_results(job_id: str, results: dict):
    """Update a job with LLM evaluation results."""
    with get_connection() as conn:
        conn.execute("""
            UPDATE jobs SET
                eligibility_score = ?,
                feasibility_score = ?,
                overall_score = ?,
                rejection_reason = ?,
                llm_summary = ?,
                is_eligible = ?,
                status = ?
            WHERE id = ?
        """, (
            results.get("eligibility_score"),
            results.get("feasibility_score"),
            results.get("overall_score"),
            results.get("rejection_reason"),
            results.get("llm_summary"),
            1 if results.get("eligible", True) else 0,
            "new" if results.get("eligible", True) else "rejected",
            job_id,
        ))


def update_job_status(job_id: str, status: str):
    """Update the status of a job (new/applied/rejected/not_interested)."""
    with get_connection() as conn:
        conn.execute("UPDATE jobs SET status = ? WHERE id = ?", (status, job_id))


def get_eligible_jobs(limit: int = 100, offset: int = 0) -> list[dict]:
    """Get eligible jobs ordered by overall score descending."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM jobs
            WHERE is_eligible = 1 AND pre_filter_rejected = 0
            ORDER BY COALESCE(overall_score, -1) DESC, scraped_at DESC
            LIMIT ? OFFSET ?
        """, (limit, offset)).fetchall()
        return [dict(row) for row in rows]


def get_jobs_by_status(status: str, limit: int = 100) -> list[dict]:
    """Get jobs filtered by status."""
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM jobs
            WHERE status = ?
            ORDER BY COALESCE(overall_score, -1) DESC, scraped_at DESC
            LIMIT ?
        """, (status, limit)).fetchall()
        return [dict(row) for row in rows]


def get_all_jobs(limit: int = 200, offset: int = 0,
                 source: str = None, min_score: float = None) -> list[dict]:
    """Get all jobs with optional filters."""
    query = "SELECT * FROM jobs WHERE 1=1"
    params = []

    if source:
        query += " AND source = ?"
        params.append(source)
    if min_score is not None and min_score > 0:
        query += " AND COALESCE(overall_score, 0) >= ?"
        params.append(min_score)

    query += " ORDER BY scraped_at DESC, COALESCE(overall_score, -1) DESC LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with get_connection() as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def get_dashboard_stats() -> dict:
    """Get aggregate stats for the dashboard."""
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        eligible = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE is_eligible = 1 AND pre_filter_rejected = 0"
        ).fetchone()[0]
        applied = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE status = 'applied'"
        ).fetchone()[0]
        pre_filtered = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE pre_filter_rejected = 1"
        ).fetchone()[0]
        new_today = conn.execute(
            "SELECT COUNT(*) FROM jobs WHERE date(scraped_at) = date('now') AND is_eligible = 1"
        ).fetchone()[0]

        # Source breakdown
        source_rows = conn.execute("""
            SELECT source, COUNT(*) as count,
                   SUM(CASE WHEN is_eligible = 1 AND pre_filter_rejected = 0 THEN 1 ELSE 0 END) as eligible
            FROM jobs GROUP BY source
        """).fetchall()
        sources = {row["source"]: {"total": row["count"], "eligible": row["eligible"]}
                   for row in source_rows}

        # Latest run
        latest_run = conn.execute(
            "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()

        return {
            "total_jobs": total,
            "eligible_jobs": eligible,
            "applied_jobs": applied,
            "pre_filtered_jobs": pre_filtered,
            "new_today": new_today,
            "sources": sources,
            "latest_run": dict(latest_run) if latest_run else None,
        }


def create_scrape_run() -> int:
    """Create a new scrape run record and return its ID."""
    with get_connection() as conn:
        cursor = conn.execute(
            "INSERT INTO scrape_runs (started_at, status) VALUES (?, 'running')",
            (datetime.now(timezone.utc).isoformat(),)
        )
        return cursor.lastrowid


def update_scrape_run(run_id: int, sources_scraped: list[str],
                      jobs_found: int, jobs_new: int,
                      jobs_eligible: int, jobs_pre_filtered: int,
                      status: str = "completed"):
    """Update a scrape run record with results."""
    with get_connection() as conn:
        conn.execute("""
            UPDATE scrape_runs SET
                completed_at = ?,
                sources_scraped = ?,
                jobs_found = ?,
                jobs_new = ?,
                jobs_eligible = ?,
                jobs_pre_filtered = ?,
                status = ?
            WHERE id = ?
        """, (
            datetime.now(timezone.utc).isoformat(),
            json.dumps(sources_scraped),
            jobs_found,
            jobs_new,
            jobs_eligible,
            jobs_pre_filtered,
            status,
            run_id,
        ))
