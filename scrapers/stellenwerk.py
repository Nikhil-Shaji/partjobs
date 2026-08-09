"""
PartJobs - Stellenwerk Erlangen-Nürnberg Scraper (Tier 1)

Scrapes the Stellenwerk university job board for FAU Erlangen-Nürnberg.
Uses dual extraction: JSON-LD structured data (most reliable) + HTML DOM fallback.
RSS feeds are deprecated/non-existent on this portal.
"""

import asyncio
import json
import logging
import re
from typing import List
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, RawJob
import config


class StellenwerkScraper(BaseScraper):
    name = "stellenwerk"

    # Known working URLs for Stellenwerk Erlangen-Nürnberg
    BASE_URLS = [
        "https://www.stellenwerk-erlangen-nuernberg.de/",
    ]

    async def scrape(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        seen_urls: set[str] = set()
        headers = {"User-Agent": config.USER_AGENT}

        # Step 1: Scrape the main job board page(s)
        for base_url in self.BASE_URLS:
            try:
                self.logger.info(f"Fetching Stellenwerk: {base_url}")
                response = await asyncio.to_thread(
                    requests.get, base_url, headers=headers, timeout=20
                )

                if response.status_code != 200:
                    self.logger.warning(
                        f"Stellenwerk returned {response.status_code} for {base_url}"
                    )
                    continue

                html = response.text
                self.logger.debug(f"HTML length: {len(html)} bytes")
                soup = BeautifulSoup(html, "html.parser")

                # Strategy 1: Extract from JSON-LD (most reliable)
                jsonld_jobs = self._extract_jsonld(soup, seen_urls)
                if jsonld_jobs:
                    self.logger.info(
                        f"Extracted {len(jsonld_jobs)} jobs from JSON-LD at {base_url}"
                    )
                    jobs.extend(jsonld_jobs)

                # Strategy 2: Extract from HTML DOM
                html_jobs = self._extract_html(soup, base_url, seen_urls)
                if html_jobs:
                    self.logger.info(
                        f"Extracted {len(html_jobs)} jobs from HTML at {base_url}"
                    )
                    jobs.extend(html_jobs)

                if jobs:
                    break  # Got results, no need to try next URL

            except Exception as e:
                self.logger.error(f"Error fetching {base_url}: {e}")

            await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        # Step 2: Try keyword searches if base page had few results
        if len(jobs) < 5:
            search_jobs = await self._search_with_keywords(headers, seen_urls)
            jobs.extend(search_jobs)

        self.logger.info(f"Stellenwerk: collected {len(jobs)} unique jobs")
        return jobs

    def _extract_jsonld(self, soup: BeautifulSoup, seen_urls: set) -> List[RawJob]:
        """Extract jobs from JSON-LD structured data (Schema.org JobPosting)."""
        jobs = []
        scripts = soup.find_all("script", type="application/ld+json")

        for script in scripts:
            try:
                data = json.loads(script.string)

                # Handle both single object and array formats
                items = data if isinstance(data, list) else [data]

                # Also handle @graph format
                if isinstance(data, dict) and "@graph" in data:
                    items = data["@graph"]

                for item in items:
                    if not isinstance(item, dict):
                        continue
                    if item.get("@type") != "JobPosting":
                        continue

                    url = item.get("url", "")
                    if not url or url in seen_urls:
                        continue
                    seen_urls.add(url)

                    # Extract location
                    location = ""
                    job_loc = item.get("jobLocation", {})
                    if isinstance(job_loc, dict):
                        addr = job_loc.get("address", {})
                        if isinstance(addr, dict):
                            parts = [
                                addr.get("addressLocality", ""),
                                addr.get("addressRegion", ""),
                            ]
                            location = ", ".join(p for p in parts if p)
                    elif isinstance(job_loc, str):
                        location = job_loc

                    # Extract description
                    desc = item.get("description", "")
                    if desc:
                        # Strip HTML tags from description
                        desc = BeautifulSoup(desc, "html.parser").get_text(
                            separator=" ", strip=True
                        )[:2000]

                    jobs.append(
                        RawJob(
                            source=self.name,
                            title=item.get("title", ""),
                            company=self._extract_company_jsonld(item),
                            location=location,
                            description=desc,
                            url=url,
                            posted_date=item.get("datePosted", ""),
                            raw_data={"employment_type": item.get("employmentType", "")},
                        )
                    )
            except (json.JSONDecodeError, AttributeError) as e:
                self.logger.debug(f"JSON-LD parse error: {e}")

        return jobs

    @staticmethod
    def _extract_company_jsonld(item: dict) -> str:
        """Extract company name from JSON-LD hiringOrganization."""
        org = item.get("hiringOrganization", {})
        if isinstance(org, dict):
            return org.get("name", "")
        elif isinstance(org, str):
            return org
        return ""

    def _extract_html(
        self, soup: BeautifulSoup, base_url: str, seen_urls: set
    ) -> List[RawJob]:
        """Extract jobs from HTML DOM elements."""
        jobs = []

        # Try multiple selector strategies
        cards = soup.select("article.job-item, div.job-teaser, div.search-result-item")
        if not cards:
            cards = soup.select("li.job-listing, div.job-listing")
        if not cards:
            cards = soup.find_all(
                ["article", "div", "li"],
                class_=lambda c: c
                and any(
                    x in str(c).lower()
                    for x in ["job-item", "job-teaser", "job-listing", "search-result"]
                ),
            )
        if not cards:
            # Last resort: find all links to job detail pages
            job_links = soup.find_all(
                "a",
                href=lambda h: h
                and (any(x in h for x in ["/job/", "/angebot/", "/stelle/"]) or (h.startswith("/erlangen-nuernberg/") and len(h) > 25)),
            )
            for link in job_links:
                href = link.get("href", "")
                full_url = urljoin(base_url, href)
                if full_url in seen_urls:
                    continue
                seen_urls.add(full_url)
                title = link.get_text(strip=True)
                # Clean up date prefix if present (e.g., "vor 2 TagenJob Title")
                import re
                title = re.sub(r"^vor \d+ Tagen?", "", title).strip()
                if title and len(title) > 5:
                    jobs.append(
                        RawJob(
                            source=self.name,
                            title=title,
                            location="Erlangen / Nürnberg",
                            company="Stellenwerk FAU",
                            url=full_url,
                        )
                    )
            return jobs

        for card in cards:
            try:
                # Title
                title_elem = card.select_one(
                    "h2.job-title, h3.job-title, a.job-link, h2 a, h3 a, h2, h3"
                )
                if not title_elem:
                    continue

                title = title_elem.get_text(strip=True)
                if not title or len(title) < 3:
                    continue

                # Link
                link_elem = (
                    title_elem
                    if title_elem.name == "a"
                    else title_elem.find("a")
                    or card.find("a", href=True)
                )
                href = link_elem.get("href", "") if link_elem else ""
                full_url = urljoin(base_url, href) if href else ""

                if full_url in seen_urls:
                    continue
                if full_url:
                    seen_urls.add(full_url)

                # Company
                comp_elem = card.select_one(
                    ".company, .employer, span[class*='company'], div[class*='employer']"
                )
                company = comp_elem.get_text(strip=True) if comp_elem else ""

                # Location
                loc_elem = card.select_one(
                    ".job-location, .location, span[class*='location'], span[class*='ort']"
                )
                location = loc_elem.get_text(strip=True) if loc_elem else ""

                # Job type
                type_elem = card.select_one(
                    ".job-type, span[class*='type'], span[class*='typ']"
                )
                job_type = type_elem.get_text(strip=True) if type_elem else ""

                jobs.append(
                    RawJob(
                        source=self.name,
                        title=title,
                        company=company,
                        location=location,
                        url=full_url,
                        raw_data={"job_type": job_type},
                    )
                )
            except Exception as e:
                self.logger.debug(f"Error parsing card: {e}")

        return jobs

    async def _search_with_keywords(
        self, headers: dict, seen_urls: set
    ) -> List[RawJob]:
        """Search with specific keywords to find more listings."""
        jobs = []
        search_terms = ["Minijob", "Werkstudent", "Aushilfe", "Teilzeit"]

        for term in search_terms:
            for base in self.BASE_URLS:
                try:
                    # Try common search parameter patterns
                    search_url = f"{base}?search={term}"
                    self.logger.info(f"Stellenwerk search: {search_url}")
                    response = await asyncio.to_thread(
                        requests.get, search_url, headers=headers, timeout=15
                    )

                    if response.status_code == 200:
                        soup = BeautifulSoup(response.text, "html.parser")
                        jsonld_jobs = self._extract_jsonld(soup, seen_urls)
                        jobs.extend(jsonld_jobs)
                        html_jobs = self._extract_html(soup, base, seen_urls)
                        jobs.extend(html_jobs)

                        if jsonld_jobs or html_jobs:
                            break  # This base URL works for search

                except Exception as e:
                    self.logger.debug(f"Search error for '{term}': {e}")

                await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        return jobs
