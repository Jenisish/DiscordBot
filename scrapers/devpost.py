"""
Devpost hackathon scraper.
Note: Devpost is a JS-rendered SPA. We extract from meta tags and structured data.
"""

import json
import re
from bs4 import BeautifulSoup

from utils.http_client import fetch_html
from utils.helpers import clean_text, extract_company, extract_location


async def scrape_devpost(url: str = "https://devpost.com/hackathons") -> list:
    """Scrape hackathons from Devpost."""
    html = await fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "lxml")
    opportunities = []

    # Try JSON-LD
    json_ld_scripts = soup.find_all("script", type="application/ld+json")
    for script in json_ld_scripts:
        try:
            data = json.loads(script.string)
            if isinstance(data, list):
                for item in data:
                    if item.get("@type") in ["Event", "Hackathon"]:
                        opportunities.append(_parse_devpost_item(item))
            elif isinstance(data, dict):
                if data.get("@type") in ["Event", "Hackathon", "ItemList"]:
                    if "itemListElement" in data:
                        for item in data["itemListElement"]:
                            opportunities.append(_parse_devpost_item(item))
                    else:
                        opportunities.append(_parse_devpost_item(data))
        except (json.JSONDecodeError, TypeError, KeyError):
            pass

    # Try sitemap links
    if not opportunities:
        hack_links = soup.select("a[href*='devpost.com/hackathons/']")
        seen = set()
        for a in hack_links:
            href = a.get("href", "")
            text = clean_text(a.get_text())
            if href and text and href not in seen and len(text) > 5:
                seen.add(href)
                opportunities.append({
                    "title": text[:150],
                    "url": href,
                    "description": text[:300],
                    "company": "",
                    "location": "",
                    "job_type": "Hackathon",
                    "source": "devpost",
                    "source_name": "Devpost",
                })

    return opportunities


def _parse_devpost_item(item: dict) -> dict:
    title = item.get("title", item.get("name", ""))
    description = item.get("description", "")
    url = item.get("url", "")

    # Location
    location = ""
    loc = item.get("location", {})
    if isinstance(loc, dict):
        location = loc.get("name", loc.get("address", ""))
    elif isinstance(loc, str):
        location = loc

    # Date
    date_str = item.get("startDate", "")

    return {
        "title": title[:150],
        "url": url,
        "description": clean_text(description)[:300],
        "company": extract_company(f"{title} {description}"),
        "location": location,
        "job_type": "Hackathon",
        "date": date_str[:10] if date_str else "",
        "source": "devpost",
        "source_name": "Devpost",
    }
