"""
PartJobs - Pipeline Orchestrator

Entry point for the full job discovery pipeline:
  scrape → normalize → deduplicate → pre-filter → LLM filter → store

Can be triggered manually or via scheduler.py.
"""

import sys
import asyncio
import logging
from pathlib import Path
from datetime import datetime, timezone

# Ensure project root is on the path
sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from database import models
from scrapers.jooble import JoobleScraper
from scrapers.stellenwerk import StellenwerkScraper
from scrapers.franken_jobs import FrankenJobsScraper
from scrapers.putzperle import PutzperleScraper
from scrapers.talent import TalentScraper
from pipeline.normalizer import normalize_batch
from pipeline.deduplicator import deduplicate
from pipeline.pre_filter import pre_filter
from pipeline.llm_filter import run_llm_filter


# ─── Logging Setup ────────────────────────────────────────────────────────────

def setup_logging():
    """Configure logging to both file and console."""
    config.LOG_DIR.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)-7s %(name)-20s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # File handler (utf-8)
    file_handler = logging.FileHandler(str(config.LOG_FILE), encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    # Console handler (utf-8 re-encoded or error handled)
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.DEBUG)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)


logger = logging.getLogger("main")


# ─── Pipeline ─────────────────────────────────────────────────────────────────

async def run_pipeline():
    """Execute the full job discovery pipeline."""
    setup_logging()
async def run_pipeline():
    """Execute the full job discovery pipeline."""
    setup_logging()
    logger.info("=" * 60)
    logger.info("PartJobs Pipeline -- Starting run")
    logger.info("=" * 60)

    # Step 1: Initialize database
    models.initialize_database()
    run_id = models.create_scrape_run()
    logger.info(f"Scrape run #{run_id} created")

    all_raw_jobs = []
    source_status = {}

    # Step 2: Run Tier 1 & 2 scrapers (safe — API, RSS, simple HTML)
    safe_scrapers = [
        JoobleScraper,
        StellenwerkScraper,
        FrankenJobsScraper,
        PutzperleScraper,
    ]

    for scraper_cls in safe_scrapers:
        scraper = scraper_cls()
        try:
            logger.info(f"> Scraping: {scraper.name}")
            jobs = await scraper.scrape()
            all_raw_jobs.extend(jobs)
            source_status[scraper.name] = {"status": "ok", "count": len(jobs)}
            logger.info(f"  [OK] {scraper.name}: {len(jobs)} jobs found")
        except Exception as e:
            logger.error(f"  [ERR] {scraper.name} failed: {type(e).__name__}: {e}")
            source_status[scraper.name] = {"status": "error", "error": str(e)}

    # Step 3: Run Tier 3 scrapers (Playwright — fully isolated with timeout)
    browser_scrapers = [TalentScraper]

    for scraper_cls in browser_scrapers:
        scraper = scraper_cls()
        try:
            logger.info(f"> Scraping (browser): {scraper.name}")
            jobs = await asyncio.wait_for(
                scraper.scrape(),
                timeout=config.PLAYWRIGHT_TIMEOUT_SECONDS
            )
            all_raw_jobs.extend(jobs)
            source_status[scraper.name] = {"status": "ok", "count": len(jobs)}
            logger.info(f"  [OK] {scraper.name}: {len(jobs)} jobs found")
        except asyncio.TimeoutError:
            logger.warning(f"  [TIMEOUT] {scraper.name} timed out after {config.PLAYWRIGHT_TIMEOUT_SECONDS}s")
            source_status[scraper.name] = {"status": "timeout"}
        except Exception as e:
            logger.error(f"  [ERR] {scraper.name} failed: {type(e).__name__}: {e}")
            source_status[scraper.name] = {"status": "error", "error": str(e)}

    total_raw = len(all_raw_jobs)
    logger.info(f"\nTotal raw jobs scraped: {total_raw}")

    if total_raw == 0:
        logger.warning("No jobs scraped from any source. Ending run.")
        models.update_scrape_run(
            run_id,
            sources_scraped=list(source_status.keys()),
            jobs_found=0, jobs_new=0, jobs_eligible=0, jobs_pre_filtered=0,
            status="completed",
        )
        return

    # Step 4: Normalize
    logger.info("> Normalizing job listings...")
    normalized = normalize_batch(all_raw_jobs)
    logger.info(f"  [OK] {len(normalized)} normalized listings")

    # Step 5: Deduplicate
    logger.info("> Deduplicating against database...")
    new_jobs = deduplicate(normalized)
    logger.info(f"  [OK] {len(new_jobs)} new jobs (filtered {len(normalized) - len(new_jobs)} duplicates)")

    if not new_jobs:
        logger.info("No new jobs this run. All already seen.")
        models.update_scrape_run(
            run_id,
            sources_scraped=list(source_status.keys()),
            jobs_found=total_raw, jobs_new=0, jobs_eligible=0, jobs_pre_filtered=0,
            status="completed",
        )
        return

    # Step 6: Pre-filter (local regex heuristics)
    logger.info("> Running pre-filter (regex heuristics)...")
    passed_jobs, rejected_jobs = pre_filter(new_jobs)
    logger.info(f"  [OK] {len(passed_jobs)} passed, {len(rejected_jobs)} pre-filtered out")

    # Store pre-filtered rejected jobs in DB (for tracking)
    if rejected_jobs:
        models.insert_jobs_batch([j.to_dict() for j in rejected_jobs])

    # Step 7: LLM filter (Gemini batch scoring)
    if passed_jobs:
        logger.info(f"> Running LLM filter on {len(passed_jobs)} jobs...")
        scored_jobs = run_llm_filter(passed_jobs)
        logger.info("  [OK] LLM scoring complete")

        # Store scored jobs in DB
        eligible_count = sum(1 for j in scored_jobs if j.is_eligible)
        models.insert_jobs_batch([j.to_dict() for j in scored_jobs])
        logger.info(f"  [OK] Stored: {eligible_count} eligible, {len(scored_jobs) - eligible_count} rejected by LLM")
    else:
        eligible_count = 0
        logger.info("No jobs passed pre-filter -- skipping LLM step")

    # Step 8: Update run stats
    models.update_scrape_run(
        run_id,
        sources_scraped=list(source_status.keys()),
        jobs_found=total_raw,
        jobs_new=len(new_jobs),
        jobs_eligible=eligible_count,
        jobs_pre_filtered=len(rejected_jobs),
        status="completed",
    )

    # Summary
    logger.info("")
    logger.info("=" * 60)
    logger.info("Pipeline complete!")
    logger.info(f"  Sources:       {', '.join(source_status.keys())}")
    logger.info(f"  Raw scraped:   {total_raw}")
    logger.info(f"  New:           {len(new_jobs)}")
    logger.info(f"  Pre-filtered:  {len(rejected_jobs)}")
    logger.info(f"  LLM evaluated: {len(passed_jobs)}")
    logger.info(f"  Eligible:      {eligible_count}")
    logger.info("=" * 60)

    # Print source health
    for name, status in source_status.items():
        icon = "[OK]" if status["status"] == "ok" else "[ERR]"
        logger.info(f"  {icon} {name}: {status}")


# ─── Entry Point ──────────────────────────────────────────────────────────────

def main():
    """Synchronous entry point."""
    try:
        asyncio.run(run_pipeline())
    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user.")
    except Exception as e:
        logger.critical(f"Pipeline crashed: {type(e).__name__}: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
