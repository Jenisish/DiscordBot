"""
MLH (Major League Hacking) scraper.
Scrapes hackathon events from MLH.
"""

import re
from bs4 import BeautifulSoup

from utils.http_client import fetch_html
from utils.helpers import clean_text, extract_location


async def scrape_mlh(url: str = "https://mlh.io/seasons/2025/events") -> list:
    """Scrape hackathon events from MLH."""
    html = await fetch_html(url)
    if not html:
        return []

    soup = BeautifulSoup(html, "lxml")
    opportunities = []

    cards = soup.select(".rounded-card")

    for card in cards:
        full_text = clean_text(card.get_text(separator=" "))
        if not full_text or len(full_text) < 10:
            continue

        # MLH card text format: "Event Name\nDate\nLocation\nType"
        # e.g. "GDG Solution Hacks\nJUN 27 - 29\nToronto, Canada, CA\nIn-Person"
        raw_lines = [l.strip() for l in card.get_text(separator="\n").split("\n") if l.strip()]
        if not raw_lines:
            continue

        title = ""
        date_str = ""
        location = ""
        extra_lines = []

        # First non-empty line is usually the title
        # But sometimes title and date are on same line
        for line in raw_lines:
            line_upper = line.upper()
            is_date = bool(re.search(r'\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\b', line_upper))
            is_type = line_upper in ["IN-PERSON", "DIGITAL", "HYBRID", "IN-PERSON DIVERSITY", "DIGITAL DIVERSITY"]
            is_location = "," in line and not is_date

            if not title:
                # This is the title line — but it might have date appended
                # Try to split: "Hack4Bengal 4.0 JUN 20 - 22" → title="Hack4Bengal 4.0", date="JUN 20 - 22"
                date_match = re.search(r'\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\s+\d{1,2}', line_upper)
                if date_match:
                    title = line[:date_match.start()].strip()
                    date_str = line[date_match.start():].strip()
                else:
                    title = line
            elif is_date and not date_str:
                date_str = line
            elif is_location and not location:
                location = line
            elif not is_type:
                extra_lines.append(line)

        if not title:
            continue

        # Find link
        link = ""
        parent = card.find_parent("a", href=True)
        if parent:
            link = parent["href"]
        else:
            a_el = card.find("a", href=True)
            if a_el:
                link = a_el["href"]
            else:
                # Walk up to find a link
                for ancestor in [card.parent, card.parent.parent if card.parent else None]:
                    if ancestor:
                        a_el = ancestor.find("a", href=True)
                        if a_el:
                            link = a_el["href"]
                            break

        if not link.startswith("http"):
            link = "https://mlh.io" + link if link else ""

        if not location:
            location = extract_location(full_text)

        description_parts = []
        if extra_lines:
            description_parts.extend(extra_lines)
        if date_str:
            description_parts.append(f"Date: {date_str}")
        if location:
            description_parts.append(f"Location: {location}")

        opportunities.append({
            "title": title[:150],
            "url": link if link else url,
            "description": "\n".join(description_parts) if description_parts else full_text[:200],
            "company": "",
            "location": location,
            "job_type": "Hackathon",
            "date": date_str,
            "source": "mlh",
            "source_name": "MLH",
        })

    return opportunities
