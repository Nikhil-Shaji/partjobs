"""
PartJobs - Database Diagnostic Script
Run from project root: python debug_db.py
"""

import sqlite3
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

print("=" * 60)
print("PartJobs Database Diagnostic")
print("=" * 60)

# 1. Find ALL jobs.db files anywhere in the project tree
print("\n[1] Scanning for ALL jobs.db files in project tree...")
found_dbs = []
for root, dirs, files in os.walk(PROJECT_ROOT):
    for f in files:
        if f == "jobs.db":
            full_path = Path(root) / f
            size = full_path.stat().st_size
            found_dbs.append((full_path, size))
            print(f"  FOUND: {full_path}  ({size:,} bytes)")

if not found_dbs:
    print("  ✗ No jobs.db file found anywhere. Scrapers have never run successfully.")
    print("  → Run 'python main.py' first to populate the database.")
else:
    print(f"\n  Total jobs.db files found: {len(found_dbs)}")
    if len(found_dbs) > 1:
        print("  ⚠ WARNING: Multiple jobs.db files detected! This is likely the bug.")
        print("    The dashboard may be reading from the wrong one.")

# 2. Check the EXPECTED database path (what models.py resolves to)
print("\n[2] Checking expected database path (from models.py)...")
expected_db = PROJECT_ROOT / "database" / "jobs.db"
print(f"  Expected: {expected_db}")
print(f"  Exists:   {expected_db.exists()}")
if expected_db.exists():
    print(f"  Size:     {expected_db.stat().st_size:,} bytes")

# 3. Inspect the expected database contents
print("\n[3] Inspecting expected database contents...")
if expected_db.exists():
    try:
        conn = sqlite3.connect(str(expected_db))
        conn.row_factory = sqlite3.Row

        # Check tables exist
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        table_names = [t["name"] for t in tables]
        print(f"  Tables: {table_names}")

        if "jobs" in table_names:
            total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
            eligible = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE is_eligible = 1 AND pre_filter_rejected = 0"
            ).fetchone()[0]
            rejected = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE is_eligible = 0 OR pre_filter_rejected = 1"
            ).fetchone()[0]
            print(f"  Total rows:     {total}")
            print(f"  Eligible:       {eligible}")
            print(f"  Rejected:       {rejected}")

            # Source breakdown
            sources = conn.execute(
                "SELECT source, COUNT(*) as cnt FROM jobs GROUP BY source"
            ).fetchall()
            print(f"  By source:")
            for s in sources:
                print(f"    {s['source']}: {s['cnt']} jobs")

            # Show first 3 jobs as sample
            if total > 0:
                print(f"\n  Sample jobs (first 3):")
                samples = conn.execute(
                    "SELECT id, source, title, location, overall_score, status "
                    "FROM jobs ORDER BY scraped_at DESC LIMIT 3"
                ).fetchall()
                for j in samples:
                    print(f"    [{j['source']}] {j['title'][:50]}")
                    print(f"      Location: {j['location']}, Score: {j['overall_score']}, Status: {j['status']}")
        else:
            print("  ✗ 'jobs' table does not exist. Database was created but never populated.")

        if "scrape_runs" in table_names:
            runs = conn.execute(
                "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 3"
            ).fetchall()
            print(f"\n  Recent scrape runs:")
            for r in runs:
                print(f"    Run #{r['id']}: {r['status']} | "
                      f"found={r['jobs_found']}, new={r['jobs_new']}, "
                      f"eligible={r['jobs_eligible']}, pre_filtered={r['jobs_pre_filtered']}")

        conn.close()
    except Exception as e:
        print(f"  ✗ Error reading database: {e}")
else:
    print("  ✗ Expected database file does not exist.")
    print("  → Run 'python main.py' to create and populate it.")

# 4. Verify what dashboard/app.py would resolve to
print("\n[4] Simulating dashboard's database resolution...")
try:
    import sys
    sys.path.insert(0, str(PROJECT_ROOT))
    from database.models import get_db_path
    dashboard_db = get_db_path()
    print(f"  models.get_db_path() → {dashboard_db}")
    print(f"  Matches expected:      {dashboard_db == expected_db}")
    print(f"  File exists:           {dashboard_db.exists()}")
except Exception as e:
    print(f"  ✗ Could not import models: {e}")

# 5. Check for ghost DB in dashboard/ directory
print("\n[5] Checking for ghost databases in wrong locations...")
ghost_locations = [
    PROJECT_ROOT / "dashboard" / "jobs.db",
    PROJECT_ROOT / "dashboard" / "database" / "jobs.db",
    PROJECT_ROOT / "jobs.db",
]
for ghost in ghost_locations:
    if ghost.exists():
        size = ghost.stat().st_size
        print(f"  ⚠ GHOST DB: {ghost}  ({size:,} bytes)")
        print(f"    → This may be confusing the dashboard. DELETE this file.")
    else:
        print(f"  ✓ No ghost at: {ghost}")

print("\n" + "=" * 60)
print("Diagnostic complete.")
print("=" * 60)
