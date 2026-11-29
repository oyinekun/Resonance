"""Database configuration and models for PostgreSQL."""
from datetime import datetime, timezone
from typing import Optional, List
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import String, Text, DateTime, Integer, ForeignKey, Enum, JSON, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship, DeclarativeBase
from sqlalchemy.dialects.postgresql import UUID
import uuid
import enum

from config import settings


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)


class ArticleStatus(str, enum.Enum):
    DRAFT = "draft"
    PUBLISHED = "published"


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.VIEWER, nullable=False)
    avatar_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    articles: Mapped[List["Article"]] = relationship("Article", back_populates="author")

    def to_dict(self):
        return {
            "id": self.id,
            "email": self.email,
            "name": self.name,
            "role": self.role.value if self.role else None,
            "avatar_url": self.avatar_url,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Article(db.Model):
    __tablename__ = "articles"

    id: Mapped[str] = mapped_column(String(50), primary_key=True, default=lambda: f"article-{datetime.now(timezone.utc).timestamp()}")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    slug: Mapped[Optional[str]] = mapped_column(String(200), unique=True, nullable=True, index=True)
    excerpt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    tags: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    status: Mapped[ArticleStatus] = mapped_column(Enum(ArticleStatus), default=ArticleStatus.DRAFT, nullable=False, index=True)
    is_lead_story: Mapped[bool] = mapped_column(Boolean, default=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, default=False)
    is_breaking_news: Mapped[bool] = mapped_column(Boolean, default=False)

    # True once a human editor writes/rewrites the body. The news ingest
    # upsert uses this to backfill bodies without clobbering editorial work.
    body_is_edited: Mapped[bool] = mapped_column(Boolean, default=False)

    # Media
    main_image_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    main_image_asset_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Author
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False, index=True)

    # Source tracking
    source_headlines: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    source_urls: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    collated_group_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    topic: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    keywords: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    sources_used: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)

    # AI generation metadata
    model: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    tokens_used: Mapped[int] = mapped_column(Integer, default=0)
    generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Metrics
    word_count: Mapped[int] = mapped_column(Integer, default=0)
    reading_time: Mapped[int] = mapped_column(Integer, default=1)
    read_count: Mapped[int] = mapped_column(Integer, default=0)

    # Timestamps
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    author: Mapped["User"] = relationship("User", back_populates="articles")
    article_categories: Mapped[List["ArticleCategory"]] = relationship(
        "ArticleCategory", back_populates="article", cascade="all, delete-orphan"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "slug": self.slug,
            "excerpt": self.excerpt,
            "body": self.body,
            "category": self.category,
            "tags": self.tags or [],
            "status": self.status.value if self.status else None,
            "is_lead_story": self.is_lead_story,
            "is_featured": self.is_featured,
            "is_breaking_news": self.is_breaking_news,
            "body_is_edited": self.body_is_edited,
            "main_image_url": self.main_image_url,
            "main_image_asset_id": self.main_image_asset_id,
            "author_id": self.author_id,
            "author": self.author.to_dict() if self.author else None,
            "source_headlines": self.source_headlines or [],
            "source_urls": self.source_urls or [],
            "collated_group_id": self.collated_group_id,
            "topic": self.topic,
            "keywords": self.keywords or [],
            "sources_used": self.sources_used or [],
            "word_count": self.word_count,
            "reading_time": self.reading_time,
            "read_count": self.read_count,
            "model": self.model,
            "tokens_used": self.tokens_used,
            "generated_at": self.generated_at.isoformat() if self.generated_at else None,
            "published_at": self.published_at.isoformat() if self.published_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class Category(db.Model):
    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    accent_color: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    icon: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    # Relationships
    article_categories: Mapped[List["ArticleCategory"]] = relationship(
        "ArticleCategory", back_populates="category"
    )

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "color": self.color,
            "accent_color": self.accent_color,
            "icon": self.icon,
            "order": self.order,
            "is_active": self.is_active,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ImageAsset(db.Model):
    __tablename__ = "image_assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    uploader: Mapped["User"] = relationship("User")

    def to_dict(self):
        return {
            "id": self.id,
            "filename": self.filename,
            "original_filename": self.original_filename,
            "url": self.url,
            "size": self.size,
            "mime_type": self.mime_type,
            "width": self.width,
            "height": self.height,
            "uploaded_by": self.uploaded_by,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ArticleCategory(db.Model):
    __tablename__ = "article_categories"

    article_id: Mapped[str] = mapped_column(String(50), ForeignKey("articles.id"), primary_key=True)
    category_id: Mapped[str] = mapped_column(String(36), ForeignKey("categories.id"), primary_key=True)

    # Relationships
    article: Mapped["Article"] = relationship("Article", back_populates="article_categories")
    category: Mapped["Category"] = relationship("Category", back_populates="article_categories")


def init_db(app):
    """Initialize database with Flask app."""
    app.config["SQLALCHEMY_DATABASE_URI"] = settings.DATABASE_URL or "postgresql://postgres:postgres@localhost:5432/resonance"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "pool_size": settings.DATABASE_POOL_SIZE,
        "max_overflow": settings.DATABASE_MAX_OVERFLOW,
        "pool_pre_ping": True,
    }

    db.init_app(app)

    with app.app_context():
        db.create_all()

        # Create default categories if they don't exist
        default_categories = [
            {"name": "UK", "slug": "uk", "description": "Latest news from across the United Kingdom", "color": "from-blue-900 to-blue-700", "accent_color": "bg-blue-900", "order": 1},
            {"name": "World", "slug": "world", "description": "International news and global perspectives", "color": "from-green-800 to-green-600", "accent_color": "bg-green-800", "order": 2},
            {"name": "Comment", "slug": "comment", "description": "Opinion pieces and editorial commentary", "color": "from-gray-700 to-gray-500", "accent_color": "bg-gray-700", "order": 3},
            {"name": "Life & Style", "slug": "life-style", "description": "Culture, fashion, food, and lifestyle trends", "color": "from-pink-600 to-pink-400", "accent_color": "bg-pink-600", "order": 4},
            {"name": "Business & Money", "slug": "business-money", "description": "Financial news, markets, and economic analysis", "color": "from-orange-700 to-orange-500", "accent_color": "bg-orange-700", "order": 5},
            {"name": "Sport", "slug": "sport", "description": "Sports news, scores, and athlete profiles", "color": "from-red-700 to-red-500", "accent_color": "bg-red-700", "order": 6},
            {"name": "Culture", "slug": "culture", "description": "Arts, entertainment, books, and cultural commentary", "color": "from-purple-700 to-purple-500", "accent_color": "bg-purple-700", "order": 7},
            {"name": "Travel", "slug": "travel", "description": "Destinations, travel guides, and adventure stories", "color": "from-teal-700 to-teal-500", "accent_color": "bg-teal-700", "order": 8},
            {"name": "Videos", "slug": "videos", "description": "Video reports and multimedia journalism", "icon": "📹", "color": "from-red-600 to-pink-600", "accent_color": "bg-red-600", "order": 9},
            {"name": "Podcasts", "slug": "podcasts", "description": "Audio stories and in-depth conversations", "icon": "🎧", "color": "from-indigo-700 to-indigo-500", "accent_color": "bg-indigo-700", "order": 10},
            {"name": "Music", "slug": "music", "description": "Music news, reviews, and artist features", "icon": "🎵", "color": "from-violet-700 to-violet-500", "accent_color": "bg-violet-700", "order": 11},
            {"name": "News & Politics", "slug": "news-politics", "description": "Political coverage and current affairs", "color": "from-slate-800 to-slate-600", "accent_color": "bg-slate-800", "order": 12},
            {"name": "Film & Television", "slug": "film-television", "description": "Reviews, interviews, and entertainment news", "color": "from-amber-700 to-amber-500", "accent_color": "bg-amber-700", "order": 13},
            {"name": "Sports", "slug": "sports", "description": "Comprehensive sports coverage", "color": "from-emerald-700 to-emerald-500", "accent_color": "bg-emerald-700", "order": 14},
            {"name": "Puzzles", "slug": "puzzles", "description": "Brain teasers, crosswords, and games", "color": "from-cyan-700 to-cyan-500", "accent_color": "bg-cyan-700", "order": 15},
            {"name": "Magazines", "slug": "magazines", "description": "Magazine-style features and long-form journalism", "color": "from-rose-700 to-rose-500", "accent_color": "bg-rose-700", "order": 16},
            {"name": "Trending", "slug": "trending", "description": "Most popular and trending stories", "color": "from-yellow-600 to-orange-600", "accent_color": "bg-yellow-600", "order": 17},
        ]

        for cat_data in default_categories:
            existing = Category.query.filter_by(slug=cat_data["slug"]).first()
            if not existing:
                category = Category(**cat_data)
                db.session.add(category)

        # Create default admin user if none exists
        if not User.query.filter_by(email="admin@resonance.news").first():
            import bcrypt
            admin = User(
                email="admin@resonance.news",
                password_hash=bcrypt.hashpw(b"admin123", bcrypt.gensalt()).decode(),
                name="Admin User",
                role=UserRole.ADMIN
            )
            db.session.add(admin)

        if not User.query.filter_by(email="editor@resonance.news").first():
            import bcrypt
            editor = User(
                email="editor@resonance.news",
                password_hash=bcrypt.hashpw(b"editor123", bcrypt.gensalt()).decode(),
                name="Editor User",
                role=UserRole.EDITOR
            )
            db.session.add(editor)

        db.session.commit()

    return db


def get_db():
    """Get database instance."""
    return db
