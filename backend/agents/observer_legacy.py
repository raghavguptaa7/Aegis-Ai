"""
Observer Agent - Monitors production systems and GitHub CI/CD
Dual-mode: Local app monitoring + GitHub CI/CD monitoring
"""
import asyncio
import logging
from re import match
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from collections import deque, defaultdict

import aiohttp
import psutil
from prometheus_client import Counter, Histogram, Gauge
from prometheus_client import start_http_server

from core.config import settings
from core.database import log_agent_activity
from core.tools import async_retry, calculate_percentile

logger = logging.getLogger(__name__)

# ============================================================================
# PROMETHEUS METRICS
# ============================================================================

REQUEST_COUNT = Counter(
    'aegis_http_requests_total',
    'Total HTTP requests by endpoint and status',
    ['endpoint', 'method', 'status']
)

REQUEST_LATENCY = Histogram(
    'aegis_http_request_duration_seconds',
    'HTTP request latency',
    ['endpoint']
)

ERROR_RATE = Gauge(
    'aegis_error_rate_percent',
    'Error rate percentage',
    ['service']
)

LATENCY_P95 = Gauge(
    'aegis_latency_p95_seconds',
    '95th percentile latency',
    ['service', 'endpoint']
)

HEALTH_SCORE = Gauge(
    'aegis_health_score',
    'Overall system health score (0-100)',
    ['service']
)

# ============================================================================
# OBSERVER AGENT - DUAL MODE (LOCAL + GITHUB)
# ============================================================================

class ObserverAgent:
    """
    Observer agent monitors both:
    1. Local production systems (HTTP endpoints, metrics)
    2. GitHub CI/CD pipelines (test failures)

    Automatically enables GitHub monitoring if GITHUB_TOKEN is configured.
    """

    def __init__(self, planner):
        self.planner = planner

        # Monitoring modes
        mode = getattr(settings, "MONITORING_MODE", "local")

        self.local_monitoring_enabled = mode in ("local", "both")
        self.github_monitoring_enabled = mode in ("github", "both")

        self.github_client = None
        self.github_repo = None

        # Initialize GitHub if configured
        self._init_github_monitoring()

        # Metrics storage
        self.metrics_history = deque(maxlen=10000)  # Last 10k metrics
        self.error_history = deque(maxlen=1000)     # Last 1k errors
        self.health_check_history = defaultdict(lambda: deque(maxlen=100))

        # GitHub monitoring
        self.processed_runs = set()  # Track processed CI runs
        self.github_check_interval = 60  # Check GitHub every 60s

        # Thresholds
        self.error_rate_threshold = settings.ERROR_RATE_THRESHOLD
        self.latency_threshold = settings.LATENCY_THRESHOLD_MS
        self.response_time_threshold = settings.RESPONSE_TIME_THRESHOLD_MS

        # Alert cooldown (prevent spam)
        self.last_alerts = {}
        self.alert_cooldown = timedelta(minutes=5)

        # Incident deduplication (type-level)
        self.active_incidents = {}  # incident_type -> last_seen_timestamp
        self.incident_dedup_window = timedelta(seconds=60)

        # Monitoring endpoints (for local monitoring)
        self.endpoints = [
            {
                "url": f"{settings.TARGET_APP_HOST}{settings.TARGET_APP_HEALTH_ENDPOINT}",
                "name": "health",
                "expected_status": 200
            },
            {
                "url": f"{settings.TARGET_APP_HOST}/api/users",
                "name": "users_api",
                "expected_status": 200
            },
            {
                "url": f"{settings.TARGET_APP_HOST}/api/users/1",
                "name": "user_detail_api",
                "expected_status": 200
            }
        ]

        # System metrics
        self.system_metrics = {
            "cpu_percent": 0.0,
            "memory_percent": 0.0,
            "disk_usage": 0.0,
            "network_io": {"bytes_sent": 0, "bytes_recv": 0}
        }

        # Monitoring state
        self.monitoring = False
        self.monitoring_task = None
        self.github_monitoring_task = None
        self.http_client = None

        # Log monitoring mode
        mode_info = []
        if self.local_monitoring_enabled:
            mode_info.append(f"Local: {settings.TARGET_APP_HOST}")
        if self.github_monitoring_enabled:
            mode_info.append(f"GitHub: {settings.GITHUB_REPO}")

        logger.info(f"[OK] Observer agent initialized")
        logger.info(f"   Monitoring: {' | '.join(mode_info) if mode_info else 'None configured'}")

    def _init_github_monitoring(self):
        """Initialize GitHub monitoring if configured"""
        if not self.github_monitoring_enabled:
            return

        try:
            if hasattr(settings, 'GITHUB_TOKEN') and settings.GITHUB_TOKEN and \
               hasattr(settings, 'GITHUB_REPO') and settings.GITHUB_REPO:

                from github import Github

                self.github_client = Github(settings.GITHUB_TOKEN)
                self.github_repo = self.github_client.get_repo(settings.GITHUB_REPO)

                logger.info(f"[OK] GitHub monitoring initialized for {settings.GITHUB_REPO}")

        except ImportError:
            logger.warning("[WARN] PyGithub not installed - GitHub monitoring disabled")
            logger.warning("[WARN] Install with: pip install PyGithub")
        except Exception as e:
            logger.warning(f"[WARN] GitHub monitoring initialization failed: {e}")

    @staticmethod
    def start_metrics_server():
        start_http_server(9000)
        logger.info("[OK] Prometheus metrics server started on :9000")

    @staticmethod
    def safe_parse_ts(ts):
        try:
            return datetime.fromisoformat(ts)
        except Exception:
            return None

    def has_active_incident(self, incident_type: str) -> bool:
        now = datetime.now()
        last_seen = self.active_incidents.get(incident_type)

        if last_seen and (now - last_seen) < self.incident_dedup_window:
            return True

        self.active_incidents[incident_type] = now
        return False

    async def start_monitoring(self):
        """Start continuous monitoring (both local and GitHub)"""
        if self.monitoring:
            logger.warning("[OBSERVER] Monitoring already started")
            return

        self.monitoring = True

        # Initialize HTTP client for local monitoring
        if self.local_monitoring_enabled:
            self.http_client = aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=10)
            )

            # Start local monitoring loop
            self.monitoring_task = asyncio.create_task(self._local_monitoring_loop())
            logger.info("[OBSERVER] Local app monitoring started")

        # Start GitHub monitoring loop
        if self.github_monitoring_enabled:
            self.github_monitoring_task = asyncio.create_task(self._github_monitoring_loop())
            logger.info(f"[OBSERVER] GitHub CI/CD monitoring started for {settings.GITHUB_REPO}")

        logger.info("[OBSERVER] [OK] Production monitoring started")

    # ========================================================================
    # LOCAL APP MONITORING
    # ========================================================================

    async def _local_monitoring_loop(self):
        """Main local monitoring loop"""
        if not self.local_monitoring_enabled:
            return
        check_interval = getattr(settings, 'OBSERVER_CHECK_INTERVAL', 30)

        while self.monitoring:
            try:
                # Collect all metrics in parallel
                await asyncio.gather(
                    self._check_health_endpoints(),
                    self._collect_system_metrics(),
                    self._analyze_metrics(),
                    return_exceptions=True
                )

                # Wait before next check
                await asyncio.sleep(check_interval)

            except Exception as e:
                logger.error(f"[OBSERVER] Local monitoring loop error: {e}", exc_info=True)
                await asyncio.sleep(60)  # Back off on error

    @async_retry(max_attempts=3, delay=1.0)
    async def _check_health_endpoints(self):
        """Check all health endpoints"""
        tasks = [self._check_endpoint(endpoint) for endpoint in self.endpoints]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Process results
        for endpoint, result in zip(self.endpoints, results):
            if isinstance(result, Exception):
                await self._handle_endpoint_failure(endpoint, str(result))
            else:
                await self._process_endpoint_result(endpoint, result)

    async def _check_endpoint(self, endpoint: Dict[str, Any]) -> Dict[str, Any]:
        """Check single endpoint"""
        start_time = time.time()

        try:
            async with self.http_client.get(endpoint["url"]) as response:
                latency = (time.time() - start_time) * 1000  # ms

                # Update Prometheus metrics
                REQUEST_COUNT.labels(
                    endpoint=endpoint["name"],
                    method="GET",
                    status=response.status
                ).inc()

                REQUEST_LATENCY.labels(
                    endpoint=endpoint["name"]
                ).observe(latency / 1000)

                return {
                    "endpoint": endpoint["name"],
                    "url": endpoint["url"],
                    "status_code": response.status,
                    "latency_ms": latency,
                    "success": response.status == endpoint.get("expected_status", 200),
                    "timestamp": datetime.now().isoformat(),
                    "body": await response.text() if response.status != 200 else None
                }

        except asyncio.TimeoutError:
            latency = (time.time() - start_time) * 1000
            return {
                "endpoint": endpoint["name"],
                "url": endpoint["url"],
                "status_code": 0,
                "latency_ms": latency,
                "success": False,
                "error": "timeout",
                "timestamp": datetime.now().isoformat()
            }
        except Exception as e:
            latency = (time.time() - start_time) * 1000
            return {
                "endpoint": endpoint["name"],
                "url": endpoint["url"],
                "status_code": 0,
                "latency_ms": latency,
                "success": False,
                "error": str(e),
                "timestamp": datetime.now().isoformat()
            }

    async def _process_endpoint_result(self, endpoint: Dict[str, Any], result: Dict[str, Any]):
        """Process endpoint check result"""
        # Store in history
        self.metrics_history.append(result)
        self.health_check_history[endpoint["name"]].append(result)

        # Check for endpoint failure
        if not result["success"]:
            await self._trigger_incident(
                incident_type="endpoint_failure",
                severity="high",
                details={
                    "endpoint": endpoint["name"],
                    "url": endpoint["url"],
                    "status_code": result.get("status_code"),
                    "error": result.get("error", "Unknown error"),
                    "latency_ms": result.get("latency_ms")
                }
            )

        # Check for high latency
        elif result["latency_ms"] > self.latency_threshold:
            await self._trigger_incident(
                incident_type="high_latency",
                severity="medium",
                details={
                    "endpoint": endpoint["name"],
                    "latency_ms": result["latency_ms"],
                    "threshold_ms": self.latency_threshold
                }
            )

    async def _handle_endpoint_failure(self, endpoint: Dict[str, Any], error: str):
        """Handle endpoint check failure"""
        logger.error(f"[OBSERVER] Endpoint {endpoint['name']} check failed: {error}")

        await self._trigger_incident(
            incident_type="monitoring_failure",
            severity="medium",
            details={
                "endpoint": endpoint["name"],
                "error": error
            }
        )

    async def _collect_system_metrics(self):
        """Collect system metrics (CPU, memory, disk, network)"""
        try:
            # CPU usage
            cpu_percent = psutil.cpu_percent(interval=None)

            # Memory usage
            memory = psutil.virtual_memory()

            # Disk usage
            disk = psutil.disk_usage('/')

            # Network I/O
            net_io = psutil.net_io_counters()

            # Update metrics
            self.system_metrics.update({
                "cpu_percent": cpu_percent,
                "memory_percent": memory.percent,
                "disk_usage": disk.percent,
                "network_io": {
                    "bytes_sent": net_io.bytes_sent,
                    "bytes_recv": net_io.bytes_recv
                },
                "timestamp": datetime.now().isoformat()
            })

            # Check thresholds
            if cpu_percent > 80:
                await self._trigger_incident(
                    incident_type="high_cpu",
                    severity="medium",
                    details={"cpu_percent": cpu_percent, "threshold": 80}
                )

            if memory.percent > 85:
                await self._trigger_incident(
                    incident_type="high_memory",
                    severity="high",
                    details={"memory_percent": memory.percent, "threshold": 85}
                )

            if disk.percent > 90:
                await self._trigger_incident(
                    incident_type="high_disk_usage",
                    severity="high",
                    details={"disk_percent": disk.percent, "threshold": 90}
                )

        except Exception as e:
            logger.error(f"[OBSERVER] System metrics collection error: {e}")

    async def _analyze_metrics(self):
        """Analyze collected metrics for anomalies"""
        try:
            # Get recent metrics (last 5 minutes)
            cutoff_time = datetime.now() - timedelta(minutes=5)
            recent_metrics = [
                m for m in self.metrics_history
                if (t := self.safe_parse_ts(m["timestamp"])) and t > cutoff_time
            ]

            if not recent_metrics:
                return

            # Calculate error rate
            total_requests = len(recent_metrics)
            failed_requests = len([m for m in recent_metrics if not m.get("success", True)])

            if total_requests > 0:
                error_rate = (failed_requests / total_requests) * 100

                # Update Prometheus gauge
                ERROR_RATE.labels(service="target_app").set(error_rate)

                # Check threshold
                if error_rate > self.error_rate_threshold:
                    await self._trigger_incident(
                        incident_type="high_error_rate",
                        severity="critical",
                        details={
                            "error_rate": error_rate,
                            "threshold": self.error_rate_threshold,
                            "sample_size": total_requests,
                            "failed_requests": failed_requests
                        }
                    )

            # Calculate latency percentiles
            latencies = [m.get("latency_ms", 0) for m in recent_metrics if "latency_ms" in m]
            if latencies:
                p95 = calculate_percentile(latencies, 95)
                p99 = calculate_percentile(latencies, 99)

                # Update Prometheus gauges
                LATENCY_P95.labels(service="target_app", endpoint="all").set(p95/1000)

                # Check thresholds
                if p95 > self.latency_threshold:
                    await self._trigger_incident(
                        incident_type="high_p95_latency",
                        severity="medium",
                        details={
                            "p95_latency": p95,
                            "p99_latency": p99,
                            "threshold": self.latency_threshold,
                            "sample_size": len(latencies)
                        }
                    )

            # Update health score
            health = await self.calculate_health_score()
            HEALTH_SCORE.labels(service="target_app").set(health["health_score"])

        except Exception as e:
            logger.error(f"[OBSERVER] Metrics analysis error: {e}")

    # ========================================================================
    # GITHUB CI/CD MONITORING
    # ========================================================================

    async def _github_monitoring_loop(self):
        """GitHub CI/CD monitoring loop"""
        while self.monitoring and self.github_monitoring_enabled:
            try:
                await self._check_github_ci_status()
                await asyncio.sleep(self.github_check_interval)

            except Exception as e:
                logger.error(f"[OBSERVER] GitHub monitoring error: {e}", exc_info=True)
                await asyncio.sleep(60)

    async def _check_github_ci_status(self):
        """Check GitHub Actions for recent failures"""
        try:
            workflows = self.github_repo.get_workflow_runs()

            # Look at last 10 runs
            recent_runs = list(workflows)[:10]

            for run in recent_runs:
                # Skip if already processed
                if run.id in self.processed_runs:
                    continue

                # Only check completed runs
                if run.status != "completed":
                    continue

                # Check if failed
                if run.conclusion == "failure":
                    # ⭐ NEW: Check if we already have an active incident for this failure type
                    if await self._has_active_incident_for_run(run):
                        logger.info(f"[OBSERVER] Skipping Run #{run.run_number} - already being handled")
                        self.processed_runs.add(run.id)
                        continue

                    logger.warning(f"[OBSERVER] GitHub CI failure detected: Run #{run.run_number}")

                    # Mark as processed
                    self.processed_runs.add(run.id)

                    # Trigger incident
                    await self._handle_github_ci_failure(run)

                # Also mark successful runs as processed
                if run.conclusion == "success":
                    self.processed_runs.add(run.id)

            # Cleanup old processed runs (keep last 100)
            if len(self.processed_runs) > 100:
                self.processed_runs = set(list(self.processed_runs)[-100:])

        except Exception as e:
            logger.error(f"[OBSERVER] Error checking GitHub CI status: {e}")

    async def _has_active_incident_for_run(self, run) -> bool:
        """
        Check if we already have an active incident for this type of failure.

        This prevents duplicate incidents for the same bug across multiple CI runs.
        """
        # Check if planner has any active incidents of type "ci_failure"
        if hasattr(self.planner, 'active_incidents'):
            for incident_id, incident_state in self.planner.active_incidents.items():
                incident_data = incident_state.get('incident_data', {})

                # If there's already an active CI failure incident, don't create another
                if incident_data.get('type') == 'ci_failure':
                    metadata = incident_data.get('metadata', {})

                    # Check if it's for the same branch
                    if metadata.get('branch') == run.head_branch:
                        return True

        return False

    async def _handle_github_ci_failure(self, workflow_run):
        """Handle a GitHub CI failure"""
        try:
            # NEW: Check if already processed
            from core.database import get_session, Incident
            from sqlalchemy import select

            async with get_session() as session:
                # Check if we processed this run
                result = await session.execute(
                    select(Incident).where(
                        Incident.incident_metadata.contains({"workflow_run_id": workflow_run.id})
                    )
                )
                existing = result.scalar_one_or_none()

                if existing:
                    logger.info(f"[OBSERVER] Skipping run #{workflow_run.run_number} - already processed as {existing.id}")
                    self.processed_runs.add(workflow_run.id)
                    return

                # Check for active incident on same branch
                result = await session.execute(
                    select(Incident).where(
                        Incident.type == "ci_failure",
                        Incident.status.in_(["detected", "analyzing", "fixing"]),
                        Incident.incident_metadata.contains({"branch": workflow_run.head_branch})
                    )
                )
                active = result.scalar_one_or_none()

                if active:
                    logger.info(f"[OBSERVER] Active incident {active.id} handling branch {workflow_run.head_branch}")
                    self.processed_runs.add(workflow_run.id)
                    return

            # KEEP ALL YOUR EXISTING CODE BELOW
            # Get commit info
            commit = self.github_repo.get_commit(workflow_run.head_sha)

            # Get jobs to find which test failed
            jobs = await self._get_workflow_run_jobs_raw(workflow_run.id)

            failed_job = None
            error_details = ""
            failed_file = "app/main.py"  # Default

            for job in jobs:
                if job.get("conclusion") == "failure":
                    failed_job = job

                    # Get error from job steps
                    for step in job.get("steps", []):
                        if step.get("conclusion") == "failure":
                            step_name = step.get("name", "unknown-step")
                            error_details += f"\nFailed step: {step_name}\n"

                            # ⭐ NEW: Try to extract file path from error
                            # Look for patterns like "tests/test_api.py" or "app.py"
                            import re

                            # Common patterns in pytest output
                            file_patterns = [
                                r'ERROR collecting ([\w/\.]+\.py)',
                                r'FAILED ([\w/\.]+\.py)',
                                r'File "([\w/\.]+\.py)"',
                                r'in ([\w/\.]+\.py)',
                            ]

                            if "pytest" in job.get("name", "").lower():
                                failed_file = "app/main.py"

                    break

            # Create incident data
            incident_data = {
                "type": "ci_failure",
                "severity": "high",
                "source": "github_ci",
                "error_message": f"CI pipeline failed on {workflow_run.head_branch}",
                "description": f"Workflow '{workflow_run.name}' failed at commit {workflow_run.head_sha[:7]}\n{error_details}",
                "file_path": failed_file,  # ⭐ ADD THIS
                "metadata": {
                    "workflow_run_id": workflow_run.id,
                    "workflow_name": workflow_run.name,
                    "run_number": workflow_run.run_number,
                    "commit_sha": workflow_run.head_sha,
                    "commit_message": commit.commit.message,
                    "branch": workflow_run.head_branch,
                    "repository": settings.GITHUB_REPO,
                    "run_url": workflow_run.html_url,
                    "failed_job": failed_job.get("name") if failed_job else "unknown",
                    "failed_file": failed_file  # ⭐ ADD THIS
                },
                "logs_url": workflow_run.logs_url
            }

            logger.info(f"[OBSERVER] Triggering GitHub CI incident for run #{workflow_run.run_number}")

            # Log activity
            await log_agent_activity(
                agent_name="observer",
                action="github_ci_failure_detected",
                status="success",
                message=f"Detected CI failure in {workflow_run.name}",
                metadata=incident_data["metadata"]
            )

            # Trigger healing workflow through planner
            await self.planner.process_incident(incident_data)

        except Exception as e:
            logger.error(f"[OBSERVER] Error handling GitHub CI failure: {e}", exc_info=True)

    # ========================================================================
    # INCIDENT TRIGGERING (COMMON FOR BOTH MODES)
    # ========================================================================

    async def _trigger_incident(
        self,
        incident_type: str,
        severity: str,
        details: Dict[str, Any]
    ):
        """Trigger a new incident (local monitoring)"""
        # Check alert cooldown
        if self.has_active_incident(incident_type):
            logger.info(f"[OBSERVER] Skipping duplicate incident type: {incident_type}")
            return

        alert_key = f"{incident_type}_{details.get('endpoint', 'global')}"
        last_alert = self.last_alerts.get(alert_key)

        if last_alert and datetime.now() - last_alert < self.alert_cooldown:
            logger.debug(f"[OBSERVER] Skipping alert {alert_key} (cooldown)")
            return

        # Create incident data
        incident_data = {
            "type": incident_type,
            "severity": severity,
            "error_message": f"{incident_type.replace('_', ' ').title()} detected",
            "metadata": {
                "system": self.system_metrics,
                "details": details
            }
        }

        # Add specific details
        if "endpoint" in details:
            incident_data["function_name"] = details["endpoint"]

        # Trigger planner
        incident_id = await self.planner.process_incident(incident_data)

        # Update last alert time
        self.last_alerts[alert_key] = datetime.now()

        logger.warning(f"[OBSERVER] [ALERT] Incident triggered: {incident_type} - {severity} (ID: {incident_id})")

        self.error_history.append({
            "type": incident_type,
            "severity": severity,
            "timestamp": datetime.now().isoformat()
        })

        # Log activity
        await log_agent_activity(
            agent_name="observer",
            action="incident_detected",
            status="success",
            incident_id=incident_id,
            message=f"{incident_type} incident detected",
            metadata=details
        )

    # ========================================================================
    # HEALTH & METRICS
    # ========================================================================

    async def _get_workflow_run_jobs_raw(self, run_id: int):
        """
        Fetch workflow run jobs using raw GitHub REST API.
        Works across all PyGithub versions.
        """
        url = f"/repos/{self.github_repo.full_name}/actions/runs/{run_id}/jobs"
        headers, data = self.github_client._Github__requester.requestJsonAndCheck(
            "GET", url
        )
        return data.get("jobs", [])

    async def calculate_health_score(
        self,
        baseline_metrics: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """Calculate health score (0-100) based on current metrics"""
        try:
            # Get recent metrics (last 2 minutes)
            cutoff_time = datetime.now() - timedelta(minutes=2)
            recent_metrics = [
                m for m in self.metrics_history
                if (t := self.safe_parse_ts(m["timestamp"])) and t > cutoff_time
            ]

            if not recent_metrics:
                return {
                    "health_score": 100.0,
                    "metrics": {},
                    "status": "no_data"
                }

            # Calculate error rate
            total = len(recent_metrics)
            successes = len([m for m in recent_metrics if m.get("success", False)])
            error_rate = ((total - successes) / total * 100) if total > 0 else 0

            # Calculate latency
            latencies = [m.get("latency_ms", 0) for m in recent_metrics if "latency_ms" in m]
            avg_latency = sum(latencies) / len(latencies) if latencies else 0

            # Calculate component scores
            error_score = max(0, 100 - error_rate * 2)  # 50% error = 0 score
            latency_score = max(0, 100 - (avg_latency / 50))  # 5s = 0 score

            # System metrics score
            cpu_score = max(0, 100 - self.system_metrics["cpu_percent"])
            memory_score = max(0, 100 - self.system_metrics["memory_percent"])

            # Weighted health score
            health_score = (
                error_score * 0.4 +
                latency_score * 0.3 +
                cpu_score * 0.15 +
                memory_score * 0.15
            )

            # Ensure bounds
            health_score = max(0, min(100, health_score))

            return {
                "health_score": round(health_score, 2),
                "metrics": {
                    "error_rate": round(error_rate, 2),
                    "avg_latency_ms": round(avg_latency, 2),
                    "cpu_percent": round(self.system_metrics["cpu_percent"], 2),
                    "memory_percent": round(self.system_metrics["memory_percent"], 2),
                    "sample_size": total
                },
                "status": "healthy" if health_score >= 80 else "unhealthy"
            }

        except Exception as e:
            logger.error(f"[OBSERVER] Health score calculation error: {e}")
            return {
                "health_score": 50.0,
                "metrics": {},
                "status": "error",
                "error": str(e)
            }

    async def get_metrics_summary(self, time_range_minutes: int = 5) -> Dict[str, Any]:
        """Get metrics summary for time range"""
        cutoff_time = datetime.now() - timedelta(minutes=time_range_minutes)
        recent_metrics = [
            m for m in self.metrics_history
            if (t := self.safe_parse_ts(m["timestamp"])) and t > cutoff_time
        ]

        if not recent_metrics:
            return {"error": "No metrics available"}

        # Calculate statistics
        latencies = [m.get("latency_ms", 0) for m in recent_metrics if "latency_ms" in m]
        total = len(recent_metrics)
        successes = len([m for m in recent_metrics if m.get("success", False)])

        summary = {
            "time_range_minutes": time_range_minutes,
            "total_requests": total,
            "successful_requests": successes,
            "failed_requests": total - successes,
            "error_rate": round(((total - successes) / total) * 100, 2) if total > 0 else 0,
            "latency_stats": {
                "avg": round(sum(latencies) / len(latencies), 2) if latencies else 0,
                "p95": round(calculate_percentile(latencies, 95), 2) if latencies else 0,
                "p99": round(calculate_percentile(latencies, 99), 2) if latencies else 0,
                "max": round(max(latencies), 2) if latencies else 0
            },
            "system_metrics": self.system_metrics
        }

        # Add GitHub info if enabled
        if self.github_monitoring_enabled:
            summary["github"] = {
                "repository": settings.GITHUB_REPO,
                "processed_runs": len(self.processed_runs)
            }

        return summary

    async def health_check(self) -> Dict[str, Any]:
        """Health check for observer agent"""
        health = {
            "status": "healthy" if self.monitoring else "paused",
            "is_monitoring": self.monitoring,
            "metrics_collected": len(self.metrics_history),
            "system_metrics": self.system_metrics,
            "monitoring_modes": {
                "local": self.local_monitoring_enabled,
                "github": self.github_monitoring_enabled
            }
        }

        if self.local_monitoring_enabled:
            health["endpoints_monitored"] = len(self.endpoints)

        if self.github_monitoring_enabled:
            health["github_repository"] = settings.GITHUB_REPO
            health["github_processed_runs"] = len(self.processed_runs)

        return health

    async def pause(self):
        """Pause monitoring"""
        self.monitoring = False

        if self.monitoring_task:
            self.monitoring_task.cancel()
            try:
                await self.monitoring_task
            except asyncio.CancelledError:
                pass

        if self.github_monitoring_task:
            self.github_monitoring_task.cancel()
            try:
                await self.github_monitoring_task
            except asyncio.CancelledError:
                pass

        logger.info("[OBSERVER] Monitoring paused")

    async def resume(self):
        """Resume monitoring"""
        await self.start_monitoring()

    async def cleanup(self):
        """Cleanup resources"""
        logger.info("[CLEANUP] Cleaning up observer agent")

        self.monitoring = False

        if self.monitoring_task:
            self.monitoring_task.cancel()
            try:
                await self.monitoring_task
            except asyncio.CancelledError:
                pass

        if self.github_monitoring_task:
            self.github_monitoring_task.cancel()
            try:
                await self.github_monitoring_task
            except asyncio.CancelledError:
                pass

        if self.http_client:
            await self.http_client.close()

        # Clear history
        self.metrics_history.clear()
        self.error_history.clear()
        self.health_check_history.clear()
        self.processed_runs.clear()