"""
Telegram channel scraper.
Uses the public t.me/s/ web view to scrape messages.
"""

import re
from bs4 import BeautifulSoup

from utils.http_client import fetch_html
from utils.helpers import clean_text, extract_url, extract_company, extract_location, extract_job_type


async def scrape_telegram(channel_url: str) -> list:
    """
    Scrape a Telegram public channel for opportunities.
    """
    html = await fetch_html(channel_url)
    if not html:
        return []

    soup = BeautifulSoup(html, "lxml")
    opportunities = []

    messages = soup.select(".tgme_widget_message_wrap")

    for msg in messages:
        text_el = msg.select_one(".tgme_widget_message_text")
        if not text_el:
            continue

        text = clean_text(text_el.get_text(separator=" "))
        if not text or len(text) < 20:
            continue

        # Extract URL
        url = ""
        link_el = msg.select_one(".tgme_widget_message_text a")
        if link_el and link_el.get("href"):
            url = link_el["href"]
        else:
            url = extract_url(text)

        if not url:
            url = channel_url

        # Date
        date_el = msg.select_one(".tgme_widget_message_date")
        date_str = ""
        if date_el:
            time_el = date_el.select_one("time")
            if time_el and time_el.get("datetime"):
                date_str = time_el["datetime"]

        # Channel name
        channel_name = channel_url.rstrip("/").split("/")[-1]

        # Extract structured fields from text
        company = extract_company(text)
        location = extract_location(text)
        job_type = extract_job_type(text)

        # Title: first line or first 100 chars
        title = text.split("\n")[0].strip() if "\n" in text else text
        title = title[:150] if len(title) > 150 else title

        opportunities.append({
            "title": title,
            "url": url,
            "description": text,
            "company": company,
            "location": location,
            "job_type": job_type,
            "date": date_str,
            "source": "telegram",
            "source_name": f"t.me/{channel_name}",
        })

    return opportunities
