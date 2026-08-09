"""
PartJobs - Talent.com Stealth Browser Scraper (Tier 3)

Scrapes de.talent.com using Playwright with enhanced anti-detection measures.
Uses correct CSS selectors: card__job, card__title, card__job-empname, etc.
Gracefully degrades on CAPTCHA/block — returns whatever was collected.
"""

import asyncio
import logging
import random
from typing import List
from urllib.parse import urljoin

from scrapers.base import BaseScraper, RawJob
import config

# Pool of realistic user agents to rotate
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
]

# Stealth init script to mask automation indicators
STEALTH_SCRIPT = """
// Remove webdriver flag
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });

// Override plugins to look real
Object.defineProperty(navigator, 'plugins', {
    get: () => [
        { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer' },
        { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai' },
        { name: 'Native Client', filename: 'internal-nacl-plugin' },
    ]
});

// Override languages
Object.defineProperty(navigator, 'languages', { get: () => ['de-DE', 'de', 'en-US', 'en'] });

// Override permissions
const originalQuery = window.navigator.permissions.query;
window.navigator.permissions.query = (parameters) =>
    parameters.name === 'notifications'
        ? Promise.resolve({ state: Notification.permission })
        : originalQuery(parameters);

// Remove automation-related chrome properties
if (window.chrome) {
    window.chrome.runtime = { connect: () => {}, sendMessage: () => {} };
}

// Fix iframe contentWindow
const originalAttachShadow = Element.prototype.attachShadow;
Element.prototype.attachShadow = function() {
    return originalAttachShadow.apply(this, arguments);
};
"""


class TalentScraper(BaseScraper):
    name = "talent"

    async def scrape(self) -> List[RawJob]:
        keywords = config.SEARCH_KEYWORDS.get("german", [])[:4]  # Limit to top 4 DE keywords
        pairs = self._build_search_pairs(keywords, config.TARGET_LOCATIONS[:2])  # Limit combos

        seen_urls: set[str] = set()
        jobs: List[RawJob] = []
        blocked = False

        try:
            from playwright.async_api import async_playwright, Error as PlaywrightError
        except ImportError:
            self.logger.error("Playwright not installed. Skipping talent.com.")
            return []

        browser = None
        try:
            async with async_playwright() as p:
                # Launch with enhanced stealth args
                browser = await p.chromium.launch(
                    headless=True,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--disable-dev-shm-usage",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--disable-infobars",
                        "--window-size=1920,1080",
                        "--disable-extensions",
                        "--disable-gpu",
                    ],
                )

                # Randomize user agent per session
                ua = random.choice(USER_AGENTS)
                context = await browser.new_context(
                    viewport={"width": 1920, "height": 1080},
                    user_agent=ua,
                    locale="de-DE",
                    timezone_id="Europe/Berlin",
                    geolocation={"latitude": 49.4521, "longitude": 11.0767},  # Nürnberg
                    permissions=["geolocation"],
                )

                # Inject stealth script before any page loads
                await context.add_init_script(STEALTH_SCRIPT)

                page = await context.new_page()

                # Pre-navigation warmup: visit a neutral page first
                try:
                    await page.goto("https://de.talent.com", timeout=15000)
                    await asyncio.sleep(random.uniform(2.0, 4.0))
                except Exception:
                    self.logger.debug("Warmup page load failed, continuing anyway")

                for kw, loc in pairs:
                    if blocked:
                        break

                    try:
                        url = f"https://de.talent.com/jobs?k={kw}&l={loc}"
                        self.logger.info(f"Talent.com: navigating to {url}")

                        # Random pre-navigation delay
                        await asyncio.sleep(random.uniform(1.5, 3.5))

                        await page.goto(url, timeout=30000, wait_until="domcontentloaded")

                        # Wait for page to settle
                        await asyncio.sleep(random.uniform(3.0, 6.0))

                        # Check for bot detection — be specific to avoid false positives
                        blocked = await self._check_blocked(page)
                        if blocked:
                            self.logger.warning(
                                f"Talent.com: anti-bot block detected. "
                                f"Returning {len(jobs)} jobs collected so far."
                            )
                            break

                        # Human-like scrolling
                        await self._human_scroll(page)

                        # Extract job cards
                        page_jobs = await self._extract_jobs(page, seen_urls)
                        if page_jobs:
                            self.logger.info(
                                f"Talent.com: found {len(page_jobs)} jobs for '{kw}' in '{loc}'"
                            )
                            jobs.extend(page_jobs)
                        else:
                            self.logger.debug(
                                f"Talent.com: no jobs found for '{kw}' in '{loc}'"
                            )

                    except Exception as e:
                        self.logger.warning(f"Talent.com page error: {e}")
                        # Don't break the loop — try next search combo

                    await asyncio.sleep(random.uniform(3.0, 7.0))

        except Exception as e:
            self.logger.error(f"Talent.com Playwright error: {type(e).__name__}: {e}")
        finally:
            if browser:
                try:
                    await browser.close()
                except Exception:
                    pass

        self.logger.info(f"Talent.com: collected {len(jobs)} unique jobs total")
        return jobs

    async def _check_blocked(self, page) -> bool:
        """Check if we hit a CAPTCHA or bot challenge page."""
        try:
            # Check page title for challenge indicators
            title = await page.title()
            title_lower = title.lower() if title else ""
            if any(x in title_lower for x in ["blocked", "captcha", "verify", "security check"]):
                return True

            # Check for DataDome / Cloudflare challenge elements
            challenge_selectors = [
                "iframe[src*='captcha']",
                "iframe[src*='datadome']",
                "iframe[src*='challenge']",
                "#captcha-container",
                ".cf-browser-verification",
                "#challenge-running",
                "#challenge-form",
                "[data-datadome]",
            ]
            for selector in challenge_selectors:
                elem = await page.query_selector(selector)
                if elem:
                    return True

            # Check if the page has actual job content (not just a challenge page)
            body_text = await page.inner_text("body")
            if len(body_text) < 200:
                # Very short body likely means a challenge page
                return True

            return False

        except Exception:
            return False

    async def _human_scroll(self, page):
        """Simulate human-like scrolling behavior."""
        try:
            for _ in range(random.randint(2, 4)):
                scroll_amount = random.randint(300, 700)
                await page.mouse.wheel(0, scroll_amount)
                await asyncio.sleep(random.uniform(0.5, 1.5))

            # Scroll back up slightly (humans do this)
            await page.mouse.wheel(0, -random.randint(50, 150))
            await asyncio.sleep(random.uniform(0.3, 0.8))
        except Exception:
            pass

    async def _extract_jobs(self, page, seen_urls: set) -> List[RawJob]:
        """Extract job listings from the current page."""
        jobs = []

        # Try multiple selector strategies for talent.com's card elements
        card_selectors = [
            "div.card.card__job",       # Primary: card card__job
            "div.card__job",            # Alt primary
            "div[data-id]",             # Data attribute based
            "div.c-card",              # Alternate card format
            "article.card",            # Article-based cards
            "div.card--job",           # Variant
        ]

        cards = []
        for sel in card_selectors:
            cards = await page.query_selector_all(sel)
            if cards:
                self.logger.debug(f"Matched selector '{sel}': {len(cards)} cards")
                break

        if not cards:
            self.logger.debug("No cards matched any selector. Trying broad search.")
            # Broad fallback: any div with a job link
            cards = await page.query_selector_all("div:has(a[href*='/view'])")

        for card in cards:
            try:
                job = await self._parse_card(card, seen_urls)
                if job:
                    jobs.append(job)
            except Exception as e:
                self.logger.debug(f"Error parsing talent card: {e}")

        return jobs

    async def _parse_card(self, card, seen_urls: set) -> RawJob | None:
        """Parse a single job card element."""
        # Title: try specific selectors first
        title = ""
        for sel in ["h2.card__title", "a.card__title-link", "h2 > a", ".c-card__title", "h2", "h3"]:
            elem = await card.query_selector(sel)
            if elem:
                title = (await elem.inner_text()).strip()
                if title:
                    break

        if not title:
            return None

        # Link
        link = ""
        for sel in ["a.card__job-link", "a.goJob", "a[href*='/view']", "a[href*='/job/']", "a"]:
            elem = await card.query_selector(sel)
            if elem:
                href = await elem.get_attribute("href")
                if href:
                    link = href if href.startswith("http") else f"https://de.talent.com{href}"
                    break

        if not link or link in seen_urls:
            return None
        seen_urls.add(link)

        # Company
        company = ""
        for sel in [".card__job-empname", "span.card__job-empname", ".c-card__company", ".company"]:
            elem = await card.query_selector(sel)
            if elem:
                company = (await elem.inner_text()).strip()
                if company:
                    break

        # Location
        location = ""
        for sel in [".card__job-location", "span.card__job-location", ".c-card__location", ".location"]:
            elem = await card.query_selector(sel)
            if elem:
                location = (await elem.inner_text()).strip()
                if location:
                    break

        return RawJob(
            source=self.name,
            title=title,
            company=company,
            location=location,
            url=link,
        )
