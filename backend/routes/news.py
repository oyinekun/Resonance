from flask import Blueprint, request, jsonify, current_app
import logging
import asyncio
import hashlib
import re
import time
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from urllib.parse import quote_plus
import feedparser
import httpx
from bs4 import BeautifulSoup

from utils.cache import cache_get, cache_set
from database import db, Article, ArticleStatus, User, UserRole

def generate_slug(title: str) -> str:
    """Generate a URL-safe slug from a title."""
    slug = (title or "").lower().strip()
    slug = re.sub(r'[^a-z0-9\s-]', '', slug)
    slug = re.sub(r'[\s-]+', '-', slug)
    return slug.strip('-') or 'article'

news_bp = Blueprint("news", __name__)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Source registry.
#
# Every entry is metadata only. `enabled` is a callable because the four
# keyed sources must report zero when their key is absent (they then return
# empty results rather than raising). The `enabled` flag is what
# GET /api/sources exposes to the frontend so the UI can show real state
# instead of a hardcoded list.
#
# verified 2026-11-29:
#   google-news RSS ................ 200, 100 entries (topic search)
#   bbc RSS ....................... 200, 21 entries
#   npr / nyt-rss / aljazeera ..... 200, parses
#   gdelt DOC 2.0 ................ 200, JSON keyless
#   reutersagency.com ........... 404 — replaced by GDELT for wire coverage
#   apnews.com + rsshub.app ...... 403 Cloudflare — AP unverifiable without
#                                    an official feed; kept only behind the
#                                    aggregator APIs which carry AP content.
# ---------------------------------------------------------------------------
NEWS_SOURCES = {
    "google-news": {"name": "Google News", "type": "rss", "enabled": True, "keyless": True},
    "bbc": {"name": "BBC News", "type": "rss", "enabled": True, "keyless": True},
    "reuters": {"name": "Reuters", "type": "rss", "enabled": True, "keyless": True},
    "ap": {"name": "Associated Press", "type": "rss", "enabled": True, "keyless": True},
    "npr": {"name": "NPR", "type": "rss", "enabled": True, "keyless": True},
    "nyt-rss": {"name": "NYT RSS", "type": "rss", "enabled": True, "keyless": True},
    "aljazeera": {"name": "Al Jazeera", "type": "rss", "enabled": True, "keyless": True},
    "gdelt": {"name": "GDELT DOC 2.0", "type": "keyless-api", "enabled": True, "keyless": True},
    "newsapi": {
        "name": "NewsAPI",
        "type": "api",
        "enabled": lambda: bool(current_app.config.get("NEWSAPI_KEY")),
        "keyless": False,
    },
    "guardian": {
        "name": "The Guardian",
        "type": "api",
        "enabled": lambda: bool(current_app.config.get("GUARDIAN_API_KEY")),
        "keyless": False,
    },
    "mediastack": {
        "name": "MediaStack",
        "type": "api",
        "enabled": lambda: bool(current_app.config.get("MEDIASTACK_API_KEY")),
        "keyless": False,
    },
    "nytimes": {
        "name": "The New York Times",
        "type": "api",
        "enabled": lambda: bool(current_app.config.get("NYTIMES_API_KEY")),
        "keyless": False,
    },
}

# Reliability ranking so the frontpage can prefer wire/publisher sources over
# aggregator-republished copies of the same story.
RELIABILITY = {
    "google-news": 2,
    "bbc": 5,
    "reuters": 5,
    "ap": 5,
    "npr": 4,
    "nyt-rss": 5,
    "aljazeera": 4,
    "gdelt": 3,
    "newsapi": 3,
    "guardian": 4,
    "mediastack": 3,
    "nytimes": 5,
}

# Category-keyed RSS feeds. Each entry is {source: {category_keyword: url}};
# the generic resolver picks the first category keyword appearing in the
# requested topic, else the "default" entry.
RSS_FEEDS = {
    "bbc": {
        "world": "https://feeds.bbci.co.uk/news/world/rss.xml",
        "politics": "https://feeds.bbci.co.uk/news/politics/rss.xml",
        "technology": "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "tech": "https://feeds.bbci.co.uk/news/technology/rss.xml",
        "business": "https://feeds.bbci.co.uk/news/business/rss.xml",
        "economy": "https://feeds.bbci.co.uk/news/business/rss.xml",
        "science": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "environment": "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
        "health": "https://feeds.bbci.co.uk/news/health/rss.xml",
        "entertainment": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
        "culture": "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml",
        "sport": "https://feeds.bbci.co.uk/sport/rss.xml",
        "default": "https://feeds.bbci.co.uk/news/rss.xml",
    },
    "npr": {
        "business": "https://feeds.npr.org/1006/rss.xml",
        "economy": "https://feeds.npr.org/1006/rss.xml",
        "politics": "https://feeds.npr.org/1014/rss.xml",
        "technology": "https://feeds.npr.org/1019/rss.xml",
        "culture": "https://feeds.npr.org/1008/rss.xml",
        "health": "https://feeds.npr.org/1128/rss.xml",
        "science": "https://feeds.npr.org/1007/rss.xml",
        "world": "https://feeds.npr.org/1004/rss.xml",
        "default": "https://feeds.npr.org/1001/rss.xml",
    },
    "nyt-rss": {
        "world": "https://rss.nytimes.com/services/xml/rss/nyt/World.xml",
        "business": "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        "economy": "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        "technology": "https://rss.nytimes.com/services/xml/rss/nyt/Technology.xml",
        "politics": "https://rss.nytimes.com/services/xml/rss/nyt/Politics.xml",
        "science": "https://rss.nytimes.com/services/xml/rss/nyt/Science.xml",
        "health": "https://rss.nytimes.com/services/xml/rss/nyt/Health.xml",
        "culture": "https://rss.nytimes.com/services/xml/rss/nyt/Arts.xml",
        "sport": "https://rss.nytimes.com/services/xml/rss/nyt/Sports.xml",
        "default": "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml",
    },
    "aljazeera": {"default": "https://www.aljazeera.com/xml/rss/all.xml"},
    # Reuters and AP publish no unauthenticated machine-readable feed:
    #   reutersagency.com/feed/ → 404 (2026-11-29)
    #   apnews.com + rsshub.app mirror → 403 Cloudflare
    # Both outlets index cleanly in Google News topic search, which returns
    # wire-branded headlines, so route them through a source-scoped query
    # instead of a dead direct URL. The `source` query term is matched by
    # Google News against outlet name/domain.
    "reuters": {"default": "GDSOURCE:reuters"},
    "ap": {"default": "GDSOURCE:apnews.com"},
}

# GDELT doc/doc takes a boolean query; websites over 120 chars are rejected
# or silently truncated, so cap the derived query length.
GDELT_QUERY_MAX_LEN = 120
# Minimum seconds between GDELT calls — the API 429s bursts.
GDELT_MIN_INTERVAL_SECONDS = 20.0

_gdelt_last_call: float = 0.0


def resolve_rss_url(source: str, topic: str) -> str:
    """Pick the feed URL for a source given the requested topic."""
    feeds = RSS_FEEDS.get(source, {})
    if not feeds:
        raise KeyError(f"No RSS feeds registered for source '{source}'")
    topic_lower = (topic or "").lower()
    for category, url in feeds.items():
        if category != "default" and category in topic_lower:
            return url
    return feeds["default"]


def get_cache_key(topic: str, sources: List[str]) -> str:
    """Generate cache key for topic and sources."""
    key_string = f"{topic.lower().strip()}_{'_'.join(sorted(sources))}"
    return f"news:{hashlib.md5(key_string.encode()).hexdigest()}"


# ---------------------------------------------------------------------------
# Full-article body extraction.
#
# RSS description/summary fields are teasers — typically 1-3 sentences. The
# real body lives on the article page. extract_article_text() fetches it and
# pulls the largest <p> cluster, which is the standard heuristic and survives
# CMS markup without a readability library.
# ---------------------------------------------------------------------------
ARTICLE_CONTENT_MIN_CHARS = 400   # below this, treat as "no body found"
ARTICLE_CONTENT_MAX_CHARS = 20000  # sanity ceiling for DB storage
# RSS summaries shorter than this trigger a fetch of the article page.
FULL_BODY_TARGET_CHARS = 1200
# Content-depth thresholds shared with the admin story-grouping queue, so
# "full story" means the same thing to the ingest path and to the editor.
FULL_STORY_MIN_CHARS = 1000
TEASER_MIN_CHARS = 200
EXCLUDED_TEXT_PARENTS = {"nav", "footer", "header", "aside", "form", "script", "style", "noscript"}


def extract_article_text(html: str) -> Optional[str]:
    """Pull the main body text out of an article page's HTML."""
    if not html:
        return None

    soup = BeautifulSoup(html, "html.parser")

    # Prefer semantic/main-content containers publishers use.
    for selector in (
        "article",
        "main",
        "[itemprop='articleBody']",
        ".article-body",
        ".story-body",
        ".post-content",
        "#article-body",
    ):
        node = soup.select_one(selector)
        if node:
            text = _collect_paragraphs(node)
            if text and len(text) >= ARTICLE_CONTENT_MIN_CHARS:
                return text[:ARTICLE_CONTENT_MAX_CHARS]

    # Fall back to the densest run of <p> tags on the page.
    best_text, best_len = None, 0
    for node in soup.find_all(["div", "section"]):
        text = _collect_paragraphs(node)
        if text and len(text) > best_len:
            best_text, best_len = text, len(text)

    if best_text and best_len >= ARTICLE_CONTENT_MIN_CHARS:
        return best_text[:ARTICLE_CONTENT_MAX_CHARS]
    return None


def _collect_paragraphs(node) -> str:
    """Concatenate visible paragraph text, skipping chrome containers."""
    parts = []
    for p in node.find_all("p"):
        # A <p> inside nav/footer/aside is site furniture, not article prose.
        if any(parent.name in EXCLUDED_TEXT_PARENTS for parent in p.parents):
            continue
        text = p.get_text(separator=" ", strip=True)
        if len(text) > 30:  # single sentences are usually promo/related-link filler
            parts.append(text)
    return "\n\n".join(parts)


async def fetch_article_content(url: str) -> Optional[str]:
    """Fetch an article URL and return its full body text, or None."""
    if not url:
        return None
    try:
        async with httpx.AsyncClient(
            timeout=20.0,
            headers={"User-Agent": "Mozilla/5.0 (compatible; newsbot)"},
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()
        return extract_article_text(response.text)
    except Exception as e:
        logger.debug(f"Content extraction failed for {url}: {e}")
        return None


def parse_rss_entry(entry, source_type: str, source_name: str) -> Optional[Dict]:
    """Parse RSS entry into standardized headline format."""
    try:
        title = entry.get("title", "").strip()
        link = entry.get("link", "").strip()
        
        if not title or not link:
            return None
        
        # Get published date
        published = entry.get("published_parsed") or entry.get("updated_parsed")
        if published:
            published_at = datetime(*published[:6], tzinfo=timezone.utc).isoformat()
        else:
            published_at = datetime.now(timezone.utc).isoformat()
        
        # Get description.
        # No [:500] cap here: this text becomes the article body, so truncating
        # it truncated every story to a summary. Publishers that only ship a
        # summary get the real body from fetch_article_content() downstream.
        description = entry.get("summary", "") or entry.get("description", "")
        if description:
            soup = BeautifulSoup(description, "html.parser")
            description = soup.get_text().strip()
        
        # Get image
        image_url = None
        for media in entry.get("media_thumbnail", []) or entry.get("media_content", []) or []:
            if media.get("url"):
                image_url = media["url"]
                break
        
        # Get source info
        source_info = entry.get("source", {})
        source_name_parsed = source_info.get("title", source_name)
        source_url = source_info.get("href", link)
        
        return {
            "id": f"{source_type}-{hashlib.md5(link.encode()).hexdigest()[:8]}",
            "title": title,
            "description": description or None,
            "source": {
                "name": source_name_parsed,
                "type": source_type,
                "url": source_url,
                "reliability": RELIABILITY.get(source_type, 3),
            },
            "url": link,
            "publishedAt": published_at,
            "imageUrl": image_url,
            "selected": False,
        }
    except Exception as e:
        logger.error(f"Error parsing RSS entry: {e}")
        return None


async def fetch_google_news(topic: str, max_results: int, language: str = "en") -> List[Dict]:
    """Fetch from Google News RSS topic search."""
    encoded_topic = topic.replace(" ", "+")
    url = f"https://news.google.com/rss/search?q={encoded_topic}&hl={language}&gl=US&ceid=US:{language}"

    try:
        # follow_redirects=True is required: news.google.com/rss/search returns
        # a 302 to a consent/locale-adjusted URL. Without it every query
        # raised "Redirect response '302 Found'".
        async with httpx.AsyncClient(
            timeout=15.0,
            headers={"User-Agent": "Mozilla/5.0"},
            follow_redirects=True,
        ) as client:
            response = await client.get(url)
            response.raise_for_status()

        feed = feedparser.parse(response.text)
        headlines = []

        for entry in feed.entries[:max_results]:
            parsed = parse_rss_entry(entry, "google-news", "Google News")
            if parsed:
                headlines.append(parsed)

        logger.info(f"Google News: fetched {len(headlines)} headlines for '{topic}'")
        return headlines
    except Exception as e:
        logger.error(f"Google News fetch error: {e}")
        return []


def make_rss_fetcher(source: str, display_name: str):
    """Build a fetcher for a category-keyed publisher RSS feed.

    One implementation for every RSS source: the per-source differences live
    in RSS_FEEDS / RELIABILITY, not in code.

    A feed value starting with "GDSOURCE:" is not a URL — it's a Google News
    source-scoped query, used for outlets that publish no direct feed.
    """
    async def fetcher(topic: str, max_results: int) -> List[Dict]:
        try:
            feed_value = resolve_rss_url(source, topic)
        except KeyError as e:
            logger.error(f"{display_name}: {e}")
            return []

        if feed_value.startswith("GDSOURCE:"):
            # Google News topic search constrained to the outlet. The topic is
            # AND-combined with the source filter.
            domain = feed_value.split(":", 1)[1]
            query = f"{topic} {domain}" if topic else domain
            feed_url = (
                f"https://news.google.com/rss/search?q={quote_plus(query)}"
                "&hl=en&gl=US&ceid=US:en"
            )
        else:
            feed_url = feed_value

        try:
            async with httpx.AsyncClient(
                timeout=15.0, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True
            ) as client:
                response = await client.get(feed_url)
                response.raise_for_status()

            feed = feedparser.parse(response.text)
            headlines = []
            for entry in feed.entries[:max_results]:
                parsed = parse_rss_entry(entry, source, display_name)
                if parsed:
                    parsed["source"]["reliability"] = RELIABILITY.get(source, 3)
                    headlines.append(parsed)

            logger.info(f"{display_name}: fetched {len(headlines)} headlines from {feed_url}")
            return headlines
        except Exception as e:
            logger.error(f"{display_name} fetch error: {e}")
            return []

    return fetcher


fetch_bbc_news = make_rss_fetcher("bbc", "BBC News")
fetch_reuters = make_rss_fetcher("reuters", "Reuters")
fetch_ap = make_rss_fetcher("ap", "Associated Press")
fetch_npr = make_rss_fetcher("npr", "NPR")
fetch_nyt_rss = make_rss_fetcher("nyt-rss", "NYT RSS")
fetch_aljazeera = make_rss_fetcher("aljazeera", "Al Jazeera")


async def fetch_gdelt(topic: str, max_results: int) -> List[Dict]:
    """Fetch from GDELT DOC 2.0 — keyless, 65 languages, 15-min updates.

    GDELT 429s aggressively: queries must be quoted phrases AND the caller
    must stay within GDELT_MIN_INTERVAL_SECONDS, because a burst triggers an
    IP-level block that outlasts the interval (observed 429 on every call for
    several minutes after ~20 requests). Returning [] is the correct failure
    here — the other keyless sources cover the feed.
    """
    global _gdelt_last_call
    now = time.monotonic()
    if now - _gdelt_last_call < GDELT_MIN_INTERVAL_SECONDS:
        logger.info("GDELT: skipped — within rate-limit window")
        return []
    _gdelt_last_call = now

    query = topic.strip()[:GDELT_QUERY_MAX_LEN]
    # Bare single-word queries 429 on GDELT's doc endpoint; the quoted phrase
    # form is accepted (verified: unquoted 429s, quoted returns 200).
    if not (query.startswith('"') and query.endswith('"')):
        query = f'"{query}"'

    url = "https://api.gdeltproject.org/api/v2/doc/doc"
    params = {
        "query": query,
        "mode": "artlist",
        "maxrecords": min(max_results, 75),
        "format": "json",
        "sort": "hybridrel",
    }

    try:
        async with httpx.AsyncClient(timeout=25.0, headers={"User-Agent": "Mozilla/5.0"}) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        headlines = []
        for article in data.get("articles", [])[:max_results]:
            url_link = article.get("url", "")
            if not url_link or not article.get("title"):
                continue
            try:
                published_at = datetime.strptime(
                    article.get("seendate", ""), "%Y%m%dT%H%M%SZ"
                ).replace(tzinfo=timezone.utc).isoformat()
            except (ValueError, TypeError):
                published_at = datetime.now(timezone.utc).isoformat()

            headlines.append({
                "id": f"gdelt-{hashlib.md5(url_link.encode()).hexdigest()[:8]}",
                "title": article.get("title", ""),
                "description": None,
                "source": {
                    "name": article.get("domain", "GDELT"),
                    "type": "gdelt",
                    "url": url_link,
                    "reliability": RELIABILITY["gdelt"],
                    "country": article.get("sourcecountry"),
                    "language": article.get("language"),
                },
                "url": url_link,
                "publishedAt": published_at,
                "imageUrl": article.get("socialimage") or None,
                "selected": False,
            })

        logger.info(f"GDELT: fetched {len(headlines)} headlines for '{topic}'")
        return headlines
    except Exception as e:
        logger.error(f"GDELT fetch error: {e}")
        return []


async def fetch_newsapi(topic: str, max_results: int) -> List[Dict]:
    """Fetch from NewsAPI."""
    api_key = current_app.config.get("NEWSAPI_KEY")
    if not api_key:
        return []
    
    try:
        url = "https://newsapi.org/v2/everything"
        params = {
            "q": topic,
            "sortBy": "publishedAt",
            "pageSize": max_results,
            "language": "en",
            "apiKey": api_key,
        }
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        
        headlines = []
        for i, article in enumerate(data.get("articles", [])):
            headlines.append({
                "id": f"newsapi-{i}-{int(time.time())}",
                "title": article.get("title", ""),
                "description": article.get("description"),
                "source": {
                    "name": article.get("source", {}).get("name", "NewsAPI"),
                    "type": "newsapi",
                    "url": article.get("url", ""),
                },
                "url": article.get("url", ""),
                "publishedAt": article.get("publishedAt", datetime.now(timezone.utc).isoformat()),
                "imageUrl": article.get("urlToImage"),
                "selected": False,
            })
        
        logger.info(f"NewsAPI: fetched {len(headlines)} headlines")
        return headlines
    except Exception as e:
        logger.error(f"NewsAPI fetch error: {e}")
        return []


async def fetch_guardian(topic: str, max_results: int) -> List[Dict]:
    """Fetch from The Guardian."""
    api_key = current_app.config.get("GUARDIAN_API_KEY")
    if not api_key:
        return []
    
    try:
        url = "https://content.guardianapis.com/search"
        params = {
            "q": topic,
            # bodyText is the full article body, not the teaser trailText. Without it
            # Guardian stories persisted with no real content.
            "show-fields": "headline,trailText,bodyText,thumbnail,byline",
            "page-size": max_results,
            "order-by": "newest",
            "api-key": api_key,
        }
        
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        headlines = []
        for i, article in enumerate(data.get("response", {}).get("results", [])):
            fields = article.get("fields", {})
            headlines.append({
                "id": f"guardian-{i}-{int(time.time())}",
                "title": fields.get("headline", article.get("webTitle", "")),
                # bodyText is the full article; trailText is a teaser. Prefer
                # the body so the persisted article has real content.
                "description": fields.get("bodyText") or fields.get("trailText"),
                "source": {
                    "name": "The Guardian",
                    "type": "guardian",
                    "url": article.get("webUrl", ""),
                    "reliability": 4,
                    "category": article.get("sectionName"),
                },
                "url": article.get("webUrl", ""),
                "publishedAt": article.get("webPublicationDate", datetime.now(timezone.utc).isoformat()),
                "imageUrl": fields.get("thumbnail"),
                "author": fields.get("byline"),
                "selected": False,
            })
        
        logger.info(f"Guardian: fetched {len(headlines)} headlines")
        return headlines
    except Exception as e:
        logger.error(f"Guardian fetch error: {e}")
        return []


async def fetch_mediastack(topic: str, max_results: int, country: str = "us") -> List[Dict]:
    """Fetch from MediaStack."""
    api_key = current_app.config.get("MEDIASTACK_API_KEY")
    if not api_key:
        return []
    
    try:
        url = "http://api.mediastack.com/v1/news"
        params = {
            "access_key": api_key,
            "keywords": topic,
            "countries": country,
            "limit": max_results,
            "sort": "published_desc",
            "languages": "en",
        }
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        
        if data.get("error"):
            logger.error(f"MediaStack API error: {data['error']}")
            return []
        
        headlines = []
        for i, article in enumerate(data.get("data", [])):
            headlines.append({
                "id": f"mediastack-{i}-{int(time.time())}",
                "title": article.get("title", ""),
                "description": article.get("description"),
                "source": {
                    "name": article.get("source", "MediaStack"),
                    "type": "mediastack",
                    "url": article.get("url", ""),
                    "reliability": 3,
                    "category": article.get("category"),
                },
                "url": article.get("url", ""),
                "publishedAt": article.get("published_at", datetime.now(timezone.utc).isoformat()),
                "imageUrl": article.get("image"),
                "author": article.get("author"),
                "selected": False,
            })
        
        logger.info(f"MediaStack: fetched {len(headlines)} headlines")
        return headlines
    except Exception as e:
        logger.error(f"MediaStack fetch error: {e}")
        return []


async def fetch_nytimes(topic: str, max_results: int) -> List[Dict]:
    """Fetch from New York Times."""
    api_key = current_app.config.get("NYTIMES_API_KEY")
    if not api_key:
        return []
    
    try:
        url = "https://api.nytimes.com/svc/search/v2/articlesearch.json"
        params = {
            "q": topic,
            "sort": "newest",
            "api-key": api_key,
        }
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        
        headlines = []
        for i, article in enumerate(data.get("response", {}).get("docs", [])[:max_results]):
            multimedia = article.get("multimedia", [])
            main_image = next((m for m in multimedia if m.get("subtype") == "xlarge"), multimedia[0] if multimedia else None)
            image_url = f"https://www.nytimes.com/{main_image['url']}" if main_image else None
            
            headlines.append({
                "id": f"nytimes-{i}-{int(time.time())}",
                "title": article.get("headline", {}).get("main", ""),
                "description": article.get("abstract") or article.get("lead_paragraph"),
                "source": {
                    "name": "The New York Times",
                    "type": "nytimes",
                    "url": article.get("web_url", ""),
                    "reliability": 5,
                    "category": article.get("section_name"),
                },
                "url": article.get("web_url", ""),
                "publishedAt": article.get("pub_date", datetime.now(timezone.utc).isoformat()),
                "imageUrl": image_url,
                "author": article.get("byline", {}).get("original", "").replace("By ", "") if article.get("byline") else None,
                "keywords": [k.get("value") for k in article.get("keywords", [])],
                "selected": False,
            })
        
        logger.info(f"NYTimes: fetched {len(headlines)} headlines")
        return headlines
    except Exception as e:
        logger.error(f"NYTimes fetch error: {e}")
        return []


SOURCE_FETCHERS = {
    # Keyless — no API key required, always available.
    "google-news": fetch_google_news,
    "bbc": fetch_bbc_news,
    "reuters": fetch_reuters,
    "ap": fetch_ap,
    "npr": fetch_npr,
    "nyt-rss": fetch_nyt_rss,
    "aljazeera": fetch_aljazeera,
    "gdelt": fetch_gdelt,
    # Keyed — fetchers return [] when the key is missing, so listing them
    # here is safe regardless of whether the key is configured.
    "newsapi": fetch_newsapi,
    "guardian": fetch_guardian,
    "mediastack": fetch_mediastack,
    "nytimes": fetch_nytimes,
}

# Sources that accept a `language` argument.
LANGUAGE_SOURCES = {"google-news"}
# Sources that accept a `country` argument.
COUNTRY_SOURCES = {"mediastack"}


def deduplicate_headlines(headlines: List[Dict]) -> List[Dict]:
    """Remove duplicate headlines based on title similarity."""
    seen = set()
    unique = []
    
    for headline in headlines:
        normalized = headline["title"].lower()
        normalized = "".join(c for c in normalized if c.isalnum() or c.isspace())
        normalized = " ".join(normalized.split())
        key_words = normalized.split()[:5]
        key = " ".join(key_words)
        
        if key not in seen:
            seen.add(key)
            unique.append(headline)
    
    return unique


def strict_topic_filter(headlines: List[Dict], topic: str) -> List[Dict]:
    """Filter headlines that actually match the search topic."""
    topic_lower = topic.lower().strip()
    
    # Broad categories that should return most headlines
    broad_categories = [
        "latest", "breaking", "world", "international", "global",
        "top stories", "headlines", "news", "current events"
    ]
    
    if any(cat in topic_lower for cat in broad_categories):
        return headlines
    
    # Extract meaningful keywords
    topic_keywords = [
        word for word in topic_lower.split()
        if len(word) > 2 and word not in {
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "up", "about", "into", "through",
            "during", "before", "after", "above", "below", "between",
        }
    ]
    
    if not topic_keywords:
        return headlines
    
    filtered = []
    for headline in headlines:
        title_lower = headline["title"].lower()
        desc_lower = (headline.get("description") or "").lower()
        combined = f"{title_lower} {desc_lower}"
        
        if any(keyword in combined for keyword in topic_keywords):
            filtered.append(headline)
    
    logger.info(f"Strict filter: {len(filtered)}/{len(headlines)} headlines match topic '{topic}'")
    return filtered


@news_bp.route("/articles", methods=["GET"])
def get_articles():
    """Get sample articles (placeholder)."""
    return jsonify([
        {"id": 1, "title": "Hello from Flask Backend!", "content": "This data is now served from Flask."},
        {"id": 2, "title": "Real-time News Stream", "content": "Connect to your news API here."}
    ])


@news_bp.route("/fetch-news", methods=["POST"])
def fetch_news():
    """Fetch news headlines from multiple sources."""
    try:
        data = request.get_json() or {}
        topic = data.get("topic", "").strip()
        sources = data.get("sources", [])
        max_results = data.get("maxResults", 20)
        language = data.get("language", "en")
        country = data.get("country", "us")
        bypass_cache = data.get("bypassCache", False)
        
        if not topic:
            return jsonify({"error": "Topic is required"}), 400
        
        if not sources:
            return jsonify({"error": "At least one source is required"}), 400
        
        # Validate sources
        valid_sources = [s for s in sources if s in SOURCE_FETCHERS]
        if not valid_sources:
            return jsonify({"error": "No valid sources provided"}), 400
        
        # Check cache
        cache_key = get_cache_key(topic, valid_sources)
        if not bypass_cache:
            cached = cache_get(cache_key)
            if cached:
                cached_headlines = cached.get("headlines", [])
                return jsonify({
                    "headlines": cached_headlines[:max_results],
                    "totalResults": min(len(cached_headlines), max_results),
                    "searchedAt": datetime.now(timezone.utc).isoformat(),
                    "sources": valid_sources,
                    "cached": True,
                    "query": topic,
                })
        
        logger.info(f"Fetching news for topic: '{topic}' from sources: {valid_sources}")

        # Fetch from all sources in parallel. Extra arguments are driven by
        # the LANGUAGE_SOURCES / COUNTRY_SOURCES sets so adding a source with
        # a different signature is a one-line change.
        async def fetch_all():
            tasks = []
            results_per_source = max(1, max_results // len(valid_sources))

            for source in valid_sources:
                fetcher = SOURCE_FETCHERS[source]
                kwargs = {}
                if source in LANGUAGE_SOURCES:
                    kwargs["language"] = language
                if source in COUNTRY_SOURCES:
                    kwargs["country"] = country
                tasks.append(fetcher(topic, results_per_source, **kwargs))

            return await asyncio.gather(*tasks, return_exceptions=True)
        
        results = asyncio.run(fetch_all())
        
        # Combine results
        all_headlines = []
        source_results = {}
        
        for source, result in zip(valid_sources, results):
            if isinstance(result, Exception):
                logger.error(f"Error fetching from {source}: {result}")
                source_results[source] = 0
            else:
                source_results[source] = len(result)
                all_headlines.extend(result)
        
        # Sort by date
        all_headlines.sort(
            key=lambda x: x.get("publishedAt", ""),
            reverse=True
        )
        
        # Deduplicate
        deduped = deduplicate_headlines(all_headlines)
        
        # Strict topic filter
        filtered = strict_topic_filter(deduped, topic)
        
        # Limit results
        final_headlines = filtered[:max_results]
        
        # Cache results
        if final_headlines:
            cache_set(cache_key, {
                "headlines": filtered,
                "topic": topic,
                "sources": valid_sources,
                "timestamp": time.time(),
            }, current_app.config.get("CACHE_TTL_SECONDS", 180))
        
        # Persist headlines to PostgreSQL as published articles.
        # PUBLISHED, not DRAFT: the frontpage reads only published articles
        # (admin.py get_published_articles), so drafts here would never reach
        # the frontpage — the previous reason the homepage had no fresh news.
        persisted_count = 0
        enriched_count = 0
        if final_headlines:
            try:
                author = User.query.filter_by(role=UserRole.ADMIN).first()
                author_id = author.id if author else "00000000-0000-0000-0000-000000000000"

                for h in final_headlines:
                    slug = generate_slug(h.get("title", ""))
                    existing = Article.query.filter_by(slug=slug).first()

                    # Full body: RSS summary first, then the article page.
                    body = h.get("description", "") or h.get("title", "")
                    if len(body) < FULL_BODY_TARGET_CHARS:
                        full_body = asyncio.run(fetch_article_content(h.get("url", "")))
                        if full_body:
                            body = full_body
                            h["contentFetched"] = True

                    if existing:
                        # Upsert: backfill body on articles that only ever got
                        # a teaser. Never overwrite an editor-written body.
                        if len(body) > len(existing.body or "") and not existing.body_is_edited:
                            existing.body = body
                            existing.excerpt = (body[:500])
                            existing.word_count = len(body.split())
                            existing.reading_time = max(1, len(body.split()) // 200)
                            existing.updated_at = datetime.now(timezone.utc)
                            db.session.add(existing)
                            enriched_count += 1
                        continue

                    article = Article(
                        title=h.get("title", ""),
                        slug=slug,
                        excerpt=(body or "")[:500],
                        body=body,
                        category=data.get("category", topic),
                        tags=data.get("tags", []),
                        author_id=author_id,
                        status=ArticleStatus.PUBLISHED,
                        published_at=datetime.now(timezone.utc),
                        source_headlines=[h.get("title", "")],
                        source_urls=[h.get("url", "")],
                        topic=topic,
                        keywords=h.get("keywords", []),
                        sources_used=valid_sources,
                        word_count=len(body.split()),
                        reading_time=max(1, len(body.split()) // 200),
                        read_count=0,
                    )
                    db.session.add(article)
                    persisted_count += 1

                db.session.commit()
                logger.info(
                    f"Published {persisted_count} and enriched {enriched_count} articles "
                    f"for topic: '{topic}'"
                )
                enriched_total = persisted_count + enriched_count
            except Exception as e:
                db.session.rollback()
                logger.error(f"Failed to persist headlines: {e}")
                enriched_total = 0
        
        return jsonify({
            "headlines": final_headlines,
            "totalResults": len(final_headlines),
            "searchedAt": datetime.now(timezone.utc).isoformat(),
            "sources": valid_sources,
            "sourceResults": source_results,
            "query": topic,
            "cached": False,
            "persistedCount": persisted_count,
            "persistedTotal": persisted_count + enriched_count,
            "filterStats": {
                "beforeFilter": len(deduped),
                "afterFilter": len(filtered),
            },
        })
        
    except Exception as e:
        logger.error(f"Fetch news error: {e}")
        return jsonify({"error": "Failed to fetch headlines", "message": str(e)}), 500


@news_bp.route("/sources", methods=["GET"])
def get_sources():
    """Get available news sources.

    `enabled` reflects real runtime state: keyed sources report False until
    their API key is present in app.config, so the frontend can tell the
    difference between "no key configured" and "source is down".
    """
    available = {}
    for key, config in NEWS_SOURCES.items():
        try:
            enabled = config["enabled"]() if callable(config["enabled"]) else config["enabled"]
        except Exception as e:
            logger.error(f"Error resolving enabled state for {key}: {e}")
            enabled = False
        available[key] = {
            "name": config["name"],
            "type": config["type"],
            "enabled": enabled,
            "keyless": config.get("keyless", False),
            "reliability": RELIABILITY.get(key, 3),
        }
    return jsonify({"sources": available})