"""
Configuration management for Aegis.dev
"""
import os
from typing import Optional, List
from pydantic_settings import BaseSettings
from pydantic import Field, field_validator
from enum import Enum

class Environment(str, Enum):
    DEVELOPMENT = "development"
    TESTING = "testing"
    STAGING = "staging"
    PRODUCTION = "production"

class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"

class Settings(BaseSettings):
    """Application settings - all configurable via environment variables"""

    # ========================================================================
    # ENVIRONMENT
    # ========================================================================
    ENVIRONMENT: Environment = Field(default=Environment.DEVELOPMENT)
    DEBUG: bool = Field(default=False)
    LOG_LEVEL: LogLevel = Field(default=LogLevel.INFO)

    # ========================================================================
    # MONITORING MODE
    # ========================================================================
    MONITORING_MODE: str = Field(
        default="local",
        description="Monitoring mode: local | github | both"
    )

    GITHUB_CLIENT_ID: str
    GITHUB_CLIENT_SECRET: str

    # ========================================================================
    # SERVER
    # ========================================================================
    HOST: str = Field(default="0.0.0.0")
    PORT: int = Field(default=8000)

    # ========================================================================
    # DATABASE (SQLite for free/local, PostgreSQL for production)
    # ========================================================================
    DATABASE_URL: str = Field(
        default="sqlite+aiosqlite:///./aegis.db",
        description="SQLite for zero-cost, PostgreSQL for production"
    )

    # ========================================================================
    # REDIS (Optional - for caching)
    # ========================================================================
    REDIS_URL: Optional[str] = Field(
        default=None,
        description="Redis URL (optional). Free tier: Upstash or Redis Labs"
    )

    # ========================================================================
    # GEMINI API (REQUIRED - Free tier)
    # ========================================================================
    GEMINI_API_KEY: str = Field(
        default="",
        description="Get from https://aistudio.google.com/app/apikey"
    )

    # Available models (from your screenshot)
    PRIMARY_MODEL: str = Field(
        default="gemini-3-flash",
        description="Primary model: 5 RPM, 250K tokens/day"
    )
    SECONDARY_MODEL: str = Field(
        default="gemini-2.5-flash",
        description="Secondary model: 5 RPM, 250K tokens/day"
    )
    FALLBACK_MODEL: str = Field(
        default="gemini-2.5-flash-lite",
        description="Fallback model: 10 RPM, 250K tokens/day"
    )

    # ========================================================================
    # TARGET APPLICATION
    # ========================================================================
    TARGET_APP_HOST: str = Field(
        default="http://localhost:5000",
        description="Target Flask application to monitor"
    )
    TARGET_APP_HEALTH_ENDPOINT: str = Field(default="/health")
    TARGET_APP_METRICS_ENDPOINT: str = Field(default="/metrics")

    # ========================================================================
    # GITHUB (Optional - for PR creation)
    # ========================================================================
    GITHUB_TOKEN: Optional[str] = Field(
        default=None,
        description="GitHub personal access token (fine-grained)"
    )
    GITHUB_REPO: Optional[str] = Field(
        default=None,
        description="GitHub repository: 'owner/repo'"
    )
    GITHUB_WEBHOOK_SECRET: Optional[str] = Field(
        default=None,
        description="GitHub webhook secret for verifying webhooks"
    )

    # ========================================================================
    # MONITORING THRESHOLDS
    # ========================================================================
    ERROR_RATE_THRESHOLD: float = Field(
        default=5.0,
        description="Error rate threshold percentage"
    )
    LATENCY_THRESHOLD_MS: int = Field(
        default=1000,
        description="P99 latency threshold in milliseconds"
    )
    RESPONSE_TIME_THRESHOLD_MS: int = Field(default=2000)

    # Monitoring intervals
    OBSERVER_CHECK_INTERVAL: int = Field(
        default=30,
        description="Observer check interval in seconds"
    )

    # ========================================================================
    # HEALING CONFIGURATION
    # ========================================================================
    MAX_HEALING_ATTEMPTS: int = Field(
        default=3,
        description="Max attempts to fix same incident"
    )
    CONFIDENCE_THRESHOLD: float = Field(
        default=0.8,
        description="Minimum confidence (0-1) to deploy a fix"
    )
    ROLLBACK_THRESHOLD: float = Field(
        default=70.0,
        description="Confidence score below this triggers rollback"
    )
    WARNING_THRESHOLD: float = Field(
        default=80.0,
        description="Warning threshold for confidence"
    )
    POST_DEPLOY_MONITOR_DURATION: int = Field(
        default=300,
        description="Post-deployment monitoring duration in seconds (5 min)"
    )

    # ========================================================================
    # DOCKER CONFIGURATION
    # ========================================================================
    DOCKER_SOCKET_PATH: str = Field(default="/var/run/docker.sock")
    SANDBOX_TIMEOUT_SECONDS: int = Field(default=300)
    MAX_CONCURRENT_SANDBOXES: int = Field(
        default=5,
        description="Maximum concurrent Docker sandboxes"
    )

    # ========================================================================
    # METRICS & OBSERVABILITY
    # ========================================================================
    METRICS_PORT: int = Field(
        default=8001,
        description="Port for Prometheus metrics endpoint"
    )
    PROMETHEUS_PORT: int = Field(
        default=9090,
        description="Prometheus server port (if running)"
    )
    ENABLE_METRICS: bool = Field(
        default=True,
        description="Enable Prometheus metrics collection"
    )

    # ========================================================================
    # ALERTING
    # ========================================================================
    ALERT_CHANNELS: List[str] = Field(
        default=["console"],
        description="Alert channels: console, slack, email, webhook"
    )
    SLACK_WEBHOOK_URL: Optional[str] = Field(
        default=None,
        description="Slack webhook URL for alerts"
    )
    EMAIL_SMTP_HOST: Optional[str] = Field(default=None)
    EMAIL_SMTP_PORT: Optional[int] = Field(default=587)
    EMAIL_FROM: Optional[str] = Field(default=None)
    EMAIL_TO: Optional[str] = Field(default=None)

    # ========================================================================
    # SECURITY
    # ========================================================================
    API_KEY_HEADER: str = Field(default="X-API-Key")
    API_KEY: Optional[str] = Field(
        default=None,
        description="API key for securing endpoints (optional)"
    )
    ALLOWED_ORIGINS: List[str] = Field(
        default=["*"],
        description="CORS allowed origins"
    )

    # ========================================================================
    # FEATURE FLAGS
    # ========================================================================
    ENABLE_AUTO_DEPLOYMENT: bool = Field(
        default=True,
        description="Enable automatic deployment after fix verification"
    )
    ENABLE_ROLLBACK: bool = Field(
        default=True,
        description="Enable automatic rollback on confidence drop"
    )
    ENABLE_GITHUB_INTEGRATION: bool = Field(
        default=True,
        description="Enable GitHub PR creation"
    )

    # ========================================================================
    # PYDANTIC CONFIG
    # ========================================================================
    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "allow"  # Allow extra fields from .env
    }

    # ========================================================================
    # VALIDATORS
    # ========================================================================

    @field_validator("GEMINI_API_KEY")
    @classmethod
    def validate_gemini_key(cls, v: str) -> str:
        """Validate Gemini API key is provided"""
        if not v or v == "":
            import warnings
            warnings.warn(
                "GEMINI_API_KEY not set. Set it in .env file or environment. "
                "Get your key from: https://aistudio.google.com/app/apikey"
            )
        return v

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        """Ensure database URL is set"""
        if not v:
            return "sqlite+aiosqlite:///./aegis.db"
        return v

    @field_validator("GITHUB_REPO")
    @classmethod
    def validate_github_repo(cls, v: Optional[str]) -> Optional[str]:
        """Validate GitHub repo format"""
        if v and "/" not in v:
            raise ValueError("GITHUB_REPO must be in format 'owner/repo'")
        return v

    @field_validator("ROLLBACK_THRESHOLD", "WARNING_THRESHOLD")
    @classmethod
    def validate_threshold_percentage(cls, v: float) -> float:
        """Validate threshold is between 0-100"""
        if not 0 <= v <= 100:
            raise ValueError("Threshold must be between 0 and 100")
        return v

# ============================================================================
# GLOBAL SETTINGS INSTANCE
# ============================================================================

settings = Settings()

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_settings() -> Settings:
    """Get global settings instance"""
    return settings

def reload_settings() -> Settings:
    """Reload settings from environment (useful for testing)"""
    global settings
    settings = Settings()
    return settings