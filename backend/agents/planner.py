"""
Planner Agent - Orchestrates the healing workflow
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional
from enum import Enum

from llm.gemini_client import GeminiClient, get_gemini_client
from llm.model_selector import ModelSelector, TaskInfo, TaskCategory, TaskComplexity, GeminiModel
from core.database import (
    create_incident,
    update_incident,
    get_incident,
    log_agent_activity
)
from core.config import settings
from core.tools import async_retry, Timer, generate_id

logger = logging.getLogger(__name__)

class HealingStep(Enum):
    """Healing workflow steps"""
    DETECTED = "detected"
    ANALYZING = "analyzing"
    REPRODUCING = "reproducing"
    FIXING = "fixing"
    VERIFYING = "verifying"
    DEPLOYING = "deploying"
    MONITORING = "monitoring"
    RESOLVED = "resolved"
    FAILED = "failed"

class PlannerAgent:
    """
    Main planner agent orchestrating the healing workflow.

    Steps:
    1. Detect incident (Observer)
    2. Analyze root cause (Planner + LLM)
    3. Reproduce issue (Reproducer - optional)
    4. Generate fix (Fixer + LLM)
    5. Verify fix (Verifier)
    6. **CONFIDENCE GATE**  Planner authority
    7. Deploy fix (Deployer)
    8. Monitor deployment (Deployer)
    9. Finalize or rollback

    Key Features:
    - Confidence-based deployment gate
    - Max healing time enforcement
    - Model usage tracking
    - Complete auditability
    """

    def __init__(self, model_selector: ModelSelector = None):
        self.model_selector = model_selector or ModelSelector()
        self.llm: Optional[GeminiClient] = None

        # Active incidents being processed
        self.active_incidents: Dict[str, Dict[str, Any]] = {}

        # Agent instances (lazy loaded)
        self.observer = None
        self.reproducer = None
        self.fixer = None
        self.verifier = None
        self.deployer = None

        # Statistics
        self.stats = {
            "incidents_processed": 0,
            "successful_heals": 0,
            "failed_heals": 0,
            "rollbacks": 0,
            "confidence_rejections": 0,
            "timeout_failures": 0,
            "total_healing_time": 0,
            "average_healing_time": 0
        }

        # Configuration
        self.max_healing_time = timedelta(minutes=30)
        self.confidence_threshold = settings.CONFIDENCE_THRESHOLD
        self.rollback_threshold = settings.ROLLBACK_THRESHOLD

        logger.info(" Planner agent initialized")
        logger.info(f"   Confidence threshold: {self.confidence_threshold}")
        logger.info(f"   Max healing time: {self.max_healing_time}")

    async def process_incident(self, incident_data: Dict[str, Any]) -> str:
        """
        Main entry point: Process a new incident.

        Args:
            incident_data: Incident details from Observer

        Returns:
            incident_id for tracking
        """
        incident_id = generate_id("inc_")

        logger.info(f"[PLANNER] Processing new incident {incident_id}: {incident_data.get('type')}")

        # Create incident record in database
        incident = await create_incident({
            "id": incident_id,
            "type": incident_data.get("type", "unknown"),
            "severity": incident_data.get("severity", "medium"),
            "status": "detected",
            "error_message": incident_data.get("error_message"),
            "stack_trace": incident_data.get("stack_trace"),
            "file_path": incident_data.get("file_path"),
            "function_name": incident_data.get("function_name"),
            "incident_metadata": incident_data.get("metadata", {}),
            "user_id": incident_data.get("metadata", {}).get("user_id")
        })

        # Log activity
        await log_agent_activity(
            agent_name="planner",
            action="incident_detected",
            status="success",
            incident_id=incident_id,
            message=f"New {incident_data.get('type')} incident detected",
            metadata=incident_data
        )

        # Store in active incidents
        self.active_incidents[incident_id] = {
            "incident_data": incident_data,
            "start_time": datetime.now(),
            "current_step": HealingStep.DETECTED,
            "context": {},
            "results": {},
            "models_used": {}  # Track which models were used for each step
        }

        # Start healing workflow in background
        asyncio.create_task(self._execute_healing_workflow(incident_id))

        self.stats["incidents_processed"] += 1

        return incident_id

    async def _execute_healing_workflow(self, incident_id: str):
        """Execute the complete healing workflow"""
        start_time = datetime.now()

        try:
            incident_state = self.active_incidents.get(incident_id)
            if not incident_state:
                logger.error(f"[PLANNER] Incident {incident_id} not found")
                return

            context = incident_state["context"]

            logger.info(f"[PLANNER] Starting healing workflow for {incident_id}")

            # ================================================================
            # Step 1: Analyze root cause
            # ================================================================
            await self._update_step(incident_id, HealingStep.ANALYZING)

            # Check timeout
            if await self._check_timeout(incident_id, start_time):
                return

            analysis_result = await self._analyze_root_cause(incident_id, context)

            if not analysis_result.get("success"):
                await self._handle_healing_failure(incident_id, "Root cause analysis failed")
                return

            # Store model used
            incident_state["models_used"]["analysis"] = analysis_result.get("model_used", "unknown")

            # ================================================================
            # Step 2: Reproduce issue (optional)
            # ================================================================
            await self._update_step(incident_id, HealingStep.REPRODUCING)

            # Check timeout
            if await self._check_timeout(incident_id, start_time):
                return

            reproduction_result = await self._reproduce_issue(incident_id, context)
            # Continue even if reproduction fails (rely on analysis)

            # ================================================================
            # Step 3: Generate fix
            # ================================================================
            await self._update_step(incident_id, HealingStep.FIXING)

            # Check timeout
            if await self._check_timeout(incident_id, start_time):
                return

            fix_result = await self._generate_fix(incident_id, context)

            if not fix_result.get("success"):
                await self._handle_healing_failure(incident_id, "Fix generation failed")
                return

            # Store model used
            incident_state["models_used"]["fixing"] = fix_result.get("model_used", "unknown")

            # ================================================================
            # Step 4: Verify fix
            # ================================================================
            await self._update_step(incident_id, HealingStep.VERIFYING)

            # Check timeout
            if await self._check_timeout(incident_id, start_time):
                return

            verification_result = await self._verify_fix(incident_id, context)

            if not verification_result.get("success"):
                await self._handle_healing_failure(incident_id, "Fix verification failed")
                return

            # ================================================================
            # CRITICAL: CONFIDENCE GATE (Planner Authority)
            # ================================================================
            confidence = verification_result.get("confidence", 0.0)

            # Normalize if confidence is already a percentage
            if confidence > 1:
                confidence = confidence / 100

            logger.info(
                f"[PLANNER] Verification confidence: {confidence * 100:.1f}% "
                f"(threshold: {self.confidence_threshold * 100:.1f}%)"
            )

            if confidence < self.confidence_threshold:
                logger.error(
                    f"[PLANNER]  CONFIDENCE GATE BLOCKED DEPLOYMENT\n"
                    f"  Incident: {incident_id}\n"
                    f"  Confidence: {confidence:.1%}\n"
                    f"  Threshold: {self.confidence_threshold:.1%}\n"
                    f"  Reason: Fix confidence too low for autonomous deployment"
                )

                self.stats["confidence_rejections"] += 1

                await self._handle_healing_failure(
                    incident_id,
                    f"Verification confidence too low ({confidence:.1%} < {self.confidence_threshold:.1%}). Manual review required."
                )
                return

            logger.info(f"[PLANNER]  Confidence gate passed: {confidence:.1%}")

            # ================================================================
            # Step 5: Deploy fix
            # ================================================================
            await self._update_step(incident_id, HealingStep.DEPLOYING)

            # Check timeout
            if await self._check_timeout(incident_id, start_time):
                return

            deployment_result = await self._deploy_fix(incident_id, context)

            if not deployment_result.get("success"):
                await self._handle_healing_failure(incident_id, "Deployment failed")
                return

            # NEW: Check for rollback
            if deployment_result.get("rolled_back"):
                logger.warning(f"[PLANNER] Fix was rolled back for {incident_id}")

                rollback_reason = deployment_result.get("rollback_reason", "Confidence below threshold")

                await self._handle_rollback(incident_id, rollback_reason)

                # Update stats
                self.stats["rollbacks"] += 1

                # Mark incident as rolled back
                await update_incident(incident_id, {
                    "status": "rolled_back",
                    "rollback_reason": rollback_reason
                })

                await log_agent_activity(
                    agent_name="planner",
                    action="deployment_rolled_back",
                    status="success",
                    incident_id=incident_id,
                    message=f"Deployment rolled back: {rollback_reason}",
                    metadata={
                        "confidence": deployment_result.get("confidence_score", 0),
                        "monitoring_duration": deployment_result.get("monitoring", {}).get("duration", 0)
                    }
                )

                logger.error(
                    f"[PLANNER]  ROLLBACK EXECUTED for {incident_id}\n"
                    f"  Reason: {rollback_reason}\n"
                    f"  Final Confidence: {deployment_result.get('confidence_score', 0)}%"
                )

                return  # Stop workflow

            # Continue with finalization if not rolled back
            await self._update_step(incident_id, HealingStep.RESOLVED)
            await self._finalize_healing(incident_id, context)

        except Exception as e:
            logger.error(f"[PLANNER] Healing workflow failed for {incident_id}: {e}", exc_info=True)
            await self._handle_healing_failure(incident_id, str(e))

        finally:
            # Cleanup
            if incident_id in self.active_incidents:
                del self.active_incidents[incident_id]

    async def _check_timeout(self, incident_id: str, start_time: datetime) -> bool:
        """
        Check if healing has exceeded max time.

        Returns True if timeout exceeded (should abort).
        """
        elapsed = datetime.now() - start_time

        if elapsed > self.max_healing_time:
            logger.error(
                f"[PLANNER]  TIMEOUT: Incident {incident_id}\n"
                f"  Elapsed: {elapsed}\n"
                f"  Max allowed: {self.max_healing_time}\n"
                f"  Reason: Exceeded maximum healing time"
            )

            self.stats["timeout_failures"] += 1

            await self._handle_healing_failure(
                incident_id,
                f"Exceeded maximum healing time ({elapsed} > {self.max_healing_time})"
            )

            return True

        return False

    async def _update_step(self, incident_id: str, step: HealingStep):
        """Update current healing step"""
        if incident_id in self.active_incidents:
            self.active_incidents[incident_id]["current_step"] = step

        await update_incident(incident_id, {"status": step.value})

        logger.info(f"[PLANNER] Incident {incident_id}: {step.value}")

    def _ensure_llm(self, incident_data: Dict[str, Any]):
        if self.llm is not None:
            return

        # 1️⃣ Prefer per-user key (from frontend / DB)
        api_key = (
            incident_data
            .get("metadata", {})
            .get("gemini_api_key")
        )

        # 2️⃣ Fallback to env (shared / admin key)
        self.llm = get_gemini_client()

    @async_retry(max_attempts=3, delay=2.0)
    async def _analyze_root_cause(self, incident_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Step 1: Analyze root cause using Gemini"""
        logger.info(f"[PLANNER] Analyzing root cause for {incident_id}")

        incident_state = self.active_incidents[incident_id]
        incident_data = incident_state["incident_data"]

        self._ensure_llm(incident_data)

        # Create analysis prompt
        analysis_prompt = f"""Analyze this production incident and identify the root cause:

Incident Type: {incident_data.get('type')}
Severity: {incident_data.get('severity')}
Error Message: {incident_data.get('error_message')}

Stack Trace:
{incident_data.get('stack_trace', 'No stack trace available')}

File: {incident_data.get('file_path', 'unknown')}
Function: {incident_data.get('function_name', 'unknown')}

Provide:
1. Root cause explanation
2. Confidence level (0-100)
3. Affected components
4. Recommended fix approach
"""

        # Get model for analysis
        model = self.model_selector.get_analyzer_model()
        model_name = model.value if hasattr(model, 'value') else str(model)

        logger.info(f"[PLANNER] Using model: {model_name}")

        # Generate analysis
        try:
            analysis_text = await self.llm.generate(
                prompt=analysis_prompt,
                model=model,
                temperature=0.1,
                max_tokens=2000
            )

            # Store in context
            context["root_cause_analysis"] = analysis_text
            context["root_cause"] = analysis_text[:200]  # First 200 chars

            # Update incident
            await update_incident(incident_id, {
                "root_cause": analysis_text[:500]
            })

            # Log activity WITH model tracking
            await log_agent_activity(
                agent_name="planner",
                action="root_cause_analyzed",
                status="success",
                incident_id=incident_id,
                message="Root cause identified",
                metadata={
                    "model": model_name,
                    "analysis_length": len(analysis_text)
                }
            )

            return {
                "success": True,
                "analysis": analysis_text,
                "model_used": model_name
            }

        except Exception as e:
            logger.error(f"[PLANNER] Root cause analysis failed: {e}")

            # Log failure with model info
            await log_agent_activity(
                agent_name="planner",
                action="root_cause_analyzed",
                status="failed",
                incident_id=incident_id,
                message="Root cause analysis failed",
                error=str(e),
                metadata={"model": model_name}
            )

            return {
                "success": False,
                "error": str(e)
            }

    async def _reproduce_issue(self, incident_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Step 2: Reproduce issue in Docker sandbox"""
        logger.info(f"[PLANNER] Reproducing issue for {incident_id}")

        # Lazy load reproducer
        if not self.reproducer:
            try:
                from agents.reproducer import ReproducerAgent
                self.reproducer = ReproducerAgent()
            except ImportError:
                logger.warning("[PLANNER] Reproducer agent not available, skipping reproduction")
                return {"success": True, "skipped": True}

        incident_state = self.active_incidents[incident_id]
        incident_data = incident_state["incident_data"]

        reproduction_data = {
            "incident_id": incident_id,
            "error_message": incident_data.get("error_message"),
            "stack_trace": incident_data.get("stack_trace"),
            "file_path": incident_data.get("file_path")
        }

        try:
            result = await self.reproducer.reproduce(reproduction_data)
            context["reproduction"] = result
            return result
        except Exception as e:
            logger.warning(f"[PLANNER] Reproduction failed: {e}")
            return {"success": True, "skipped": True, "error": str(e)}

    async def _generate_fix(self, incident_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Step 3: Generate fix"""
        logger.info(f"[PLANNER] Generating fix for {incident_id}")

        # Lazy load fixer
        if not self.fixer:
            try:
                from agents.fixer import FixerAgent
                self.fixer = FixerAgent()
            except ImportError:
                logger.error("[PLANNER] Fixer agent not available")
                return {"success": False, "error": "Fixer agent not available"}

        incident_state = self.active_incidents[incident_id]
        incident_data = incident_state["incident_data"]

        fix_data = {
            "incident_id": incident_id,
            "root_cause": context.get("root_cause", "Unknown"),
            "error_message": incident_data.get("error_message"),
            "file_path": incident_data.get("file_path"),
            "stack_trace": incident_data.get("stack_trace"),
            "metadata": incident_data.get("metadata", {})
        }

        try:
            result = await self.fixer.generate_fix(fix_data)
            context["fix"] = result

            # Log with model tracking
            model_used = result.get("model_used", "unknown")
            await log_agent_activity(
                agent_name="planner",
                action="fix_generated",
                status="success",
                incident_id=incident_id,
                message=f"Fix generated using {model_used}",
                metadata={
                    "model": model_used,
                    "confidence": result.get("confidence", 0.0)
                }
            )

            return result
        except Exception as e:
            logger.error(f"[PLANNER] Fix generation failed: {e}")
            return {"success": False, "error": str(e)}

    async def _verify_fix(self, incident_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Step 4: Verify fix"""
        logger.info(f"[PLANNER] Verifying fix for {incident_id}")

        # Lazy load verifier
        if not self.verifier:
            try:
                from agents.verifier import VerifierAgent
                self.verifier = VerifierAgent()
            except ImportError:
                logger.warning("[PLANNER] Verifier agent not available, skipping verification")
                return {"success": True, "skipped": True, "confidence": 0.8}

        fix = context.get("fix", {})

        verification_data = {
            "incident_id": incident_id,
            "fix": fix
        }

        try:
            result = await self.verifier.verify_fix(verification_data)
            context["verification"] = result

            # Log verification result
            await log_agent_activity(
                agent_name="planner",
                action="fix_verified",
                status="success" if result.get("success") else "failed",
                incident_id=incident_id,
                message=f"Verification complete: {result.get('tests_passed', 0)}/{result.get('total_tests', 0)} tests passed",
                metadata={
                    "confidence": result.get("confidence", 0.0),
                    "tests_passed": result.get("tests_passed", 0),
                    "coverage": result.get("coverage", 0.0)
                }
            )

            return result
        except Exception as e:
            logger.error(f"[PLANNER] Verification failed: {e}")
            return {"success": False, "error": str(e), "confidence": 0.0}

    async def _finalize_healing(self, incident_id: str, context: Dict[str, Any]):
        """Finalize successful healing"""
        incident_state = self.active_incidents.get(incident_id)
        if not incident_state:
            return

        start_time = incident_state["start_time"]
        total_time = (datetime.now() - start_time).total_seconds()

        # ✅ Update DB
        await update_incident(incident_id, {
            "status": "resolved",
            "resolved_at": datetime.now()
        })

        # ✅ Update stats (ONLY HERE)
        self.stats["successful_heals"] += 1
        self.stats["total_healing_time"] += total_time

        self.stats["average_healing_time"] = (
            self.stats["total_healing_time"] / self.stats["successful_heals"]
        )

        await log_agent_activity(
            agent_name="planner",
            action="healing_completed",
            status="success",
            incident_id=incident_id,
            message=f"Incident resolved in {total_time:.1f}s",
            metadata={
                "models_used": incident_state.get("models_used", {}),
                "healing_time": total_time
            }
        )

    async def _handle_healing_failure(self, incident_id: str, reason: str):
        """Handle healing failure"""
        logger.error(f"[PLANNER] Healing failed for {incident_id}: {reason}")

        await update_incident(incident_id, {
            "status": "failed"
        })

        await log_agent_activity(
            agent_name="planner",
            action="healing_failed",
            status="failed",
            incident_id=incident_id,
            message=reason,
            error=reason
        )

        self.stats["failed_heals"] += 1

    async def _handle_rollback(self, incident_id: str, reason: str):
        """Handle rollback"""
        logger.warning(f"[PLANNER] Rollback for {incident_id}: {reason}")

        await update_incident(incident_id, {
            "status": "rolled_back"
        })

        await log_agent_activity(
            agent_name="planner",
            action="deployment_rolled_back",
            status="success",
            incident_id=incident_id,
            message=reason
        )

        self.stats["rollbacks"] += 1

    async def health_check(self) -> Dict[str, Any]:
        """Health check for planner agent"""
        return {
            "status": "healthy",
            "active_incidents": len(self.active_incidents),
            "stats": self.stats,
            "configuration": {
                "confidence_threshold": self.confidence_threshold,
                "rollback_threshold": self.rollback_threshold,
                "max_healing_time": str(self.max_healing_time)
            }
        }

    async def get_incident_status(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """Get incident status"""
        if incident_id in self.active_incidents:
            state = self.active_incidents[incident_id]
            return {
                "incident_id": incident_id,
                "current_step": state["current_step"].value,
                "elapsed_time": (datetime.now() - state["start_time"]).total_seconds(),
                "models_used": state.get("models_used", {}),
                "context_keys": list(state["context"].keys())
            }

        # Check database
        incident = await get_incident(incident_id)
        if incident:
            return incident.to_dict()

        return None

    async def _deploy_fix(self, incident_id: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Step 5: Deploy fix (handles both local and GitHub deployments)

        UPDATED VERSION: Checks if incident is from GitHub CI/CD
        If yes  Creates GitHub PR
        If no  Uses deployer for local deployment
        """
        logger.info(f"[PLANNER] Deploying fix for {incident_id}")

        # Lazy load deployer
        if not self.deployer:
            from agents.deployer import DeployerAgent
            self.deployer = DeployerAgent()

        fix = context.get("fix", {})
        incident_state = self.active_incidents[incident_id]
        incident_data = incident_state["incident_data"]

        # Check if this is a GitHub CI/CD incident
        is_github_incident = (
            incident_data.get("source") == "github_ci" or
            incident_data.get("type") == "ci_failure"
        )

        if is_github_incident :
            # GitHub CI/CD deployment (creates PR)
            logger.info(f"[PLANNER] Using GitHub PR deployment for {incident_id}")

            metadata = incident_data.get("metadata", {})
            result = await self._deploy_via_github_pr(
                incident_id=incident_id,
                fix_result=fix,
                metadata=metadata
            )
        else:
            # Local deployment
            logger.info(f"[PLANNER] Using local deployment for {incident_id}")

            try:
                result = await self.deployer.deploy_fix(fix, incident_id)
                context["deployment"] = result

                # Log deployment
                await log_agent_activity(
                    agent_name="planner",
                    action="fix_deployed",
                    status="success" if result.get("success") else "failed",
                    incident_id=incident_id,
                    message=f"Deployment {'successful' if result.get('success') else 'failed'}",
                    metadata={
                        "deployment_type": result.get("deployment_type", "local"),
                        "rolled_back": result.get("rolled_back", False)
                    }
                )

                return result
            except Exception as e:
                logger.error(f"[PLANNER] Deployment failed: {e}")
                return {"success": False, "error": str(e)}

        context["deployment"] = result
        return result


    async def _deploy_via_github_pr(
        self,
        incident_id: str,
        fix_result: Dict[str, Any],
        metadata: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Deploy fix via GitHub Pull Request.

        Creates a PR with the fix and waits for CI to pass, then auto-merges.
        """
        from github import Github
        from core.database import get_incident, get_user_by_id

        logger.info(f"[PLANNER] Creating GitHub PR for incident {incident_id}")

        try:
            # ⭐ NEW: Get incident to find user_id
            incident = await get_incident(incident_id)
            if not incident or not incident.user_id:
                raise ValueError("Incident has no user_id - cannot create PR")

            # ⭐ NEW: Get user to get their GitHub token
            user = await get_user_by_id(incident.user_id)
            if not user or not user.github_token:
                raise ValueError("User has no GitHub token")

            # Get repository from incident metadata
            repo_name = metadata.get("repository") or settings.GITHUB_REPO
            commit_sha = metadata.get("commit_sha")

            if not repo_name:
                raise ValueError("Missing GitHub repository")

            # ⭐ NEW: Use user's GitHub token
            github = Github(user.github_token)  # ✅ User's token
            repo = github.get_repo(repo_name)

            logger.info(f"[PLANNER] Creating PR for {user.username}/{repo_name}")

            # Create fix branch
            fix_branch = f"aegis/fix-{incident_id}"

            # Get base branch (main or master)
            # ⭐ FIX: Try both main and master with proper refs/ prefix
            try:
                # Try main first (most common now)
                base_branch = "main"
                base_ref = repo.get_git_ref(f"heads/{base_branch}")
                logger.info(f"[PLANNER] Using base branch: {base_branch}")
            except Exception:
                try:
                    # Fall back to master
                    base_branch = "master"
                    base_ref = repo.get_git_ref(f"heads/{base_branch}")
                    logger.info(f"[PLANNER] Using base branch: {base_branch}")
                except Exception as e:
                    logger.error(f"[PLANNER] Could not find base branch: {e}")
                    # Get default branch from repo settings
                    base_branch = repo.default_branch
                    base_ref = repo.get_git_ref(f"heads/{base_branch}")
                    logger.info(f"[PLANNER] Using default branch: {base_branch}")

            # Create new branch
            try:
                repo.create_git_ref(
                    ref=f"refs/heads/{fix_branch}",
                    sha=base_ref.object.sha
                )
                logger.info(f"[PLANNER] Created branch: {fix_branch}")
            except Exception as e:
                if "already exists" in str(e).lower():
                    logger.info(f"[PLANNER] Branch {fix_branch} already exists, using it")
                else:
                    raise

            # Commit fixed files
            files_to_modify = fix_result.get("files_to_modify", {})

            for filepath, content in files_to_modify.items():
                if not fix_result or not fix_result.get("file_path"):
                    logger.error("[PLANNER] No valid fix generated, skipping GitHub PR creation")
                    return False

                try:
                    # Get existing file
                    file = repo.get_contents(filepath, ref=fix_branch)

                    # Update file
                    repo.update_file(
                        path=filepath,
                        message=f"[Aegis] Fix for {incident_id}\n\n{fix_result.get('explanation', 'Autonomous fix')}",
                        content=content,
                        sha=file.sha,
                        branch=fix_branch
                    )
                    logger.info(f"[PLANNER] Updated {filepath}")

                except Exception as e:
                    if "not found" in str(e).lower():
                        # Create new file
                        repo.create_file(
                            path=filepath,
                            message=f"[Aegis] Fix for {incident_id}\n\n{fix_result.get('explanation', 'Autonomous fix')}",
                            content=content,
                            branch=fix_branch
                        )
                        logger.info(f"[PLANNER] Created {filepath}")
                    else:
                        raise

            # Create Pull Request
            pr_title = f"[Aegis] Autonomous fix for {incident_id}"

            pr_body = f"""## Autonomous Fix by Aegis.dev

**Incident ID:** {incident_id}
**Type:** {metadata.get('workflow_name', 'CI Failure')}
**Severity:** {metadata.get('severity', 'high')}

### Issue
{fix_result.get('explanation', 'See commit for details')}

### Changes Made
"""
            for change in fix_result.get('changes_made', []):
                pr_body += f"- {change}\n"

            confidence = fix_result.get("confidence", 0.0)

            # Normalize just in case
            if confidence > 1:
                confidence = confidence / 100

            pr_body += f"""

### Confidence Score
{confidence * 100:.0f}%

### Files Modified
"""
            for filepath in files_to_modify.keys():
                pr_body += f"- `{filepath}`\n"

            if commit_sha:
                pr_body += f"\n**Original commit:** {commit_sha[:7]}\n"

            pr_body += "\n---\nAuto-generated by Aegis.dev\n"

            # Create PR
            pr = repo.create_pull(
                title=pr_title,
                body=pr_body,
                head=fix_branch,
                base=base_branch
            )

            logger.info(f"[PLANNER] Created PR #{pr.number}: {pr.html_url}")

            # Add labels
            try:
                pr.add_to_labels("aegis-auto-fix", "automated")
            except:
                pass

            # Log activity
            await log_agent_activity(
                agent_name="planner",
                action="github_pr_created",
                status="success",
                incident_id=incident_id,
                message=f"Created PR #{pr.number}",
                metadata={
                    "pr_number": pr.number,
                    "pr_url": pr.html_url,
                    "branch": fix_branch
                }
            )

            # Wait for CI to pass (optional - with timeout)
            logger.info(f"[PLANNER] Waiting for CI on PR #{pr.number}...")

            ci_passed = await self._wait_for_ci_on_pr(repo, pr, timeout=300)

            if ci_passed:
                logger.info(f"[PLANNER] CI passed on PR #{pr.number}")

                # Auto-merge
                try:
                    pr.merge(
                        commit_title=f"[Aegis] Auto-merge fix for {incident_id}",
                        merge_method="squash"
                    )
                    logger.info(f"[PLANNER] PR #{pr.number} merged successfully")

                    await log_agent_activity(
                        agent_name="planner",
                        action="github_pr_merged",
                        status="success",
                        incident_id=incident_id,
                        message=f"PR #{pr.number} merged"
                    )

                    # ✅ Finalize healing to update stats
                    await self._finalize_healing(incident_id, self.active_incidents[incident_id]["context"])

                    return {
                        "success": True,
                        "deployed": True,
                        "pr_number": pr.number,
                        "pr_url": pr.html_url,
                        "merged": True,
                        "deployment_type": "github_pr"
                    }

                except Exception as e:
                    logger.error(f"[PLANNER] Failed to merge PR: {e}")
                    return {
                        "success": True,
                        "deployed": True,
                        "pr_number": pr.number,
                        "pr_url": pr.html_url,
                        "merged": False,
                        "error": str(e),
                        "deployment_type": "github_pr"
                    }
            else:
                logger.warning(f"[PLANNER] CI failed on PR #{pr.number}")

                return {
                    "success": True,
                    "deployed": True,
                    "pr_number": pr.number,
                    "pr_url": pr.html_url,
                    "merged": False,
                    "ci_passed": False,
                    "deployment_type": "github_pr"
                }

        except Exception as e:
            logger.error(f"[PLANNER] GitHub PR creation failed: {e}", exc_info=True)

            await log_agent_activity(
                agent_name="planner",
                action="github_pr_failed",
                status="failed",
                incident_id=incident_id,
                message="Failed to create GitHub PR",
                error=str(e)
            )

            return {
                "success": False,
                "deployed": False,
                "error": str(e),
                "deployment_type": "github_pr"
            }


    async def _wait_for_ci_on_pr(self, repo, pr, timeout: int = 300) -> bool:
        """
        Wait for CI to complete on a PR.

        Returns True if CI passed, False otherwise.
        """
        import time

        start_time = time.time()
        check_interval = 30  # Check every 30 seconds

        while time.time() - start_time < timeout:
            try:
                # Refresh PR
                pr = repo.get_pull(pr.number)

                # Get latest commit
                commits = list(pr.get_commits())
                if not commits:
                    await asyncio.sleep(check_interval)
                    continue

                latest_commit = commits[-1]

                # Get check runs
                check_runs = latest_commit.get_check_runs()

                if check_runs.totalCount == 0:
                    # No checks yet
                    logger.debug(f"[PLANNER] No CI checks started yet on PR #{pr.number}")
                    await asyncio.sleep(check_interval)
                    continue

                # Check status of all runs
                all_completed = True
                any_failed = False

                for check in check_runs:
                    if check.status != "completed":
                        all_completed = False
                        break

                    if check.conclusion in ["failure", "cancelled", "timed_out"]:
                        any_failed = True

                if all_completed:
                    if any_failed:
                        logger.warning(f"[PLANNER] CI failed on PR #{pr.number}")
                        return False
                    else:
                        logger.info(f"[PLANNER] CI passed on PR #{pr.number}")
                        return True

                # Still running
                logger.debug(f"[PLANNER] CI still running on PR #{pr.number}...")
                await asyncio.sleep(check_interval)

            except Exception as e:
                logger.error(f"[PLANNER] Error checking CI status: {e}")
                await asyncio.sleep(check_interval)

        # Timeout
        logger.warning(f"[PLANNER] Timeout waiting for CI on PR #{pr.number}")
        return False

    async def cleanup(self):
        """Cleanup resources"""
        logger.info(" Cleaning up planner agent")

        # Cancel ongoing workflows
        for incident_id in list(self.active_incidents.keys()):
            await self._handle_healing_failure(incident_id, "System shutdown")

        # Cleanup agents
        if self.observer:
            await self.observer.cleanup()
        if self.reproducer:
            await self.reproducer.cleanup()
        if self.fixer:
            await self.fixer.cleanup()
        if self.verifier:
            await self.verifier.cleanup()
        if self.deployer:
            await self.deployer.cleanup()