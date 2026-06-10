"""
Discord bot — opportunity aggregator.
Scrapes Telegram, Unstop, Devpost, MLH.
Stores in local JSON. Deduplicates by URL hash + delivery log.
Posts structured messages to dedicated Discord channels.
Fetch window: max(1st of current month, today - 10 days).
"""

import json
import logging
import os
import asyncio

import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv

from utils.classifier import classify
from utils.llm_classifier import init_llm, classify_posting
from utils.store import OpportunityStore
from utils.helpers import (
    truncate, now_iso,
    get_fetch_window, is_within_fetch_window_discovered,
)
from scrapers.telegram import scrape_telegram
from scrapers.unstop import scrape_unstop
from scrapers.devpost import scrape_devpost
from scrapers.mlh import scrape_mlh

load_dotenv()

# ── Logging ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("data/bot.log")],
)
log = logging.getLogger("OpportunityBot")

# ── Config ───────────────────────────────────────────────
with open("config.json", "r") as f:
    CONFIG = json.load(f)

DATA_FILE = CONFIG.get("DATA_FILE", "data/opportunities.json")
SCRAPE_INTERVAL = CONFIG.get("SCRAPE_INTERVAL_MINUTES", 30)
CHANNEL_IDS = CONFIG.get("CHANNEL_IDS", {})

# ── Bot setup ────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
store = OpportunityStore(DATA_FILE)

# ── Category config ──────────────────────────────────────
CATEGORY_CONFIG = {
    "internship": {"emoji": "🎓", "channel_key": "internship"},
    "job":        {"emoji": "💼", "channel_key": "job"},
    "hackathon":  {"emoji": "🏆", "channel_key": "hackathon"},
    "unknown":    {"emoji": "📌", "channel_key": "general"},
}


# ── Message builder (embed-like format) ───────────────────
DISCORD_MAX_LENGTH = 2000

def build_message(opp: dict) -> str:
    """
    Build an embed-like Discord message with emoji icons.
    Enforces Discord's 2000-character limit.

    Format:
        🚀 New Job Opportunity

        📌 Job Title: SDE-1 at Google
        🏢 Company: Google
        📍 Location: Bangalore
        📅 Posted Date: 2025-06-05
        💼 Job Type: Full-time

        📝 Description:
        Google is hiring Software Development Engineers...

        🔗 Apply Here:
        https://careers.google.com/apply

        ━━━━━━━━━━━━━━
        Source: t.me/gocareers
        Job ID: a1b2c3d4e5f6
    """
    title = opp.get("title", "N/A").strip() or "N/A"
    company = opp.get("company", "").strip() or "N/A"
    location = opp.get("location", "").strip() or "N/A"
    posted_date = opp.get("date", "").strip() or "N/A"
    if posted_date != "N/A" and len(posted_date) > 10:
        posted_date = posted_date[:10]
    job_type = opp.get("job_type", "").strip() or "N/A"
    url = opp.get("url", "").strip() or "N/A"
    source_name = opp.get("source_name", "N/A").strip() or "N/A"
    job_id = opp.get("id", "N/A")[:12]

    # Description: reserve space for the rest of the message
    # Calculate overhead first (all other lines)
    overhead_lines = [
        "🚀 New Job Opportunity",
        "",
        f"📌 Job Title: {title}",
        f"🏢 Company: {company}",
        f"📍 Location: {location}",
        f"📅 Posted Date: {posted_date}",
        f"💼 Job Type: {job_type}",
        "",
        "📝 Description:",
        "",  # description goes here
        "",
        "🔗 Apply Here:",
        url,
        "",
        "━━━━━━━━━━━━━━",
        f"Source: {source_name}",
        f"Job ID: {job_id}",
    ]
    overhead = "\n".join(overhead_lines)
    # Reserve 10 chars for "..." + safety margin
    max_desc_len = DISCORD_MAX_LENGTH - len(overhead) - 10
    if max_desc_len < 50:
        max_desc_len = 50

    description = opp.get("description", "").strip() or "N/A"
    if len(description) > max_desc_len:
        description = description[:max_desc_len] + "..."

    lines = [
        "🚀 New Job Opportunity",
        "",
        f"📌 Job Title: {title}",
        f"🏢 Company: {company}",
        f"📍 Location: {location}",
        f"📅 Posted Date: {posted_date}",
        f"💼 Job Type: {job_type}",
        "",
        "📝 Description:",
        description,
        "",
        "🔗 Apply Here:",
        url,
        "",
        "━━━━━━━━━━━━━━",
        f"Source: {source_name}",
        f"Job ID: {job_id}",
    ]

    message = "\n".join(lines)

    # Final safety trim
    if len(message) > DISCORD_MAX_LENGTH:
        message = message[:DISCORD_MAX_LENGTH - 3] + "..."

    return message


def get_target_channel(category: str) -> int | None:
    """Get the Discord channel ID for a category."""
    cfg = CATEGORY_CONFIG.get(category, CATEGORY_CONFIG["unknown"])
    channel_id = CHANNEL_IDS.get(cfg["channel_key"])
    if not channel_id:
        channel_id = CHANNEL_IDS.get("general")
    return channel_id


# ── Scraping orchestrator ────────────────────────────────
async def run_scrapers() -> list:
    """Run all scrapers and return raw opportunities."""
    all_raw = []

    for channel_url in CONFIG.get("TELEGRAM_CHANNELS", []):
        try:
            results = await scrape_telegram(channel_url)
            all_raw.extend(results)
            log.info(f"Telegram ({channel_url}): {len(results)} results")
        except Exception as e:
            log.error(f"Telegram error ({channel_url}): {e}")

    for url in CONFIG.get("UNSTOP_URLS", []):
        try:
            results = await scrape_unstop(url)
            all_raw.extend(results)
            log.info(f"Unstop ({url}): {len(results)} results")
        except Exception as e:
            log.error(f"Unstop error ({url}): {e}")

    try:
        devpost_url = CONFIG.get("DEVPOST_URL", "https://devpost.com/hackathons")
        results = await scrape_devpost(devpost_url)
        all_raw.extend(results)
        log.info(f"Devpost: {len(results)} results")
    except Exception as e:
        log.error(f"Devpost error: {e}")

    try:
        mlh_url = CONFIG.get("MLH_URL", "https://mlh.io/seasons/2025/events")
        results = await scrape_mlh(mlh_url)
        all_raw.extend(results)
        log.info(f"MLH: {len(results)} results")
    except Exception as e:
        log.error(f"MLH error: {e}")

    return all_raw


async def process_and_store(raw_opportunities: list) -> list:
    """
    Filter → Classify → Dedup → Store.
    Returns list of NEWLY stored opportunities.
    """
    new_opportunities = []
    max_per_run = CONFIG.get("MAX_OPPORTUNITIES_PER_RUN", 50)
    classified_count = 0

    # Build list of candidates (not already in store)
    candidates = []
    for raw in raw_opportunities[:max_per_run]:
        url = raw.get("url", "").strip()
        if not url or store.exists(url):
            continue
        candidates.append(raw)

    if not candidates:
        return new_opportunities

    # Classify using LLM (batch)
    log.info(f"Classifying {len(candidates)} postings with LLM...")
    candidate_texts = []
    for raw in candidates:
        text = f"{raw.get('title', '')}\n{raw.get('description', '')}"
        candidate_texts.append({"text": text[:3000], "source": raw.get("source", "")})

    llm_results = await classify_batch(candidate_texts)

    for raw, llm_result in zip(candidates, llm_results):
        # Skip irrelevant / non-genuine postings
        if not llm_result.get("is_genuine", True):
            log.info(f"  FILTERED (not genuine): {raw.get('title', '')[:60]}")
            continue

        category = llm_result.get("category", "irrelevant")
        if category == "irrelevant":
            log.info(f"  FILTERED (irrelevant): {raw.get('title', '')[:60]}")
            continue

        # Use LLM-extracted fields, fall back to scraper-extracted
        opportunity = {
            "title": raw.get("title", "Untitled").strip(),
            "url": llm_result.get("apply_url", "") or raw.get("url", "").strip(),
            "description": llm_result.get("description", "") or raw.get("description", "").strip(),
            "company": llm_result.get("company", "") or raw.get("company", "").strip(),
            "location": llm_result.get("location", "") or raw.get("location", "").strip(),
            "job_type": llm_result.get("job_type", "") or raw.get("job_type", "").strip(),
            "category": category,
            "source": raw.get("source", "unknown"),
            "source_name": raw.get("source_name", "Unknown"),
            "date": raw.get("date", ""),
            "discovered_at": now_iso(),
            "published": False,
        }

        if store.add(opportunity):
            new_opportunities.append(opportunity)
            classified_count += 1
            log.info(f"  NEW: [{category}] {opportunity['title'][:60]}")

    log.info(f"LLM classified: {len(candidates)} in, {classified_count} kept, {len(candidates) - classified_count} filtered")
    return new_opportunities


async def publish_opportunities(opportunities: list):
    """
    Publish new opportunities to Discord channels.
    Uses delivery log to prevent duplicate sends.
    Only sends opportunities within the fetch window.
    """
    if not opportunities:
        log.info("No new opportunities to publish")
        return

    # Filter: only within fetch window
    start_date, end_date = get_fetch_window()
    log.info(f"Fetch window: {start_date.strftime('%Y-%m-%d')} → {end_date.strftime('%Y-%m-%d')}")

    windowed_opps = [o for o in opportunities if is_within_fetch_window_discovered(o.get("discovered_at", ""))]
    skipped_window = len(opportunities) - len(windowed_opps)
    if skipped_window > 0:
        log.info(f"Skipped {skipped_window} opportunity/ies outside fetch window")

    if not windowed_opps:
        log.info("No opportunities within fetch window to publish")
        return

    published_ids = []
    sent_count = 0
    failed = 0

    for opp in windowed_opps:
        h = opp.get("id", "")

        # ── Delivery log check: skip if already sent ──
        if store.is_already_sent(h):
            if store.should_retry(h):
                log.info(f"  RETRY: {opp.get('title', '')[:50]}")
            else:
                log.info(f"  SKIP (already sent): {opp.get('title', '')[:50]}")
                continue

        cat = opp.get("category", "unknown")
        channel_id = get_target_channel(cat)

        if not channel_id:
            log.warning(f"No channel for category '{cat}': {opp.get('title', '')[:40]}")
            continue

        channel = bot.get_channel(int(channel_id))
        if not channel:
            try:
                channel = await bot.fetch_channel(int(channel_id))
            except Exception as e:
                log.warning(f"Cannot find channel {channel_id}: {e}")
                failed += 1
                continue

        try:
            message = build_message(opp)
            await channel.send(message)

            # ── Mark as sent in delivery log immediately ──
            store.mark_sent(h, channel_id, "sent")
            published_ids.append(h)
            sent_count += 1
            log.info(f"  SENT [{cat}]: {opp.get('title', '')[:50]}")

            await asyncio.sleep(1.2)

        except discord.errors.HTTPException as e:
            log.error(f"Discord API error: {e}")
            store.mark_sent(h, channel_id, "failed")
            failed += 1
        except Exception as e:
            log.error(f"Error publishing: {e}")
            store.mark_sent(h, channel_id, "failed")
            failed += 1

    if published_ids:
        store.mark_published(published_ids)

    log.info(f"Published {sent_count} opportunities ({failed} failed)")


# ── Background task ──────────────────────────────────────
@tasks.loop(minutes=SCRAPE_INTERVAL)
async def scrape_and_publish():
    """Main loop: scrape → filter → classify → dedup → store → publish."""
    log.info("=" * 60)
    log.info("Starting scrape cycle...")

    raw = await run_scrapers()
    log.info(f"Total raw results: {len(raw)}")

    new_opps = process_and_store(raw)
    log.info(f"New opportunities stored: {len(new_opps)}")

    # Publish newly scraped + any backlog of unsent items
    await publish_opportunities(new_opps)

    # Also publish any previously stored but unsent opportunities (backlog)
    backlog = store.get_unsent_opportunities(limit=50)
    if backlog:
        log.info(f"Found {len(backlog)} unsent backlog entries — publishing...")
        await publish_opportunities(backlog)

    store.cleanup_old(days=30)

    stats = store.get_stats()
    log.info(
        f"Store: {stats['total']} total | "
        f"{stats['sent_to_discord']} sent | "
        f"{stats['unsent']} unsent | "
        f"({stats['internships']} intern, {stats['jobs']} jobs, {stats['hackathons']} hack)"
    )
    log.info("Scrape cycle complete")


@scrape_and_publish.before_loop
async def before_scrape():
    await bot.wait_until_ready()
    log.info("Bot ready — scrape loop starting")


# ── Bot events ───────────────────────────────────────────
@bot.event
async def on_ready():
    log.info(f"Bot online as {bot.user} (ID: {bot.user.id})")
    stats = store.get_stats()
    log.info(
        f"Store: {stats['total']} total, {stats['sent_to_discord']} sent, {stats['unsent']} unsent"
    )
    if not scrape_and_publish.is_running():
        scrape_and_publish.start()


# ── Commands ─────────────────────────────────────────────
@bot.command(name="ping")
async def ping(ctx):
    latency = round(bot.latency * 1000)
    await ctx.send(f"Pong! {latency}ms")


@bot.command(name="stats")
async def stats_cmd(ctx):
    s = store.get_stats()
    start_date, end_date = get_fetch_window()
    await ctx.send(
        f"**Opportunity Stats**\n"
        f"Total: {s['total']} | Sent: {s['sent_to_discord']} | Unsent: {s['unsent']}\n"
        f"🎓 Internships: {s['internships']}  💼 Jobs: {s['jobs']}  🏆 Hackathons: {s['hackathons']}\n"
        f"Fetch window: {start_date.strftime('%b %d')} → {end_date.strftime('%b %d')}\n"
        f"_Last updated: {s['last_updated'][:10]}_"
    )


@bot.command(name="scrape")
@commands.has_permissions(administrator=True)
async def force_scrape(ctx):
    await ctx.send("Scrape triggered...")

    raw = await run_scrapers()
    new_opps = await process_and_store(raw)
    await publish_opportunities(new_opps)
    await ctx.send(f"Done! {len(raw)} scraped, {len(new_opps)} new stored.")


@bot.command(name="pending")
async def pending_cmd(ctx):
    unsent = store.get_unsent_opportunities()
    await ctx.send(f"{len(unsent)} opportunities pending delivery.")


@bot.command(name="publish_pending")
@commands.has_permissions(administrator=True)
async def publish_pending_cmd(ctx):
    unsent = store.get_unsent_opportunities(limit=100)
    if not unsent:
        await ctx.send("No pending opportunities.")
        return

    await ctx.send(f"Publishing {len(unsent)} pending...")
    await publish_opportunities(unsent)
    await ctx.send("Done!")


@bot.command(name="search")
async def search_cmd(ctx, *, query: str):
    all_opps = store.get_all()
    q = query.lower()
    matches = [
        o for o in all_opps
        if q in o.get("title", "").lower() or q in o.get("description", "").lower()
    ]
    if not matches:
        await ctx.send(f"No results for '{query}'.")
        return

    lines = [f"**Search: '{query}'** — {len(matches)} results\n"]
    for o in matches[:5]:
        cat = o.get("category", "unknown")
        emoji = CATEGORY_CONFIG.get(cat, CATEGORY_CONFIG["unknown"])["emoji"]
        title = truncate(o.get("title", "Untitled"), 70)
        url = o.get("url", "")
        lines.append(f"{emoji} {title}")
        if url:
            lines.append(f"  {url}")

    await ctx.send("\n".join(lines))


@bot.command(name="classify")
async def classify_cmd(ctx, *, text: str):
    result = classify(text, text, "")
    cfg = CATEGORY_CONFIG.get(result["category"], CATEGORY_CONFIG["unknown"])
    await ctx.send(
        f"**Classification**\n"
        f"Category: {cfg['emoji']} {result['category']}\n"
        f"Confidence: {result['confidence']:.0%}\n"
        f"Keywords: {', '.join(result['matched_keywords']) or 'None'}"
    )


@bot.command(name="test")
async def test_platforms(ctx):
    """Test connectivity to all configured platforms."""
    await ctx.send("Testing platform connectivity...")

    results = []

    # Test Telegram channels
    import aiohttp
    for url in CONFIG.get("TELEGRAM_CHANNELS", []):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers={"User-Agent": "Mozilla/5.0"},
                                       timeout=aiohttp.ClientTimeout(total=8)) as resp:
                    if resp.status == 200:
                        from bs4 import BeautifulSoup
                        html = await resp.text()
                        soup = BeautifulSoup(html, "lxml")
                        msgs = soup.select(".tgme_widget_message_wrap")
                        results.append(f"  ✓ {url} — OK ({len(msgs)} messages found)")
                    else:
                        results.append(f"  ✗ {url} — HTTP {resp.status}")
        except Exception as e:
            results.append(f"  ✗ {url} — {str(e)[:50]}")

    # Test Unstop
    for url in CONFIG.get("UNSTOP_URLS", []):
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, headers={"User-Agent": "Mozilla/5.0"},
                                       timeout=aiohttp.ClientTimeout(total=8)) as resp:
                    status = "OK" if resp.status == 200 else f"HTTP {resp.status}"
                    results.append(f"  {'✓' if resp.status == 200 else '✗'} {url} — {status}")
        except Exception as e:
            results.append(f"  ✗ {url} — {str(e)[:50]}")

    # Test Devpost
    try:
        devpost_url = CONFIG.get("DEVPOST_URL", "https://devpost.com/hackathons")
        async with aiohttp.ClientSession() as session:
            async with session.get(devpost_url, headers={"User-Agent": "Mozilla/5.0"},
                                   timeout=aiohttp.ClientTimeout(total=8)) as resp:
                status = "OK" if resp.status == 200 else f"HTTP {resp.status}"
                results.append(f"  {'✓' if resp.status == 200 else '✗'} {devpost_url} — {status}")
    except Exception as e:
        results.append(f"  ✗ Devpost — {str(e)[:50]}")

    # Test MLH
    try:
        mlh_url = CONFIG.get("MLH_URL", "https://mlh.io/seasons/2025/events")
        async with aiohttp.ClientSession() as session:
            async with session.get(mlh_url, headers={"User-Agent": "Mozilla/5.0"},
                                   timeout=aiohttp.ClientTimeout(total=8)) as resp:
                status = "OK" if resp.status == 200 else f"HTTP {resp.status}"
                results.append(f"  {'✓' if resp.status == 200 else '✗'} {mlh_url} — {status}")
    except Exception as e:
        results.append(f"  ✗ MLH — {str(e)[:50]}")

    # Test Discord channels
    for name, ch_id in CHANNEL_IDS.items():
        ch = bot.get_channel(int(ch_id))
        if ch:
            results.append(f"  ✓ Discord #{name} ({ch_id}) — Found")
        else:
            results.append(f"  ✗ Discord #{name} ({ch_id}) — Not found")

    await ctx.send("**Platform Test Results:**\n" + "\n".join(results))


@bot.command(name="cleardata")
@commands.has_permissions(administrator=True)
async def clear_data(ctx):
    """Clear all stored opportunities and delivery log (admin only)."""
    store._write_all({
        "opportunities": [],
        "delivery_log": {},
        "meta": {"last_updated": now_iso(), "total_count": 0},
    })
    await ctx.send("All data cleared. Store is empty.")


@bot.command(name="help_bot")
async def help_cmd(ctx):
    await ctx.send(
        "**Bot Commands**\n"
        "`!ping` — Check latency\n"
        "`!stats` — View statistics\n"
        "`!pending` — Count unsent\n"
        "`!search <query>` — Search opportunities\n"
        "`!classify <text>` — Test classifier\n"
        "`!test` — Test all platform connectivity\n"
        "\n**Admin:**\n"
        "`!scrape` — Force scrape\n"
        "`!publish_pending` — Publish all pending\n"
        "`!cleardata` — Clear all stored data"
    )


# ── Entry point ──────────────────────────────────────────
def main():
    token = os.getenv("DISCORD_TOKEN")
    if not token:
        log.error("DISCORD_TOKEN not set!")
        return

    # Initialize LLM classifier
    or_key = os.getenv("OPENROUTER_API_KEY", "")
    or_model = os.getenv("OPENROUTER_MODEL", "anthropic/claude-3-haiku")
    if or_key and or_key != "your-openrouter-api-key-here":
        init_llm(or_key, or_model)
        log.info(f"LLM classifier initialized: {or_model}")
    else:
        log.warning("No OPENROUTER_API_KEY set — using keyword-based classification")

    os.makedirs("data", exist_ok=True)
    bot.run(token)


if __name__ == "__main__":
    main()
