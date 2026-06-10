"""Shared HTTP client utility."""

import aiohttp


async def fetch_html(url: str, timeout: int = 15) -> str:
    """Fetch HTML content from a URL."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                },
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 200:
                    return await resp.text()
                return ""
    except Exception:
        return ""


async def fetch_json(url: str, timeout: int = 15) -> dict:
    """Fetch JSON from a URL."""
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                headers={"User-Agent": "OpportunityBot/1.0"},
                timeout=aiohttp.ClientTimeout(total=timeout),
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return {}
    except Exception:
        return {}
