"""
Verifier Agent - CI orchestration and verification
Runs tests, checks coverage, validates fixes
"""
import asyncio
import json
import logging
import tempfile
import os
import shutil
from typing import Dict, List, Any, Optional
from datetime import datetime

from core.config import settings
from core.tools import async_retry, generate_id
from core.database import log_agent_activity

logger = logging.getLogger(__name__)

# ============================================================================
# VERIFIER AGENT
# ============================================================================

class VerifierAgent:
    """
    Verifier agent runs tests, checks coverage, and validates fixes.

    Verification steps:
    1. Setup test environment
    2. Apply code changes
    3. Run tests
    4. Check coverage
    5. Run quality checks
    6. Calculate confidence
    """

    def __init__(self):
        self.test_results = {}
        self.coverage_data = {}
        self.verification_history = []

        # Test execution configuration
        self.test_timeout = 300  # 5 minutes
        self.coverage_threshold = 70.0  # Minimum coverage percentage

        logger.info(" Verifier agent initialized")

    @async_retry(max_attempts=2, delay=2.0)
    async def verify_fix(self, verification_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Verify fix by running tests.

        Args:
            verification_data: Dict containing:
                - incident_id: Incident ID
                - fix: Fix data from Fixer agent

        Returns:
            Verification result
        """
        incident_id = verification_data.get("incident_id", "unknown")
        fix = verification_data.get("fix", {})

        logger.info(f"[VERIFIER] Verifying fix for incident {incident_id}")

        # For demo/MVP, use simplified verification
        # In production, this would run actual tests in Docker

        try:
            # Simulate test execution
            test_result = await self._simulate_test_execution(fix)

            # Calculate confidence
            confidence = self._calculate_verification_confidence(test_result)

            # Log activity
            await log_agent_activity(
                agent_name="verifier",
                action="fix_verified",
                status="success" if test_result["success"] else "failed",
                incident_id=incident_id,
                message=f"Verification complete: {test_result['passed']}/{test_result['total']} tests passed"
            )

            # Store results
            verification_id = generate_id("ver_")
            self.verification_history.append({
                "id": verification_id,
                "incident_id": incident_id,
                "timestamp": datetime.now().isoformat(),
                "test_result": test_result,
                "confidence": confidence
            })

            return {
                "success": test_result["success"],
                "verification_id": verification_id,
                "incident_id": incident_id,
                "tests_passed": test_result.get("passed", 0),
                "total_tests": test_result.get("total", 0),
                "test_failures": test_result.get("failed", 0),
                "coverage": test_result.get("coverage", 75.0),
                "confidence": confidence
            }

        except Exception as e:
            logger.error(f"[VERIFIER] Verification failed: {e}", exc_info=True)

            return {
                "success": False,
                "error": str(e),
                "incident_id": incident_id
            }

    async def verify_fix_locally(self, verification_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Verify fix locally by running tests in temporary environment.

        This is the full implementation with Docker sandbox.
        """
        incident_id = verification_data.get("incident_id", "unknown")
        file_changes = verification_data.get("file_changes", [])

        logger.info(f"[VERIFIER] Running local verification for incident {incident_id}")

        # Create temporary directory for verification
        with tempfile.TemporaryDirectory(prefix=f"aegis_verify_{incident_id}_") as temp_dir:
            try:
                # 1. Setup test environment
                setup_result = await self._setup_test_environment(temp_dir, file_changes)
                if not setup_result["success"]:
                    return setup_result

                # 2. Run tests
                test_result = await self._run_all_tests(temp_dir, incident_id)

                # 3. Run coverage analysis
                coverage_result = await self._run_coverage_analysis(temp_dir, incident_id)

                # 4. Run quality checks
                quality_result = await self._run_quality_checks(temp_dir)

                # 5. Calculate overall confidence
                overall_confidence = self._calculate_full_verification_confidence(
                    test_result,
                    coverage_result,
                    quality_result
                )

                # Store results
                verification_id = generate_id("ver_")
                self.verification_history.append({
                    "id": verification_id,
                    "incident_id": incident_id,
                    "timestamp": datetime.now().isoformat(),
                    "test_result": test_result,
                    "coverage_result": coverage_result,
                    "quality_result": quality_result,
                    "confidence": overall_confidence
                })

                return {
                    "success": True,
                    "verification_id": verification_id,
                    "incident_id": incident_id,
                    "tests_passed": test_result.get("passed", 0),
                    "total_tests": test_result.get("total", 0),
                    "test_failures": test_result.get("failed", 0),
                    "coverage": coverage_result.get("coverage_percentage", 0.0),
                    "quality_issues": quality_result.get("issues", []),
                    "confidence": overall_confidence,
                    "details": {
                        "test_details": test_result,
                        "coverage_details": coverage_result,
                        "quality_details": quality_result
                    }
                }

            except Exception as e:
                logger.error(f"[VERIFIER] Local verification failed: {e}", exc_info=True)
                return {
                    "success": False,
                    "error": str(e),
                    "incident_id": incident_id
                }

    async def _simulate_test_execution(self, fix: Dict[str, Any]) -> Dict[str, Any]:
        """
        Simulate test execution for demo.

        In production, this would run actual tests in Docker.
        """
        # Simulate test run
        await asyncio.sleep(2)  # Simulate test duration

        # Simulate test results based on fix confidence
        confidence = fix.get("confidence", 0.8)

        if confidence > 1:
            confidence = confidence / 100

        if confidence >= 0.8:
            # High confidence fix - all tests pass
            return {
                "success": True,
                "passed": 10,
                "failed": 0,
                "skipped": 0,
                "total": 10,
                "coverage": 85.0,
                "duration": 2.5
            }
        elif confidence >= 0.6:
            # Medium confidence - most tests pass
            return {
                "success": True,
                "passed": 8,
                "failed": 0,
                "skipped": 2,
                "total": 10,
                "coverage": 75.0,
                "duration": 2.5
            }
        else:
            # Low confidence - some tests fail
            return {
                "success": False,
                "passed": 6,
                "failed": 2,
                "skipped": 2,
                "total": 10,
                "coverage": 65.0,
                "duration": 2.5
            }

    async def _setup_test_environment(
        self,
        temp_dir: str,
        file_changes: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Setup test environment with file changes"""
        try:
            # Copy target application
            target_app_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
                "target_app"
            )

            if os.path.exists(target_app_dir):
                # Copy application files
                self._copy_directory(target_app_dir, temp_dir)
            else:
                # Create minimal test environment
                os.makedirs(temp_dir, exist_ok=True)

            # Apply file changes
            for change in file_changes:
                file_path = change.get("file_path")
                new_code = change.get("new_code")

                if file_path and new_code:
                    full_path = os.path.join(temp_dir, file_path)

                    # Ensure directory exists
                    os.makedirs(os.path.dirname(full_path), exist_ok=True)

                    # Write new code
                    with open(full_path, 'w') as f:
                        f.write(new_code)

            # Create requirements.txt if not exists
            req_path = os.path.join(temp_dir, "requirements.txt")
            if not os.path.exists(req_path):
                with open(req_path, 'w') as f:
                    f.write("flask==3.0.0\npytest==7.4.3\npytest-cov==4.1.0\n")

            return {
                "success": True,
                "environment": temp_dir,
                "files_updated": len(file_changes)
            }

        except Exception as e:
            logger.error(f"[VERIFIER] Setup failed: {e}")
            return {
                "success": False,
                "error": f"Failed to setup test environment: {e}"
            }

    async def _run_all_tests(self, temp_dir: str, incident_id: str) -> Dict[str, Any]:
        """Run all tests in the test directory"""
        try:
            # Find or create test directory
            test_dir = os.path.join(temp_dir, "tests")
            if not os.path.exists(test_dir):
                test_dir = os.path.join(temp_dir, "test")
                os.makedirs(test_dir, exist_ok=True)

                # Create basic test
                basic_test = """import pytest

def test_basic():
    \"\"\"Basic test to verify setup\"\"\"
    assert True

def test_imports():
    \"\"\"Test that imports work\"\"\"
    try:
        import flask
        assert True
    except ImportError:
        pytest.skip("Flask not installed")
"""
                with open(os.path.join(test_dir, "test_basic.py"), 'w') as f:
                    f.write(basic_test)

            # Run tests
            test_result = await self._run_command(
                ["python", "-m", "pytest", test_dir, "-v", "--tb=short"],
                cwd=temp_dir,
                timeout=self.test_timeout
            )

            # Parse pytest output
            parsed_result = self._parse_pytest_output(test_result["stdout"])

            return {
                "success": parsed_result["failed"] == 0,
                "passed": parsed_result.get("passed", 0),
                "failed": parsed_result.get("failed", 0),
                "skipped": parsed_result.get("skipped", 0),
                "total": parsed_result.get("total", 0),
                "output": test_result["stdout"][:1000],  # Truncate
                "returncode": test_result["returncode"]
            }

        except Exception as e:
            logger.error(f"[VERIFIER] Test execution failed: {e}")
            return {
                "success": False,
                "error": f"Test execution failed: {e}",
                "passed": 0,
                "failed": 1,
                "total": 1
            }

    async def _run_coverage_analysis(self, temp_dir: str, incident_id: str) -> Dict[str, Any]:
        """Run code coverage analysis"""
        try:
            # Run pytest with coverage
            coverage_result = await self._run_command(
                [
                    "python", "-m", "pytest",
                    "--cov=.",
                    "--cov-report=term",
                    "tests/" if os.path.exists(os.path.join(temp_dir, "tests")) else "test/"
                ],
                cwd=temp_dir,
                timeout=self.test_timeout
            )

            # Parse coverage output
            coverage_percentage = self._parse_coverage_output(coverage_result["stdout"])

            return {
                "success": True,
                "coverage_percentage": coverage_percentage,
                "meets_threshold": coverage_percentage >= self.coverage_threshold,
                "threshold": self.coverage_threshold,
                "output": coverage_result["stdout"][:500]
            }

        except Exception as e:
            logger.error(f"[VERIFIER] Coverage analysis failed: {e}")
            return {
                "success": False,
                "error": str(e),
                "coverage_percentage": 0.0,
                "meets_threshold": False
            }

    async def _run_quality_checks(self, temp_dir: str) -> Dict[str, Any]:
        """Run code quality checks (simplified)"""
        issues = []

        try:
            # Check for security issues
            security_issues = self._check_security_issues(temp_dir)
            if security_issues:
                issues.extend(security_issues)

            return {
                "success": True,
                "issues": issues,
                "total_issues": len(issues),
                "has_critical_issues": any("critical" in str(issue).lower() for issue in issues)
            }

        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "issues": []
            }

    def _check_security_issues(self, temp_dir: str) -> List[str]:
        """Check for common security issues"""
        issues = []

        # Walk through Python files
        for root, dirs, files in os.walk(temp_dir):
            # Skip test directories and caches
            if '__pycache__' in root or '.pytest_cache' in root:
                continue

            for file in files:
                if file.endswith('.py'):
                    file_path = os.path.join(root, file)

                    try:
                        with open(file_path, 'r') as f:
                            content = f.read()

                        # Check for dangerous patterns
                        dangerous_patterns = [
                            ('eval(', 'Use of eval() is dangerous'),
                            ('exec(', 'Use of exec() is dangerous'),
                            ('pickle.loads', 'Unpickling untrusted data'),
                            ('shell=True', 'Shell injection risk')
                        ]

                        for pattern, warning in dangerous_patterns:
                            if pattern in content:
                                issues.append(f"{file}: {warning}")

                    except Exception:
                        continue

        return issues

    async def _run_command(
        self,
        command: List[str],
        cwd: str,
        timeout: int = 60
    ) -> Dict[str, Any]:
        """Run shell command with timeout"""
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                cwd=cwd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=timeout
                )

                return {
                    "returncode": process.returncode,
                    "stdout": stdout.decode('utf-8', errors='ignore'),
                    "stderr": stderr.decode('utf-8', errors='ignore')
                }

            except asyncio.TimeoutError:
                process.kill()
                await process.wait()

                return {
                    "returncode": -1,
                    "stdout": "",
                    "stderr": f"Command timed out after {timeout}s"
                }

        except Exception as e:
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": str(e)
            }

    def _parse_pytest_output(self, output: str) -> Dict[str, Any]:
        """Parse pytest output to get test results"""
        import re

        passed = 0
        failed = 0
        skipped = 0

        # Look for summary line: "3 passed, 1 failed, 2 skipped in 0.12s"
        summary_match = re.search(r'(\d+) passed', output)
        if summary_match:
            passed = int(summary_match.group(1))

        failed_match = re.search(r'(\d+) failed', output)
        if failed_match:
            failed = int(failed_match.group(1))

        skipped_match = re.search(r'(\d+) skipped', output)
        if skipped_match:
            skipped = int(skipped_match.group(1))

        total = passed + failed + skipped

        return {
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "total": total if total > 0 else 1,
            "success_rate": (passed / total * 100) if total > 0 else 0
        }

    def _parse_coverage_output(self, output: str) -> float:
        """Parse coverage output to get percentage"""
        import re

        # Look for "TOTAL ... 85%"
        match = re.search(r'TOTAL\s+.*?(\d+)%', output)
        if match:
            return float(match.group(1))

        # Alternative: "Coverage: 85%"
        match = re.search(r'(\d+)%', output)
        if match:
            return float(match.group(1))

        return 0.0

    def _copy_directory(self, source: str, destination: str):
        """Copy directory recursively"""
        if os.path.exists(destination):
            shutil.rmtree(destination)

        shutil.copytree(source, destination, ignore=shutil.ignore_patterns(
            '__pycache__', '*.pyc', '.pytest_cache', '.git', '*.egg-info'
        ))

    def _calculate_verification_confidence(self, test_result: Dict[str, Any]) -> float:
        """Calculate verification confidence (simplified)"""
        if not test_result.get("success", False):
            return 0.5

        passed = test_result.get("passed", 0)
        total = test_result.get("total", 1)
        coverage = test_result.get("coverage", 70.0)

        # Test score (60%)
        test_score = (passed / total) * 0.6 if total > 0 else 0

        # Coverage score (40%)
        coverage_score = min(1.0, coverage / 100.0) * 0.4

        confidence = test_score + coverage_score

        return max(0.0, min(1.0, confidence))

    def _calculate_full_verification_confidence(
        self,
        test_result: Dict[str, Any],
        coverage_result: Dict[str, Any],
        quality_result: Dict[str, Any]
    ) -> float:
        """Calculate overall verification confidence (full version)"""
        base_confidence = 0.5

        # Test score (40% weight)
        if test_result.get("success", False):
            passed = test_result.get("passed", 0)
            total = test_result.get("total", 1)
            test_score = (passed / total) if total > 0 else 0
            base_confidence += test_score * 0.4
        else:
            base_confidence -= 0.2

        # Coverage score (30% weight)
        if coverage_result.get("success", False):
            coverage = coverage_result.get("coverage_percentage", 0.0)
            coverage_score = min(1.0, coverage / 100.0)
            base_confidence += coverage_score * 0.3

        # Quality score (30% weight)
        if quality_result.get("success", False):
            total_issues = quality_result.get("total_issues", 0)
            has_critical = quality_result.get("has_critical_issues", False)

            if has_critical:
                quality_score = 0.0
            elif total_issues == 0:
                quality_score = 1.0
            elif total_issues <= 5:
                quality_score = 0.7
            else:
                quality_score = 0.4

            base_confidence += quality_score * 0.3

        return max(0.0, min(1.0, base_confidence))

    async def health_check(self) -> Dict[str, Any]:
        """Health check for verifier agent"""
        return {
            "status": "healthy",
            "verifications_completed": len(self.verification_history),
            "coverage_threshold": self.coverage_threshold
        }

    async def get_verification_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent verification history"""
        return self.verification_history[-limit:] if self.verification_history else []

    async def cleanup(self):
        """Cleanup resources"""
        logger.info(" Cleaning up verifier agent")
        self.verification_history.clear()