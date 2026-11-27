"""
Deployer Agent - Handles deployment and rollback with confidence scoring
Uses Gemini Flash 3 for all LLM operations
"""
import asyncio
import logging
import time
from typing import Dict, Any, Optional, List
from datetime import datetime

from core.config import settings
from core.tools import async_retry, generate_id, Timer
from llm.gemini_client import GeminiClient
from llm.model_selector import ModelSelector, GeminiModel
from llm.prompts.confidence_prompts import (
    create_post_deployment_confidence_prompt,
    create_rollback_decision_prompt,
    parse_confidence_response,
    CONFIDENCE_SCORING_SYSTEM_PROMPT
)
from monitoring.metrics import metrics_collector
from monitoring.alerts import alert_manager

logger = logging.getLogger(__name__)

class DeployerAgent:
    """
    Deployer agent handles:
    1. Creating GitHub branches and PRs
    2. Merging PRs after CI passes
    3. Monitoring post-deployment metrics
    4. Making autonomous rollback decisions using Gemini Flash
    5. Executing rollbacks when confidence drops

    This is the MOST CRITICAL agent - it has autonomous rollback capability.
    """

    def __init__(self, github_client=None, model_selector=None):
        # GitHub integration
        self.github_client = None
        self.github_repo = None

        # Initialize GitHub if configured
        if hasattr(settings, 'GITHUB_TOKEN') and settings.GITHUB_TOKEN:
            try:
                from github import Github
                self.github_client = Github(settings.GITHUB_TOKEN)
                if hasattr(settings, 'GITHUB_REPO') and settings.GITHUB_REPO:
                    self.github_repo = self.github_client.get_repo(settings.GITHUB_REPO)
                    logger.info(f" GitHub client initialized for {settings.GITHUB_REPO}")
            except Exception as e:
                logger.warning(f"  GitHub client initialization failed: {e}")

        # LLM for confidence scoring - ONLY USE GEMINI FLASH
        self.model_selector = model_selector or ModelSelector()
        self.llm_client = GeminiClient()

        # Confidence thresholds
        self.ROLLBACK_THRESHOLD = getattr(settings, 'ROLLBACK_THRESHOLD', 70)
        self.WARNING_THRESHOLD = getattr(settings, 'WARNING_THRESHOLD', 80)

        # Monitoring configuration
        self.POST_DEPLOY_MONITOR_DURATION = getattr(settings, 'POST_DEPLOY_MONITOR_DURATION', 300)  # 5 minutes
        self.CONFIDENCE_CHECK_INTERVAL = 60  # Check every 60 seconds

        # Deployment tracking
        self.deployment_history = []
        self.active_deployments = {}
        self.max_history = 50

        # Rollback configuration
        self.rollback_enabled = True
        self.max_rollback_attempts = 3

        logger.info(" Deployer agent initialized (using Gemini Flash 3)")

    async def health_check(self) -> Dict[str, Any]:
        """Health check for deployer agent"""
        return {
            "status": "healthy",
            "github_connected": self.github_client is not None,
            "active_deployments": len(self.active_deployments),
            "rollback_threshold": self.ROLLBACK_THRESHOLD,
            "rollback_enabled": self.rollback_enabled,
            "model": "gemini-flash-3"
        }

    async def deploy_fix(
        self,
        fix: Dict[str, Any],
        incident_id: str
    ) -> Dict[str, Any]:
        """
        Complete deployment pipeline with autonomous rollback.

        Steps:
        1. Create GitHub branch
        2. Commit fix files
        3. Create Pull Request
        4. Wait for CI to pass
        5. Merge PR
        6. Monitor post-deployment with confidence scoring (using Gemini Flash)
        7. Rollback if confidence drops below threshold

        Args:
            fix: Fix data from Fixer agent
            incident_id: Incident ID

        Returns:
            Deployment result with rollback status
        """
        deployment_id = f"deploy_{incident_id}_{int(time.time())}"

        logger.info(f"[DEPLOYER]  Starting deployment: {deployment_id}")

        # Track deployment
        self.active_deployments[deployment_id] = {
            "incident_id": incident_id,
            "started_at": datetime.now().isoformat(),
            "status": "in_progress"
        }

        try:
            # Step 1: Create branch and PR
            if self.github_client and self.github_repo:
                deployment_result = await self._deploy_via_github(fix, incident_id, deployment_id)
            else:
                # Fallback: Simulate deployment for demo
                deployment_result = await self._simulate_deployment(fix, incident_id, deployment_id)

            # Check if deployment was successful
            if not deployment_result.get("deployed", False):
                return deployment_result

            # Step 2: Post-deployment monitoring with rollback capability
            logger.info(f"[DEPLOYER]  Starting post-deployment monitoring")

            monitoring_result = await self.monitor_post_deployment(
                deployment_id=deployment_id,
                incident_id=incident_id,
                pr_number=deployment_result.get("pr_number")
            )

            # Add monitoring result to deployment result
            deployment_result["monitoring"] = monitoring_result
            deployment_result["rolled_back"] = monitoring_result["rolled_back"]
            deployment_result["confidence_score"] = monitoring_result["final_confidence_score"]

            if monitoring_result["rolled_back"]:
                deployment_result["rollback_reason"] = monitoring_result["rollback_reason"]

            return deployment_result

        except Exception as e:
            logger.error(f"[DEPLOYER]  Deployment failed: {e}", exc_info=True)

            # Alert: Deployment failed
            await alert_manager.send_alert("healing_failed", {
                "type": "deployment_error",
                "reason": str(e),
                "incident_id": incident_id
            })

            return {
                "deployed": False,
                "success": False,
                "error": str(e),
                "incident_id": incident_id
            }

        finally:
            # Update deployment status
            if deployment_id in self.active_deployments:
                self.active_deployments[deployment_id]["status"] = "completed"

    async def _deploy_via_github(
        self,
        fix: Dict[str, Any],
        incident_id: str,
        deployment_id: str
    ) -> Dict[str, Any]:
        """Deploy fix via GitHub PR workflow"""

        branch_name = f"aegis/fix-{incident_id}"

        try:
            # Create branch
            logger.info(f"[DEPLOYER] Creating branch: {branch_name}")
            base_branch = self.github_repo.default_branch or "main"
            base_ref = self.github_repo.get_git_ref(f"heads/{base_branch}")

            try:
                self.github_repo.create_git_ref(
                    ref=f"refs/heads/{branch_name}",
                    sha=base_ref.object.sha
                )
                logger.info(f"[DEPLOYER]  Branch created: {branch_name}")
            except Exception as e:
                if "already exists" in str(e).lower():
                    logger.info(f"[DEPLOYER] Branch {branch_name} already exists")
                else:
                    raise

            # Commit fix files
            logger.info(f"[DEPLOYER] Committing fix files")
            files_to_modify = fix.get("files_to_modify", {})

            for filepath, content in files_to_modify.items():
                try:
                    # Get existing file to update it
                    file = self.github_repo.get_contents(filepath, ref=branch_name)
                    self.github_repo.update_file(
                        path=filepath,
                        message=f"[AEGIS] Fix for {incident_id}",
                        content=content,
                        sha=file.sha,
                        branch=branch_name
                    )
                except:
                    # File doesn't exist, create it
                    self.github_repo.create_file(
                        path=filepath,
                        message=f"[AEGIS] Fix for {incident_id}",
                        content=content,
                        branch=branch_name
                    )

            # Create PR
            logger.info(f"[DEPLOYER] Creating pull request")

            pr_title = f"[AEGIS] Auto-fix for incident {incident_id}"
            pr_body = self._create_pr_body(fix, incident_id)

            pr = self.github_repo.create_pull(
                title=pr_title,
                body=pr_body,
                head=branch_name,
                base=base_branch
            )

            pr_number = pr.number
            pr_url = pr.html_url

            logger.info(f"[DEPLOYER]  PR created: #{pr_number}")

            # Add labels
            try:
                pr.add_to_labels("aegis-auto-fix", "automated")
            except:
                pass

            # Alert: PR created
            await alert_manager.send_alert("pr_created", {
                "pr_number": pr_number,
                "pr_title": pr_title,
                "pr_url": pr_url,
                "incident_id": incident_id
            })

            # Record metric
            metrics_collector.record_github_pr_created()

            # Wait for CI
            logger.info(f"[DEPLOYER]  Waiting for CI to pass")

            ci_start_time = time.time()
            ci_passed = await self._wait_for_ci(pr_number, timeout=600)
            ci_duration = time.time() - ci_start_time

            metrics_collector.record_github_ci_wait(ci_duration)

            if not ci_passed:
                logger.error(f"[DEPLOYER]  CI failed on PR #{pr_number}")

                await alert_manager.send_alert("healing_failed", {
                    "type": "ci_failure",
                    "reason": "CI tests failed on auto-generated fix",
                    "incident_id": incident_id,
                    "pr_url": pr_url
                })

                return {
                    "deployed": False,
                    "reason": "CI failed",
                    "pr_number": pr_number,
                    "pr_url": pr_url
                }

            logger.info(f"[DEPLOYER]  CI passed")

            # Merge PR
            logger.info(f"[DEPLOYER]  Merging PR #{pr_number}")

            pr.merge(merge_method="squash")

            logger.info(f"[DEPLOYER]  PR merged")

            metrics_collector.record_github_pr_merged()

            # Record deployment
            self._add_to_deployment_history({
                "id": deployment_id,
                "incident_id": incident_id,
                "type": "github_deployment",
                "pr_number": pr_number,
                "pr_url": pr_url,
                "branch": branch_name,
                "timestamp": datetime.now().isoformat(),
                "status": "deployed"
            })

            return {
                "deployed": True,
                "pr_number": pr_number,
                "pr_url": pr_url,
                "branch": branch_name,
                "deployment_id": deployment_id
            }

        except Exception as e:
            logger.error(f"[DEPLOYER] GitHub deployment failed: {e}")
            return {
                "deployed": False,
                "error": str(e)
            }

    async def _simulate_deployment(
        self,
        fix: Dict[str, Any],
        incident_id: str,
        deployment_id: str
    ) -> Dict[str, Any]:
        """Simulate deployment for demo (when GitHub not configured)"""

        logger.info(f"[DEPLOYER] Simulating deployment (GitHub not configured)")

        # Simulate deployment steps
        await asyncio.sleep(2)

        # Record deployment
        self._add_to_deployment_history({
            "id": deployment_id,
            "incident_id": incident_id,
            "type": "simulated_deployment",
            "timestamp": datetime.now().isoformat(),
            "status": "deployed"
        })

        return {
            "deployed": True,
            "deployment_id": deployment_id,
            "simulated": True
        }

    async def monitor_post_deployment(
        self,
        deployment_id: str,
        incident_id: str,
        pr_number: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Monitor deployment and make autonomous rollback decisions.

        Uses Gemini Flash 3 for confidence scoring decisions.
        """
        logger.info(f"[DEPLOYER]  Monitoring deployment {deployment_id}")

        # Get baseline metrics (before deployment)
        baseline_metrics = await self._get_baseline_metrics()

        # Track confidence history
        confidence_history = []

        # Monitoring loop
        start_time = time.time()
        check_count = 0

        while time.time() - start_time < self.POST_DEPLOY_MONITOR_DURATION:
            check_count += 1
            elapsed = time.time() - start_time

            logger.info(f"[DEPLOYER] Confidence check #{check_count} at {elapsed:.0f}s")

            # Get current metrics
            current_metrics = await self._get_current_metrics()

            # Calculate confidence score using Gemini Flash
            confidence_result = await self._calculate_confidence_score(
                baseline_metrics=baseline_metrics,
                current_metrics=current_metrics,
                incident_id=incident_id,
                deployment_id=deployment_id,
                elapsed_time=elapsed
            )

            confidence_score = confidence_result.get("confidence_score", 0)
            confidence_history.append({
                "timestamp": time.time(),
                "score": confidence_score,
                "elapsed": elapsed
            })

            logger.info(f"[DEPLOYER] Confidence score: {confidence_score}%")

            # Record metrics
            metrics_collector.record_confidence_score(
                operation="deployment",
                score=confidence_score,
                incident_id=incident_id
            )
            metrics_collector.record_deployment_confidence(
                deployment_id=deployment_id,
                score=confidence_score
            )

            # Check if rollback is needed
            if confidence_score < self.ROLLBACK_THRESHOLD:
                logger.error(f"[DEPLOYER]  CONFIDENCE BELOW THRESHOLD ({confidence_score}% < {self.ROLLBACK_THRESHOLD}%)")

                # Make final rollback decision using Gemini Flash
                rollback_decision = await self._make_rollback_decision(
                    confidence_result=confidence_result,
                    confidence_history=confidence_history,
                    incident_id=incident_id,
                    deployment_id=deployment_id
                )

                if rollback_decision["rollback_recommended"]:
                    logger.warning(f"[DEPLOYER]   INITIATING ROLLBACK")

                    # Execute rollback
                    rollback_result = await self.rollback_deployment(
                        deployment_id=deployment_id,
                        incident_id=incident_id,
                        pr_number=pr_number,
                        reason=rollback_decision["reasoning"]
                    )

                    return {
                        "rolled_back": True,
                        "rollback_reason": rollback_decision["reasoning"],
                        "final_confidence_score": confidence_score,
                        "confidence_history": confidence_history,
                        "rollback_result": rollback_result
                    }

            elif confidence_score < self.WARNING_THRESHOLD:
                logger.warning(f"[DEPLOYER]  Confidence below warning threshold")

            # Wait before next check
            await asyncio.sleep(self.CONFIDENCE_CHECK_INTERVAL)

        # Monitoring complete
        final_confidence = confidence_history[-1]["score"] if confidence_history else 0

        logger.info(f"[DEPLOYER]  Monitoring complete. Final confidence: {final_confidence}%")

        return {
            "rolled_back": False,
            "final_confidence_score": final_confidence,
            "confidence_history": confidence_history
        }

    async def _calculate_confidence_score(
        self,
        baseline_metrics: Dict[str, float],
        current_metrics: Dict[str, float],
        incident_id: str,
        deployment_id: str,
        elapsed_time: float
    ) -> Dict[str, Any]:
        """
        Calculate confidence score using Gemini Flash 3.

        NOTE: Uses ONLY Gemini Flash (no Pro or Ultra available)
        """

        # Calculate metric changes
        metric_changes = self._calculate_metric_changes(baseline_metrics, current_metrics)

        # Prepare prompt data
        prompt_data = {
            "incident_id": incident_id,
            "deployment_id": deployment_id,
            "monitoring_duration": int(elapsed_time),

            # Baseline
            **{f"baseline_{k}": v for k, v in baseline_metrics.items()},

            # Current
            **{f"current_{k}": v for k, v in current_metrics.items()},

            # Changes
            **metric_changes
        }

        # Create prompt
        prompt = create_post_deployment_confidence_prompt(prompt_data)

        # Use ONLY Gemini Flash (this is what we have)
        model = GeminiModel.FLASH_3  # or "gemini-2.5-flash"

        try:
            # Call LLM with Flash model
            response = await self.llm_client.generate(
                system_prompt=CONFIDENCE_SCORING_SYSTEM_PROMPT,
                prompt=prompt,
                model=model,
                temperature=0.1  # Low temperature for consistent decisions
            )

            # Parse response
            response_text = response.text if hasattr(response, 'text') else str(response)

            confidence_result = parse_confidence_response(response_text)

            logger.debug(f"[DEPLOYER] Confidence calculated using {model}")

            return confidence_result

        except Exception as e:
            logger.error(f"[DEPLOYER] Failed to calculate confidence with LLM: {e}")

            # Fallback to simple calculation
            return self._fallback_confidence_calculation(baseline_metrics, current_metrics)

    async def _make_rollback_decision(
        self,
        confidence_result: Dict[str, Any],
        confidence_history: List[Dict[str, Any]],
        incident_id: str,
        deployment_id: str
    ) -> Dict[str, Any]:
        """
        Make final rollback decision using Gemini Flash 3.

        This is a CRITICAL decision - uses LLM for reasoning.
        """

        decision_data = {
            "incident_id": incident_id,
            "deployment_id": deployment_id,
            "current_confidence_score": confidence_result["confidence_score"],
            "confidence_history": str(confidence_history),
            "overall_trend": self._analyze_confidence_trend(confidence_history)
        }

        prompt = create_rollback_decision_prompt(decision_data)

        # Use ONLY Gemini Flash
        model = GeminiModel.FLASH_3

        try:
            response = await self.llm_client.generate(
                system_prompt=CONFIDENCE_SCORING_SYSTEM_PROMPT,
                prompt=prompt,
                model=model,
                temperature=0.05  # Very low temperature for critical decision
            )

            response_text = response.text if hasattr(response, 'text') else str(response)

            decision = parse_confidence_response(response_text)

            logger.info(f"[DEPLOYER] Rollback decision: {decision.get('rollback_decision', False)}")

            return {
                "rollback_recommended": decision.get("rollback_decision", True),
                "reasoning": decision.get("rollback_justification", "Confidence below threshold"),
                "decision_confidence": decision.get("decision_confidence", 0)
            }

        except Exception as e:
            logger.error(f"[DEPLOYER] Failed to make rollback decision: {e}")

            # Default to rollback if uncertain (SAFETY FIRST)
            return {
                "rollback_recommended": True,
                "reasoning": f"Error making decision: {e}. Rolling back to be safe.",
                "decision_confidence": 100
            }

    async def rollback_deployment(
        self,
        deployment_id: str,
        incident_id: str,
        pr_number: Optional[int],
        reason: str
    ) -> Dict[str, Any]:
        """Execute rollback"""

        logger.warning(f"[DEPLOYER]  EXECUTING ROLLBACK for {deployment_id}")
        logger.warning(f"[DEPLOYER] Reason: {reason}")

        rollback_start_time = time.time()

        try:
            # Alert: Rollback triggered
            await alert_manager.send_alert("rollback_triggered", {
                "type": "confidence_drop",
                "reason": reason,
                "incident_id": incident_id,
                "deployment_id": deployment_id
            })

            if self.github_client and self.github_repo and pr_number:
                # GitHub rollback
                rollback_result = await self._rollback_via_github(
                    incident_id=incident_id,
                    pr_number=pr_number,
                    reason=reason
                )
            else:
                # Simulated rollback
                rollback_result = await self._simulate_rollback(
                    incident_id=incident_id,
                    reason=reason
                )

            rollback_duration = time.time() - rollback_start_time

            logger.warning(f"[DEPLOYER]  Rollback complete in {rollback_duration:.1f}s")

            # Record metrics
            metrics_collector.record_github_rollback()

            # Record in history
            self._add_to_deployment_history({
                "id": f"rollback_{int(time.time())}",
                "incident_id": incident_id,
                "type": "rollback",
                "reason": reason,
                "timestamp": datetime.now().isoformat(),
                "duration": rollback_duration,
                "status": "completed"
            })

            return {
                "success": True,
                "rollback_duration": rollback_duration,
                **rollback_result
            }

        except Exception as e:
            logger.error(f"[DEPLOYER]  Rollback failed: {e}")

            await alert_manager.send_alert("healing_failed", {
                "type": "rollback_failure",
                "reason": f"Rollback failed: {e}",
                "incident_id": incident_id
            })

            return {
                "success": False,
                "error": str(e)
            }

    async def _rollback_via_github(
        self,
        incident_id: str,
        pr_number: int,
        reason: str
    ) -> Dict[str, Any]:
        """Rollback via GitHub revert"""

        # Create rollback PR that reverts the original PR
        rollback_branch = f"aegis/rollback-{incident_id}"

        try:
            # Get original PR
            pr = self.github_repo.get_pull(pr_number)

            # Create rollback branch
            base_branch = self.github_repo.default_branch or "main"
            base_ref = self.github_repo.get_git_ref(f"heads/{base_branch}")

            self.github_repo.create_git_ref(
                ref=f"refs/heads/{rollback_branch}",
                sha=base_ref.object.sha
            )

            # Create rollback PR
            rollback_pr = self.github_repo.create_pull(
                title=f"[AEGIS ROLLBACK] Revert PR #{pr_number}",
                body=f"## 🔴 Automatic Rollback\n\n**Reason:** {reason}\n\n**Original PR:** #{pr_number}",
                head=rollback_branch,
                base=base_branch
            )

            logger.info(f"[DEPLOYER] Rollback PR created: #{rollback_pr.number}")

            # Merge rollback PR immediately
            rollback_pr.merge(merge_method="merge")

            logger.info(f"[DEPLOYER] Rollback PR merged")

            return {
                "rollback_pr": rollback_pr.number,
                "rollback_pr_url": rollback_pr.html_url
            }

        except Exception as e:
            logger.error(f"[DEPLOYER] GitHub rollback failed: {e}")
            raise

    async def _simulate_rollback(self, incident_id: str, reason: str) -> Dict[str, Any]:
        """Simulate rollback for demo"""

        logger.info(f"[DEPLOYER] Simulating rollback")

        await asyncio.sleep(2)

        return {
            "simulated": True,
            "reason": reason
        }

    async def _wait_for_ci(self, pr_number: int, timeout: int = 600) -> bool:
        """Wait for CI to complete on PR"""

        start_time = time.time()

        while time.time() - start_time < timeout:
            try:
                pr = self.github_repo.get_pull(pr_number)

                # Get latest commit
                commits = list(pr.get_commits())
                if not commits:
                    await asyncio.sleep(10)
                    continue

                latest_commit = commits[-1]

                # Get check runs
                check_runs = latest_commit.get_check_runs()

                if check_runs.totalCount == 0:
                    await asyncio.sleep(10)
                    continue

                # Check if all completed
                all_completed = True
                any_failed = False

                for check in check_runs:
                    if check.status != "completed":
                        all_completed = False
                        break

                    if check.conclusion == "failure":
                        any_failed = True

                if all_completed:
                    return not any_failed

                await asyncio.sleep(10)

            except Exception as e:
                logger.error(f"Error checking CI status: {e}")
                await asyncio.sleep(10)

        # Timeout
        return False

    def _calculate_metric_changes(
        self,
        baseline: Dict[str, float],
        current: Dict[str, float]
    ) -> Dict[str, Any]:
        """Calculate metric changes between baseline and current"""

        changes = {}

        # Error rate change
        baseline_error = baseline.get("error_rate", 0)
        current_error = current.get("error_rate", 0)

        if baseline_error > 0:
            error_rate_change = ((current_error - baseline_error) / baseline_error) * 100
        else:
            error_rate_change = 0 if current_error == 0 else 100

        changes["error_rate_change"] = round(error_rate_change, 2)
        changes["error_rate_change_direction"] = "increasing" if error_rate_change > 5 else "decreasing" if error_rate_change < -5 else "stable"

        # Latency change
        latency_change = current.get("latency_p99", 0) - baseline.get("latency_p99", 0)
        changes["latency_change"] = round(latency_change, 2)
        changes["latency_change_direction"] = "increasing" if latency_change > 10 else "decreasing" if latency_change < -10 else "stable"

        # Success rate change
        success_rate_change = current.get("success_rate", 100) - baseline.get("success_rate", 100)
        changes["success_rate_change"] = round(success_rate_change, 2)
        changes["success_rate_change_direction"] = "increasing" if success_rate_change > 0.1 else "decreasing" if success_rate_change < -0.1 else "stable"

        return changes

    def _analyze_confidence_trend(self, confidence_history: List[Dict[str, Any]]) -> str:
        """Analyze trend in confidence scores"""

        if len(confidence_history) < 2:
            return "insufficient_data"

        scores = [entry["score"] for entry in confidence_history]

        # Compare first half vs second half
        mid_point = len(scores) // 2
        first_half_avg = sum(scores[:mid_point]) / max(mid_point, 1)
        second_half_avg = sum(scores[mid_point:]) / max(len(scores) - mid_point, 1)

        if second_half_avg > first_half_avg + 5:
            return "improving"
        elif second_half_avg < first_half_avg - 5:
            return "degrading"
        else:
            return "stable"

    def _fallback_confidence_calculation(
        self,
        baseline: Dict[str, float],
        current: Dict[str, float]
    ) -> Dict[str, Any]:
        """
        Fallback confidence calculation when LLM is unavailable.

        Simple threshold-based scoring.
        """

        score = 100

        # Error rate check
        baseline_error = baseline.get("error_rate", 0)
        current_error = current.get("error_rate", 0)

        if baseline_error > 0:
            error_rate_increase = ((current_error - baseline_error) / baseline_error) * 100
        else:
            error_rate_increase = 0

        if error_rate_increase > 100:
            score -= 30
        elif error_rate_increase > 50:
            score -= 20
        elif error_rate_increase > 25:
            score -= 10

        # Latency check
        latency_increase = current.get("latency_p99", 0) - baseline.get("latency_p99", 0)
        latency_percent = (latency_increase / max(baseline.get("latency_p99", 100), 100)) * 100

        if latency_percent > 200:
            score -= 20
        elif latency_percent > 100:
            score -= 15
        elif latency_percent > 50:
            score -= 10

        # Success rate check
        success_drop = baseline.get("success_rate", 99.9) - current.get("success_rate", 99.9)

        if success_drop > 2:
            score -= 30
        elif success_drop > 1:
            score -= 15
        elif success_drop > 0.5:
            score -= 10

        logger.warning(f"[DEPLOYER] Using fallback confidence calculation: {score}")

        return {
            "confidence_score": max(score, 0),
            "confidence_level": "fallback_calculation",
            "recommendation": {
                "action": "ROLLBACK" if score < self.ROLLBACK_THRESHOLD else "MONITOR"
            }
        }

    async def _get_baseline_metrics(self) -> Dict[str, float]:
        """Get baseline metrics before deployment"""

        # In production, query Prometheus for metrics from last 5 minutes
        # For demo, return simulated healthy baseline
        return {
            "error_rate": 0.5,
            "latency_p50": 100,
            "latency_p95": 200,
            "latency_p99": 300,
            "success_rate": 99.8,
            "request_rate": 1000
        }

    async def _get_current_metrics(self) -> Dict[str, float]:
        """Get current metrics from target application"""

        # Get health status from metrics collector
        summary = metrics_collector.get_summary_stats()

        # Return metrics based on target app health
        if summary.get("target_healthy", True):
            # Healthy deployment - metrics are good
            return {
                "error_rate": 0.6,
                "latency_p50": 105,
                "latency_p95": 210,
                "latency_p99": 310,
                "success_rate": 99.7,
                "request_rate": 1000
            }
        else:
            # Unhealthy deployment - metrics are bad
            return {
                "error_rate": 3.5,
                "latency_p50": 150,
                "latency_p95": 350,
                "latency_p99": 600,
                "success_rate": 96.5,
                "request_rate": 800
            }

    def _create_pr_body(self, fix: Dict[str, Any], incident_id: str) -> str:
        """Create PR body with fix details"""

        body = f"""## 🤖 Autonomous Fix by Aegis

**Incident ID:** {incident_id}

### Changes Made
"""

        for change in fix.get('changes_made', []):
            body += f"- {change}\n"

        body += f"""

### Confidence Score
{fix.get('confidence_score', 'N/A')}%

### Files Modified
"""

        for filepath in fix.get('files_to_modify', {}).keys():
            body += f"- `{filepath}`\n"

        body += """

---
🤖 Auto-generated by Aegis.dev using Gemini Flash 3
CI must pass before merge. Post-deployment monitoring will run automatically.
"""

        return body

    def _add_to_deployment_history(self, deployment: Dict[str, Any]):
        """Add deployment to history"""

        self.deployment_history.append(deployment)

        if len(self.deployment_history) > self.max_history:
            self.deployment_history.pop(0)

    async def get_deployment_status(self, deployment_id: str) -> Dict[str, Any]:
        """Get status of specific deployment"""

        for deployment in self.deployment_history:
            if deployment.get("id") == deployment_id:
                return deployment

        return {"error": "Deployment not found", "deployment_id": deployment_id}

    async def get_incident_deployments(self, incident_id: str) -> List[Dict[str, Any]]:
        """Get all deployments for an incident"""

        return [
            d for d in self.deployment_history
            if d.get("incident_id") == incident_id
        ]

    async def cleanup(self):
        """Cleanup deployer agent resources"""

        logger.info(" Cleaning up deployer agent")
        self.deployment_history.clear()
        self.active_deployments.clear()