"""
Reproducer Agent - Docker sandbox for issue reproduction
"""
import asyncio
import tempfile
import os
import json
import logging
import shutil
import uuid
from typing import Dict, Any, Optional
from datetime import datetime
from pathlib import Path

from core.config import settings
from core.tools import async_retry, Timer

logger = logging.getLogger(__name__)

class ReproducerAgent:
    """
    Reproducer agent creates isolated Docker environments
    to reproduce production issues safely before attempting fixes.

    Key responsibilities:
    1. Create isolated Docker sandbox
    2. Clone repo at failing commit
    3. Run failing tests to confirm bug
    4. Capture error details for Fixer
    5. Keep sandbox alive for Verifier to use
    """

    def __init__(self, github_client=None):
        self.docker_available = False
        self.docker_client = None

        try:
            import docker
            self.docker_client = docker.from_env()
            self.docker_available = True
            logger.info("[OK] Docker client initialized")
        except ImportError:
            logger.warning("[WARN] Docker package not installed: pip install docker")
        except Exception as e:
            logger.warning(f"[WARN] Docker not available: {e}")

        # GitHub client for cloning repos
        self.github_client = github_client

        # Active sandboxes (keep track for cleanup)
        self.active_sandboxes = {}
        self.max_sandboxes = 5
        self.sandbox_timeout = getattr(settings, 'SANDBOX_TIMEOUT_SECONDS', 300)

        # Base images for different languages
        self.base_images = {
            "python": "python:3.11-slim",
            "node": "node:18-alpine",
            "java": "openjdk:17-jdk-slim",
            "go": "golang:1.21-alpine"
        }

    async def health_check(self) -> Dict[str, Any]:
        """Health check for reproducer agent"""
        return {
            "status": "healthy" if self.docker_available else "degraded",
            "docker_available": self.docker_available,
            "active_sandboxes": len(self.active_sandboxes),
            "max_sandboxes": self.max_sandboxes
        }

    async def reproduce(self, reproduction_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Reproduce issue - SIMPLIFIED version for Planner compatibility.

        This is called by Planner with simple reproduction_data.
        For full reproduction, use reproduce_bug() directly.

        Args:
            reproduction_data: {
                "incident_id": str,
                "error_message": str,
                "stack_trace": str,
                "file_path": str
            }

        Returns:
            {
                "success": bool,
                "reproduced": bool,
                "skipped": bool,
                "error": str (optional)
            }
        """
        if not self.docker_available:
            logger.info("[REPRODUCER] Docker not available - skipping reproduction")
            return {
                "success": True,
                "reproduced": False,
                "skipped": True,
                "reason": "Docker not available"
            }

        # Convert to format expected by reproduce_bug
        incident_data = {
            "incident_id": reproduction_data.get("incident_id"),
            "type": "generic_error",
            "error_message": reproduction_data.get("error_message"),
            "stack_trace": reproduction_data.get("stack_trace"),
            "metadata": {
                "file_path": reproduction_data.get("file_path")
            }
        }

        try:
            result = await self.reproduce_bug(incident_data)

            return {
                "success": True,
                "reproduced": result.get("reproduced", False),
                "sandbox_id": result.get("sandbox_id"),
                "error_output": result.get("error_output"),
                "logs": result.get("stdout", "")
            }

        except Exception as e:
            logger.error(f"[REPRODUCER] Reproduction failed: {e}")
            return {
                "success": True,
                "reproduced": False,
                "skipped": True,
                "error": str(e)
            }

    async def reproduce_bug(self, incident_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Main entry point for bug reproduction.

        Args:
            incident_data: {
                "incident_id": str,
                "type": str (e.g., "ci_failure"),
                "metadata": {
                    "commit_sha": str,
                    "repository": str,
                    "test_command": str (optional),
                    "logs_url": str (optional)
                },
                "error_message": str,
                "stack_trace": str (optional)
            }

        Returns:
            {
                "reproduced": bool,
                "sandbox_id": str,
                "error_output": str,
                "stack_trace": str,
                "failed_test": str,
                "exit_code": int
            }
        """
        if not self.docker_available:
            logger.error("[REPRODUCER] Docker not available - cannot reproduce")
            return {
                "reproduced": False,
                "error": "Docker not available",
                "sandbox_id": None
            }

        incident_id = incident_data.get("incident_id", f"incident_{uuid.uuid4().hex[:8]}")
        metadata = incident_data.get("metadata", {})

        logger.info(f"[REPRODUCER] Starting reproduction for incident {incident_id}")

        # Check sandbox limit
        if len(self.active_sandboxes) >= self.max_sandboxes:
            await self._cleanup_oldest_sandbox()

        try:
            # Step 1: Create sandbox
            sandbox_id = await self.create_sandbox(incident_id)

            # Step 2: Clone repository at failing commit
            if metadata.get("commit_sha") and self.github_client:
                await self.clone_repo_in_sandbox(
                    sandbox_id=sandbox_id,
                    commit_sha=metadata["commit_sha"]
                )
            else:
                # For demo scenarios without GitHub integration
                await self._prepare_demo_sandbox(sandbox_id, incident_data)

            # Step 3: Run failing test
            test_command = metadata.get("test_command", "pytest tests/ -v")
            test_result = await self.run_test_in_sandbox(
                sandbox_id=sandbox_id,
                test_command=test_command
            )

            # Step 4: Analyze if bug was reproduced
            error_reproduced = test_result["exit_code"] != 0

            if error_reproduced:
                logger.info(f"[REPRODUCER] [OK] Bug reproduced in sandbox {sandbox_id}")

                # Extract stack trace
                stack_trace = self._extract_traceback(test_result["stderr"])

                return {
                    "reproduced": True,
                    "sandbox_id": sandbox_id,
                    "error_output": test_result["stderr"],
                    "stack_trace": stack_trace,
                    "failed_test": self._extract_failed_test(test_result["stderr"]),
                    "exit_code": test_result["exit_code"],
                    "stdout": test_result["stdout"]
                }
            else:
                logger.warning(f"[REPRODUCER] [ERROR] Bug NOT reproduced (tests passed)")

                # Cleanup sandbox since we won't use it
                await self.cleanup_sandbox(sandbox_id)

                return {
                    "reproduced": False,
                    "sandbox_id": None,
                    "error": "Tests passed - cannot reproduce bug"
                }

        except Exception as e:
            logger.error(f"[REPRODUCER] Reproduction failed: {e}", exc_info=True)
            return {
                "reproduced": False,
                "sandbox_id": None,
                "error": str(e)
            }

    async def create_sandbox(self, incident_id: str) -> str:
        """
        Create isolated Docker sandbox.

        Returns sandbox_id for tracking.
        """
        sandbox_id = f"sandbox_{uuid.uuid4().hex[:8]}"

        logger.info(f"[REPRODUCER] Creating sandbox: {sandbox_id}")

        # Create workspace directory
        workspace = Path(f"/tmp/aegis-sandboxes/{sandbox_id}")
        workspace.mkdir(parents=True, exist_ok=True)

        # Use docker-compose for multi-container setup
        compose_file = Path(__file__).parent.parent / "sandbox" / "docker-compose.sandbox.yml"

        if compose_file.exists():
            # Start via docker-compose
            process = await asyncio.create_subprocess_exec(
                "docker", "compose",
                "-f", str(compose_file),
                "-p", sandbox_id,
                "up", "-d",
                env={**os.environ, "SANDBOX_ID": sandbox_id},
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await process.communicate()

            if process.returncode != 0:
                raise Exception(f"Failed to create sandbox: {stderr.decode()}")
        else:
            # Fallback: Create single container
            container = self.docker_client.containers.run(
                self.base_images["python"],
                name=f"aegis-sandbox-{sandbox_id}",
                detach=True,
                command="tail -f /dev/null",  # Keep alive
                volumes={
                    str(workspace): {"bind": "/home/tester/workspace", "mode": "rw"}
                },
                mem_limit="512m",
                cpu_period=100000,
                cpu_quota=50000,  # 50% CPU
                working_dir="/home/tester/workspace"
            )

            # Store container reference
            self.active_sandboxes[sandbox_id] = {
                "container": container,
                "workspace": workspace,
                "created_at": datetime.now()
            }

        logger.info(f"[REPRODUCER] [OK] Sandbox created: {sandbox_id}")

        return sandbox_id

    async def clone_repo_in_sandbox(
        self,
        sandbox_id: str,
        commit_sha: str
    ):
        """Clone repository at specific commit inside sandbox."""

        if not self.github_client:
            raise Exception("GitHub client not configured")

        container_name = f"aegis-sandbox-{sandbox_id}"
        repo_url = f"https://github.com/{self.github_client.repo_name}.git"

        logger.info(f"[REPRODUCER] Cloning {repo_url} at {commit_sha[:7]}")

        # Install git if not present
        await self._exec_in_sandbox(
            container_name,
            "apt-get update && apt-get install -y git"
        )

        # Clone repo
        commands = [
            f"git clone {repo_url} /home/tester/workspace/repo",
            f"cd /home/tester/workspace/repo && git checkout {commit_sha}",
            f"cd /home/tester/workspace/repo && pip install -r requirements.txt"
        ]

        for cmd in commands:
            result = await self._exec_in_sandbox(container_name, cmd)
            if result["exit_code"] != 0:
                logger.error(f"Git command failed: {result['stderr']}")
                raise Exception(f"Failed to clone repo: {result['stderr']}")

        logger.info(f"[REPRODUCER] [OK] Repo cloned at commit {commit_sha[:7]}")

    async def run_test_in_sandbox(
        self,
        sandbox_id: str,
        test_command: str
    ) -> Dict[str, Any]:
        """
        Run test command in sandbox.

        Returns:
            {
                "exit_code": int,
                "stdout": str,
                "stderr": str
            }
        """
        container_name = f"aegis-sandbox-{sandbox_id}"

        logger.info(f"[REPRODUCER] Running test: {test_command}")

        # Change to repo directory and run test
        full_command = f"cd /home/tester/workspace/repo && {test_command}"

        result = await self._exec_in_sandbox(container_name, full_command)

        logger.info(f"[REPRODUCER] Test exit code: {result['exit_code']}")

        return result

    async def _exec_in_sandbox(self, container_name: str, command: str) -> Dict[str, Any]:
        """Execute command in sandbox container."""

        try:
            container = self.docker_client.containers.get(container_name)
        except Exception as e:
            raise Exception(f"Sandbox container not found: {container_name}")

        # Execute command
        exit_code, output = container.exec_run(
            f"/bin/bash -c '{command}'",
            demux=True,
            workdir="/home/tester/workspace"
        )

        stdout = output[0].decode() if output[0] else ""
        stderr = output[1].decode() if output[1] else ""

        return {
            "exit_code": exit_code,
            "stdout": stdout,
            "stderr": stderr
        }

    def _extract_traceback(self, stderr: str) -> str:
        """Extract Python traceback from test output."""
        lines = stderr.split('\n')
        traceback_lines = []
        in_traceback = False

        for line in lines:
            if "Traceback" in line or "FAILED" in line:
                in_traceback = True

            if in_traceback:
                traceback_lines.append(line)

                # Stop at error line
                if any(line.strip().startswith(err) for err in ["Error:", "Exception:", "AssertionError"]):
                    break

        return '\n'.join(traceback_lines) if traceback_lines else stderr[:500]

    def _extract_failed_test(self, stderr: str) -> str:
        """Extract name of failed test from output."""
        # Look for pytest-style failure
        for line in stderr.split('\n'):
            if "FAILED" in line:
                # Format: FAILED tests/test_api.py::test_user_endpoint
                parts = line.split()
                for part in parts:
                    if "::" in part:
                        return part

        return "unknown_test"

    async def _prepare_demo_sandbox(self, sandbox_id: str, incident_data: Dict[str, Any]):
        """
        Prepare sandbox for demo scenarios (when no GitHub repo available).
        Creates reproduction scripts based on incident type.
        """
        container_name = f"aegis-sandbox-{sandbox_id}"
        incident_type = incident_data.get("type", "unknown")

        logger.info(f"[REPRODUCER] Preparing demo sandbox for {incident_type}")

        # Create reproduction script
        script = self._create_reproduction_script(incident_data)

        # Write script to sandbox
        script_path = "/tmp/reproduce_issue.py"
        with open(script_path, "w") as f:
            f.write(script)

        # Copy script into container
        container = self.docker_client.containers.get(container_name)

        # Create repo structure
        await self._exec_in_sandbox(container_name, "mkdir -p /home/tester/workspace/repo/tests")

        # Copy script via docker cp
        os.system(f"docker cp {script_path} {container_name}:/home/tester/workspace/repo/tests/test_bug.py")

        # Install dependencies
        await self._exec_in_sandbox(container_name, "pip install pytest requests flask")

        logger.info(f"[REPRODUCER] [OK] Demo sandbox prepared")

    def _create_reproduction_script(self, incident_data: Dict[str, Any]) -> str:
        """
        Create Python test script based on incident type.
        This is for demo purposes when GitHub integration isn't available.
        """
        issue_type = incident_data.get("type", "unknown")

        scripts = {
            "ci_failure": """
import pytest

def test_failing_endpoint():
    '''Test that reproduces the CI failure'''
    # Simulate the bug
    user = None

    # This should fail with AttributeError
    result = user.name  # BUG: NoneType has no attribute 'name'

    assert result is not None
""",
            "division_by_zero": """
import pytest

def test_division_calculation():
    '''Test that reproduces division by zero'''
    denominator = 0

    # This should fail with ZeroDivisionError
    result = 10 / denominator

    assert result > 0
""",
            "null_pointer": """
import pytest

class User:
    def __init__(self, name):
        self.name = name

def test_user_profile():
    '''Test that reproduces null pointer error'''
    user = None

    # This should fail with AttributeError
    profile = user.name

    assert profile is not None
"""
        }

        return scripts.get(issue_type, scripts["ci_failure"])

    async def cleanup_sandbox(self, sandbox_id: str):
        """Destroy specific sandbox and cleanup resources."""

        logger.info(f"[REPRODUCER] Cleaning up sandbox: {sandbox_id}")

        container_name = f"aegis-sandbox-{sandbox_id}"

        try:
            # Stop and remove container
            container = self.docker_client.containers.get(container_name)
            container.stop(timeout=5)
            container.remove(force=True)
        except Exception:
            pass

        # Remove from active sandboxes
        if sandbox_id in self.active_sandboxes:
            del self.active_sandboxes[sandbox_id]

        # Cleanup workspace
        workspace = Path(f"/tmp/aegis-sandboxes/{sandbox_id}")
        if workspace.exists():
            shutil.rmtree(workspace, ignore_errors=True)

        logger.info(f"[REPRODUCER] [OK] Sandbox cleaned up: {sandbox_id}")

    async def _cleanup_oldest_sandbox(self):
        """Cleanup oldest sandbox when limit reached."""
        if not self.active_sandboxes:
            return

        # Find oldest
        oldest_id = min(
            self.active_sandboxes.keys(),
            key=lambda k: self.active_sandboxes[k]["created_at"]
        )

        logger.warning(f"Sandbox limit reached. Cleaning up oldest: {oldest_id}")
        await self.cleanup_sandbox(oldest_id)

    async def cleanup(self):
        """Cleanup all sandboxes on shutdown."""
        logger.info("[REPRODUCER] Cleaning up all sandboxes")

        # Cleanup all active sandboxes
        sandbox_ids = list(self.active_sandboxes.keys())
        for sandbox_id in sandbox_ids:
            await self.cleanup_sandbox(sandbox_id)

        # Cleanup any orphaned containers
        if self.docker_client:
            try:
                containers = self.docker_client.containers.list(all=True)
                for container in containers:
                    if container.name.startswith("aegis-sandbox-"):
                        try:
                            container.stop(timeout=5)
                            container.remove(force=True)
                        except:
                            pass
            except:
                pass

        logger.info("[REPRODUCER] [OK] Cleanup complete")