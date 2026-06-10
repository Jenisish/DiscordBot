"""Simple utility helpers."""

import hashlib
import re
from datetime import datetime, timezone, timedelta

# ── Timezone ─────────────────────────────────────────────
IST = timezone(timedelta(hours=5, minutes=30))  # Asia/Kolkata


def now_iso() -> str:
    """Current time as ISO string in Asia/Kolkata timezone."""
    return datetime.now(IST).isoformat()


def now_utc() -> datetime:
    """Current UTC datetime."""
    return datetime.now(timezone.utc)


# ── Hashing ──────────────────────────────────────────────
def url_hash(url: str) -> str:
    """Generate a short hash of a URL for deduplication."""
    return hashlib.md5(url.strip().lower().encode()).hexdigest()


def content_fingerprint(title: str, company: str, location: str) -> str:
    """
    Generate a content-based fingerprint for cross-platform dedup.
    Same job posted on different URLs will still match.
    """
    parts = [
        title.strip().lower() if title else "",
        company.strip().lower() if company else "",
        location.strip().lower() if location else "",
    ]
    combined = "|".join(parts)
    return hashlib.md5(combined.encode()).hexdigest()


# ── Text helpers ─────────────────────────────────────────
def clean_text(text: str) -> str:
    """Clean and normalize text."""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    text = text.replace("&quot;", '"').replace("&#39;", "'").replace("&nbsp;", "")
    return text


def truncate(text: str, max_length: int = 300) -> str:
    """Truncate text with ellipsis."""
    if len(text) <= max_length:
        return text
    return text[: max_length - 3] + "..."


def extract_url(text: str) -> str:
    """Extract the first URL from text, if any."""
    match = re.search(r"https?://[^\s<>\")\]]+", text)
    return match.group(0) if match else ""


# ── Fetch window ─────────────────────────────────────────
def get_fetch_window() -> tuple:
    """
    Calculate the fetch window start date.
    Returns (start_date, end_date) in IST where:
    - start_date = later of (1st of current month) or (today - 10 days)
    - end_date = now
    """
    now = datetime.now(IST)
    first_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    ten_days_ago = now - timedelta(days=10)
    start_date = max(first_of_month, ten_days_ago)
    return (start_date, now)


def is_within_fetch_window_discovered(discovered_at: str) -> bool:
    """Check if the discovered_at timestamp is within the fetch window."""
    if not discovered_at:
        return True
    try:
        start_date, end_date = get_fetch_window()
        dt = datetime.fromisoformat(discovered_at.replace("Z", "+00:00"))
        # Convert to IST for fair comparison
        dt_ist = dt.astimezone(IST)
        return start_date <= dt_ist <= end_date
    except Exception:
        return True


# ── Field extraction ─────────────────────────────────────
def extract_company(text: str) -> str:
    """Try to extract company name from text."""
    if not text:
        return ""
    patterns = [
        r"(?:at|by|for|from|with)\s+([A-Z][A-Za-z0-9&.' ]+?)(?:\.|\,|\s+and|\s+is|\s+has|\s+are|\s+for|\s+–|\s+—|\s+-\s|\s+in\s|\s*$)",
        r"(?:company|organization|employer)\s*[:\-]\s*([A-Za-z0-9&.' ]+?)(?:\.|\,|$)",
    ]
    location_words = [
        "bangalore", "bengaluru", "mumbai", "delhi", "noida", "gurgaon", "gurugram",
        "hyderabad", "chennai", "pune", "kolkata", "ahmedabad", "jaipur", "lucknow",
        "chandigarh", "indore", "bhopal", "nagpur", "remote", "india",
        "new york", "san francisco", "seattle", "austin", "chicago",
        "london", "berlin", "toronto", "singapore", "dubai",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            company = match.group(1).strip()
            company_lower = company.lower()
            for lw in location_words:
                if company_lower.endswith(lw):
                    company = company[:-(len(lw))].strip()
                    break
            if 2 <= len(company) <= 50:
                return company
    return ""


def extract_location(text: str) -> str:
    """Try to extract location from text."""
    if not text:
        return ""
    cities = [
        "Bangalore", "Bengaluru", "Mumbai", "Delhi", "Noida", "Gurgaon",
        "Gurugram", "Hyderabad", "Chennai", "Pune", "Kolkata", "Ahmedabad",
        "Jaipur", "Lucknow", "Chandigarh", "Indore", "Bhopal", "Nagpur",
        "Remote", "Work from Home", "WFH", "Hybrid",
        "New York", "San Francisco", "Seattle", "Austin", "Chicago",
        "London", "Berlin", "Toronto", "Singapore", "Dubai",
    ]
    text_lower = text.lower()
    for city in cities:
        if city.lower() in text_lower:
            return city
    return ""


def extract_job_type(text: str) -> str:
    """Try to extract job type from text."""
    if not text:
        return ""
    text_lower = text.lower()
    type_keywords = {
        "internship": "Internship",
        "intern": "Internship",
        "full-time": "Full-time",
        "full time": "Full-time",
        "fulltime": "Full-time",
        "part-time": "Part-time",
        "part time": "Part-time",
        "parttime": "Part-time",
        "contract": "Contract",
        "freelance": "Freelance",
        "temporary": "Temporary",
    }
    for keyword, job_type in type_keywords.items():
        if keyword in text_lower:
            return job_type
    return ""
