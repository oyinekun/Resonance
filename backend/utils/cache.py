import json
import logging
from typing import Optional, Any
from flask import current_app, g

logger = logging.getLogger(__name__)


_redis_client = None
_memory_cache = {}


def init_cache(app):
    """Initialize Redis cache if available."""
    global _redis_client
    try:
        import redis
        if current_app.config.get("REDIS_URL"):
            _redis_client = redis.from_url(
                current_app.config["REDIS_URL"],
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
            )
            _redis_client.ping()
            logger.info("Redis cache connected")
        else:
            logger.info("Redis URL not configured, using in-memory cache")
    except Exception as e:
        logger.warning(f"Redis not available, using in-memory cache: {e}")
        _redis_client = None


def get_cache() -> Any:
    """Get cache client (Redis or in-memory)."""
    if _redis_client:
        return _redis_client
    return _memory_cache


def close_cache():
    """Close cache connections."""
    global _redis_client
    if _redis_client:
        try:
            _redis_client.close()
        except Exception:
            pass


def cache_get(key: str) -> Optional[Any]:
    """Get value from cache."""
    cache = get_cache()
    try:
        if _redis_client:
            value = cache.get(key)
            if value:
                return json.loads(value)
        else:
            return cache.get(key)
    except Exception as e:
        logger.error(f"Cache get error: {e}")
    return None


def cache_set(key: str, value: Any, ttl: int = 180) -> bool:
    """Set value in cache with TTL."""
    cache = get_cache()
    try:
        if _redis_client:
            return cache.setex(key, ttl, json.dumps(value))
        else:
            cache[key] = value
            return True
    except Exception as e:
        logger.error(f"Cache set error: {e}")
    return False


def cache_delete(key: str) -> bool:
    """Delete value from cache."""
    cache = get_cache()
    try:
        if _redis_client:
            return cache.delete(key) > 0
        else:
            if key in cache:
                del cache[key]
                return True
    except Exception as e:
        logger.error(f"Cache delete error: {e}")
    return False


def cache_clear_pattern(pattern: str) -> int:
    """Clear keys matching pattern (Redis only)."""
    if not _redis_client:
        return 0
    try:
        keys = _redis_client.keys(pattern)
        if keys:
            return _redis_client.delete(*keys)
    except Exception as e:
        logger.error(f"Cache clear pattern error: {e}")
    return 0