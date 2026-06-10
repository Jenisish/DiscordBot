"""
Opportunity Aggregator Discord Bot — Main Entry Point

Run this file to start the bot:
    python main.py

Or use:
    python bot.py

Make sure you have:
    1. A .env file with your DISCORD_TOKEN
    2. A config.json with your channel IDs
    3. Dependencies installed: pip install -r requirements.txt
"""

from bot import main

if __name__ == "__main__":
    main()
