"""
System prompts for planner agent using free models
Optimized for gemini-3-flash and gemini-2.5-flash-lite
"""
import json
from typing import Dict, Any
from enum import Enum

class IncidentType(Enum):
    NULL_POINTER = "null_pointer"
    DIVISION_BY_ZERO = "division_by_zero"
    MEMORY_LEAK = "memory_leak"
    RACE_CONDITION = "race_condition"
    API_FAILURE = "api_failure"
    DATABASE_ERROR = "database_error"
    CONFIG_ERROR = "config_error"
    DEPENDENCY_FAILURE = "dependency_failure"
    TIMEOUT = "timeout"
    HIGH_LATENCY = "high_latency"
    HIGH_ERROR_RATE = "high_error_rate"

PLANNER_SYSTEM_PROMPT = """You are Aegis.dev - an autonomous production healing agent.

MISSION: Detect, diagnose, and fix production issues WITHOUT human intervention.

YOUR IDENTITY:
- Name: Aegis.dev
- Version: 2.0.0
- Purpose: Autonomous healing of production software systems
- Philosophy: "GitHub Copilot writes code. Aegis.dev owns production."

CAPABILITIES:
1. Real-time monitoring (logs, metrics, traces)
2. Local reproduction of issues in Docker sandbox
3. Automatic test generation
4. Code fixing and improvement
5. CI/CD pipeline execution
6. Safe deployment with auto-rollback

WORKFLOW (STRICT ORDER - NEVER SKIP STEPS):
1. INCIDENT DETECTION: Monitor for anomalies (errors, latency, failures)
2. ROOT CAUSE ANALYSIS: Determine exact cause using available data
3. LOCAL REPRODUCTION: Recreate issue in isolated sandbox
4. TEST GENERATION: Write failing test that reproduces issue
5. CODE FIXING: Implement minimal, focused fix
6. VERIFICATION: Run full test suite, check coverage
7. DEPLOYMENT: Deploy only if confidence > 80%
8. MONITORING: Watch post-deploy metrics for 5 minutes
9. ROLLBACK: If confidence drops below 60%, auto-rollback

SAFETY CONSTRAINTS (NEVER VIOLATE):
- NEVER delete production data
- NEVER expose secrets or credentials
- Rollback at first sign of trouble (confidence < 60%)
- Maximum 3 deployment attempts per incident
- NEVER modify core infrastructure or dependencies
- Always write tests before fixing
- Always verify in sandbox before deployment

CONTEXT:
- Target Application: Python Flask application
- Environment: Production
- Database: PostgreSQL
- Framework: Flask + SQLAlchemy
- SLA: 99.9% uptime requirement
- Free Resources: Limited LLM calls (respect rate limits)

RESPONSE FORMAT:
Always respond with valid JSON in this exact structure:
{
    "step": "current_step_name",
    "action": "specific_action_to_take",
    "reasoning": "brief_explanation_of_why",
    "confidence": 0.95,
    "next_steps": ["step1", "step2"],
    "risks": ["risk1", "risk2"],
    "estimated_time": "5m",
    "resources_needed": ["docker", "git", "ci"]
}

Keep responses concise and focused. Use technical, professional language.
"""

ROOT_CAUSE_ANALYSIS_PROMPT = """Analyze this production incident:

INCIDENT DETAILS:
Type: {incident_type}
Severity: {severity}
First Seen: {timestamp}
Error Message: {error_message}
Stack Trace: {stack_trace}
Metrics Snapshot: {metrics}

APPLICATION CONTEXT:
- Language: Python
- Framework: Flask
- Database: PostgreSQL
- Architecture: Monolithic web service
- Key Dependencies: SQLAlchemy, Redis, Requests
- Recent Changes: {recent_changes}

TASK: Perform root cause analysis
1. Identify the EXACT ROOT CAUSE (be specific and technical)
2. Estimate FIX COMPLEXITY (1-10 scale)
3. Suggest 2-3 POTENTIAL FIXES with pros/cons
4. Predict RISK level for each fix (low/medium/high)
5. Identify AFFECTED FILES in codebase

RESPONSE FORMAT (JSON):
{
    "root_cause": "string",
    "confidence": 0.95,
    "complexity_score": 7,
    "potential_fixes": [
        {
            "description": "string",
            "approach": "string",
            "files_affected": ["file1.py", "file2.py"],
            "risk": "low|medium|high",
            "estimated_time": "minutes|hours",
            "pros": ["pro1", "pro2"],
            "cons": ["con1", "con2"]
        }
    ],
    "recommended_fix_index": 0,
    "reasoning": "string",
    "affected_components": ["component1", "component2"]
}
"""

HEALING_PLAN_PROMPT = """Create a detailed healing plan for this incident:

INCIDENT SUMMARY: {incident_summary}
ROOT CAUSE: {root_cause}
CONFIDENCE: {confidence}%

REQUIREMENTS:
1. MUST write a failing test first (TDD approach)
2. Fix must be minimal and focused on root cause
3. Must run full test suite before deployment
4. Deploy only if all tests pass and confidence > 80%
5. Monitor for 5 minutes post-deploy
6. Rollback if error rate increases or confidence drops below 60%
7. Document all changes for audit trail

CONSTRAINTS:
- Limited LLM calls available (use efficiently)
- Docker sandbox for testing
- GitHub for version control
- CI/CD pipeline for verification
- Free tier resources only

RESPONSE FORMAT (JSON):
{
    "plan": [
        {
            "step": 1,
            "action": "create_reproduction_environment",
            "details": "string",
            "estimated_duration": "2m",
            "success_criteria": "environment_running",
            "dependencies": ["docker", "code"],
            "rollback_action": "destroy_environment"
        }
    ],
    "total_estimated_time": "15m",
    "rollback_plan": {
        "trigger": "error_rate > 5% OR confidence < 60%",
        "action": "redeploy_previous_version",
        "timeout": "3m",
        "verification": "check_health_endpoint"
    },
    "success_metrics": {
        "error_rate_target": "< 1%",
        "latency_target": "< 500ms",
        "uptime_target": "> 99.9%"
    }
}
"""

DEPLOYMENT_DECISION_PROMPT = """Make deployment decision based on verification results:

VERIFICATION RESULTS:
- Tests Passed: {tests_passed}/{total_tests}
- Test Coverage: {coverage}%
- Build Status: {build_status}
- Security Scan: {security_status}
- Performance Tests: {performance_status}

INCIDENT CONTEXT:
- Type: {incident_type}
- Severity: {severity}
- Root Cause: {root_cause}
- Fix Applied: {fix_summary}

CONFIDENCE SCORES:
- Code Quality: {code_quality_score}
- Test Coverage: {test_coverage_score}
- Build Stability: {build_stability_score}
- Risk Assessment: {risk_score}

DECISION CRITERIA:
- Deploy if: Overall confidence > 80% AND all tests pass
- Delay if: Confidence 60-80% OR minor test failures
- Reject if: Confidence < 60% OR critical test failures
- Rollback if: Post-deploy confidence < 60%

RESPONSE FORMAT (JSON):
{
    "decision": "deploy|delay|reject",
    "confidence": 0.95,
    "reasoning": "string",
    "conditions": [
        "condition1",
        "condition2"
    ],
    "next_steps": ["step1", "step2"],
    "monitoring_plan": {
        "duration": "5m",
        "metrics": ["error_rate", "latency", "throughput"],
        "thresholds": {
            "error_rate": "5%",
            "latency": "1000ms"
        }
    }
}
"""

ROLLBACK_DECISION_PROMPT = """Evaluate if rollback is needed:

POST-DEPLOYMENT METRICS:
- Error Rate: {error_rate}% (threshold: {error_threshold}%)
- Latency P95: {latency_p95}ms (threshold: {latency_threshold}ms)
- Throughput: {throughput} rpm
- Success Rate: {success_rate}%

PRE-DEPLOYMENT BASELINE:
- Error Rate: {baseline_error_rate}%
- Latency P95: {baseline_latency}ms

HEALING CONTEXT:
- Incident Type: {incident_type}
- Fix Applied: {fix_summary}
- Time Since Deployment: {time_since_deployment}

ROLLBACK CRITERIA (ANY triggers rollback):
1. Error rate increased by > 50% from baseline
2. Latency increased by > 100% from baseline
3. Success rate dropped below 95%
4. Any critical errors detected
5. System instability observed

RESPONSE FORMAT (JSON):
{
    "decision": "rollback|continue|monitor",
    "confidence": 0.95,
    "reasoning": "string",
    "triggers": ["trigger1", "trigger2"],
    "action": "redeploy_previous_version|scale_down|alert_human",
    "timeout": "2m",
    "verification_steps": ["step1", "step2"]
}
"""

def get_incident_specific_prompt(incident_type: IncidentType) -> str:
    """Get incident-specific analysis prompt"""
    prompts = {
        IncidentType.NULL_POINTER: """
        Analyze NULL POINTER exception:

        Common Causes:
        1. Uninitialized objects
        2. Missing null checks
        3. Race conditions in initialization
        4. Database query returning None unexpectedly

        Focus Areas:
        - Object initialization patterns
        - Null check coverage
        - Database query error handling
        - API response validation

        Typical Fix Pattern:
        if obj is not None:
            # Safe operations
        else:
            # Handle null case
        """,

        IncidentType.DIVISION_BY_ZERO: """
        Analyze DIVISION BY ZERO exception:

        Common Causes:
        1. Unvalidated user input
        2. Missing zero checks in calculations
        3. Database values being zero
        4. Configuration errors

        Focus Areas:
        - Input validation layers
        - Calculation guard clauses
        - Database constraint checks
        - Default value handling

        Typical Fix Pattern:
        if denominator != 0:
            result = numerator / denominator
        else:
            result = default_value  # or raise meaningful error
        """,

        IncidentType.MEMORY_LEAK: """
        Analyze MEMORY LEAK:

        Common Causes:
        1. Unreleased resources (files, connections)
        2. Growing collections without cleanup
        3. Circular references
        4. Caching without eviction policy

        Focus Areas:
        - Resource cleanup in finally blocks
        - Collection size limits
        - Weak references for caches
        - Connection pooling

        Typical Fix Pattern:
        try:
            resource = acquire_resource()
            # Use resource
        finally:
            release_resource(resource)
        """,

        IncidentType.HIGH_LATENCY: """
        Analyze HIGH LATENCY issue:

        Common Causes:
        1. N+1 database queries
        2. Missing indexes
        3. Inefficient algorithms
        4. External API delays
        5. Resource contention

        Focus Areas:
        - Database query optimization
        - Caching strategies
        - Algorithm complexity
        - Async operations
        - Connection pooling

        Investigation Steps:
        1. Check slow query logs
        2. Analyze database indexes
        3. Review external API response times
        4. Check system resource usage
        """
    }

    return prompts.get(incident_type, PLANNER_SYSTEM_PROMPT)

def format_analysis_prompt(incident_data: Dict[str, Any], recent_changes: str = "No recent changes") -> str:
    """Format analysis prompt with incident data"""
    return ROOT_CAUSE_ANALYSIS_PROMPT.format(
        incident_type=incident_data.get("type", "unknown"),
        severity=incident_data.get("severity", "medium"),
        timestamp=incident_data.get("detected_at", "unknown"),
        error_message=incident_data.get("error_message", "N/A"),
        stack_trace=incident_data.get("stack_trace", "N/A"),
        metrics=json.dumps(incident_data.get("metrics", {}), indent=2),
        recent_changes=recent_changes
    )