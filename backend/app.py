from flask import Flask, request, jsonify, g
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import logging
import os

from config import settings
from routes.news import news_bp
from routes.stories import stories_bp
from routes.ai import ai_bp
from routes.auth import auth_bp
from routes.admin import admin_bp
from routes.images import images_bp
from utils.cache import init_cache, get_cache, close_cache
from utils.rate_limit import init_limiter
from database import init_db


def create_app() -> Flask:
    app = Flask(__name__)

    # Verify JWT secret is configured before the app can sign any tokens.
    if not settings.JWT_SECRET or settings.JWT_SECRET == "dev-secret-change-in-production":
        raise RuntimeError(
            "JWT_SECRET is not configured. Set a strong random value in backend/.env "
            "before starting the server. Refusing to start with an insecure default."
        )

    app.config["JWT_SECRET"] = settings.JWT_SECRET
    app.config["JWT_ALGORITHM"] = settings.JWT_ALGORITHM
    app.config["JWT_EXPIRY_HOURS"] = settings.JWT_EXPIRY_HOURS
    app.config["RATE_LIMIT_DEFAULT"] = settings.RATE_LIMIT_DEFAULT
    app.config["REDIS_URL"] = settings.REDIS_URL

    # News source API keys. routes/news.py reads these via current_app.config;
    # without this block every keyed source silently returns zero headlines
    # because its fetcher sees None and bails.
    app.config["NEWSAPI_KEY"] = settings.NEWSAPI_KEY
    app.config["GUARDIAN_API_KEY"] = settings.GUARDIAN_API_KEY
    app.config["MEDIASTACK_API_KEY"] = settings.MEDIASTACK_API_KEY
    app.config["NYTIMES_API_KEY"] = settings.NYTIMES_API_KEY
    app.config["CACHE_TTL_SECONDS"] = settings.CACHE_TTL_SECONDS

    # Configure logging
    logging.basicConfig(
        level=logging.DEBUG if settings.DEBUG else logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # CORS — bearer-token auth: no cookies, so credentials mode is off.
    CORS(
        app,
        origins=settings.cors_origins_list,
        supports_credentials=False,
        allow_headers=["Content-Type", "Authorization"],
        expose_headers=["Content-Length"],
        methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    )
    
    # Rate limiter
    limiter = init_limiter(app)
    app.limiter = limiter
    
    # Cache
    init_cache(app)
    
    # Initialize database
    init_db(app)
    
    # Register blueprints
    app.register_blueprint(news_bp, url_prefix="/api")
    app.register_blueprint(stories_bp, url_prefix="/api")
    app.register_blueprint(ai_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api")
    app.register_blueprint(admin_bp, url_prefix="/api")
    app.register_blueprint(images_bp, url_prefix="")
    
    # Health check
    @app.route("/health")
    def health():
        return jsonify({"status": "healthy", "service": "resonance-backend"})
    
    # Root
    @app.route("/")
    def root():
        return jsonify({
            "service": "Resonance News API",
            "version": "1.0.0",
            "endpoints": {
                "news": "/api/fetch-news",
                "stories": "/api/read-stories",
                "ai": "/api/ai-generate",
                "auth": "/api/auth/*",
                "admin": "/api/admin/*",
            }
        })
    
    # Error handlers
    @app.errorhandler(429)
    def ratelimit_handler(e):
        return jsonify({"error": "Rate limit exceeded", "message": str(e)}), 429
    
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Not found"}), 404
    
    @app.errorhandler(500)
    def internal_error(e):
        logging.error(f"Internal error: {e}")
        return jsonify({"error": "Internal server error"}), 500
    
    @app.teardown_appcontext
    def teardown_cache(exception):
        close_cache()
    
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host=settings.HOST, port=settings.PORT, debug=settings.DEBUG)