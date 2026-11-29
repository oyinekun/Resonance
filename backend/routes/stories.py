from flask import Blueprint, request, jsonify, current_app
import logging
import asyncio
import re
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
import httpx
from bs4 import BeautifulSoup
from routes.news import generate_slug

logger = logging.getLogger(__name__)
from database import db, Article, ArticleStatus, User, UserRole

stories_bp = Blueprint("stories", __name__)


def clean_rss_description(description: str) -> str:
    """Clean Google News RSS descriptions."""
    if not description:
        return ""
    
    text = description
    text = re.sub(r'<a[^>]*>([^<]*)<\/a>', r'\1', text, flags=re.IGNORECASE)
    text = re.sub(r'<font[^>]*>([^<]*)<\/font>', r'\1', text, flags=re.IGNORECASE)
    text = re.sub(r'<\/?(?:table|tr|td|th|tbody|thead)[^>]*>', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'<img[^>]*>', '', text, flags=re.IGNORECASE)
    text = re.sub(r'<[^>]+>', '', text)
    text = text.replace('&nbsp;', ' ')
    text = text.replace('&', '&')
    text = text.replace('<', '<')
    text = text.replace('>', '>')
    text = text.replace('"', '"')
    text = text.replace('\'', "'")
    text = re.sub(r'&#(\d+);', lambda m: chr(int(m.group(1))), text)
    text = re.sub(r'&[a-zA-Z]+;', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    
    if len(text) < 30:
        return ""
    
    lines = re.split(r'\s{2,}', text)
    lines = [line for line in lines if not re.match(r'^(source:|from |via |by |\d+ hours? ago|\d+ min)', line, re.IGNORECASE) and len(line) >= 20]
    
    return ' '.join(lines).strip()


# Quality thresholds
QUALITY_THRESHOLDS = {
    "MIN_WORD_COUNT": 50,
    "MIN_SENTENCE_COUNT": 3,
    "MAX_HTML_ARTIFACT_RATIO": 0.1,
    "MIN_AVG_WORD_LENGTH": 3,
    "MAX_AVG_WORD_LENGTH": 15,
    "MIN_ALPHANUMERIC_RATIO": 0.7,
}

STOP_WORDS = {
    'the', 'a', 'an', 'and', 'or', 'but', 'in', 'on', 'at', 'to', 'for', 'of', 'with',
    'by', 'from', 'as', 'is', 'was', 'are', 'were', 'been', 'be', 'have', 'has', 'had',
    'do', 'does', 'did', 'will', 'would', 'could', 'should', 'may', 'might', 'must',
    'shall', 'can', 'need', 'dare', 'ought', 'used', 'it', 'its', 'this', 'that',
    'these', 'those', 'i', 'you', 'he', 'she', 'we', 'they', 'what', 'which', 'who',
    'whom', 'whose', 'where', 'when', 'why', 'how', 'all', 'each', 'every', 'both',
    'few', 'more', 'most', 'other', 'some', 'such', 'no', 'nor', 'not', 'only', 'own',
    'same', 'so', 'than', 'too', 'very', 'just', 'also', 'now', 'new', 'said', 'says',
    'after', 'before', 'about', 'over', 'into', 'through', 'during', 'including',
    'until', 'against', 'among', 'throughout', 'despite', 'towards', 'upon', 'according'
}


def clean_text_from_html(html: str) -> str:
    """Clean HTML to plain text."""
    if not html:
        return ""
    
    text = html
    # Remove scripts and styles
    text = re.sub(r'<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>', '', text, flags=re.IGNORECASE)
    text = re.sub(r'<style\b[^<]*(?:(?!<\/style>)<[^<]*)*<\/style>', '', text, flags=re.IGNORECASE)
    # Add newlines for block elements
    text = re.sub(r'<\/?(p|div|br|h[1-6]|li|blockquote|article|section)[^>]*>', '\n', text, flags=re.IGNORECASE)
    # Remove all remaining HTML tags
    text = re.sub(r'<[^>]+>', '', text)
    # Decode HTML entities
    text = text.replace('&nbsp;', ' ')
    text = text.replace('&', '&')
    text = text.replace('<', '<')
    text = text.replace('>', '>')
    text = text.replace('"', '"')
    text = text.replace('\'', "'")
    text = text.replace('&rsquo;', "'")
    text = text.replace('&lsquo;', "'")
    text = text.replace('&rdquo;', '"')
    text = text.replace('&ldquo;', '"')
    text = text.replace('&mdash;', '—')
    text = text.replace('&ndash;', '–')
    text = text.replace('&hellip;', '...')
    text = text.replace('&bull;', '•')
    text = text.replace('&copy;', '©')
    text = text.replace('&reg;', '®')
    text = text.replace('&trade;', '™')
    text = re.sub(r'&#(\d+);', lambda m: chr(int(m.group(1))), text)
    text = re.sub(r'&#x([0-9a-fA-F]+);', lambda m: chr(int(m.group(1), 16)), text)
    text = re.sub(r'&[a-zA-Z]+;', ' ', text)
    # Clean whitespace
    text = re.sub(r'\n\s*\n', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)
    return text.strip()


def extract_content_from_html(html: str) -> str:
    """Extract article content from HTML using BeautifulSoup."""
    soup = BeautifulSoup(html, 'html.parser')
    
    # Remove unwanted elements
    for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside']):
        tag.decompose()
    
    # Try article tag
    article = soup.find('article')
    if article:
        return clean_text_from_html(str(article))
    
    # Try main tag
    main = soup.find('main')
    if main:
        return clean_text_from_html(str(main))
    
    # Extract paragraphs
    paragraphs = []
    for p in soup.find_all('p'):
        text = clean_text_from_html(str(p))
        if len(text) > 50:
            paragraphs.append(text)
    
    if paragraphs:
        return '\n\n'.join(paragraphs)
    
    # Fallback to body
    body = soup.find('body')
    return clean_text_from_html(str(body)) if body else ""


def extract_author(html: str) -> Optional[str]:
    """Extract author from HTML meta tags."""
    patterns = [
        r'<meta[^>]*name="author"[^>]*content="([^"]+)"',
        r'<meta[^>]*property="article:author"[^>]*content="([^"]+)"',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            return clean_text_from_html(match.group(1))
    return None


def extract_published_date(html: str) -> Optional[str]:
    """Extract published date from HTML meta tags."""
    patterns = [
        r'<meta[^>]*property="article:published_time"[^>]*content="([^"]+)"',
        r'<time[^>]*datetime="([^"]+)"',
    ]
    for pattern in patterns:
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            try:
                return datetime.fromisoformat(match.group(1).replace('Z', '+00:00')).isoformat()
            except Exception:
                continue
    return None


def extract_source_from_url(url: str) -> str:
    """Extract source name from URL."""
    try:
        from urllib.parse import urlparse
        hostname = urlparse(url).hostname.replace('www.', '')
        parts = hostname.split('.')
        return parts[0].capitalize()
    except Exception:
        return "Unknown Source"


def extract_keywords(text: str) -> List[str]:
    """Extract keywords from text."""
    words = text.lower().replace(r'[^a-z0-9\s]', ' ').split()
    words = [w for w in words if len(w) > 3 and w not in STOP_WORDS]
    
    word_count = {}
    for word in words:
        word_count[word] = word_count.get(word, 0) + 1
    
    return [w for w, _ in sorted(word_count.items(), key=lambda x: x[1], reverse=True)[:10]]


def calculate_similarity(keywords1: List[str], keywords2: List[str]) -> float:
    """Calculate Jaccard similarity between keyword sets."""
    if not keywords1 or not keywords2:
        return 0.0
    set1 = set(keywords1)
    set2 = set(keywords2)
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


def validate_content_quality(content: str, title: str) -> Dict[str, Any]:
    """Validate and score content quality."""
    issues = []
    score = 100
    
    if not content or not content.strip():
        return {
            "isValid": False,
            "quality": "unusable",
            "score": 0,
            "issues": ["No content provided"],
            "cleanedContent": "",
            "wordCount": 0,
        }
    
    cleaned = clean_text_from_html(content)
    
    # Check HTML artifacts
    html_artifacts = [
        (r'&[a-z]+;', 'HTML entities'),
        (r'<[a-z][^>]*>', 'HTML tags'),
        (r'href\s*=', 'href attributes'),
        (r'class\s*=', 'class attributes'),
        (r'style\s*=', 'style attributes'),
    ]
    
    artifact_count = 0
    for pattern, name in html_artifacts:
        matches = re.findall(pattern, content, re.IGNORECASE)
        if matches:
            artifact_count += len(matches)
            if len(matches) > 5:
                issues.append(f"Contains {name} ({len(matches)} occurrences)")
    
    # Word count
    words = cleaned.split()
    word_count = len(words)
    
    if word_count < QUALITY_THRESHOLDS["MIN_WORD_COUNT"]:
        issues.append(f"Insufficient word count: {word_count} (minimum: {QUALITY_THRESHOLDS['MIN_WORD_COUNT']})")
        score -= 40
    elif word_count < QUALITY_THRESHOLDS["MIN_WORD_COUNT"] * 2:
        issues.append(f"Low word count: {word_count}")
        score -= 20
    
    # Sentence count
    sentences = [s for s in re.split(r'[.!?]+', cleaned) if len(s.strip()) > 10]
    if len(sentences) < QUALITY_THRESHOLDS["MIN_SENTENCE_COUNT"]:
        issues.append(f"Insufficient sentences: {len(sentences)}")
        score -= 20
    
    # Average word length
    avg_word_length = sum(len(w) for w in words) / max(len(words), 1)
    if avg_word_length < QUALITY_THRESHOLDS["MIN_AVG_WORD_LENGTH"]:
        issues.append(f"Suspicious average word length: {avg_word_length:.1f} (possible gibberish)")
        score -= 30
    if avg_word_length > QUALITY_THRESHOLDS["MAX_AVG_WORD_LENGTH"]:
        issues.append(f"Suspicious average word length: {avg_word_length:.1f} (possible encoded content)")
        score -= 30
    
    # Alphanumeric ratio
    alpha_chars = len(re.findall(r'[a-zA-Z0-9]', cleaned))
    total_chars = len(cleaned)
    alpha_ratio = alpha_chars / max(total_chars, 1)
    if alpha_ratio < QUALITY_THRESHOLDS["MIN_ALPHANUMERIC_RATIO"]:
        issues.append(f"Low alphanumeric ratio: {(alpha_ratio * 100):.1f}%")
        score -= 25
    
    # HTML artifact ratio
    artifact_ratio = artifact_count / max(word_count, 1)
    if artifact_ratio > QUALITY_THRESHOLDS["MAX_HTML_ARTIFACT_RATIO"]:
        issues.append(f"High HTML artifact ratio: {(artifact_ratio * 100):.1f}%")
        score -= 20
    
    # Repetitive content
    unique_words = set(w.lower() for w in words)
    unique_ratio = len(unique_words) / max(len(words), 1)
    if unique_ratio < 0.3 and word_count > 20:
        issues.append(f"Highly repetitive content: {(unique_ratio * 100):.1f}% unique words")
        score -= 15
    
    # Title relevance
    if title:
        title_keywords = extract_keywords(title)
        content_keywords = extract_keywords(cleaned)
        relevance = calculate_similarity(title_keywords, content_keywords)
        if relevance < 0.1 and word_count > 50:
            issues.append(f"Content may not be relevant to title (similarity: {(relevance * 100):.1f}%)")
            score -= 10
    
    score = max(0, min(100, score))
    
    if score >= 70:
        quality = "high"
    elif score >= 50:
        quality = "medium"
    elif score >= 25:
        quality = "low"
    else:
        quality = "unusable"
    
    return {
        "isValid": score >= 25,
        "quality": quality,
        "score": score,
        "issues": issues,
        "cleanedContent": cleaned,
        "wordCount": word_count,
    }


def validate_url(url: str) -> Dict[str, Any]:
    """Validate URL format."""
    issues = []
    
    if not url:
        return {"isValid": False, "issues": ["URL is missing"]}
    
    try:
        from urllib.parse import urlparse
        parsed = urlparse(url)
        
        if parsed.scheme not in ("http", "https"):
            issues.append(f"Invalid protocol: {parsed.scheme}")
        
        if "javascript:" in url:
            issues.append("Contains javascript protocol")
        if "data:" in url:
            issues.append("Contains data URI")
        
        return {"isValid": len(issues) == 0, "issues": issues}
    except Exception:
        return {"isValid": False, "issues": ["Malformed URL"]}


async def extract_article_content(
    url: str,
    title: str,
    headline_id: str,
    fallback_description: str = "",
    fallback_source: str = "",
    fallback_pub_date: str = "",
) -> Dict[str, Any]:
    """Extract article content from URL."""
    logger.info(f"Extracting content from: {url}")
    
    cleaned_description = clean_rss_description(fallback_description) if fallback_description else ""
    url_validation = validate_url(url)
    
    # Handle Google News URLs
    if "news.google.com" in url:
        logger.info("Google News URL detected, using fallback description")
        content_to_use = cleaned_description if len(cleaned_description) >= 30 else title
        validation = validate_content_quality(content_to_use, title)
        
        return {
            "headlineId": headline_id,
            "url": url,
            "title": clean_text_from_html(title),
            "content": validation["cleanedContent"] or content_to_use,
            "publishedAt": fallback_pub_date or datetime.now(timezone.utc).isoformat(),
            "source": fallback_source or "Google News",
            "wordCount": validation["wordCount"],
            "readingTime": max(1, validation["wordCount"] // 200),
            "extractedAt": datetime.now(timezone.utc).isoformat(),
            "success": validation["isValid"],
            "error": None if validation["isValid"] else "; ".join(validation["issues"]),
            "contentQuality": validation["quality"],
            "qualityScore": validation["score"],
            "validationIssues": validation["issues"],
        }
    
    try:
        async with httpx.AsyncClient(timeout=10.0, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
            html = response.text
        
        logger.info(f"Received {len(html)} bytes from {url}")
        
        content = extract_content_from_html(html)
        author = extract_author(html)
        published_at = extract_published_date(html) or fallback_pub_date
        source = fallback_source or extract_source_from_url(url)
        
        # Use fallback if extraction failed
        if len(content) < 100 and len(cleaned_description) >= 30:
            logger.info("Using cleaned fallback description")
            content = cleaned_description
        
        validation = validate_content_quality(content, title)
        
        logger.info(f"Extracted {validation['wordCount']} words, quality: {validation['quality']}, score: {validation['score']}")
        
        return {
            "headlineId": headline_id,
            "url": url,
            "title": clean_text_from_html(title),
            "content": validation["cleanedContent"] or content,
            "author": author,
            "publishedAt": published_at or datetime.now(timezone.utc).isoformat(),
            "source": source,
            "wordCount": validation["wordCount"],
            "readingTime": max(1, validation["wordCount"] // 200),
            "extractedAt": datetime.now(timezone.utc).isoformat(),
            "success": validation["isValid"],
            "error": None if validation["isValid"] else "; ".join(validation["issues"]),
            "contentQuality": validation["quality"],
            "qualityScore": validation["score"],
            "validationIssues": validation["issues"],
        }
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Error fetching {url}: {error_msg}")
        
        if len(cleaned_description) >= 30:
            logger.info("Using cleaned fallback description after error")
            validation = validate_content_quality(cleaned_description, title)
            
            return {
                "headlineId": headline_id,
                "url": url,
                "title": clean_text_from_html(title),
                "content": validation["cleanedContent"] or cleaned_description,
                "publishedAt": fallback_pub_date or datetime.now(timezone.utc).isoformat(),
                "source": fallback_source or extract_source_from_url(url),
                "wordCount": validation["wordCount"],
                "readingTime": max(1, validation["wordCount"] // 200),
                "extractedAt": datetime.now(timezone.utc).isoformat(),
                "success": validation["isValid"],
                "error": error_msg,
                "contentQuality": validation["quality"],
                "qualityScore": validation["score"],
                "validationIssues": validation["issues"],
            }
        
        return {
            "headlineId": headline_id,
            "url": url,
            "title": title,
            "content": "",
            "publishedAt": fallback_pub_date or datetime.now(timezone.utc).isoformat(),
            "source": fallback_source or extract_source_from_url(url),
            "wordCount": 0,
            "readingTime": 0,
            "extractedAt": datetime.now(timezone.utc).isoformat(),
            "success": False,
            "error": error_msg,
            "contentQuality": "unusable",
            "qualityScore": 0,
            "validationIssues": [error_msg],
        }


def collate_stories(stories: List[Dict], similarity_threshold: float = 0.2) -> List[Dict]:
    """Collate similar stories into groups."""
    if not stories:
        return []
    
    # Add keywords to each story
    for story in stories:
        story["keywords"] = extract_keywords(story.get("title", "") + " " + story.get("content", ""))
    
    groups = []
    assigned = set()
    
    for story in stories:
        if story["headlineId"] in assigned:
            continue
        
        similar = []
        for other in stories:
            if other["headlineId"] == story["headlineId"] or other["headlineId"] in assigned:
                continue
            similarity = calculate_similarity(
                story.get("keywords", []),
                other.get("keywords", [])
            )
            if similarity >= similarity_threshold:
                similar.append(other)
        
        group_stories = [story] + similar
        for s in group_stories:
            assigned.add(s["headlineId"])
        
        # Find common keywords
        all_keywords = []
        for s in group_stories:
            all_keywords.extend(s.get("keywords", []))
        
        keyword_counts = {}
        for kw in all_keywords:
            keyword_counts[kw] = keyword_counts.get(kw, 0) + 1
        
        common_keywords = [
            kw for kw, count in sorted(keyword_counts.items(), key=lambda x: x[1], reverse=True)
            if count >= len(group_stories) / 2
        ][:5]
        
        topic = " ".join(common_keywords[:3]) if common_keywords else " ".join(story["title"].split()[:5])
        
        combined_content = "\n\n---\n\n".join([
            f"[Source: {s['source']}]\n{s['title']}\n{s['content']}"
            for s in group_stories
        ])
        
        total_words = sum(s.get("wordCount", 0) for s in group_stories)
        sources = list(set(s["source"] for s in group_stories))
        
        # Average similarity
        total_sim = 0
        comparisons = 0
        for i in range(len(group_stories)):
            for j in range(i + 1, len(group_stories)):
                total_sim += calculate_similarity(
                    group_stories[i].get("keywords", []),
                    group_stories[j].get("keywords", [])
                )
                comparisons += 1
        avg_similarity = total_sim / comparisons if comparisons > 0 else 1.0
        
        # Quality metrics
        quality_scores = [s.get("qualityScore", 0) for s in group_stories]
        avg_quality = sum(quality_scores) / len(quality_scores) if quality_scores else 0
        has_high_quality = any(s.get("contentQuality") == "high" for s in group_stories)
        
        groups.append({
            "id": f"group-{int(datetime.now().timestamp())}-{len(groups)}",
            "topic": topic,
            "keywords": common_keywords,
            "stories": group_stories,
            "combinedContent": combined_content,
            "totalWordCount": total_words,
            "sourceCount": len(sources),
            "sources": sources,
            "primaryStory": story,
            "similarity": avg_similarity,
            "averageQualityScore": avg_quality,
            "hasHighQualitySource": has_high_quality,
        })
    
    return sorted(groups, key=lambda g: len(g["stories"]), reverse=True)


@stories_bp.route("/read-stories", methods=["POST"])
def read_stories():
    """Extract full article content from URLs."""
    try:
        data = request.get_json() or {}
        headlines = data.get("headlines", [])
        collate = data.get("collate", True)
        similarity_threshold = data.get("similarityThreshold", 0.2)
        
        if not headlines:
            return jsonify({"error": "Headlines are required"}), 400
        
        logger.info(f"Processing {len(headlines)} headlines, collate: {collate}")
        
        # Process in batches
        async def process_batch():
            results = []
            concurrency_limit = 3
            
            for i in range(0, len(headlines), concurrency_limit):
                batch = headlines[i:i + concurrency_limit]
                batch_results = await asyncio.gather(*[
                    extract_article_content(
                        h.get("url", ""),
                        h.get("title", ""),
                        h.get("id", ""),
                        h.get("description", ""),
                        h.get("source", {}).get("name", "") if isinstance(h.get("source"), dict) else h.get("source", ""),
                        h.get("publishedAt") or h.get("pubDate", ""),
                    )
                    for h in batch
                ])
                results.extend(batch_results)
            
            return results
        
        results = asyncio.run(process_batch())
        
        successful = [r for r in results if r.get("success")]
        success_count = len(successful)
        failed_count = len(results) - success_count
        
        logger.info(f"Completed: {success_count} success, {failed_count} failed")
        
        # Collate if enabled
        collated_groups = []
        if collate and successful:
            collated_groups = collate_stories(successful, similarity_threshold)
            logger.info(f"Collated into {len(collated_groups)} groups")
        
        # Persist successful extractions to PostgreSQL as draft articles
        persisted_count = 0
        if successful:
            try:
                author = User.query.filter_by(role=UserRole.ADMIN).first()
                author_id = author.id if author else "00000000-0000-0000-0000-000000000000"
                
                for s in successful:
                    slug = generate_slug(s.get("title", ""))
                    existing = Article.query.filter_by(slug=slug).first()
                    if existing:
                        continue
                    
                    article = Article(
                        title=s.get("title", ""),
                        slug=slug,
                        excerpt=(s.get("content", "") or "")[:500],
                        body=s.get("content", ""),
                        category=s.get("source", "") or "",
                        tags=s.get("keywords", []),
                        author_id=author_id,
                        status=ArticleStatus.DRAFT,
                        source_headlines=[s.get("title", "")],
                        source_urls=[s.get("url", "")],
                        topic=s.get("source", ""),
                        keywords=s.get("keywords", []),
                        sources_used=[s.get("source", "")],
                        word_count=s.get("wordCount", 0),
                        reading_time=s.get("readingTime", 1),
                        read_count=0,
                    )
                    db.session.add(article)
                    persisted_count += 1
                
                db.session.commit()
                logger.info(f"Persisted {persisted_count} stories to PostgreSQL")
            except Exception as e:
                db.session.rollback()
                logger.error(f"Failed to persist stories: {e}")
        
        return jsonify({
            "stories": results,
            "successCount": success_count,
            "failedCount": failed_count,
            "persistedCount": persisted_count,
            "collatedGroups": collated_groups,
            "collationEnabled": collate,
        })
        
    except Exception as e:
        logger.error(f"Read stories error: {e}")
        return jsonify({"error": "Failed to read stories", "message": str(e)}), 500