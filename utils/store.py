"""
Opportunity store — JSON file-based storage with URL hash + content fingerprint dedup.

Schema (opportunities.json):
{
    "opportunities": [
        {
            "id": "md5_hash_of_url",
            "content_fp": "md5_hash_of_title+company+location",
            "title": "...",
            "url": "...",
            "description": "...",
            "company": "...",
            "location": "...",
            "job_type": "...",
            "category": "internship|job|hackathon",
            "source": "telegram|unstop|devpost|mlh",
            "source_name": "...",
            "posted_date": "...",
            "discovered_at": "ISO timestamp",
            "published": false
        }
    ],
    "delivery_log": {
        "<url_hash>": {
            "sent_at": "ISO timestamp",
            "channel_id": "...",
            "status": "sent|failed",
            "retry_count": 0
        }
    },
    "meta": {
        "last_updated": "ISO timestamp",
        "total_count": 0
    }
}
"""

import json
import os
import threading
from datetime import datetime, timezone

from utils.helpers import url_hash, content_fingerprint, now_iso


class OpportunityStore:
    MAX_RETRIES = 3

    def __init__(self, filepath: str = "data/opportunities.json"):
        self.filepath = filepath
        self._lock = threading.Lock()
        self._ensure_file()

    def _ensure_file(self):
        os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
        if not os.path.exists(self.filepath):
            self._write_all({
                "opportunities": [],
                "delivery_log": {},
                "meta": {"last_updated": now_iso(), "total_count": 0},
            })

    def _read_all(self) -> dict:
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
                if "delivery_log" not in data:
                    data["delivery_log"] = {}
                return data
        except (json.JSONDecodeError, FileNotFoundError):
            return {
                "opportunities": [],
                "delivery_log": {},
                "meta": {"last_updated": now_iso(), "total_count": 0},
            }

    def _write_all(self, data: dict):
        data["meta"]["last_updated"] = now_iso()
        data["meta"]["total_count"] = len(data["opportunities"])
        with open(self.filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    # ── Dedup: URL hash ───────────────────────────────────
    def exists(self, url: str) -> bool:
        h = url_hash(url)
        data = self._read_all()
        return any(opp["id"] == h for opp in data["opportunities"])

    def exists_by_hash(self, h: str) -> bool:
        data = self._read_all()
        return any(opp["id"] == h for opp in data["opportunities"])

    # ── Dedup: Content fingerprint ────────────────────────
    def exists_by_content(self, title: str, company: str, location: str) -> bool:
        """Check if a job with same title+company+location already exists."""
        fp = content_fingerprint(title, company, location)
        data = self._read_all()
        return any(opp.get("content_fp") == fp for opp in data["opportunities"])

    # ── Delivery log ──────────────────────────────────────
    def is_already_sent(self, url_hash: str) -> bool:
        """
        Check if a posting has been successfully sent.
        Returns True only if status is 'sent'.
        Failed sends with retry_count < MAX_RETRIES are retried.
        """
        data = self._read_all()
        log = data.get("delivery_log", {})
        entry = log.get(url_hash)
        if not entry:
            return False
        if entry.get("status") == "sent":
            return True
        # Failed but retries exhausted — treat as sent to avoid infinite retry
        if entry.get("status") == "failed" and entry.get("retry_count", 0) >= self.MAX_RETRIES:
            return True
        return False

    def should_retry(self, url_hash: str) -> bool:
        """Check if a failed send should be retried."""
        data = self._read_all()
        log = data.get("delivery_log", {})
        entry = log.get(url_hash)
        if not entry:
            return False
        if entry.get("status") == "failed" and entry.get("retry_count", 0) < self.MAX_RETRIES:
            return True
        return False

    def mark_sent(self, url_hash: str, channel_id: str, status: str = "sent"):
        """Record delivery attempt. Increments retry_count on failure."""
        with self._lock:
            data = self._read_all()
            if "delivery_log" not in data:
                data["delivery_log"] = {}

            existing = data["delivery_log"].get(url_hash, {})
            retry_count = existing.get("retry_count", 0)

            if status == "failed":
                retry_count += 1

            data["delivery_log"][url_hash] = {
                "sent_at": now_iso(),
                "channel_id": str(channel_id),
                "status": status,
                "retry_count": retry_count,
            }
            self._write_all(data)

    def get_unsent_opportunities(self, limit: int = 50) -> list:
        """
        Get opportunities that have NOT been successfully sent.
        Includes failed sends that haven't exceeded MAX_RETRIES.
        """
        data = self._read_all()
        delivery_log = data.get("delivery_log", {})
        unsent = []
        for opp in data["opportunities"]:
            h = opp.get("id", "")
            entry = delivery_log.get(h)
            if not entry:
                # Never attempted — send it
                unsent.append(opp)
            elif entry.get("status") == "failed" and entry.get("retry_count", 0) < self.MAX_RETRIES:
                # Failed but can retry
                unsent.append(opp)
            # If status == "sent" or retries exhausted, skip
            if len(unsent) >= limit:
                break
        return unsent

    # ── CRUD ──────────────────────────────────────────────
    def add(self, opportunity: dict) -> bool:
        """Add a new opportunity. Returns False if duplicate (URL or content)."""
        with self._lock:
            url = opportunity.get("url", "")
            if not url:
                return False

            h = url_hash(url)

            # Check URL dedup
            if self.exists_by_hash(h):
                return False

            # Check content dedup (same job posted on different platforms)
            title = opportunity.get("title", "").strip()
            company = opportunity.get("company", "").strip()
            location = opportunity.get("location", "").strip()
            if title and self.exists_by_content(title, company, location):
                return False

            opportunity["id"] = h
            opportunity["content_fp"] = content_fingerprint(title, company, location)
            opportunity["discovered_at"] = opportunity.get("discovered_at", now_iso())
            opportunity["published"] = opportunity.get("published", False)

            data = self._read_all()
            data["opportunities"].append(opportunity)
            self._write_all(data)
            return True

    def add_many(self, opportunities: list) -> int:
        added = 0
        for opp in opportunities:
            if self.add(opp):
                added += 1
        return added

    def get_unpublished(self, limit: int = 50) -> list:
        data = self._read_all()
        unpublished = [o for o in data["opportunities"] if not o.get("published", False)]
        return unpublished[:limit]

    def mark_published(self, opportunity_ids: list):
        with self._lock:
            data = self._read_all()
            published_set = set(opportunity_ids)
            for opp in data["opportunities"]:
                if opp["id"] in published_set:
                    opp["published"] = True
            self._write_all(data)

    def get_all(self) -> list:
        data = self._read_all()
        return data["opportunities"]

    def get_stats(self) -> dict:
        data = self._read_all()
        all_opps = data["opportunities"]
        delivery_log = data.get("delivery_log", {})
        sent_count = sum(1 for v in delivery_log.values() if v.get("status") == "sent")
        failed_count = sum(
            1 for v in delivery_log.values()
            if v.get("status") == "failed" and v.get("retry_count", 0) < self.MAX_RETRIES
        )
        return {
            "total": len(all_opps),
            "published": sum(1 for o in all_opps if o.get("published")),
            "unpublished": sum(1 for o in all_opps if not o.get("published")),
            "sent_to_discord": sent_count,
            "failed_pending_retry": failed_count,
            "unsent": len(all_opps) - sent_count - failed_count,
            "internships": sum(1 for o in all_opps if o.get("category") == "internship"),
            "jobs": sum(1 for o in all_opps if o.get("category") == "job"),
            "hackathons": sum(1 for o in all_opps if o.get("category") == "hackathon"),
            "last_updated": data["meta"].get("last_updated", "never"),
        }

    def cleanup_old(self, days: int = 30):
        """
        Remove published opportunities older than N days.
        Also cleans up corresponding delivery_log entries.
        """
        with self._lock:
            data = self._read_all()
            cutoff = datetime.now(timezone.utc).timestamp() - (days * 86400)
            kept = []
            removed_ids = []

            for opp in data["opportunities"]:
                if opp.get("published"):
                    discovered = opp.get("discovered_at", "")
                    try:
                        dt = datetime.fromisoformat(discovered.replace("Z", "+00:00"))
                        if dt.timestamp() < cutoff:
                            removed_ids.append(opp["id"])
                            continue  # Remove this opportunity
                    except Exception:
                        pass
                kept.append(opp)

            data["opportunities"] = kept

            # Clean up delivery_log entries for removed opportunities
            delivery_log = data.get("delivery_log", {})
            for rid in removed_ids:
                delivery_log.pop(rid, None)
            # Also clean up any delivery_log entries older than N days
            stale_log_ids = []
            for h, entry in delivery_log.items():
                sent_at = entry.get("sent_at", "")
                try:
                    dt = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
                    if dt.timestamp() < cutoff:
                        stale_log_ids.append(h)
                except Exception:
                    pass
            for h in stale_log_ids:
                delivery_log.pop(h, None)

            self._write_all(data)
