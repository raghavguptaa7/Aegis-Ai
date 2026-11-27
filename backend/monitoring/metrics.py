"""
Metrics collection and monitoring
Prometheus integration for observability
"""
import asyncio
import logging
import time
from datetime import datetime
from typing import Dict, List, Any, Optional

from prometheus_client import (
    Counter, Histogram, Gauge, Summary,
    generate_latest, REGISTRY, CollectorRegistry
)
from starlette.requests import Request
from starlette.responses import Response

from core.config import settings

logger = logging.getLogger(__name__)

# ============================================================================
# PROMETHEUS METRICS DEFINITIONS
# ============================================================================

# Incident metrics
INCIDENTS_TOTAL = Counter(
    'aegis_incidents_total',
    'Total number of incidents detected',
    ['type', 'severity']
)

INCIDENTS_RESOLVED = Counter(
    'aegis_incidents_resolved',
    'Number of incidents resolved',
    ['type', 'resolution']
)

INCIDENTS_ACTIVE = Gauge(
    'aegis_incidents_active',
    'Number of currently active incidents',
    ['type']
)

# Healing process metrics
HEALING_STEPS = Counter(
    'aegis_healing_steps_total',
    'Total healing steps executed',
    ['step', 'agent', 'success']
)

HEALING_DURATION = Histogram(
    'aegis_healing_duration_seconds',
    'Time taken to heal incidents',
    ['type', 'severity'],
    buckets=(10, 30, 60, 120, 300, 600, 1200)
)

HEALING_SUCCESS_RATE = Gauge(
    'aegis_healing_success_rate',
    'Success rate of healing operations',
    ['type']
)

# Agent metrics
AGENT_REQUESTS = Counter(
    'aegis_agent_requests_total',
    'Total requests made by agents',
    ['agent', 'model', 'status']
)

AGENT_DURATION = Histogram(
    'aegis_agent_duration_seconds',
    'Time taken by agent operations',
    ['agent', 'operation'],
    buckets=(1, 5, 10, 30, 60, 120, 300)
)

# LLM metrics
LLM_TOKENS = Counter(
    'aegis_llm_tokens_total',
    'Total tokens used by LLM',
    ['model', 'type']  # type: input or output
)

LLM_REQUESTS = Counter(
    'aegis_llm_requests_total',
    'Total LLM API requests',
    ['model', 'status']
)

LLM_COST = Counter(
    'aegis_llm_cost_dollars',
    'Estimated LLM API cost in dollars',
    ['model']
)

# Target application metrics (what we're monitoring)
TARGET_ERROR_RATE = Gauge(
    'aegis_target_error_rate',
    'Error rate of target application',
    ['service']
)

TARGET_LATENCY = Histogram(
    'aegis_target_latency_seconds',
    'Latency of target application',
    ['service', 'percentile'],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
)

# Confidence scoring
CONFIDENCE_SCORE = Gauge(
    'aegis_confidence_score',
    'Confidence score for operations (0-100)',
    ['operation', 'incident_id']
)

DEPLOYMENT_CONFIDENCE = Gauge(
    'aegis_deployment_confidence',
    'Post-deployment confidence score',
    ['deployment_id']
)

# Sandbox metrics
SANDBOX_ACTIVE = Gauge(
    'aegis_sandbox_active',
    'Number of active sandbox containers'
)

SANDBOX_CREATED_TOTAL = Counter(
    'aegis_sandbox_created_total',
    'Total sandboxes created'
)

SANDBOX_DURATION = Histogram(
    'aegis_sandbox_duration_seconds',
    'Time sandbox was active',
    buckets=(10, 30, 60, 120, 300, 600)
)

# GitHub integration metrics
GITHUB_PR_CREATED = Counter(
    'aegis_github_pr_created_total',
    'Total PRs created by Aegis'
)

GITHUB_PR_MERGED = Counter(
    'aegis_github_pr_merged_total',
    'Total PRs merged by Aegis'
)

GITHUB_ROLLBACKS = Counter(
    'aegis_github_rollbacks_total',
    'Total rollbacks performed'
)

GITHUB_CI_WAIT_TIME = Histogram(
    'aegis_github_ci_wait_seconds',
    'Time waiting for CI to complete',
    buckets=(10, 30, 60, 120, 300, 600)
)

# System resource metrics
SYSTEM_RESOURCES = Gauge(
    'aegis_system_resources',
    'System resource usage',
    ['resource', 'unit']
)

# ============================================================================
# METRICS COLLECTOR CLASS
# ============================================================================

class MetricsCollector:
    """
    Collects and exposes metrics for Aegis.

    Integrates with Prometheus for monitoring and alerting.
    Used by Grafana dashboards for visualization.
    """

    def __init__(self):
        self.collection_interval = 10  # seconds (more frequent for demo)
        self.is_collecting = False
        self.collection_task = None

        # Track metrics state
        self.total_incidents = 0
        self.resolved_incidents = 0
        self.total_tokens_used = 0
        self.total_cost = 0.0

        # For demo: simulate target app metrics
        self.simulate_target_metrics = getattr(settings, 'DEMO_MODE', True)
        self.target_healthy = True
        self.last_incident_time = None

        logger.info(" Metrics collector initialized")

    async def start(self):
        """Start metrics collection"""
        if self.is_collecting:
            logger.warning("Metrics collection already running")
            return

        self.is_collecting = True
        self.collection_task = asyncio.create_task(self._collection_loop())

        logger.info(" Metrics collection started")

    async def _collection_loop(self):
        """Main metrics collection loop"""
        while self.is_collecting:
            try:
                # Collect system metrics
                await self._collect_system_metrics()

                # Collect target app metrics
                if self.simulate_target_metrics:
                    await self._collect_simulated_target_metrics()
                else:
                    await self._collect_real_target_metrics()

                await asyncio.sleep(self.collection_interval)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Metrics collection error: {e}", exc_info=True)
                await asyncio.sleep(60)  # Back off on error

    async def _collect_system_metrics(self):
        """Collect system resource metrics"""
        try:
            import psutil

            # CPU usage
            cpu_percent = psutil.cpu_percent(interval=0.1)
            SYSTEM_RESOURCES.labels(resource='cpu', unit='percent').set(cpu_percent)

            # Memory usage
            memory = psutil.virtual_memory()
            SYSTEM_RESOURCES.labels(resource='memory_used', unit='bytes').set(memory.used)
            SYSTEM_RESOURCES.labels(resource='memory_percent', unit='percent').set(memory.percent)

            # Disk usage
            disk = psutil.disk_usage('/')
            SYSTEM_RESOURCES.labels(resource='disk_used', unit='bytes').set(disk.used)
            SYSTEM_RESOURCES.labels(resource='disk_percent', unit='percent').set(disk.percent)

        except ImportError:
            # psutil not installed - skip system metrics
            pass
        except Exception as e:
            logger.warning(f"Failed to collect system metrics: {e}")

    async def _collect_simulated_target_metrics(self):
        """
        Simulate target application metrics for demo.

        Shows:
        - Healthy state: Low error rate
        - Incident state: High error rate (when incident active)
        - Recovery: Error rate decreasing
        """
        import random

        if self.target_healthy:
            # Normal healthy state
            error_rate = random.uniform(0.1, 0.5)  # 0.1-0.5% errors
            latency_p50 = random.uniform(0.1, 0.3)
            latency_p99 = random.uniform(0.5, 1.0)
        else:
            # Incident active - high error rate
            error_rate = random.uniform(5.0, 15.0)  # 5-15% errors
            latency_p50 = random.uniform(1.0, 3.0)
            latency_p99 = random.uniform(5.0, 10.0)

        TARGET_ERROR_RATE.labels(service='demo_app').set(error_rate)
        TARGET_LATENCY.labels(service='demo_app', percentile='p50').set(latency_p50)
        TARGET_LATENCY.labels(service='demo_app', percentile='p99').set(latency_p99)

    async def _collect_real_target_metrics(self):
        """
        Collect real metrics from target application.

        Queries Prometheus or application endpoints.
        """
        try:
            # TODO: Implement real metric collection
            # Example: Query Prometheus for actual error rate
            pass
        except Exception as e:
            logger.warning(f"Failed to collect target metrics: {e}")

    # ========================================================================
    # PUBLIC METRIC RECORDING METHODS
    # ========================================================================

    def record_incident(self, incident_type: str, severity: str):
        """Record an incident detection"""
        INCIDENTS_TOTAL.labels(type=incident_type, severity=severity).inc()
        INCIDENTS_ACTIVE.labels(type=incident_type).inc()

        self.total_incidents += 1
        self.target_healthy = False  # Mark as unhealthy
        self.last_incident_time = time.time()

        logger.info(f" Incident recorded: {incident_type} ({severity})")

    def record_incident_resolution(
        self,
        incident_type: str,
        resolution: str,
        success: bool = True
    ):
        """Record incident resolution"""
        INCIDENTS_RESOLVED.labels(type=incident_type, resolution=resolution).inc()
        INCIDENTS_ACTIVE.labels(type=incident_type).dec()

        if success:
            self.resolved_incidents += 1
            self.target_healthy = True  # Mark as healthy again

        # Update success rate
        if self.total_incidents > 0:
            success_rate = self.resolved_incidents / self.total_incidents
            HEALING_SUCCESS_RATE.labels(type=incident_type).set(success_rate)

        logger.info(f" Resolution recorded: {incident_type} ({resolution})")

    def record_healing_step(self, step: str, agent: str, success: bool):
        """Record a healing step"""
        HEALING_STEPS.labels(step=step, agent=agent, success=str(success)).inc()

    def record_healing_duration(self, incident_type: str, severity: str, duration: float):
        """Record healing duration"""
        HEALING_DURATION.labels(type=incident_type, severity=severity).observe(duration)

    def record_agent_request(
        self,
        agent: str,
        model: str,
        success: bool,
        duration: float = 0
    ):
        """Record agent request"""
        status = "success" if success else "failure"
        AGENT_REQUESTS.labels(agent=agent, model=model, status=status).inc()

        if duration > 0:
            AGENT_DURATION.labels(agent=agent, operation='llm_call').observe(duration)

    def record_llm_tokens(self, model: str, input_tokens: int, output_tokens: int):
        """Record LLM token usage"""
        LLM_TOKENS.labels(model=model, type='input').inc(input_tokens)
        LLM_TOKENS.labels(model=model, type='output').inc(output_tokens)

        self.total_tokens_used += input_tokens + output_tokens

        # Calculate cost (approximate)
        cost = self._calculate_token_cost(model, input_tokens, output_tokens)
        LLM_COST.labels(model=model).inc(cost)
        self.total_cost += cost

    def _calculate_token_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        """Calculate approximate cost of LLM call"""
        # Gemini 3 Flash pricing (approximate)
        pricing = {
            'gemini-3-flash': {
                'input': 0.50 / 1_000_000,   # $0.50 per 1M tokens
                'output': 3.00 / 1_000_000   # $3.00 per 1M tokens
            },
            'gemini-3-pro': {
                'input': 2.50 / 1_000_000,   # Estimated
                'output': 10.00 / 1_000_000  # Estimated
            }
        }

        rates = pricing.get(model, pricing['gemini-3-flash'])
        cost = (input_tokens * rates['input']) + (output_tokens * rates['output'])

        return cost

    def record_llm_request(self, model: str, success: bool):
        """Record LLM API request"""
        status = "success" if success else "failure"
        LLM_REQUESTS.labels(model=model, status=status).inc()

    def record_confidence_score(
        self,
        operation: str,
        score: float,
        incident_id: str = "unknown"
    ):
        """Record confidence score (0-100)"""
        CONFIDENCE_SCORE.labels(operation=operation, incident_id=incident_id).set(score)

    def record_deployment_confidence(self, deployment_id: str, score: float):
        """Record post-deployment confidence"""
        DEPLOYMENT_CONFIDENCE.labels(deployment_id=deployment_id).set(score)

    def record_sandbox_created(self):
        """Record sandbox creation"""
        SANDBOX_CREATED_TOTAL.inc()
        SANDBOX_ACTIVE.inc()

    def record_sandbox_destroyed(self, duration: float):
        """Record sandbox destruction"""
        SANDBOX_ACTIVE.dec()
        SANDBOX_DURATION.observe(duration)

    def record_github_pr_created(self):
        """Record GitHub PR creation"""
        GITHUB_PR_CREATED.inc()

    def record_github_pr_merged(self):
        """Record GitHub PR merge"""
        GITHUB_PR_MERGED.inc()

    def record_github_rollback(self):
        """Record rollback"""
        GITHUB_ROLLBACKS.inc()

    def record_github_ci_wait(self, duration: float):
        """Record CI wait time"""
        GITHUB_CI_WAIT_TIME.observe(duration)

    async def get_metrics(self) -> str:
        """Get all metrics as Prometheus text format"""
        return generate_latest(REGISTRY).decode('utf-8')

    def get_summary_stats(self) -> Dict[str, Any]:
        """Get summary statistics for dashboards"""
        success_rate = 0
        if self.total_incidents > 0:
            success_rate = (self.resolved_incidents / self.total_incidents) * 100

        return {
            "total_incidents": self.total_incidents,
            "resolved_incidents": self.resolved_incidents,
            "success_rate": round(success_rate, 2),
            "total_tokens_used": self.total_tokens_used,
            "total_cost": round(self.total_cost, 4),
            "target_healthy": self.target_healthy
        }

    async def stop(self):
        """Stop metrics collection"""
        self.is_collecting = False

        if self.collection_task:
            self.collection_task.cancel()
            try:
                await self.collection_task
            except asyncio.CancelledError:
                pass

        logger.info(" Metrics collection stopped")

# ============================================================================
# FASTAPI INTEGRATION
# ============================================================================

def setup_metrics(app):
    """
    Setup metrics endpoint and middleware for FastAPI.

    Adds:
    - GET /metrics - Prometheus scrape endpoint
    - Middleware for request duration tracking
    """

    @app.get("/metrics", include_in_schema=False)
    async def metrics_endpoint():
        """Prometheus metrics endpoint"""
        from monitoring.metrics import metrics_collector

        metrics_data = await metrics_collector.get_metrics()

        return Response(
            content=metrics_data,
            media_type="text/plain; version=0.0.4"
        )

    @app.get("/metrics/summary", include_in_schema=True)
    async def metrics_summary():
        """Human-readable metrics summary"""
        from monitoring.metrics import metrics_collector

        return metrics_collector.get_summary_stats()

    # Request duration middleware
    @app.middleware("http")
    async def add_metrics_middleware(request: Request, call_next):
        """Track request duration"""
        start_time = time.time()

        try:
            response = await call_next(request)
            duration = time.time() - start_time

            # Add header
            response.headers["X-Process-Time"] = f"{duration:.4f}"

            return response

        except Exception as e:
            duration = time.time() - start_time
            logger.error(f"Request failed after {duration:.2f}s: {e}")
            raise

    logger.info(" Metrics endpoint and middleware configured")

# ============================================================================
# GLOBAL INSTANCE
# ============================================================================

# Singleton metrics collector
metrics_collector = MetricsCollector()