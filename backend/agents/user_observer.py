"""
User-Specific Observer Agent
Monitors a single user's GitHub repository for CI/CD failures
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from collections import deque

from core.database import log_agent_activity, get_session, Incident, UserConfiguration
from core.tools import async_retry
from sqlalchemy import select

logger = logging.getLogger(__name__)


class UserObserverAgent:
    """
    Observer agent for a single user's repository
    Each user gets their own instance with isolated monitoring
    """

    def __init__(
        self,
        user_id: str,
        username: str,
        repository: str,
        github_token: str,
        planner,
        gemini_api_key: str = None
    ):
        """
        Initialize user-specific observer

        Args:
            user_id: User's unique ID
            username: GitHub username
            repository: Full repo name (owner/repo)
            github_token: User's GitHub access token
            planner: Planner agent instance
            gemini_api_key: User's Gemini API key
        """
        self.user_id = user_id
        self.username = username
        self.repository = repository
        self.github_token = github_token
        self.planner = planner
        self.gemini_api_key = gemini_api_key

        # GitHub client
        self.github_client = None
        self.github_repo = None

        # Initialize GitHub
        self._init_github()

        # Monitoring state
        self.monitoring = False
        self.monitoring_task = None
        self.processed_runs = set()  # Track processed CI runs
        self.github_check_interval = 60  # Check every 60s

        # Incident deduplication
        self.active_incidents = {}
        self.incident_dedup_window = timedelta(seconds=60)

        logger.info(f"[USER-OBSERVER] Initialized for {username}/{repository}")

    def _init_github(self):
        """Initialize GitHub client for this user's repo"""
        try:
            from github import Github

            self.github_client = Github(self.github_token)
            self.github_repo = self.github_client.get_repo(self.repository)

            logger.info(f"[USER-OBSERVER] GitHub initialized for {self.repository}")

        except ImportError:
            logger.error("[USER-OBSERVER] PyGithub not installed")
            raise
        except Exception as e:
            logger.error(f"[USER-OBSERVER] GitHub init failed for {self.repository}: {e}")
            raise

    def _ci_fingerprint(self, workflow_run, failed_job: str, failed_file: str) -> str:
        """Generate unique fingerprint for CI failure"""
        return (
            f"ci|{self.user_id}|{self.repository}|"
            f"{workflow_run.head_branch}|"
            f"{workflow_run.head_sha}|"
            f"{failed_job}|{failed_file}"
        )

    async def start_monitoring(self):
        """Start monitoring this user's repository"""
        if self.monitoring:
            logger.warning(f"[USER-OBSERVER] Already monitoring {self.repository}")
            return

        self.monitoring = True
        self.monitoring_task = asyncio.create_task(self._monitoring_loop())

        logger.info(f"[USER-OBSERVER] Started monitoring {self.repository} for {self.username}")

    async def stop_monitoring(self):
        """Stop monitoring"""
        self.monitoring = False

        if self.monitoring_task:
            self.monitoring_task.cancel()
            try:
                await self.monitoring_task
            except asyncio.CancelledError:
                pass

        logger.info(f"[USER-OBSERVER] Stopped monitoring {self.repository}")

    async def _monitoring_loop(self):
        """Main monitoring loop"""
        while self.monitoring:
            try:
                await self._check_github_ci_status()
                await asyncio.sleep(self.github_check_interval)

            except Exception as e:
                logger.error(f"[USER-OBSERVER] Monitoring error for {self.repository}: {e}", exc_info=True)
                await asyncio.sleep(60)

    async def _check_github_ci_status(self):
        """Check GitHub Actions for failures - ONLY process latest failed run"""
        try:
            # Get workflow runs
            runs = sorted(
                self.github_repo.get_workflow_runs(),
                key=lambda r: r.created_at,
                reverse=True  # newest first
            )

            default_branch = self.github_repo.default_branch

            # Find ONLY the LATEST failed run on default branch
            latest_failed_run = None
            latest_success_run = None

            for run in runs:
                if run.status != "completed":
                    continue

                if run.conclusion == "failure" and latest_failed_run is None:
                    latest_failed_run = run
                    continue

                if (
                    run.conclusion == "success"
                    and run.head_branch == default_branch
                    and latest_success_run is None
                ):
                    latest_success_run = run

            # If no failed run, mark successful runs and return
            if not latest_failed_run:
                if latest_success_run and latest_success_run.id not in self.processed_runs:
                    self.processed_runs.add(latest_success_run.id)
                    logger.debug(f"[USER-OBSERVER] Latest run is successful for {self.username}")
                return

            # Process ONLY if this is a NEW failure (not already processed)
            if latest_failed_run.id in self.processed_runs:
                logger.debug(f"[USER-OBSERVER] Latest failed run #{latest_failed_run.run_number} already processed")
                return

            # Check if there's a successful run AFTER this failure
            # (means the failure was already fixed)
            if latest_success_run and latest_success_run.created_at > latest_failed_run.created_at:
                logger.info(
                    f"[USER-OBSERVER] Skipping run #{latest_failed_run.run_number} - "
                    f"already fixed by successful run #{latest_success_run.run_number}"
                )
                self.processed_runs.add(latest_failed_run.id)
                return

            # Check for duplicate in database
            if await self._is_duplicate_incident(latest_failed_run):
                logger.info(
                    f"[USER-OBSERVER] Skipping run #{latest_failed_run.run_number} - "
                    f"incident already exists for this failure"
                )
                self.processed_runs.add(latest_failed_run.id)
                return

            # This is a NEW, LATEST failure - process it!
            logger.warning(
                f"[USER-OBSERVER] CI failure detected for {self.username}: "
                f"Run #{latest_failed_run.run_number} (latest)"
            )

            # Mark as processed
            self.processed_runs.add(latest_failed_run.id)

            # Handle the failure
            await self._handle_ci_failure(latest_failed_run)

            # Cleanup old processed runs (keep last 100)
            if len(self.processed_runs) > 100:
                self.processed_runs = set(list(self.processed_runs)[-100:])

        except Exception as e:
            logger.error(f"[USER-OBSERVER] Error checking CI for {self.repository}: {e}")

    async def _is_duplicate_incident(self, run, fingerprint: str = None) -> bool:
        """Check if incident already exists for this run"""
        async for session in get_session():
            # If fingerprint provided, use it for precise matching
            if fingerprint:
                result = await session.execute(
                    select(Incident).where(
                        Incident.user_id == self.user_id,
                        Incident.type == "ci_failure",
                        Incident.incident_metadata.contains({
                            "fingerprint": fingerprint
                        })
                    )
                )
                if result.scalar_one_or_none():
                    return True
            else:
                # Fallback: check by workflow_run_id
                result = await session.execute(
                    select(Incident).where(
                        Incident.user_id == self.user_id,
                        Incident.type == "ci_failure",
                        Incident.incident_metadata.contains({
                            "workflow_run_id": run.id
                        })
                    )
                )
                if result.scalar_one_or_none():
                    return True

            return False

    async def _handle_ci_failure(self, workflow_run):
        """Handle GitHub CI failure"""
        try:
            # Get commit info
            commit = self.github_repo.get_commit(workflow_run.head_sha)

            # Get failed job details
            jobs = await self._get_workflow_jobs(workflow_run.id)

            failed_job = None
            error_details = ""
            failed_file = "app/main.py"

            for job in jobs:
                if job.get("conclusion") == "failure":
                    failed_job = job

                    for step in job.get("steps", []):
                        if step.get("conclusion") == "failure":
                            step_name = step.get("name", "unknown")
                            error_details += f"\nFailed step: {step_name}\n"

                    break

            # Generate fingerprint
            failed_job_name = failed_job.get("name") if failed_job else "unknown"
            fingerprint = self._ci_fingerprint(
                workflow_run,
                failed_job_name,
                failed_file
            )

            # Check for duplicate with real fingerprint
            if await self._is_duplicate_incident(workflow_run, fingerprint):
                logger.info(
                    f"[USER-OBSERVER] Duplicate CI failure skipped "
                    f"(fingerprint match) for {self.username}"
                )
                self.processed_runs.add(workflow_run.id)
                return

            # Create incident data
            incident_data = {
                "user_id": self.user_id,  # Critical: Link to user
                "type": "ci_failure",
                "severity": "high",
                "source": "github_ci",
                "error_message": f"CI pipeline failed on {workflow_run.head_branch}",
                "description": f"Workflow '{workflow_run.name}' failed at commit {workflow_run.head_sha[:7]}\n{error_details}",
                "file_path": failed_file,
                "metadata": {
                    "workflow_run_id": workflow_run.id,
                    "workflow_name": workflow_run.name,
                    "run_number": workflow_run.run_number,
                    "commit_sha": workflow_run.head_sha,
                    "commit_message": commit.commit.message,
                    "branch": workflow_run.head_branch,
                    "repository": self.repository,
                    "run_url": workflow_run.html_url,
                    "failed_job": failed_job_name,
                    "failed_file": failed_file,
                    "fingerprint": fingerprint,
                    "user_id": self.user_id,  # Additional tracking
                    "username": self.username
                }
            }

            logger.info(f"[USER-OBSERVER] Triggering incident for {self.username}: {workflow_run.name}")

            # Log activity
            await log_agent_activity(
                agent_name="user_observer",
                action="github_ci_failure_detected",
                status="success",
                message=f"Detected CI failure for {self.username} in {workflow_run.name}",
                metadata=incident_data["metadata"]
            )

            # Trigger planner with user's Gemini key
            await self._trigger_healing(incident_data)

        except Exception as e:
            logger.error(f"[USER-OBSERVER] Error handling CI failure for {self.username}: {e}", exc_info=True)

    async def _trigger_healing(self, incident_data: dict):
        """Trigger healing workflow with user's credentials"""
        try:
            fixer = getattr(self.planner, "fixer", None)

            if self.gemini_api_key and fixer is not None:
                # Store original key
                original_key = getattr(fixer, "gemini_api_key", None)

                # Temporarily use user's key
                fixer.gemini_api_key = self.gemini_api_key

                # Process incident
                await self.planner.process_incident(incident_data)

                # Restore original key
                if original_key:
                    fixer.gemini_api_key = original_key
            else:
                # Use default planner
                await self.planner.process_incident(incident_data)

        except Exception as e:
            logger.error(
                f"[USER-OBSERVER] Healing trigger failed for {self.username}: {e}",
                exc_info=True
            )

    async def _get_workflow_jobs(self, run_id: int):
        """Get workflow run jobs"""
        try:
            url = f"/repos/{self.github_repo.full_name}/actions/runs/{run_id}/jobs"
            headers, data = self.github_client._Github__requester.requestJsonAndCheck("GET", url)
            return data.get("jobs", [])
        except Exception as e:
            logger.error(f"[USER-OBSERVER] Error getting jobs: {e}")
            return []

    async def health_check(self) -> Dict[str, Any]:
        """Health check for this observer"""
        return {
            "user_id": self.user_id,
            "username": self.username,
            "repository": self.repository,
            "monitoring": self.monitoring,
            "processed_runs": len(self.processed_runs)
        }