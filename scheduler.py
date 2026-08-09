"""
PartJobs - Scheduler

Runs the job discovery pipeline on a twice-daily schedule (08:00 and 18:00).
Can also be set up via Windows Task Scheduler for zero-process overhead.

Usage:
    # Option 1: Run as persistent process
    python scheduler.py

    # Option 2: Windows Task Scheduler (recommended)
    schtasks /create /tn "PartJobs Morning" /tr "python c:\\...\\main.py" /sc daily /st 08:00
    schtasks /create /tn "PartJobs Evening" /tr "python c:\\...\\main.py" /sc daily /st 18:00
"""

import sys
import time
import logging
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import schedule
import config
from main import main as run_pipeline


logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s] %(levelname)-7s │ %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("scheduler")


def job():
    """Execute the full pipeline."""
    logger.info("⏰ Scheduled run triggered")
    try:
        run_pipeline()
    except Exception as e:
        logger.error(f"Scheduled run failed: {type(e).__name__}: {e}")


def main():
    """Set up and run the scheduler."""
    logger.info("PartJobs Scheduler starting...")
    logger.info(f"Scheduled times: {', '.join(config.SCAN_TIMES)}")

    for scan_time in config.SCAN_TIMES:
        schedule.every().day.at(scan_time).do(job)
        logger.info(f"  ✓ Registered daily run at {scan_time}")

    logger.info("Scheduler running. Press Ctrl+C to stop.")
    logger.info("")

    try:
        while True:
            schedule.run_pending()
            time.sleep(30)  # Check every 30 seconds
    except KeyboardInterrupt:
        logger.info("Scheduler stopped by user.")


if __name__ == "__main__":
    main()
