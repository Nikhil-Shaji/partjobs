"""
PartJobs - Jooble REST API Scraper (Tier 1)

Uses the official Jooble API for reliable, structured job data.
Register for a free API key at: https://jooble.org/api/about
"""

import asyncio
import logging
from typing import List

import requests

from scrapers.base import BaseScraper, RawJob
import config


class JoobleScraper(BaseScraper):
    name = "jooble"

    async def scrape(self) -> List[RawJob]:
        api_key = config.JOOBLE_API_KEY
        if not api_key or api_key == "your_jooble_api_key_here":
            self.logger.warning("JOOBLE_API_KEY is not set. Skipping Jooble.")
            return []

        url = f"https://jooble.org/api/{api_key}"
        keywords = (
            config.SEARCH_KEYWORDS.get("german", [])
            + config.SEARCH_KEYWORDS.get("english", [])
        )
        pairs = self._build_search_pairs(keywords, config.TARGET_LOCATIONS)

        seen_urls: set[str] = set()
        jobs: List[RawJob] = []

        for kw, loc in pairs:
            for page in range(1, config.MAX_PAGES_PER_QUERY + 1):
                payload = {
                    "keywords": kw,
                    "location": loc,
                    "radius": config.SEARCH_RADIUS_KM,
                    "page": page,
                }
                try:
                    response = await asyncio.to_thread(
                        requests.post, url, json=payload, timeout=30
                    )
                    if response.status_code != 200:
                        self.logger.error(
                            f"Jooble API error {response.status_code} for '{kw}' in '{loc}'"
                        )
                        break

                    data = response.json()
                    items = data.get("jobs", [])
                    if not items:
                        break

                    for item in items:
                        link = item.get("link", "")
                        if not link or link in seen_urls:
                            continue

                        seen_urls.add(link)
                        jobs.append(
                            RawJob(
                                source=self.name,
                                title=item.get("title", ""),
                                company=item.get("company", ""),
                                location=item.get("location", ""),
                                description=item.get("snippet", ""),
                                url=link,
                                posted_date=item.get("updated", ""),
                                raw_data=item,
                            )
                        )
                except Exception as e:
                    self.logger.error(
                        f"Error scraping Jooble for '{kw}', '{loc}', page {page}: {e}"
                    )

                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        self.logger.info(f"Jooble: collected {len(jobs)} unique jobs")
        return jobs
