"""
Common utilities and tools for Aegis.dev
"""
import asyncio
import json
import hashlib
import inspect
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Tuple
from functools import wraps
import random

import aiohttp

logger = logging.getLogger(__name__)

# ============================================================================
# EXCEPTIONS
# ============================================================================

class RetryableError(Exception):
    """Exception that can be retried"""
    pass

class NonRetryableError(Exception):
    """Exception that should not be retried"""
    pass

# ============================================================================
# RETRY DECORATORS
# ============================================================================

def async_retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Tuple = (Exception,)
):
    """
    Retry decorator for async functions.

    Usage:
        @async_retry(max_attempts=3, delay=1.0, backoff=2.0)
        async def my_function():
            ...
    """
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay

            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    if attempt == max_attempts:
                        logger.error(
                            f"Function {func.__name__} failed after {max_attempts} attempts: {e}"
                        )
                        raise

                    logger.warning(
                        f"Attempt {attempt}/{max_attempts} failed for {func.__name__}: {e}. "
                        f"Retrying in {current_delay}s..."
                    )

                    await asyncio.sleep(current_delay)
                    current_delay *= backoff

            raise last_exception

        return wrapper
    return decorator

def sync_retry(
    max_attempts: int = 3,
    delay: float = 1.0,
    backoff: float = 2.0,
    exceptions: Tuple = (Exception,)
):
    """
    Retry decorator for synchronous functions.

    Usage:
        @sync_retry(max_attempts=3)
        def my_function():
            ...
    """
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            current_delay = delay

            for attempt in range(1, max_attempts + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e

                    if attempt == max_attempts:
                        logger.error(
                            f"Function {func.__name__} failed after {max_attempts} attempts: {e}"
                        )
                        raise

                    logger.warning(
                        f"Attempt {attempt}/{max_attempts} failed for {func.__name__}: {e}. "
                        f"Retrying in {current_delay}s..."
                    )

                    time.sleep(current_delay)
                    current_delay *= backoff

            raise last_exception

        return wrapper
    return decorator

# ============================================================================
# TIMING UTILITIES
# ============================================================================

class Timer:
    """
    Context manager for timing code execution.

    Usage:
        with Timer("my_operation"):
            # code here
    """

    def __init__(self, name: str = None):
        self.name = name
        self.start_time = None
        self.end_time = None

    def __enter__(self):
        self.start_time = time.time()
        return self

    def __exit__(self, *args):
        self.end_time = time.time()
        elapsed = self.end_time - self.start_time

        if self.name:
            logger.debug(f"{self.name} took {elapsed:.3f} seconds")
        else:
            logger.debug(f"Execution took {elapsed:.3f} seconds")

    @property
    def elapsed(self) -> float:
        """Get elapsed time in seconds"""
        if self.start_time is None:
            return 0.0
        if self.end_time is None:
            return time.time() - self.start_time
        return self.end_time - self.start_time

class AsyncTimer:
    """
    Async context manager for timing code execution.

    Usage:
        async with AsyncTimer("my_operation"):
            # async code here
    """

    def __init__(self, name: str = None):
        self.name = name
        self.start_time = None
        self.end_time = None

    async def __aenter__(self):
        self.start_time = time.time()
        return self

    async def __aexit__(self, *args):
        self.end_time = time.time()
        elapsed = self.end_time - self.start_time

        if self.name:
            logger.debug(f"{self.name} took {elapsed:.3f} seconds")
        else:
            logger.debug(f"Execution took {elapsed:.3f} seconds")

    @property
    def elapsed(self) -> float:
        """Get elapsed time in seconds"""
        if self.start_time is None:
            return 0.0
        if self.end_time is None:
            return time.time() - self.start_time
        return self.end_time - self.start_time

# ============================================================================
# ID & HASH GENERATION
# ============================================================================

def generate_id(prefix: str = "") -> str:
    """
    Generate a unique ID with optional prefix.

    Example:
        generate_id("inc_")  # returns "inc_1706123456789123"
    """
    timestamp = int(time.time() * 1000)
    random_part = random.randint(1000, 9999)
    return f"{prefix}{timestamp}{random_part}"

def hash_string(text: str) -> str:
    """Generate SHA256 hash of a string (first 16 chars)"""
    return hashlib.sha256(text.encode()).hexdigest()[:16]

# ============================================================================
# JSON & TEXT UTILITIES
# ============================================================================

def safe_json_loads(text: str, default: Any = None) -> Any:
    """
    Safely parse JSON, returning default if parsing fails.

    Usage:
        data = safe_json_loads('{"key": "value"}', default={})
    """
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError, ValueError):
        return default

def safe_json_dumps(obj: Any, default: str = "{}") -> str:
    """
    Safely serialize to JSON, returning default if serialization fails.
    """
    try:
        return json.dumps(obj)
    except (TypeError, ValueError):
        return default

def truncate_text(text: str, max_length: int = 1000, suffix: str = "...") -> str:
    """
    Truncate text to maximum length.

    Usage:
        truncate_text("long text here", max_length=10)  # "long te..."
    """
    if len(text) <= max_length:
        return text

    return text[:max_length - len(suffix)] + suffix

# ============================================================================
# FORMATTING UTILITIES
# ============================================================================

def format_bytes(size: int) -> str:
    """
    Format bytes to human readable string.

    Example:
        format_bytes(1024)  # "1.00 KB"
    """
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size < 1024.0:
            return f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{size:.2f} PB"

def format_duration(seconds: float) -> str:
    """
    Format seconds to human readable duration.

    Example:
        format_duration(65)  # "1m 5s"
    """
    if seconds < 60:
        return f"{seconds:.1f}s"
    elif seconds < 3600:
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}m {secs}s"
    else:
        hours = int(seconds // 3600)
        minutes = int((seconds % 3600) // 60)
        return f"{hours}h {minutes}m"

# ============================================================================
# HTTP CLIENT
# ============================================================================

class HTTPClient:
    """
    Async HTTP client with retry logic.

    Usage:
        async with HTTPClient(base_url="http://localhost:5000") as client:
            data = await client.get("/api/users")
    """

    def __init__(self, base_url: str = None, timeout: int = 30):
        self.base_url = base_url.rstrip("/") if base_url else None
        self.timeout = timeout
        self.session = None

    async def __aenter__(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=self.timeout)
        )
        return self

    async def __aexit__(self, *args):
        if self.session:
            await self.session.close()

    @async_retry(max_attempts=3, delay=1.0, backoff=2.0)
    async def get(self, endpoint: str, **kwargs) -> Dict[str, Any]:
        """HTTP GET request"""
        url = f"{self.base_url}{endpoint}" if self.base_url else endpoint

        async with self.session.get(url, **kwargs) as response:
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "")
            if "application/json" in content_type:
                return await response.json()
            else:
                return {"text": await response.text()}

    @async_retry(max_attempts=3, delay=1.0, backoff=2.0)
    async def post(self, endpoint: str, data: Any = None, json: Any = None, **kwargs) -> Dict[str, Any]:
        """HTTP POST request"""
        url = f"{self.base_url}{endpoint}" if self.base_url else endpoint

        async with self.session.post(url, data=data, json=json, **kwargs) as response:
            response.raise_for_status()

            content_type = response.headers.get("Content-Type", "")
            if "application/json" in content_type:
                return await response.json()
            else:
                return {"text": await response.text()}

    async def health_check(self, endpoint: str = "/health") -> Tuple[bool, Dict[str, Any]]:
        """Perform health check"""
        try:
            response = await self.get(endpoint)
            return True, response
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return False, {"error": str(e)}

# ============================================================================
# RATE LIMITER
# ============================================================================

class RateLimiter:
    """
    Simple rate limiter.

    Usage:
        limiter = RateLimiter(calls_per_second=5.0)
        await limiter.acquire()  # Will wait if needed
    """

    def __init__(self, calls_per_second: float = 1.0):
        self.calls_per_second = calls_per_second
        self.min_interval = 1.0 / calls_per_second if calls_per_second > 0 else 0
        self.last_call_time = 0

    async def acquire(self):
        """Acquire rate limit slot (async)"""
        if self.min_interval == 0:
            return

        now = time.time()
        elapsed = now - self.last_call_time

        if elapsed < self.min_interval:
            sleep_time = self.min_interval - elapsed
            await asyncio.sleep(sleep_time)

        self.last_call_time = time.time()

    def acquire_sync(self):
        """Acquire rate limit slot (sync)"""
        if self.min_interval == 0:
            return

        now = time.time()
        elapsed = now - self.last_call_time

        if elapsed < self.min_interval:
            sleep_time = self.min_interval - elapsed
            time.sleep(sleep_time)

        self.last_call_time = time.time()

# ============================================================================
# CACHE
# ============================================================================

class Cache:
    """
    Simple in-memory cache with TTL.

    Usage:
        cache = Cache(default_ttl=300)
        cache.set("key", "value", ttl=60)
        value = cache.get("key")
    """

    def __init__(self, default_ttl: int = 300):
        self.cache = {}
        self.default_ttl = default_ttl

    def set(self, key: str, value: Any, ttl: int = None):
        """Set cache value with TTL"""
        ttl = ttl or self.default_ttl
        self.cache[key] = {
            "value": value,
            "expires": time.time() + ttl
        }

    def get(self, key: str, default: Any = None) -> Any:
        """Get cache value"""
        item = self.cache.get(key)

        if not item:
            return default

        if time.time() > item["expires"]:
            del self.cache[key]
            return default

        return item["value"]

    def delete(self, key: str):
        """Delete cache key"""
        if key in self.cache:
            del self.cache[key]

    def clear(self):
        """Clear all cache"""
        self.cache.clear()

    def cleanup_expired(self):
        """Remove all expired entries"""
        now = time.time()
        expired_keys = [
            key for key, item in self.cache.items()
            if now > item["expires"]
        ]

        for key in expired_keys:
            del self.cache[key]

        return len(expired_keys)

# ============================================================================
# VALIDATION & INSPECTION
# ============================================================================

def validate_config(config: Dict[str, Any], required_keys: List[str]) -> bool:
    """
    Validate configuration dictionary has required keys.

    Usage:
        if not validate_config(config, ["API_KEY", "HOST"]):
            raise ValueError("Invalid config")
    """
    missing = [key for key in required_keys if key not in config]
    if missing:
        logger.error(f"Missing required config keys: {missing}")
        return False
    return True

def get_caller_info(depth: int = 2) -> Dict[str, Any]:
    """
    Get information about the caller function.

    Useful for debugging and logging.
    """
    frame = inspect.currentframe()
    for _ in range(depth):
        if frame:
            frame = frame.f_back

    if not frame:
        return {}

    info = inspect.getframeinfo(frame)
    return {
        "filename": info.filename,
        "function": info.function,
        "line": info.lineno,
        "code": "".join(info.code_context or []).strip() if info.code_context else ""
    }

# ============================================================================
# STATISTICS
# ============================================================================

def calculate_percentile(values: List[float], percentile: float) -> float:
    """
    Calculate percentile value from list of numbers.

    Example:
        calculate_percentile([1, 2, 3, 4, 5], 95)  # Returns ~4.8
    """
    if not values:
        return 0.0

    sorted_values = sorted(values)
    index = (len(sorted_values) - 1) * percentile / 100
    lower = int(index)
    upper = lower + 1

    if upper >= len(sorted_values):
        return sorted_values[lower]

    weight = index - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight

def calculate_mean(values: List[float]) -> float:
    """Calculate arithmetic mean"""
    return sum(values) / len(values) if values else 0.0

def calculate_median(values: List[float]) -> float:
    """Calculate median value"""
    if not values:
        return 0.0

    sorted_values = sorted(values)
    n = len(sorted_values)

    if n % 2 == 0:
        return (sorted_values[n // 2 - 1] + sorted_values[n // 2]) / 2
    else:
        return sorted_values[n // 2]

# ============================================================================
# GLOBAL INSTANCES (for convenience)
# ============================================================================

# These can be imported directly:
# from core.tools import cache, rate_limiter

cache = Cache(default_ttl=300)