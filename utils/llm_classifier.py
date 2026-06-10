"""
LLM-powered opportunity classifier and extractor.

Uses the bot's existing OpenRouter (owl-alpha) model to:
1. Classify postings (job / internship / hackathon / irrelevant)
2. Filter out noise (promotions, paid courses, motivational content, etc.)
3. Extract structured fields (company, location, job_type, description, apply_url)

Returns structured JSON for each posting.
"""

import json
import re
import logging
import aiohttp

log = logging.getLogger("OpportunityBot.LLM")

# ── OpenRouter config ────────────────────────────────────
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

# Will be loaded from config at runtime
API_KEY = ""
MODEL = ""


def init_llm(api_key: str, model: str):
    """Initialize LLM config."""
    global API_KEY, MODEL
    API_KEY = api_key
    MODEL = model


# ── System prompt ────────────────────────────────────────
SYSTEM_PROMPT = """You are an opportunity classifier for a job/internship/hackathon aggregator bot.

Your task: Given a raw posting message, determine:
1. Whether it is a genuine opportunity (job opening, internship, or hackathon)
2. What category it belongs to
3. Extract structured fields

CLASSIFICATION CATEGORIES:
- "job" — Full-time, part-time, contract, or freelance job opening at a company
- "internship" — Internship, training, apprentice, or fellowship program
- "hackathon" — Hackathon, coding competition, buildathon, datathon, game jam
- "irrelevant" — NOT a genuine opportunity (promotional content, paid courses, motivational quotes, discussion threads, news articles, job-seeker posts asking for help, etc.)

FILTER OUT these as "irrelevant":
- Paid courses or training programs seeking students
- Motivational/inspirational content
- News articles about companies (not job postings)
- Discussion threads or opinion posts
- Posts by job seekers asking for referrals
- General tech news or announcements without hiring
- Duplicate/repost indicators without original content
- Telegram channel promo or cross-promotion
- Salary/benefit discussions without job links
- Memes or jokes about jobs

ALWAYS extract the apply URL if present. If there's a clear application link, use it as apply_url.
If no clear apply URL exists, use the most relevant URL (company careers page, etc.).

Return ONLY a valid JSON object (no markdown, no explanation) with these exact keys:
{
  "category": "job" | "internship" | "hackathon" | "irrelevant",
  "company": "Company name or empty string",
  "location": "City/Remote/Country or empty string",
  "job_type": "Full-time" | "Part-time" | "Internship" | "Contract" | "Freelance" | "Hackathon" | "",
  "description": "1-2 sentence summary of the opportunity",
  "apply_url": "Direct application URL or most relevant URL",
  "is_genuine": true | false,
  "confidence": 0.0 to 1.0
}"""


async def classify_posting(text: str, source_hint: str = "") -> dict:
    """
    Classify a single posting using the LLM.

    Args:
        text: The raw posting text
        source_hint: Source platform name (e.g., "telegram", "mlh")

    Returns:
        dict with keys: category, company, location, job_type, description,
                         apply_url, is_genuine, confidence
    """
    if not API_KEY or not MODEL:
        log.warning("LLM not initialized, falling back to keyword classifier")
        return _fallback_classify(text)

    user_message = f"Source: {source_hint}\n\nPosting:\n{text[:3000]}"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {API_KEY}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "https://github.com/opportunity-bot",
                    "X-Title": "Opportunity Aggregator Bot",
                },
                json={
                    "model": MODEL,
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_message},
                    ],
                    "temperature": 0.1,
                    "max_tokens": 300,
                },
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status != 200:
                    log.error(f"LLM API error: {resp.status}")
                    return _fallback_classify(text)

                data = await resp.json()
                content = data.get("choices", [{}])[0].get("message", {}).get("content", "")

                # Parse JSON from response
                result = _parse_llm_response(content)
                if result:
                    return result
                else:
                    log.warning(f"Failed to parse LLM response: {content[:200]}")
                    return _fallback_classify(text)

    except asyncio.TimeoutError:
        log.warning("LLM request timed out, falling back to keyword classifier")
        return _fallback_classify(text)
    except Exception as e:
        log.error(f"LLM error: {e}")
        return _fallback_classify(text)


async def classify_batch(postings: list) -> list:
    """
    Classify a batch of postings. Each posting is a dict with 'text' and optionally 'source'.
    Returns list of classification dicts in the same order.
    """
    results = []
    for posting in postings:
        text = posting.get("text", posting.get("description", posting.get("title", "")))
        source = posting.get("source", posting.get("source_name", ""))
        result = await classify_posting(text, source)
        results.append(result)
    return results


def _parse_llm_response(content: str) -> dict | None:
    """Parse JSON from LLM response, handling markdown code blocks."""
    if not content:
        return None

    # Try direct JSON parse
    content = content.strip()

    # Remove markdown code blocks if present
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)
    content = content.strip()

    try:
        result = json.loads(content)

        # Validate required fields
        if "category" not in result:
            return None

        # Ensure all fields exist
        return {
            "category": result.get("category", "irrelevant"),
            "company": str(result.get("company", "")).strip(),
            "location": str(result.get("location", "")).strip(),
            "job_type": str(result.get("job_type", "")).strip(),
            "description": str(result.get("description", ""))[:400].strip(),
            "apply_url": str(result.get("apply_url", "")).strip(),
            "is_genuine": bool(result.get("is_genuine", True)),
            "confidence": float(result.get("confidence", 0.5)),
        }
    except (json.JSONDecodeError, ValueError):
        # Try to extract JSON from within the text
        match = re.search(r'\{[^{}]*"category"[^{}]*\}', content, re.DOTALL)
        if match:
            try:
                return _parse_llm_response(match.group(0))
            except Exception:
                pass
        return None


def _fallback_classify(text: str) -> dict:
    """Fallback to keyword-based classification if LLM fails."""
    from utils.classifier import classify
    result = classify(text, text, "")

    return {
        "category": result["category"],
        "company": "",
        "location": "",
        "job_type": "",
        "description": text[:300],
        "apply_url": "",
        "is_genuine": result["category"] != "unknown",
        "confidence": result["confidence"] * 0.5,  # Lower confidence for fallback
    }
