"""
PartJobs - Base Scraper Interface

Defines the abstract base class and shared data structures for all scrapers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Optional
import logging


@dataclass
class RawJob:
    """Unified raw job representation from any source."""
    source: str                         # e.g., "jooble", "stellenwerk"
    title: str
    company: Optional[str] = None
    location: Optional[str] = None
    description: str = ""               # Full text or summary
    url: str = ""                       # Link to original listing
    posted_date: Optional[str] = None   # ISO date string or natural language
    raw_data: dict = field(default_factory=dict)  # Source-specific metadata

    def to_dict(self) -> dict:
        return asdict(self)


class BaseScraper(ABC):
    """Abstract base class for all job scrapers."""

    name: str = "base"

    def __init__(self):
        self.logger = logging.getLogger(f"scraper.{self.name}")

    @abstractmethod
    async def scrape(self) -> list[RawJob]:
        """
        Execute scraping and return a list of RawJob objects.

        Must handle its own:
        - Pagination
        - Rate limiting / delays
        - Error recovery / retries

        Returns:
            List of RawJob objects extracted from the source.
        """
        ...

    def _build_search_pairs(self, keywords: list[str], locations: list[str]) -> list[tuple[str, str]]:
        """Generate all (keyword, location) combinations for searching."""
        return [(kw, loc) for kw in keywords for loc in locations]

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__} source='{self.name}'>"
