"""
Unstop scraper.
Scrapes internships, hackathons, and competitions from Unstop.
Note: Unstop is a JS-rendered SPA. We extract from meta tags and JSON-LD.
"""

import json
import re
from bs4 import BeautifulSoup

from utils.http_client import fetch_html
from utils.helpers import clean_text, extract_company, extract_location, extract_job_type


async def scrape_unstop(url: str) -> list:
    """Scrape opportunities from Unstop."""
    html = await fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "lxml")
    opportunities = []

    # Try JSON-LD structured data
    json_ld_scripts = soup.find_all("script", type="application/ld+json")
    for script in json_ld_scripts:
        try:
            data = json.loads(script.string)
            if isinstance(data, list):
                for item in data:
                    if item.get("@type") in ["JobPosting", "Event"]:
                        opportunities.append(_parse_unstop_item(item, url))
            elif isinstance(data, dict):
                if data.get("@type") in ["JobPosting", "Event", "ItemList"]:
                    if "itemListElement" in data:
                        for item in data["itemListElement"]:
                            opportunities.append(_parse_unstop_item(item, url))
                    else:
                        opportunities.append(_parse_unstop_item(data, url))
        except (json.JSONDecodeError, TypeError, KeyError):
            pass

    # Try meta tags
    if not opportunities:
        meta_title = soup.find("meta", property="og:title")
        meta_desc = soup.find("meta", property="og:description")
        if meta_title and meta_desc:
            title = meta_title.get("content", "")
            desc = meta_desc.get("content", "")
            if title:
                opportunities.append({
                    "title": title[:150],
                    "url": url,
                    "description": desc[:300],
                    "company": extract_company(f"{title} {desc}"),
                    "location": extract_location(f"{title} {desc}"),
                    "job_type": extract_job_type(f"{title} {desc}"),
                    "source": "unstop",
                    "source_name": _get_unstop_source_name(url),
                })

    return opportunities


def _parse_unstop_item(item: dict, url: str) -> dict:
    """Parse a JSON-LD item from Unstop."""
    title = item.get("title", item.get("name", ""))
    description = item.get("description", "")
    job_url = item.get("url", url)

    # Company
    company = ""
    org = item.get("hiringOrganization", item.get("organizer", {}))
    if isinstance(org, dict):
        company = org.get("name", "")

    # Location
    location = ""
    loc = item.get("jobLocation", item.get("location", {}))
    if isinstance(loc, dict):
        address = loc.get("address", {})
        if isinstance(address, dict):
            location = address.get("addressLocality", address.get("addressRegion", ""))
        elif isinstance(address, str):
            location = address

    # Date
    date_str = item.get("datePosted", item.get("startDate", ""))

    # Job type
    job_type = item.get("employmentType", "")
    if not job_type:
        job_type = extract_job_type(f"{title} {description}")

    return {
        "title": title[:150],
        "url": job_url,
        "description": clean_text(description)[:300],
        "company": company,
        "location": location,
        "job_type": job_type,
        "date": date_str[:10] if date_str else "",
        "source": "unstop",
        "source_name": _get_unstop_source_name(url),
    }


def _get_unstop_source_name(url: str) -> str:
    if "internship" in url:
        return "Unstop Internships"
    elif "hackathon" in url:
        return "Unstop Hackathons"
    elif "competition" in url:
        return "Unstop Competitions"
    return "Unstop"
