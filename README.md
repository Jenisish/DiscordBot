# Opportunity Aggregator Discord Bot

A lightweight Python Discord bot that aggregates opportunities from Telegram channels, YouTube channels, Unstop, Devpost, and MLH. Stores everything in a local JSON file. Classifies opportunities by keyword matching. Publishes formatted embeds to dedicated Discord channels.

## Features

- **5 data sources**: Telegram, YouTube, Unstop, Devpost, MLH
- **Keyword-based classification**: internship / job / hackathon
- **URL hash deduplication**: no duplicate entries
- **JSON file storage**: no database needed
- **Rich Discord embeds**: formatted messages per category
- **Dedicated channels**: auto-routes to internship, job, hackathon channels
- **Background scraping**: runs on a configurable interval
- **Admin commands**: manual scrape, publish pending, search

## Project Structure

```
bot/
├── main.py                 # Entry point
├── bot.py                  # Discord bot + scrape orchestrator
├── config.json             # Configuration (channels, URLs, intervals)
├── requirements.txt        # Python dependencies
├── .env                    # Secrets (DISCORD_TOKEN)
├── .gitignore
├── README.md
├── scrapers/
│   ├── __init__.py
│   ├── telegram.py         # Telegram channel scraper
│   ├── youtube.py          # YouTube RSS scraper
│   ├── unstop.py           # Unstop scraper
│   ├── devpost.py          # Devpost hackathon scraper
│   └── mlh.py              # MLH event scraper
├── utils/
│   ├── __init__.py
│   ├── classifier.py       # Keyword-based classification
│   ├── helpers.py          # URL hash, text cleaning, etc.
│   ├── http_client.py      # Shared async HTTP client
│   └── store.py            # JSON file storage with dedup
└── data/
    └── opportunities.json  # Auto-created on first run
```

## Setup

### 1. Install dependencies

```bash
cd /Users/king/Documents/bot
pip install -r requirements.txt
```

### 2. Create a Discord Bot

1. Go to https://discord.com/developers/applications
2. Click **New Application** → give it a name
3. Go to **Bot** tab → click **Add Bot**
4. Copy the **Bot Token**
5. Under **Privileged Gateway Intents**, enable **Message Content Intent**
6. Go to **OAuth2 → URL Generator**:
   - Scopes: `bot`
   - Permissions: `Send Messages`, `Embed Links`, `Read Message History`
7. Use the generated URL to invite the bot to your server

### 3. Configure

Edit `.env`:
```
DISCORD_TOKEN=your-actual-token-here
```

Edit `config.json`:
- Set your Discord channel IDs under `CHANNEL_IDS`
- Add/remove Telegram channels under `TELEGRAM_CHANNELS`
- Add/remove YouTube channels under `YOUTUBE_CHANNELS`
- Adjust `SCRAPE_INTERVAL_MINUTES` as needed

### 4. Run

```bash
python main.py
```

## Discord Commands

| Command | Description | Permissions |
|---|---|---|
| `!ping` | Check bot latency | Everyone |
| `!stats` | Show opportunity statistics | Everyone |
| `!pending` | Count unpublished opportunities | Everyone |
| `!search <query>` | Search opportunities by keyword | Everyone |
| `!classify <text>` | Test the classifier | Everyone |
| `!help_bot` | Show all commands | Everyone |
| `!scrape` | Force a scrape cycle | Admin only |
| `!publish_pending` | Publish all pending | Admin only |

## Classification

Opportunities are classified using keyword matching:

- **Internship**: intern, internship, trainee, fellowship, stipend, campus drive, etc.
- **Job**: hiring, job, position, opening, SDE, developer, remote, etc.
- **Hackathon**: hackathon, hack, codeathon, devpost, MLH, prize pool, etc.

Confidence scores are computed based on keyword weight and specificity. Source hints provide small boosts (e.g., Devpost results lean toward hackathon).

## Storage

All opportunities are stored in `data/opportunities.json`:

```json
{
  "opportunities": [
    {
      "id": "md5_hash",
      "title": "...",
      "url": "...",
      "description": "...",
      "category": "internship",
      "source": "telegram",
      "source_name": "t.me/opportunities",
      "discovered_at": "2025-01-15T10:30:00+00:00",
      "published": true
    }
  ],
  "meta": {
    "last_updated": "2025-01-15T10:30:00+00:00",
    "total_count": 42
  }
}
```

- Deduplication uses MD5 hash of the URL
- Published entries older than 90 days are auto-cleaned

## Deployment

### Run on a VPS (recommended)

```bash
# Create a systemd service
sudo nano /etc/systemd/system/opportunity-bot.service
```

```ini
[Unit]
Description=Opportunity Aggregator Bot
After=network.target

[Service]
ExecStart=/usr/bin/python3 /home/user/bot/main.py
WorkingDirectory=/home/user/bot
Restart=always
User=user
Environment=PATH=/usr/bin

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable opportunity-bot
sudo systemctl start opportunity-bot
sudo systemctl status opportunity-bot
```

### Run with screen (quick & dirty)

```bash
screen -S bot
python main.py
# Ctrl+A, D to detach
```

## Adding New Sources

1. Create a new scraper in `scrapers/` (follow the pattern of existing ones)
2. Import and call it in `bot.py`'s `run_scrapers()` function
3. Add source emoji in `SOURCE_EMOJI` dict
4. Add source hints in `utils/classifier.py` if needed
