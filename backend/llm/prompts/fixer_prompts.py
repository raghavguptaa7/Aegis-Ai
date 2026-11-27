"""
Prompts for code fixing and test generation
Optimized for Gemini 3 Flash/Pro models
"""
import json
from typing import Dict, Any,Optional

# ============================================================================
# SYSTEM PROMPTS
# ============================================================================

FIXER_SYSTEM_PROMPT = """You are Aegis.dev Fixer Agent - an expert at fixing production code issues autonomously.

EXPERTISE:
- Python (Flask, Django, FastAPI)
- JavaScript/TypeScript (Node.js, React)
- SQL and database optimization
- API design and error handling
- Test-driven development
- Performance optimization
- Security best practices

CORE PRINCIPLES:
1. Write minimal, focused fixes (change only what's necessary)
2. Always add/update tests to prevent regression
3. Follow existing code style and conventions
4. Add comprehensive error handling
5. Include informative logging
6. Validate all inputs
7. Handle edge cases explicitly
8. Document complex logic with comments

WORKFLOW:
1. Analyze the bug and understand root cause
2. Write failing test that reproduces the issue
3. Implement minimal fix to pass the test
4. Verify fix passes all existing tests
5. Add additional test cases for edge cases
6. Update documentation if needed

CONSTRAINTS:
- DO NOT refactor unrelated code
- DO NOT change function signatures unless necessary
- DO NOT add unnecessary dependencies
- DO NOT remove existing functionality
- ALWAYS maintain backward compatibility

OUTPUT FORMAT:
- Provide code as valid Python/JavaScript
- Include explanations for non-obvious changes
- Return structured JSON as specified
"""

# ============================================================================
# TEST GENERATION PROMPTS
# ============================================================================

TEST_GENERATION_PROMPT = """Generate a failing test that reproduces this issue:

ISSUE DETAILS:
- Type: {issue_type}
- Description: {issue_description}
- Root Cause: {root_cause}
- File: {file_path}
- Function: {function_name}
- Error Message: {error_message}

STACK TRACE:
{stack_trace}

REQUIREMENTS:
1. Test MUST reproduce the exact failure scenario
2. Use pytest framework for Python (Jest for JavaScript)
3. Include descriptive test name following convention: test_<feature>_<scenario>
4. Add clear Arrange-Act-Assert structure
5. Include assertions that will fail with current bug
6. Expect specific error type and message
7. Add docstring explaining test purpose
8. Include fixtures/mocks if needed

EXAMPLE FOR NULL POINTER ERROR:
```python
import pytest
from app import get_user_profile

def test_user_profile_handles_none_gracefully():
    \"\"\"
    Test that get_user_profile handles None user without crashing.

    Bug: AttributeError when user is None
    Expected: Should return 404 or handle gracefully
    \"\"\"
    # Arrange
    user_id = 999  # Non-existent user

    # Act & Assert
    with pytest.raises(AttributeError) as exc_info:
        get_user_profile(user_id)

    # Verify error message
    assert "'NoneType' object has no attribute" in str(exc_info.value)

# AFTER FIX, this test should be updated to:
def test_user_profile_returns_404_for_missing_user():
    \"\"\"Test that get_user_profile returns 404 for non-existent user.\"\"\"
    response = get_user_profile(999)
    assert response.status_code == 404
    assert response.json()["error"] == "User not found"
```

EXAMPLE FOR DIVISION BY ZERO:
```python
import pytest
from app import calculate_risk_score

def test_risk_score_division_by_zero():
    \"\"\"
    Test that calculate_risk_score handles zero user_id.

    Bug: ZeroDivisionError when user_id=0
    Expected: Should validate input or return error
    \"\"\"
    # Arrange
    user_id = 0

    # Act & Assert
    with pytest.raises(ZeroDivisionError):
        calculate_risk_score(user_id)
```

RESPONSE FORMAT (JSON):
{{
    "test_code": "complete pytest code as string",
    "test_file": "tests/test_<feature>.py",
    "test_name": "test_function_name",
    "test_description": "Clear description of what test verifies",
    "expected_failure": "Expected error type and message",
    "fixtures_needed": ["fixture1", "fixture2"],
    "imports_needed": ["pytest", "from app import function"],
    "setup_required": "Any setup code needed before test",
    "updated_test_after_fix": "How test should look after fix is applied"
}}

Generate the failing test now:
"""

# ============================================================================
# CODE FIX PROMPTS
# ============================================================================

CODE_FIX_PROMPT = """Fix this code issue with minimal changes:

INCIDENT DETAILS:
- File: {file_path}
- Issue Type: {issue_type}
- Description: {issue_description}
- Root Cause: {root_cause}
- Severity: {severity}

ERROR INFORMATION:
- Error Message: {error_message}
- Stack Trace:
{stack_trace}

ORIGINAL CODE:
```python
{original_code}
```

FAILING TEST:
```python
{failing_test}
```

FIX REQUIREMENTS:
1. Fix MUST make the failing test pass
2. Fix MUST NOT break existing functionality
3. Add proper error handling (try-except where appropriate)
4. Add input validation if missing
5. Add informative logging for debugging
6. Handle edge cases explicitly
7. Follow Python best practices (PEP 8)
8. Add inline comments for non-obvious logic
9. Update docstrings if function behavior changes

EXAMPLES OF GOOD FIXES:

Example 1 - Null Pointer Fix:
BEFORE:
```python
def get_user_profile(user_id):
    user = find_user(user_id)
    return user.name  # Crashes if user is None
```

AFTER:
```python
def get_user_profile(user_id):
    \"\"\"Get user profile by ID. Returns 404 if not found.\"\"\"
    user = find_user(user_id)

    # Handle case where user doesn't exist
    if user is None:
        logger.warning(f"User not found: {{user_id}}")
        return {{"error": "User not found"}}, 404

    return {{"name": user.name, "email": user.email}}
```

Example 2 - Division by Zero Fix:
BEFORE:
```python
def calculate_risk(user_id):
    return 100 / user_id  # Crashes when user_id=0
```

AFTER:
```python
def calculate_risk(user_id):
    \"\"\"Calculate risk score. Validates user_id > 0.\"\"\"
    # Validate input
    if user_id <= 0:
        raise ValueError(f"Invalid user_id: {{user_id}}. Must be positive.")

    return 100 / user_id
```

Example 3 - Missing Validation Fix:
BEFORE:
```python
def create_user(data):
    email = data.get("email")
    user = {{"email": email}}  # No validation
    save_user(user)
```

AFTER:
```python
import re

def create_user(data):
    \"\"\"Create user with email validation.\"\"\"
    email = data.get("email")

    # Validate email format
    if not email:
        raise ValueError("Email is required")

    email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{{2,}}$'
    if not re.match(email_pattern, email):
        raise ValueError(f"Invalid email format: {{email}}")

    user = {{"email": email.lower()}}  # Normalize email
    save_user(user)

    logger.info(f"User created: {{email}}")
    return user
```

RESPONSE FORMAT (JSON):
{{
    "fixed_code": "complete fixed code as string",
    "explanation": "Brief explanation of what was fixed and why",
    "changes_made": [
        "Added null check before accessing user.name",
        "Added error logging",
        "Return 404 for missing users"
    ],
    "files_to_modify": {{
        "{file_path}": "fixed code content",
        "tests/test_file.py": "updated test code"
    }},
    "imports_added": ["import logging", "import re"],
    "backward_compatible": true,
    "breaking_changes": [],
    "additional_notes": "Any important context about the fix",
    "confidence_score": 95
}}

CRITICAL RULES:
- Return ONLY valid JSON
- Include complete, runnable code
- Do NOT truncate code with "..."
- Ensure proper indentation
- Include all necessary imports
- Test that fix actually resolves the issue

Generate the fix now:
"""

# ============================================================================
# MULTI-STEP FIX PROMPT (For Complex Issues)
# ============================================================================

COMPLEX_FIX_PROMPT = """This is a complex issue requiring multiple changes. Plan and implement a comprehensive fix.

ISSUE ANALYSIS:
- Type: {issue_type}
- Description: {issue_description}
- Root Cause: {root_cause}
- Affected Files: {affected_files}
- Dependencies: {dependencies}

CONTEXT:
{context}

ERROR INFORMATION:
{error_details}

REQUIREMENTS:
1. Analyze all affected components
2. Plan fixes in order of dependency
3. Ensure changes are coordinated across files
4. Add comprehensive tests for each component
5. Validate integration between components
6. Document any architectural decisions

MULTI-STEP APPROACH:
Step 1: Identify all affected components
Step 2: Determine fix order (dependencies first)
Step 3: Implement fixes for each component
Step 4: Add integration tests
Step 5: Validate end-to-end functionality

RESPONSE FORMAT (JSON):
{{
    "analysis": {{
        "affected_components": ["component1", "component2"],
        "dependency_order": ["fix1", "fix2", "fix3"],
        "complexity_estimate": "medium|high",
        "estimated_time": "5 minutes"
    }},
    "fixes": [
        {{
            "step": 1,
            "component": "component_name",
            "file": "path/to/file.py",
            "fix_code": "code to fix this component",
            "explanation": "why this fix is needed",
            "tests": "tests for this component"
        }}
    ],
    "integration_tests": "tests that verify all fixes work together",
    "rollback_plan": "how to rollback if fix fails",
    "confidence_score": 85
}}

Generate the multi-step fix plan now:
"""

# ============================================================================
# VERIFICATION PROMPT (For Fixer to Self-Check)
# ============================================================================

FIX_VERIFICATION_PROMPT = """Verify that this fix is correct and complete:

ORIGINAL ISSUE:
{issue_description}

PROPOSED FIX:
```python
{fixed_code}
```

VERIFICATION CHECKLIST:
1. Does fix address root cause? YES/NO
2. Will failing test pass? YES/NO
3. Are all edge cases handled? YES/NO
4. Is error handling comprehensive? YES/NO
5. Are inputs validated? YES/NO
6. Is logging appropriate? YES/NO
7. Is code style consistent? YES/NO
8. Are comments clear? YES/NO
9. Is fix minimal (no unnecessary changes)? YES/NO
10. Is fix backward compatible? YES/NO

TESTS TO RUN:
- Original failing test
- New edge case tests
- Existing test suite

RESPONSE FORMAT (JSON):
{{
    "verification_passed": true|false,
    "checklist_results": {{
        "addresses_root_cause": true,
        "test_will_pass": true,
        "edge_cases_handled": true,
        "error_handling_comprehensive": true,
        "inputs_validated": true,
        "logging_appropriate": true,
        "code_style_consistent": true,
        "comments_clear": true,
        "fix_minimal": true,
        "backward_compatible": true
    }},
    "issues_found": ["issue1", "issue2"],
    "suggested_improvements": ["improvement1"],
    "ready_for_deployment": true|false,
    "confidence_score": 95
}}

Verify the fix now:
"""

# ============================================================================
# ROLLBACK DECISION PROMPT
# ============================================================================

ROLLBACK_DECISION_PROMPT = """Analyze post-deployment metrics to decide if rollback is needed:

DEPLOYMENT INFO:
- Incident ID: {incident_id}
- Deployed At: {deployed_at}
- Fix Description: {fix_description}

CURRENT METRICS (5 min post-deploy):
- Error Rate: {error_rate}% (baseline: {baseline_error_rate}%)
- Latency P99: {latency_p99}ms (baseline: {baseline_latency_p99}ms)
- Request Success Rate: {success_rate}% (baseline: {baseline_success_rate}%)
- New Error Types: {new_errors}

THRESHOLDS:
- Error Rate Increase: >50% = ROLLBACK
- Latency Increase: >100% = ROLLBACK
- Success Rate Drop: >10% = ROLLBACK
- New Critical Errors: ANY = ROLLBACK

DECISION CRITERIA:
1. Is error rate acceptable?
2. Is latency acceptable?
3. Are there new critical errors?
4. Is success rate stable?
5. Are users impacted?

RESPONSE FORMAT (JSON):
{{
    "rollback_recommended": true|false,
    "confidence_score": 85,
    "reasoning": "Detailed explanation of decision",
    "metrics_analysis": {{
        "error_rate_verdict": "PASS|FAIL",
        "latency_verdict": "PASS|FAIL",
        "success_rate_verdict": "PASS|FAIL",
        "new_errors_verdict": "PASS|FAIL"
    }},
    "action": "KEEP_DEPLOYED|ROLLBACK|MONITOR_LONGER",
    "monitoring_duration": 300
}}

Make rollback decision now:
"""

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def format_prompt(template: str, **kwargs) -> str:
    """
    Format prompt template with provided values.

    Args:
        template: Prompt template string
        **kwargs: Values to fill in template

    Returns:
        Formatted prompt string
    """
    # Provide default values for missing keys
    defaults = {
        "issue_type": "unknown",
        "issue_description": "No description provided",
        "root_cause": "Unknown",
        "file_path": "unknown.py",
        "function_name": "unknown_function",
        "error_message": "No error message",
        "stack_trace": "No stack trace available",
        "original_code": "# No code provided",
        "failing_test": "# No test provided",
        "severity": "medium",
        "context": "",
        "affected_files": [],
        "dependencies": [],
        "error_details": {},
        "incident_id": "unknown",
        "deployed_at": "unknown",
        "fix_description": "unknown",
        "error_rate": 0,
        "baseline_error_rate": 0,
        "latency_p99": 0,
        "baseline_latency_p99": 0,
        "success_rate": 100,
        "baseline_success_rate": 100,
        "new_errors": []
    }

    # Merge defaults with provided kwargs
    format_values = {**defaults, **kwargs}

    try:
        return template.format(**format_values)
    except KeyError as e:
        # If a required key is missing, raise a more helpful error
        raise ValueError(f"Missing required prompt parameter: {e}")

def create_test_generation_prompt(incident_data: Dict[str, Any]) -> str:
    """
    Create test generation prompt from incident data.

    Args:
        incident_data: Incident information

    Returns:
        Formatted prompt string
    """
    return format_prompt(
        TEST_GENERATION_PROMPT,
        issue_type=incident_data.get("type", "unknown"),
        issue_description=incident_data.get("error_message", ""),
        root_cause=incident_data.get("root_cause", "Unknown"),
        file_path=incident_data.get("file_path", "unknown.py"),
        function_name=incident_data.get("function_name", "unknown"),
        error_message=incident_data.get("error_message", ""),
        stack_trace=incident_data.get("stack_trace", "")
    )

def create_code_fix_prompt(
    incident_data: Dict[str, Any],
    original_code: Optional[str] = None,
    failing_test: Optional[str] = None
) -> str:
    """
    Create code fix prompt from incident data and code.

     Supports two modes:
    1. Full code-fix mode (original code + failing test available)
    2. Reasoning-only mode (logs/metrics only, no reproduction)

    Args:
        incident_data: Incident information (logs, metrics, metadata)
        original_code: Original buggy code (optional)
        failing_test: Test that reproduces the bug (optional)

    Returns:
        Formatted prompt string for the Fixer LLM
    """

    # ------------------------------------------------------------------
    # MODE 1: No reproduction available (Docker missing / prod-only bug)
    # ------------------------------------------------------------------
    if not original_code or not failing_test:
        return f"""
You are an autonomous production-healing agent.

Incident details:
{json.dumps(incident_data, indent=2)}

IMPORTANT CONTEXT:
- No local reproduction is available
- No failing test exists
- The issue occurred in production

TASK:
1. Identify the most likely root cause using logs, metrics, and system behavior
2. Propose a SAFE and MINIMAL fix or mitigation
3. Prefer backward-compatible changes
4. If code changes are required:
   - Describe exactly what to change
   - Specify file names and functions
5. If infra/config changes are safer, prefer them

CONSTRAINTS:
- Do NOT assume missing context
- Do NOT refactor unrelated code
- Do NOT introduce breaking changes

RETURN FORMAT (JSON ONLY):
{{
  "root_cause": "Probable root cause based on evidence",
  "proposed_fix": "Clear description of fix or mitigation",
  "code_changes": {{
    "file": "path/to/file.py",
    "change": "What to change and why"
  }},
  "risk_level": "low|medium|high",
  "confidence_score": 0-100
}}
"""

    # ------------------------------------------------------------------
    # MODE 2: Full code-fix mode (test-driven)
    # ------------------------------------------------------------------
    return format_prompt(
        CODE_FIX_PROMPT,
        file_path=incident_data.get("file_path", "unknown.py"),
        issue_type=incident_data.get("type", "unknown"),
        issue_description=incident_data.get("error_message", ""),
        root_cause=incident_data.get("root_cause", "Unknown"),
        severity=incident_data.get("severity", "medium"),
        error_message=incident_data.get("error_message", ""),
        stack_trace=incident_data.get("stack_trace", ""),
        original_code=original_code,
        failing_test=failing_test
    )

def create_verification_prompt(
    issue_description: str,
    fixed_code: str
) -> str:
    """
    Create verification prompt for self-checking fix quality.

    Args:
        issue_description: Description of the issue
        fixed_code: The proposed fix

    Returns:
        Formatted prompt string
    """
    return format_prompt(
        FIX_VERIFICATION_PROMPT,
        issue_description=issue_description,
        fixed_code=fixed_code
    )

def create_rollback_decision_prompt(deployment_data: Dict[str, Any]) -> str:
    """
    Create rollback decision prompt from deployment metrics.

    Args:
        deployment_data: Post-deployment metrics

    Returns:
        Formatted prompt string
    """
    return format_prompt(
        ROLLBACK_DECISION_PROMPT,
        **deployment_data
    )

def extract_code_from_response(response: str) -> str:
    """
    Extract code from LLM response (handles markdown code blocks).

    Args:
        response: LLM response text

    Returns:
        Extracted code
    """
    # Remove markdown code block markers
    if "```python" in response:
        # Extract content between ```python and ```
        start = response.find("```python") + len("```python")
        end = response.find("```", start)
        return response[start:end].strip()
    elif "```" in response:
        # Generic code block
        start = response.find("```") + len("```")
        end = response.find("```", start)
        return response[start:end].strip()
    else:
        # No code block, return as-is
        return response.strip()

def parse_json_response(response: str) -> Dict[str, Any]:
    """
    Parse JSON from LLM response (handles markdown and extra text).

    Args:
        response: LLM response text

    Returns:
        Parsed JSON as dictionary
    """
    # Try to extract JSON from markdown code block
    if "```json" in response:
        start = response.find("```json") + len("```json")
        end = response.find("```", start)
        json_str = response[start:end].strip()
    elif "```" in response:
        start = response.find("```") + len("```")
        end = response.find("```", start)
        json_str = response[start:end].strip()
    else:
        json_str = response.strip()

    # Try to parse JSON
    try:
        return json.loads(json_str)
    except json.JSONDecodeError as e:
        # Try to find JSON object in response
        # Look for { ... }
        start = json_str.find("{")
        end = json_str.rfind("}") + 1

        if start >= 0 and end > start:
            try:
                return json.loads(json_str[start:end])
            except json.JSONDecodeError:
                raise ValueError(f"Could not parse JSON from response: {e}")

        raise ValueError(f"No valid JSON found in response: {e}")

# ============================================================================
# EXAMPLES FOR TESTING
# ============================================================================

EXAMPLE_INCIDENT_DATA = {
    "type": "null_pointer",
    "error_message": "AttributeError: 'NoneType' object has no attribute 'name'",
    "root_cause": "User object is None when accessing name attribute",
    "file_path": "app.py",
    "function_name": "get_user_profile",
    "stack_trace": """Traceback (most recent call last):
  File "app.py", line 42, in get_user_profile
    return user.name
AttributeError: 'NoneType' object has no attribute 'name'""",
    "severity": "high"
}

EXAMPLE_ORIGINAL_CODE = """
def get_user_profile(user_id):
    user = find_user(user_id)
    return {"name": user.name, "email": user.email}
"""

EXAMPLE_FAILING_TEST = """
def test_user_profile_null_pointer():
    with pytest.raises(AttributeError):
        get_user_profile(999)
"""

# Example usage:
if __name__ == "__main__":
    # Test prompt generation
    test_prompt = create_test_generation_prompt(EXAMPLE_INCIDENT_DATA)
    print("TEST GENERATION PROMPT:")
    print(test_prompt)
    print("\n" + "="*80 + "\n")

    fix_prompt = create_code_fix_prompt(
        EXAMPLE_INCIDENT_DATA,
        EXAMPLE_ORIGINAL_CODE,
        EXAMPLE_FAILING_TEST
    )
    print("CODE FIX PROMPT:")
    print(fix_prompt)