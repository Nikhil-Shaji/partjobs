"""
PartJobs - Franken Regional Jobs Scraper (Tier 2)

Scrapes jobs.infranken.de — the inFranken.de regional job portal for Franconia.
Extracts job listings from target categories and search queries.
"""

import asyncio
import logging
from typing import List
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, RawJob
import config


class FrankenJobsScraper(BaseScraper):
    name = "franken_jobs"

    BASE_URL = "https://jobs.infranken.de"
    SEARCH_URL = "https://jobs.infranken.de/stellenangebote"
    CATEGORY_URLS = [
        "https://jobs.infranken.de/stellenangebote/minijobs",
        "https://jobs.infranken.de/stellenangebote/praktikum",
        "https://jobs.infranken.de/stellenangebote/aushilfe",
        "https://jobs.infranken.de/stellenangebote",
    ]

    async def scrape(self) -> List[RawJob]:
        keywords = (
            config.SEARCH_KEYWORDS.get("german", [])
            + config.SEARCH_KEYWORDS.get("english", [])
        )
        pairs = self._build_search_pairs(keywords, config.TARGET_LOCATIONS)

        seen_urls: set[str] = set()
        jobs: List[RawJob] = []
        headers = {"User-Agent": config.USER_AGENT}

        # Step 1: Scrape target category pages on inFranken
        for cat_url in self.CATEGORY_URLS:
            try:
                self.logger.info(f"Fetching inFranken category page: {cat_url}")
                response = await asyncio.to_thread(
                    requests.get, cat_url, headers=headers, timeout=20
                )
                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, "html.parser")
                    cat_jobs = self._extract_jobs_from_soup(soup, cat_url, seen_urls)
                    if cat_jobs:
                        self.logger.info(f"Found {len(cat_jobs)} jobs on {cat_url}")
                        jobs.extend(cat_jobs)
            except Exception as e:
                self.logger.warning(f"Error fetching category {cat_url}: {e}")
            await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        # Step 2: Keyword search queries on inFranken
        for kw, loc in pairs[:6]:  # Limit query pairs to top combinations
            try:
                params = {"q": kw, "l": loc}
                self.logger.info(f"Searching infranken: q='{kw}', l='{loc}'")
                response = await asyncio.to_thread(
                    requests.get,
                    self.SEARCH_URL,
                    params=params,
                    headers=headers,
                    timeout=20,
                )

                if response.status_code == 200:
                    soup = BeautifulSoup(response.text, "html.parser")
                    search_jobs = self._extract_jobs_from_soup(soup, self.SEARCH_URL, seen_urls)
                    if search_jobs:
                        jobs.extend(search_jobs)

            except Exception as e:
                self.logger.error(f"Error searching infranken for '{kw}': {e}")

            await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        self.logger.info(f"Franken Jobs (infranken): collected {len(jobs)} unique jobs")
        return jobs

    def _extract_jobs_from_soup(
        self, soup: BeautifulSoup, page_url: str, seen_urls: set
    ) -> List[RawJob]:
        """Extract job listings from inFranken HTML page."""
        jobs = []

        # Find all job links following pattern /jobs/<id>/<slug>
        job_links = soup.find_all(
            "a",
            href=lambda h: h and h.startswith("/jobs/") and len(h) > 10,
        )

        for link in job_links:
            href = link.get("href", "")
            full_url = urljoin(self.BASE_URL, href)

            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)

            title = link.get_text(strip=True)
            if not title or len(title) < 4:
                continue

            # Try to find parent card for location/company/description
            company = "inFranken Regional"
            location = "Franken Region"

            parent = link.find_parent(["div", "article", "li"])
            if parent:
                # Try location elements
                loc_elem = parent.select_one(".location, .job-location, span[class*='location']")
                if loc_elem:
                    location = loc_elem.get_text(strip=True)

                comp_elem = parent.select_one(".company, .employer, span[class*='company']")
                if comp_elem:
                    company = comp_elem.get_text(strip=True)

            jobs.append(
                RawJob(
                    source=self.name,
                    title=title,
                    company=company,
                    location=location,
                    description=f"{title} - Regional job opportunity via inFranken.de",
                    url=full_url,
                )
            )

        return jobs
