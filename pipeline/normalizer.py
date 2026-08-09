"""
PartJobs - Job Listing Normalizer

Converts RawJob objects from various scrapers into a unified JobListing schema
with deterministic IDs for deduplication.
"""

import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional

from scrapers.base import RawJob


@dataclass
class JobListing:
    """Unified, normalized job listing with LLM-assigned fields."""
    id: str                                     # SHA256(source + url)
    source: str
    title: str
    company: Optional[str] = None
    location: Optional[str] = None
    description: str = ""
    url: str = ""
    posted_date: Optional[str] = None
    scraped_at: str = ""

    # LLM-assigned fields (populated after filtering)
    eligibility_score: Optional[float] = None
    feasibility_score: Optional[float] = None
    overall_score: Optional[float] = None
    rejection_reason: Optional[str] = None
    llm_summary: Optional[str] = None
    status: str = "new"                         # new / approved / rejected / applied / not_interested
    is_eligible: int = 1
    pre_filter_rejected: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


def generate_job_id(source: str, url: str) -> str:
    """Generate a deterministic ID by hashing source + url."""
    raw = f"{source}:{url}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def normalize_job(raw: RawJob) -> JobListing:
    """Convert a RawJob into a normalized JobListing."""
    job_id = generate_job_id(raw.source, raw.url)
    now = datetime.now(timezone.utc).isoformat()

    return JobListing(
        id=job_id,
        source=raw.source,
        title=_clean_text(raw.title),
        company=_clean_text(raw.company) if raw.company else None,
        location=_clean_text(raw.location) if raw.location else None,
        description=_clean_text(raw.description),
        url=raw.url.strip(),
        posted_date=raw.posted_date,
        scraped_at=now,
    )


def normalize_batch(raw_jobs: list[RawJob]) -> list[JobListing]:
    """Normalize a batch of RawJob objects."""
    return [normalize_job(raw) for raw in raw_jobs]


def _clean_text(text: str | None) -> str:
    """Clean whitespace, newlines, and control characters from text."""
    if not text:
        return ""
    # Collapse multiple whitespace/newlines into single spaces
    import re
    text = re.sub(r'\s+', ' ', text)
    return text.strip()
