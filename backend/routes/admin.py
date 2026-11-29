from flask import Blueprint, request, jsonify, current_app
import logging
import re
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional
from routes.auth import require_auth, require_role
from routes.news import FULL_STORY_MIN_CHARS, TEASER_MIN_CHARS
from database import db, Article, ArticleStatus, Category, ArticleCategory, User, UserRole

admin_bp = Blueprint("admin", __name__)
logger = logging.getLogger(__name__)


def generate_slug(title: str) -> str:
    """Generate a URL-safe slug from a title."""
    slug = title.lower().strip()
    slug = re.sub(r'[^a-z0-9\s-]', '', slug)
    slug = re.sub(r'[\s-]+', '-', slug)
    return slug.strip('-') or 'article'


def transform_article_for_frontend(article):
    """Transform backend article to frontend schema."""
    if not article:
        return None
    
    return {
        "id": article.id,
        "title": article.title,
        "slug": {"current": article.slug or article.id},
        "publishedAt": article.published_at.isoformat() if article.published_at else (article.created_at.isoformat() if article.created_at else None),
        "mainImage": article.main_image_url and {"asset": {"_ref": f"image-{article.id}"}} or None,
        "excerpt": article.excerpt or "",
        "isLeadStory": article.is_lead_story or False,
        "isFeatured": article.is_featured or False,
        "isBreakingNews": article.is_breaking_news or False,
        "readCount": article.read_count or 0,
        "mediaType": "standard",
        "author": {"name": article.author.name} if article.author else {"name": "Staff Writer"},
        "categories": [{"title": article.category}] if article.category else [],
        "isLatestUpdate": False,
        "body": article.body,
        "excerpt": article.excerpt or "",
        "category": article.category,
        "tags": article.tags or [],
        "status": article.status.value if article.status else "published",
        "readingTime": article.reading_time,
        "wordCount": article.word_count,
    }


@admin_bp.route("/admin/setup", methods=["POST"])
@require_role("admin")
def admin_setup():
    """Admin setup - create initial admin user or configure system."""
    try:
        data = request.get_json() or {}
        action = data.get("action", "")
        
        if action == "create_admin":
            email = data.get("email", "").strip().lower()
            password = data.get("password", "")
            name = data.get("name", "Admin")
            
            if not email or not password:
                return jsonify({"error": "Email and password required"}), 400
            
            # Check if user already exists
            existing = User.query.filter_by(email=email).first()
            if existing:
                return jsonify({"error": "User already exists"}), 400
            
            import bcrypt
            user = User(
                email=email,
                password_hash=bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode(),
                name=name,
                role=UserRole.ADMIN
            )
            db.session.add(user)
            db.session.commit()
            
            return jsonify({
                "success": True,
                "message": "Admin user created",
                "user": {"email": email, "name": name, "role": "admin"},
            })
        
        elif action == "health_check":
            return jsonify({
                "status": "healthy",
                "services": {
                    "database": "connected",
                    "redis": "connected" if current_app.config.get("REDIS_URL") else "not configured",
                    "nim": "configured" if current_app.config.get("NVIDIA_NIM_API_KEY") else "not configured",
                },
            })
        
        return jsonify({"error": "Unknown action"}), 400
        
    except Exception as e:
        logger.error(f"Admin setup error: {e}")
        db.session.rollback()
        return jsonify({"error": "Setup failed", "message": str(e)}), 500


@admin_bp.route("/admin/articles", methods=["GET"])
@require_role("admin", "editor")
def list_articles():
    """List all articles (drafts and published)."""
    try:
        status = request.args.get("status", "all")  # all, draft, published
        page = int(request.args.get("page", 1))
        limit = int(request.args.get("limit", 20))
        
        query = Article.query
        
        if status != "all":
            query = query.filter(Article.status == ArticleStatus(status))
        
        # Sort by updated date
        query = query.order_by(Article.updated_at.desc())
        
        # Pagination
        paginated = query.paginate(page=page, per_page=limit, error_out=False)
        
        return jsonify({
            "articles": [article.to_dict() for article in paginated.items],
            "total": paginated.total,
            "page": page,
            "limit": limit,
            "totalPages": paginated.pages,
        })
        
    except Exception as e:
        logger.error(f"List articles error: {e}")
        return jsonify({"error": "Failed to list articles", "message": str(e)}), 500


@admin_bp.route("/admin/articles/<article_id>", methods=["GET"])
@require_role("admin", "editor")
def get_article(article_id: str):
    """Get article by ID."""
    try:
        article = Article.query.get_or_404(article_id)
        return jsonify({"article": article.to_dict()})
        
    except Exception as e:
        logger.error(f"Get article error: {e}")
        return jsonify({"error": "Failed to get article", "message": str(e)}), 500


@admin_bp.route("/admin/articles", methods=["POST"])
@require_role("admin", "editor")
def create_article():
    """Create new article."""
    try:
        data = request.get_json() or {}
        
        # Handle tags: accept both comma-separated string and array
        tags = data.get("tags", [])
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        elif not isinstance(tags, list):
            tags = []
        
        # Generate slug from title if not provided
        slug = data.get("slug")
        if not slug:
            slug = generate_slug(data.get("title", ""))
        
        article = Article(
            title=data.get("title", ""),
            slug=slug,
            excerpt=data.get("excerpt", ""),
            body=data.get("body", ""),
            author_id=request.current_user.get("user_id", "unknown"),
            status=ArticleStatus(data.get("status", "draft")),  # draft, published
            is_lead_story=bool(data.get("isLeadStory", data.get("is_lead_story", False))),
            is_featured=bool(data.get("isFeatured", data.get("is_featured", False))),
            is_breaking_news=bool(data.get("isBreakingNews", data.get("is_breaking_news", False))),
            # An article built through this route was written by a human editor,
            # so the news ingest upsert must not overwrite its body.
            body_is_edited=True,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            published_at=None,
            source_headlines=data.get("sourceHeadlines", []),
            source_urls=data.get("sourceUrls", []),
            word_count=len(data.get("body", "").split()),
            reading_time=max(1, len(data.get("body", "").split()) // 200),
        )
        
        if article.status == ArticleStatus.PUBLISHED:
            article.published_at = datetime.now(timezone.utc)
        
        db.session.add(article)
        db.session.commit()
        
        logger.info(f"Created article: {article.id} ({article.status})")
        
        return jsonify({"article": article.to_dict()}), 201
        
    except Exception as e:
        logger.error(f"Create article error: {e}")
        db.session.rollback()
        return jsonify({"error": "Failed to create article", "message": str(e)}), 500


@admin_bp.route("/admin/articles/<article_id>", methods=["PUT"])
@require_role("admin", "editor")
def update_article(article_id: str):
    """Update article."""
    try:
        data = request.get_json() or {}

        article = Article.query.get_or_404(article_id)

        # Snapshot the old status before the field loop below replaces it with
        # a raw string; the transition check further down needs the enum.
        old_status = article.status

        # Update fields
        updatable = ["title", "excerpt", "body", "category", "tags", "status"]
        for field in updatable:
            if field in data:
                if field == "tags":
                    tags = data[field]
                    if isinstance(tags, str):
                        article.tags = [t.strip() for t in tags.split(",") if t.strip()]
                    elif isinstance(tags, list):
                        article.tags = tags
                    else:
                        article.tags = []
                else:
                    setattr(article, field, data[field])

        # A body written through this endpoint is editorial work — the news
        # ingest upsert must not overwrite it with a wire fuller-text.
        if data.get("body") is not None:
            article.body_is_edited = True
        
        article.updated_at = datetime.now(timezone.utc)
        article.word_count = len(article.body.split()) if article.body else 0
        article.reading_time = max(1, article.word_count // 200)
        
        # Handle status change
        new_status = data.get("status")
        if new_status:
            target = ArticleStatus(new_status)
            if target != old_status:
                article.status = target
                if target == ArticleStatus.PUBLISHED and old_status == ArticleStatus.DRAFT:
                    article.published_at = datetime.now(timezone.utc)
                elif target == ArticleStatus.DRAFT and old_status == ArticleStatus.PUBLISHED:
                    article.published_at = None
        
        # Update slug if title changed
        if "title" in data:
            article.slug = generate_slug(data["title"])
        
        db.session.commit()
        
        logger.info(f"Updated article: {article_id}")
        
        return jsonify({"article": article.to_dict()})
        
    except Exception as e:
        logger.error(f"Update article error: {e}")
        db.session.rollback()
        return jsonify({"error": "Failed to update article", "message": str(e)}), 500


@admin_bp.route("/admin/articles/<article_id>", methods=["DELETE"])
@require_role("admin")
def delete_article(article_id: str):
    """Delete article."""
    try:
        article = Article.query.get_or_404(article_id)
        db.session.delete(article)
        db.session.commit()
        
        logger.info(f"Deleted article: {article_id}")
        
        return jsonify({"success": True, "message": "Article deleted"})
        
    except Exception as e:
        logger.error(f"Delete article error: {e}")
        db.session.rollback()
        return jsonify({"error": "Failed to delete article", "message": str(e)}), 500


@admin_bp.route("/admin/publish-story", methods=["POST"])
@require_role("admin", "editor")
def publish_story():
    """Publish a generated story."""
    try:
        data = request.get_json() or {}
        
        story_data = data.get("story", {})
        if not story_data:
            return jsonify({"error": "Story data required"}), 400

        # Generate slug from title if not provided
        slug = story_data.get("slug")
        if not slug:
            slug = generate_slug(story_data.get("title", ""))

        body = story_data.get("body", "")
        story_fields = {
            "title": story_data.get("title", ""),
            "slug": slug,
            "excerpt": story_data.get("excerpt", ""),
            "body": body,
            "category": story_data.get("category", ""),
            "tags": story_data.get("tags", []),
            "author_id": request.current_user.get("user_id", "unknown"),
            "source_headlines": story_data.get("sourceHeadlines", []),
            "source_urls": story_data.get("sourceUrls", []),
            "collated_group_id": story_data.get("collatedGroupId"),
            "topic": story_data.get("topic"),
            "keywords": story_data.get("keywords", []),
            "sources_used": story_data.get("sourcesUsed", []),
            "word_count": story_data.get("wordCount", len(body.split())),
            "reading_time": story_data.get("readingTime", max(1, len(body.split()) // 200)),
            "model": story_data.get("model", "unknown"),
            "tokens_used": story_data.get("tokensUsed", 0),
            "generated_at": story_data.get("generatedAt"),
            "is_lead_story": story_data.get("isLeadStory", False),
            "is_featured": story_data.get("isFeatured", False),
            "is_breaking_news": story_data.get("isBreakingNews", False),
            "main_image_url": story_data.get("mainImageUrl"),
            "main_image_asset_id": story_data.get("mainImageAssetId"),
        }

        # Re-publishing the same story must not trip the unique slug index.
        # Update the existing row instead of inserting a duplicate.
        existing = Article.query.filter_by(slug=slug).first()
        if existing:
            for field, value in story_fields.items():
                setattr(existing, field, value)
            existing.status = ArticleStatus.PUBLISHED
            existing.published_at = datetime.now(timezone.utc)
            existing.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            logger.info(f"Updated existing story on re-publish: {existing.id}")
            return jsonify({"article": existing.to_dict()}), 200

        article = Article(
            **story_fields,
            status=ArticleStatus.PUBLISHED,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
            published_at=datetime.now(timezone.utc),
        )

        db.session.add(article)
        db.session.commit()
        
        logger.info(f"Published story: {article.id}")
        
        return jsonify({"article": article.to_dict()}), 201
        
    except Exception as e:
        logger.error(f"Publish story error: {e}")
        db.session.rollback()
        return jsonify({"error": "Failed to publish story", "message": str(e)}), 500


def transform_article_for_frontend(article):
    """Transform backend article to frontend schema."""
    if not article:
        return None
    
    return {
        "id": article.id,
        "title": article.title,
        "slug": {"current": article.slug or article.id},
        "publishedAt": article.published_at.isoformat() if article.published_at else (article.created_at.isoformat() if article.created_at else None),
        "mainImage": article.main_image_url and {"asset": {"_ref": f"image-{article.id}"}} or None,
        "excerpt": article.excerpt or "",
        "isLeadStory": article.is_lead_story or False,
        "isFeatured": article.is_featured or False,
        "isBreakingNews": article.is_breaking_news or False,
        "readCount": article.read_count or 0,
        "mediaType": "standard",
        "author": {"name": article.author.name} if article.author else {"name": "Staff Writer"},
        "categories": [
            {"title": ac.category.name, "slug": {"current": ac.category.slug}}
            for ac in (article.article_categories or [])
        ],
        "isLatestUpdate": False,
        "body": article.body,
        "excerpt": article.excerpt or "",
        "category": article.category or (article.article_categories[0].category.name if article.article_categories else ""),
        "category_slug": article.article_categories[0].category.slug if article.article_categories else "",
        "tags": article.tags or [],
        "status": article.status.value if article.status else "published",
        "readingTime": article.reading_time,
        "wordCount": article.word_count,
    }


@admin_bp.route("/public/articles", methods=["GET"])
def get_published_articles():
    """Get published articles for frontend (public API)."""
    try:
        page = int(request.args.get("page", 1))
        limit = int(request.args.get("limit", 20))
        category = request.args.get("category", "")
        category_slug = request.args.get("category_slug", "")
        
        # Only return published articles
        query = Article.query.filter(Article.status == ArticleStatus.PUBLISHED)
        
        # Filter by category slug via join table
        if category_slug:
            query = query.join(ArticleCategory).join(Category).filter(
                Category.slug == category_slug
            )
        elif category:
            query = query.filter(Article.category.ilike(category))
        
        # Sort by published date (newest first)
        query = query.order_by(Article.published_at.desc())
        
        # Pagination
        paginated = query.paginate(page=page, per_page=limit, error_out=False)
        
        return jsonify({
            "articles": [transform_article_for_frontend(article) for article in paginated.items],
            "total": paginated.total,
            "page": page,
            "limit": limit,
            "totalPages": paginated.pages,
        })
        
    except Exception as e:
        logger.error(f"Get published articles error: {e}")
        return jsonify({"error": "Failed to get articles", "message": str(e)}), 500


@admin_bp.route("/public/articles/<article_id>", methods=["GET"])
def get_published_article(article_id: str):
    """Get single published article by ID (public API)."""
    try:
        article = Article.query.filter_by(id=article_id, status=ArticleStatus.PUBLISHED).first()
        
        if not article:
            return jsonify({"error": "Article not found"}), 404
        
        return jsonify({"article": transform_article_for_frontend(article)})
        
    except Exception as e:
        logger.error(f"Get published article error: {e}")
        return jsonify({"error": "Failed to get article", "message": str(e)}), 500


@admin_bp.route("/public/categories", methods=["GET"])
def get_categories():
    """Get all categories from published articles."""
    try:
        categories = Category.query.filter_by(is_active=True).order_by(Category.order).all()
        return jsonify({"categories": [cat.to_dict() for cat in categories]})
        
    except Exception as e:
        logger.error(f"Get categories error: {e}")
        return jsonify({"error": "Failed to get categories", "message": str(e)}), 500


@admin_bp.route("/admin/stats", methods=["GET"])
@require_role("admin")
def admin_stats():
    """Get admin statistics."""
    try:
        return jsonify({
            "articles": {
                "drafts": Article.query.filter_by(status=ArticleStatus.DRAFT).count(),
                "published": Article.query.filter_by(status=ArticleStatus.PUBLISHED).count(),
                "total": Article.query.count(),
            },
            "users": {
                "total": User.query.count(),
                "admins": User.query.filter_by(role=UserRole.ADMIN).count(),
                "editors": User.query.filter_by(role=UserRole.EDITOR).count(),
            },
            "system": {
                "uptime": "running",
                "version": "1.0.0",
            },
        })
        
    except Exception as e:
        logger.error(f"Admin stats error: {e}")
        return jsonify({"error": "Failed to get stats", "message": str(e)}), 500


@admin_bp.route("/admin/pipeline", methods=["GET"])
@require_role("admin", "editor")
def get_pipeline():
    """Get stories in the pipeline (drafts with generation metadata)."""
    try:
        page = int(request.args.get("page", 1))
        limit = int(request.args.get("limit", 20))
        status_filter = request.args.get("status", "all")
        
        query = Article.query
        
        # Filter by status if specified
        if status_filter != "all":
            query = query.filter(Article.status == ArticleStatus(status_filter))
        
        # Sort by updated date (newest first)
        query = query.order_by(Article.updated_at.desc())
        
        # Pagination
        paginated = query.paginate(page=page, per_page=limit, error_out=False)
        
        return jsonify({
            "stories": [article.to_dict() for article in paginated.items],
            "total": paginated.total,
            "page": page,
            "limit": limit,
            "totalPages": paginated.pages,
        })
        
    except Exception as e:
        logger.error(f"Get pipeline error: {e}")
        return jsonify({"error": "Failed to get pipeline", "message": str(e)}), 500


@admin_bp.route("/admin/collated-groups", methods=["GET"])
@require_role("admin", "editor")
def get_collated_groups():
    """Get collated groups of related articles."""
    try:
        # Get articles that have collated_group_id
        query = Article.query.filter(Article.collated_group_id.isnot(None))
        query = query.order_by(Article.updated_at.desc())
        
        groups = {}
        for article in query.all():
            group_id = article.collated_group_id
            if group_id not in groups:
                groups[group_id] = {
                    "group_id": group_id,
                    "topic": article.topic,
                    "keywords": article.keywords or [],
                    "sources_used": article.sources_used or [],
                    "source_count": len(article.source_urls or []),
                    "articles": [],
                    "created_at": article.created_at.isoformat() if article.created_at else None,
                    "updated_at": article.updated_at.isoformat() if article.updated_at else None,
                }
            groups[group_id]["articles"].append(article.to_dict())
        
        # Convert to list and sort by updated date
        group_list = list(groups.values())
        group_list.sort(key=lambda g: g["updated_at"] or "", reverse=True)
        
        return jsonify({
            "groups": group_list,
            "total": len(group_list),
        })
        
    except Exception as e:
        logger.error(f"Get collated groups error: {e}")
        return jsonify({"error": "Failed to get collated groups", "message": str(e)}), 500


@admin_bp.route("/admin/stories/grouped", methods=["GET"])
@require_role("admin", "editor")
def get_stories_grouped():
    """Group stories by content depth for the editorial queue.

    Splits ingested stories into `full` (real article body present) and
    `teaser` (only a headline/summary). Each story carries `aiReady` plus a
    `reason` explaining the verdict, so an editor can see at a glance which
    stories are safe to send to the AI generator for factual expansion and
    which still need a body fetch first.
    """
    try:
        from sqlalchemy import func

        query = Article.query.filter(Article.source_urls.isnot(None))
        query = query.filter(Article.status == ArticleStatus.PUBLISHED)
        articles = query.order_by(Article.published_at.desc(), Article.updated_at.desc()).all()

        def depth_of(article: Article) -> int:
            return len((article.body or "").strip())

        def bucket_of(article: Article) -> str:
            return "full" if depth_of(article) >= FULL_STORY_MIN_CHARS else "teaser"

        def summarize(article: Article) -> dict:
            body_len = depth_of(article)
            bucket = bucket_of(article)
            sources = article.sources_used or []
            primary = sources[0] if sources else (article.topic or "unknown")

            # aiReady is True only when there is enough real text for the model
            # to work from. Editors should not send a 80-char stub to the AI —
            # it would produce a story with no factual grounding.
            if body_len >= FULL_STORY_MIN_CHARS:
                ai_ready, reason = True, "full-body"
            elif body_len >= TEASER_MIN_CHARS:
                ai_ready, reason = False, "teaser-only: fetch full body before generating"
            else:
                ai_ready, reason = False, "no body: headline only"

            return {
                "id": article.id,
                "title": article.title,
                "slug": article.slug,
                "excerpt": article.excerpt or "",
                "bodyLength": body_len,
                "wordCount": article.word_count or 0,
                "bucket": bucket,
                "aiReady": ai_ready,
                "reason": reason,
                "source": primary,
                "sourcesUsed": sources,
                "sourceUrls": article.source_urls or [],
                "topic": article.topic,
                "category": article.category,
                "isEdited": article.body_is_edited,
                "publishedAt": article.published_at.isoformat() if article.published_at else None,
            }

        stories = [summarize(a) for a in articles]
        full = [s for s in stories if s["bucket"] == "full"]
        teaser = [s for s in stories if s["bucket"] == "teaser"]
        ai_ready = [s for s in stories if s["aiReady"]]

        return jsonify({
            "groups": {
                "full": full,
                "teaser": teaser,
            },
            "counts": {
                "total": len(stories),
                "full": len(full),
                "teaser": len(teaser),
                "aiReady": len(ai_ready),
                "edited": len([s for s in stories if s["isEdited"]]),
            },
            "thresholds": {
                "fullStoryMinChars": FULL_STORY_MIN_CHARS,
                "teaserMinChars": TEASER_MIN_CHARS,
            },
        })

    except Exception as e:
        logger.error(f"Get grouped stories error: {e}")
        return jsonify({"error": "Failed to get grouped stories", "message": str(e)}), 500


@admin_bp.route("/admin/stories/by-source", methods=["GET"])
@require_role("admin", "editor")
def get_stories_by_source():
    """Get stories grouped by source URL."""
    try:
        query = Article.query.filter(Article.source_urls.isnot(None))
        query = query.order_by(Article.updated_at.desc())
        
        articles = query.all()
        
        # Group by source URL
        sources = {}
        for article in articles:
            for url in (article.source_urls or []):
                if url not in sources:
                    sources[url] = {
                        "url": url,
                        "articles": [],
                        "article_count": 0,
                    }
                sources[url]["articles"].append(article.to_dict())
                sources[url]["article_count"] += 1
        
        # Sort by article count
        source_list = sorted(sources.values(), key=lambda s: s["article_count"], reverse=True)
        
        return jsonify({
            "sources": source_list,
            "total": len(source_list),
        })
        
    except Exception as e:
        logger.error(f"Get stories by source error: {e}")
        return jsonify({"error": "Failed to get stories by source", "message": str(e)}), 500