"""
PartJobs - Putzperle Cleaning Jobs Scraper (Tier 2)

Scrapes putzperle.de SEO landing pages for cleaning job listings.
Uses corrected CSS selectors matching Putzperle's actual DOM structure:
profile-card, listing-card, search-result-card patterns.
"""

import asyncio
import logging
from typing import List
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from scrapers.base import BaseScraper, RawJob
import config


class PutzperleScraper(BaseScraper):
    name = "putzperle"

    # SEO landing pages with actual cleaning job listings
    LANDING_PAGES = [
        "https://putzperle.de/reinigungskraft-in-nuernberg",
        "https://putzperle.de/reinigungskraft-in-erlangen",
        "https://putzperle.de/reinigungskraft-in-fuerth",
        "https://putzperle.de/putzhilfe-nuernberg",
        "https://putzperle.de/putzhilfe-erlangen",
        "https://putzperle.de/putzhilfe-fuerth",
        "https://putzperle.de/haushaltshilfe-nuernberg",
        "https://putzperle.de/haushaltshilfe-erlangen",
        "https://putzperle.de",
    ]

    async def scrape(self) -> List[RawJob]:
        jobs: List[RawJob] = []
        seen_ids: set[str] = set()
        headers = {"User-Agent": config.USER_AGENT}

        # Use a session to handle cookies / CSRF
        session = requests.Session()
        session.headers.update(headers)

        for url in self.LANDING_PAGES:
            try:
                self.logger.info(f"Scraping Putzperle: {url}")
                response = await asyncio.to_thread(
                    session.get, url, timeout=15
                )

                if response.status_code != 200:
                    self.logger.warning(
                        f"Putzperle returned {response.status_code} for {url}"
                    )
                    continue

                html = response.text
                self.logger.debug(
                    f"Putzperle response: {len(html)} bytes, "
                    f"content-type: {response.headers.get('content-type', 'unknown')}"
                )

                # Check for Cloudflare/bot block
                if len(html) < 500 or "cf-browser-verification" in html.lower():
                    self.logger.warning(
                        f"Putzperle may be blocked (HTML too short: {len(html)} bytes)"
                    )
                    continue

                soup = BeautifulSoup(html, "html.parser")
                page_jobs = self._extract_listings(soup, url, seen_ids)

                if page_jobs:
                    self.logger.info(
                        f"Found {len(page_jobs)} listings on {url}"
                    )
                    jobs.extend(page_jobs)
                else:
                    self.logger.debug(
                        f"No listings found on {url}. "
                        f"Page title: '{soup.title.string if soup.title else 'N/A'}'"
                    )

            except Exception as e:
                self.logger.error(f"Error scraping {url}: {e}")

            await asyncio.sleep(config.REQUEST_DELAY_SECONDS)

        self.logger.info(f"Putzperle: collected {len(jobs)} unique listings")
        return jobs

    def _extract_listings(
        self, soup: BeautifulSoup, page_url: str, seen_ids: set
    ) -> List[RawJob]:
        """Extract job/service listings using multiple selector strategies."""
        jobs = []

        # Strategy 1: Putzperle-specific card selectors
        cards = soup.select(
            "div.profile-card, article.listing-card, "
            "div.search-result-card, div.result-card"
        )

        # Strategy 2: Generic card patterns
        if not cards:
            cards = soup.find_all(
                ["div", "article", "li", "section"],
                class_=lambda c: c and any(
                    x in str(c).lower()
                    for x in [
                        "profile-card", "listing-card", "search-result",
                        "result-card", "card", "listing", "profile",
                        "angebot", "cleaner", "helper",
                    ]
                ),
            )

        # Strategy 3: Look for profile/job links and work backwards
        if not cards:
            profile_links = soup.find_all(
                "a",
                href=lambda h: h and any(
                    x in h for x in ["/profil/", "/reinigungsjob/", "/angebot/", "/detail/"]
                ),
            )
            if profile_links:
                self.logger.debug(
                    f"Found {len(profile_links)} profile links, extracting from parents"
                )
                parents = []
                for link in profile_links:
                    parent = link.find_parent(["div", "article", "li", "section"])
                    if parent and parent not in parents:
                        parents.append(parent)
                cards = parents

        # Strategy 4: Text-content based extraction (last resort)
        if not cards:
            # Look for any sections that contain price indicators (€/Std.)
            all_elements = soup.find_all(
                ["div", "section"],
                string=lambda s: s and ("€" in s or "Std" in s or "Reinigung" in s),
            )
            if all_elements:
                for elem in all_elements:
                    parent = elem.find_parent(["div", "article", "section"])
                    if parent and parent not in cards:
                        cards.append(parent)

        self.logger.debug(f"Found {len(cards)} candidate cards")

        for card in cards:
            parsed = self._parse_listing_card(card, page_url, seen_ids)
            if parsed:
                jobs.append(parsed)

        return jobs

    def _parse_listing_card(
        self, card, page_url: str, seen_ids: set
    ) -> RawJob | None:
        """Parse a single listing card into a RawJob."""
        try:
            # Title / heading
            title_elem = card.select_one(
                "h2.card-title, h3.card-title, h2, h3, "
                ".card-title, .listing-title, .profile-title"
            )
            title = title_elem.get_text(strip=True) if title_elem else ""

            # Profile / provider name
            name_elem = card.select_one(
                ".profile-name, .user-name, .provider-name, .name"
            )
            provider = name_elem.get_text(strip=True) if name_elem else ""

            # Infer fallback title from URL slug (e.g. reinigungskraft-in-nuernberg -> Reinigungskraft in Nürnberg)
            url_slug = page_url.rstrip("/").split("/")[-1].replace("-in-", " in ").replace("-", " ").title()
            
            # If no card heading, use page URL title
            if not title or "unsere putzhilfe" in title.lower() or len(title) > 80:
                title = url_slug if url_slug and "Putzperle" not in url_slug else "Reinigungskraft / Haushaltshilfe"

            if not title or len(title) < 5:
                return None

            # Link
            link_elem = card.select_one(
                "a.profile-link, a[href*='/profil/'], a[href*='/reinigungsjob/'], "
                "a[href*='/angebot/'], a[href*='/detail/'], a"
            )
            link = ""
            if link_elem:
                href = link_elem.get("href", "")
                link = urljoin("https://putzperle.de", href) if href else page_url
            else:
                link = page_url

            # Dedup by link + title combination
            uid = f"{link}|{title}"
            if uid in seen_ids:
                return None
            seen_ids.add(uid)

            # Location
            loc_elem = card.select_one(
                ".location, .distance, .city, .area, "
                "span[class*='location'], div[class*='location'], "
                "span[class*='ort'], div[class*='stadt']"
            )
            location = loc_elem.get_text(strip=True) if loc_elem else ""

            # If no location found, infer from page URL
            if not location:
                if "nuernberg" in page_url.lower():
                    location = "Nürnberg"
                elif "erlangen" in page_url.lower():
                    location = "Erlangen"
                elif "fuerth" in page_url.lower():
                    location = "Fürth"

            # Price / rate
            rate_elem = card.select_one(
                ".hourly-rate, .price, .rate, "
                "span[class*='rate'], span[class*='price'], div[class*='preis']"
            )
            rate = rate_elem.get_text(strip=True) if rate_elem else ""

            # Description
            desc_elem = card.select_one("p, .description, .text, .info")
            desc = desc_elem.get_text(strip=True) if desc_elem else ""
            if rate and rate not in desc:
                desc = f"{desc} | Rate: {rate}".strip(" |")

            return RawJob(
                source=self.name,
                title=title,
                company=provider or "Putzperle",
                location=location,
                description=desc,
                url=link,
            )

        except Exception as e:
            self.logger.debug(f"Error parsing listing card: {e}")
            return None
