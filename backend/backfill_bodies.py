"""Backfill short article bodies from their source URLs.

Articles ingested before full-content extraction existed are stored with a
teaser-length body (often under 200 chars). This re-fetches each article page
and replaces the body when a longer text is found.

Safe to re-run: it only ever replaces a body with a strictly longer one, and it
never touches articles a human editor has written (body_is_edited = True).

Usage:
    cd backend
    python3 backfill_bodies.py            # process every short article
    python3 backfill_bodies.py --limit 20 # cap the number of fetches
    python3 backfill_bodies.py --dry-run  # report, write nothing
"""

import argparse
import asyncio
import logging
import os
import sys

os.environ.setdefault("JWT_SECRET", "backfill-dev-secret")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sqlalchemy import func  # noqa: E402

from app import app  # noqa: E402
from database import db, Article  # noqa: E402
from routes.news import FULL_BODY_TARGET_CHARS, fetch_article_content  # noqa: E402

logger = logging.getLogger(__name__)


async def enrich_one(article: Article) -> bool:
    """Fetch the fuller body for one article. Returns True if it changed."""
    urls = article.source_urls or []
    if not urls:
        return False

    for url in urls:
        if not url:
            continue
        text = await fetch_article_content(url)
        if text and len(text) > len(article.body or ""):
            article.body = text
            article.excerpt = text[:500]
            article.word_count = len(text.split())
            article.reading_time = max(1, len(text.split()) // 200)
            db.session.add(article)
            return True
    return False


async def run(limit: int, dry_run: bool) -> None:
    with app.app_context():
        query = (
            Article.query.filter(func.length(Article.body) < FULL_BODY_TARGET_CHARS)
            .filter(Article.body_is_edited.is_(False))
            .filter(Article.source_urls.isnot(None))
            .order_by(Article.published_at.desc())
        )
        targets = query.limit(limit).all() if limit else query.all()

        print(f"Found {len(targets)} short-bodied articles to process")
        changed, failed = 0, 0

        for i, article in enumerate(targets, 1):
            ok = await enrich_one(article)
            if ok:
                changed += 1
                print(
                    f"[{i}/{len(targets)}] enriched -> {len(article.body)} chars | "
                    f"{(article.title or '')[:52]}"
                )
            else:
                failed += 1
                print(f"[{i}/{len(targets)}] no longer text | {(article.title or '')[:52]}")

        if dry_run:
            print("Dry run — no changes written")
        else:
            db.session.commit()
            print(f"Done: {changed} enriched, {failed} left as-is")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=0, help="max articles to fetch")
    parser.add_argument("--dry-run", action="store_true", help="report only")
    args = parser.parse_args()
    asyncio.run(run(args.limit, args.dry_run))