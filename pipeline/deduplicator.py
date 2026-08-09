import logging
from pipeline.normalizer import JobListing
from database import models

logger = logging.getLogger(__name__)

def deduplicate(jobs: list[JobListing]) -> list[JobListing]:
    """Filter out jobs that already exist in the database. Return only new jobs."""
    new_jobs = []
    for job in jobs:
        if not models.job_exists(job.id):
            new_jobs.append(job)
    logger.info(f"Deduplication: {len(jobs)} total → {len(new_jobs)} new")
    return new_jobs
