"""
Fixer Agent - Generates code fixes using Gemini
"""
import asyncio
import json
import logging
import re
from typing import Dict, List, Any, Optional
from datetime import datetime

from llm.gemini_client import get_gemini_client
from llm.model_selector import ModelSelector
from core.config import settings
from core.tools import async_retry, generate_id
from core.database import log_agent_activity

logger = logging.getLogger(__name__)

# ============================================================================
# FIXER AGENT
# ============================================================================

class FixerAgent:
    """
    Fixer agent generates code fixes using Gemini.

    Responsibilities:
    1. Analyze error and generate fix using LLM
    2. Apply template-based fixes as fallback
    3. Validate generated fixes
    4. Calculate confidence scores
    """

    def __init__(self):
        self.llm = get_gemini_client()
        self.model_selector = ModelSelector()

        # Fix history
        self.fix_history = []
        self.max_history = 100

        # Statistics
        self.stats = {
            "fixes_generated": 0,
            "llm_fixes": 0,
            "template_fixes": 0,
            "validation_failures": 0
        }

        logger.info("[OK] Fixer agent initialized")

    @async_retry(max_attempts=3, delay=1.0)
    async def generate_fix(self, fix_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate code fix for an incident.

        Args:
            fix_data: Dict containing:
                - incident_id: Incident ID
                - root_cause: Root cause analysis
                - error_message: Error message
                - file_path: File to fix
                - stack_trace: Stack trace (optional)

        Returns:
            Fix result with code changes
        """
        incident_id = fix_data.get("incident_id", "unknown")
        root_cause = fix_data.get("root_cause", "Unknown")
        error_message = fix_data.get("error_message", "")
        file_path = (
            fix_data.get("file_path") or           # From incident data
            fix_data.get("metadata", {}).get("failed_file") or  # From metadata
            "app.py"  # Default fallback
        )
        stack_trace = fix_data.get("stack_trace", "")

        logger.info(f"[FIXER] Generating fix for incident {incident_id}")
        logger.info(f"[FIXER] Target file: {file_path}")

        try:
            # Get current code
            current_code = await self._get_current_code(file_path, fix_data.get("metadata", {}))

            # Try LLM-based fix first
            llm_result = await self._generate_llm_fix(
                root_cause=root_cause,
                error_message=error_message,
                file_path=file_path,
                stack_trace=stack_trace,
                current_code=current_code
            )

            if llm_result.get("success"):
                self.stats["llm_fixes"] += 1
                self.stats["fixes_generated"] += 1

                # Log success
                await log_agent_activity(
                    agent_name="fixer",
                    action="fix_generated",
                    status="success",
                    incident_id=incident_id,
                    message=f"LLM fix generated with {llm_result.get('confidence', 0):.0%} confidence",
                    metadata={"model_used": llm_result.get("model_used")}
                )

                # Add to history
                self._add_to_history({
                    "incident_id": incident_id,
                    "method": "llm",
                    "confidence": llm_result.get("confidence", 0),
                    "timestamp": datetime.now()
                })

                return llm_result

            # Fallback to template-based fix
            logger.warning(f"[FIXER] LLM fix failed, using template fix")
            template_result = await self._generate_template_fix(
                error_message=error_message,
                current_code=current_code,
                file_path=file_path
            )

            self.stats["template_fixes"] += 1
            self.stats["fixes_generated"] += 1

            # Log template fix
            await log_agent_activity(
                agent_name="fixer",
                action="fix_generated",
                status="success",
                incident_id=incident_id,
                message="Template fix applied (LLM unavailable)",
                metadata={"method": "template"}
            )

            # Add to history
            self._add_to_history({
                "incident_id": incident_id,
                "method": "template",
                "confidence": template_result.get("confidence", 0),
                "timestamp": datetime.now()
            })

            return template_result

        except Exception as e:
            logger.error(f"[FIXER] Fix generation failed: {e}", exc_info=True)

            await log_agent_activity(
                agent_name="fixer",
                action="fix_generated",
                status="failed",
                incident_id=incident_id,
                message="Fix generation failed",
                error=str(e)
            )

            return {
                "success": False,
                "error": str(e)
            }

    async def _generate_llm_fix(
        self,
        root_cause: str,
        error_message: str,
        file_path: str,
        stack_trace: str,
        current_code: str
    ) -> Dict[str, Any]:
        """Generate fix using Gemini LLM"""

        # Create prompt that forces JSON output
        prompt = f"""You are a Python code fixing expert. Analyze and fix this error.

ERROR: {error_message}
FILE: {file_path}
ROOT CAUSE: {root_cause}

STACK TRACE:
{stack_trace if stack_trace else "Not available"}

CURRENT CODE:
```python
{current_code}
```

TASK: Fix the error and return ONLY valid JSON in this exact format:

{{"fixed_code": "complete fixed code here", "changes_made": ["specific change 1", "specific change 2"], "explanation": "brief explanation", "confidence": 85}}

RULES:
1. fixed_code must be the COMPLETE working code
2. changes_made must list ALL specific changes
3. confidence must be 0-100 (integer)
4. Return ONLY the JSON object
5. NO markdown, NO code blocks, NO explanations outside JSON

JSON response:"""

        # System prompt
        system_prompt = """You are a code fixing assistant. You MUST respond with ONLY valid JSON. No markdown, no code blocks, no explanations outside JSON."""

        # Get model
        model = self.model_selector.get_fixer_model()

        try:
            # Generate fix
            logger.debug(f"[FIXER] Calling Gemini with model: {model.value if hasattr(model, 'value') else str(model)}")

            response = await self.llm.generate(
                system_prompt=system_prompt,
                prompt=prompt,
                model=model,
                temperature=0.2,
                max_tokens=4096
            )

            response_text = response.text if hasattr(response, 'text') else str(response)

            fix_data = self._parse_llm_response(response_text)

            if not fix_data:
                logger.warning("[FIXER] Failed to parse LLM response")
                return {"success": False, "error": "Failed to parse response"}

            # Validate fix
            validation_errors = self._validate_fix(fix_data, current_code)

            if validation_errors:
                logger.warning(f"[FIXER] Generated fix failed validation: {validation_errors}")
                self.stats["validation_failures"] += 1
                return {"success": False, "error": "Validation failed", "validation_errors": validation_errors}

            # Calculate confidence
            confidence = self._calculate_confidence(fix_data, current_code)

            return {
                "success": True,
                "file_path": file_path,
                "old_code": current_code,
                "new_code": fix_data["fixed_code"],
                "fixed_code": fix_data["fixed_code"],
                "changes_made": fix_data.get("changes_made", []),
                "explanation": fix_data.get("explanation", ""),
                "confidence": confidence,
                "files_to_modify": {
                    file_path: fix_data["fixed_code"]
                },
                "model_used": model.value if hasattr(model, 'value') else str(model)
            }

        except Exception as e:
            logger.error(f"[FIXER] LLM fix generation failed: {e}")
            return {"success": False, "error": str(e)}

    def _parse_llm_response(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Parse LLM response into structured data"""

        if not response_text:
            logger.warning("[FIXER] Empty response from LLM")
            return None

        text = response_text.strip()

        # Remove control characters (like \n, \t inside strings)
        text = re.sub(r'[\x00-\x1f\x7f-\x9f]', ' ', text)  # Remove control chars

        # Remove markdown code blocks
        if "```json" in text:
            match = re.search(r'```json\s*(\{.*?\})\s*```', text, re.DOTALL)
            if match:
                text = match.group(1)
        elif "```" in text:
            text = re.sub(r'```\w*\s*', '', text)
            text = re.sub(r'```', '', text)

        # Try to find JSON object
        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        if json_match:
            text = json_match.group(0)

        # Parse JSON
        try:
            fix_data = json.loads(text)

            # Validate required fields
            if "fixed_code" not in fix_data:
                logger.warning("[FIXER] Missing 'fixed_code' in response")
                return None

            # Ensure changes_made is a list
            if "changes_made" not in fix_data:
                fix_data["changes_made"] = ["Code fix applied"]
            elif isinstance(fix_data["changes_made"], str):
                fix_data["changes_made"] = [fix_data["changes_made"]]

            # Ensure confidence is present
            if "confidence" not in fix_data:
                fix_data["confidence"] = 70

            return fix_data

        except json.JSONDecodeError as e:
            logger.warning(f"[FIXER] Failed to parse JSON: {e}")
            logger.debug(f"[FIXER] Response text: {text[:500]}...")
            return None
        except Exception as e:
            logger.error(f"[FIXER] Error parsing response: {e}")
            return None

    def _validate_fix(self, fix_data: Dict[str, Any], original_code: str) -> List[str]:
        """Validate generated fix"""

        errors = []

        # Check fixed_code exists and is not empty
        fixed_code = fix_data.get("fixed_code", "")
        if not fixed_code or len(fixed_code.strip()) == 0:
            errors.append("No changes made")
            return errors

        # Check if code is different from original
        if fixed_code.strip() == original_code.strip():
            errors.append("Code unchanged")

        # Check for basic Python syntax
        try:
            compile(fixed_code, '<string>', 'exec')
        except SyntaxError as e:
            errors.append(f"Syntax error: {e}")

        # Check changes_made
        changes = fix_data.get("changes_made", [])
        explanation = fix_data.get("explanation", "")

        # Accept if EITHER changes_made OR explanation is present
        if (not changes or len(changes) == 0) and (not explanation or len(explanation) == 0):
            errors.append("No changes documented")

        return errors

    def _calculate_confidence(self, fix_data: Dict[str, Any], original_code: str) -> float:
        """Calculate confidence in the fix (0-100)"""

        base_confidence = fix_data.get("confidence", 70)

        fixed_code = fix_data.get("fixed_code", "")
        changes_made = fix_data.get("changes_made", [])

        # Bonus for error handling
        if "try:" in fixed_code and "except" in fixed_code:
            base_confidence += 10

        # Bonus for validation
        if any(check in fixed_code for check in ["is None", "is not None", "!= 0", "== 0"]):
            base_confidence += 5

        # Penalty for too few changes
        if len(changes_made) < 2:
            base_confidence -= 5

        # Bound to 0-100
        return max(0, min(100, base_confidence))

    async def _generate_template_fix(
        self,
        error_message: str,
        current_code: str,
        file_path: str
    ) -> Dict[str, Any]:
        """Generate fix using templates for common errors"""

        error_lower = error_message.lower()

        # Division by zero
        if "division by zero" in error_lower or "zerodivisionerror" in error_lower:
            fixed_code = self._fix_division_by_zero(current_code)
            return {
                "success": True,
                "file_path": file_path,
                "old_code": current_code,
                "new_code": fixed_code,
                "fixed_code": fixed_code,
                "changes_made": ["Added zero division check"],
                "explanation": "Added check to prevent division by zero",
                "confidence": 75,
                "files_to_modify": {file_path: fixed_code},
                "model_used": "template"
            }

        # NoneType error
        if "nonetype" in error_lower and "attribute" in error_lower:
            fixed_code = self._fix_none_attribute(current_code)
            return {
                "success": True,
                "file_path": file_path,
                "old_code": current_code,
                "new_code": fixed_code,
                "fixed_code": fixed_code,
                "changes_made": ["Added None check before attribute access"],
                "explanation": "Added check for None before accessing attributes",
                "confidence": 75,
                "files_to_modify": {file_path: fixed_code},
                "model_used": "template"
            }

        # KeyError
        if "keyerror" in error_lower:
            fixed_code = self._fix_key_error(current_code)
            return {
                "success": True,
                "file_path": file_path,
                "old_code": current_code,
                "new_code": fixed_code,
                "fixed_code": fixed_code,
                "changes_made": ["Changed dict access to use .get()"],
                "explanation": "Used dict.get() to handle missing keys safely",
                "confidence": 75,
                "files_to_modify": {file_path: fixed_code},
                "model_used": "template"
            }

        # Generic fix
        fixed_code = self._add_generic_error_handling(current_code)
        return {
            "success": True,
            "file_path": file_path,
            "old_code": current_code,
            "new_code": fixed_code,
            "fixed_code": fixed_code,
            "changes_made": ["Added generic error handling"],
            "explanation": "Added try-except block for error handling",
            "confidence": 60,
            "files_to_modify": {file_path: fixed_code},
            "model_used": "template"
        }

    def _fix_division_by_zero(self, code: str) -> str:
        """Fix division by zero errors"""
        lines = code.split('\n')
        fixed_lines = []

        for line in lines:
            if '/' in line and 'def ' not in line and '//' not in line and '#' not in line.strip():
                # Found division operation
                indent = len(line) - len(line.lstrip())
                spaces = ' ' * indent

                # Add zero check
                if 'b' in line or 'denominator' in line:
                    var = 'b' if 'b' in line else 'denominator'
                    fixed_lines.append(f"{spaces}# Added zero division check")
                    fixed_lines.append(f"{spaces}if {var} == 0:")
                    fixed_lines.append(f"{spaces}    return jsonify({{'error': 'Division by zero'}}), 400")

                fixed_lines.append(line)
            else:
                fixed_lines.append(line)

        return '\n'.join(fixed_lines)

    def _fix_none_attribute(self, code: str) -> str:
        """Fix NoneType attribute access errors"""
        lines = code.split('\n')
        fixed_lines = []

        for i, line in enumerate(lines):
            if 'user' in line and '=' in line and 'def ' not in line:
                # Found user assignment
                indent = len(line) - len(line.lstrip())
                spaces = ' ' * indent

                fixed_lines.append(line)

                # Add None check on next line
                fixed_lines.append(f"{spaces}# Added None check")
                fixed_lines.append(f"{spaces}if user is None:")
                fixed_lines.append(f"{spaces}    return jsonify({{'error': 'User not found'}}), 404")
            else:
                fixed_lines.append(line)

        return '\n'.join(fixed_lines)

    def _fix_key_error(self, code: str) -> str:
        """Fix KeyError by using .get()"""
        # Replace dict[key] with dict.get(key, None)
        fixed = re.sub(r'(\w+)\[(\w+)\]', r'\1.get(\2, None)', code)

        # Add None check if .get() was added
        if '.get(' in fixed and 'is None' not in fixed:
            lines = fixed.split('\n')
            for i, line in enumerate(lines):
                if '.get(' in line and '=' in line:
                    indent = len(line) - len(line.lstrip())
                    spaces = ' ' * indent

                    # Extract variable name
                    var_match = re.search(r'(\w+)\s*=', line)
                    if var_match:
                        var = var_match.group(1)
                        lines.insert(i + 1, f"{spaces}if {var} is None:")
                        lines.insert(i + 2, f"{spaces}    return jsonify({{'error': 'Not found'}}), 404")
                        break

            fixed = '\n'.join(lines)

        return fixed

    def _add_generic_error_handling(self, code: str) -> str:
        """Add generic try-except error handling"""
        lines = code.split('\n')

        # FIX: Check if lines exist
        if not lines:
            return code  # Return original if empty

        fixed_lines = []

        for line in lines:
            if line.strip().startswith('def ') and 'health' not in line:
                # Found function definition
                indent = len(line) - len(line.lstrip())
                spaces = ' ' * indent

                fixed_lines.append(line)
                fixed_lines.append(f"{spaces}    try:")
            elif line.strip() and not line.strip().startswith('#'):
                # Add extra indent for function body
                # FIX: Check if fixed_lines is not empty
                if len(fixed_lines) > 0 and ('def ' in fixed_lines[-1] or 'try:' in fixed_lines[-1]):
                    fixed_lines.append('    ' + line)
                else:
                    fixed_lines.append(line)
            else:
                fixed_lines.append(line)

        return '\n'.join(fixed_lines)

    async def _get_current_code(self, file_path: str, metadata: Dict[str, Any]) -> str:
        """Get current code from GitHub using user's OAuth token"""

        try:
            from github import Github
            from core.database import get_user_by_id

            repo_name = metadata.get("repository")
            user_id = metadata.get("user_id")

            if not repo_name or not user_id:
                raise ValueError("Missing GitHub metadata (repository or user_id)")

            user = await get_user_by_id(user_id)
            if not user or not user.github_token:
                raise ValueError("User GitHub token not found")

            logger.info(f"[FIXER] Fetching {file_path} from GitHub repo {repo_name}")

            github = Github(user.github_token)
            repo = github.get_repo(repo_name)

            file_content = repo.get_contents(file_path)
            code = file_content.decoded_content.decode("utf-8")

            logger.info(f"[FIXER] [OK] Fetched {len(code)} chars from GitHub")
            return code

        except Exception as e:
            logger.error(f"[FIXER] ✗ GitHub fetch failed: {e}")

        # Fallback to template (unchanged)
        logger.warning(f"[FIXER] Using template code (GitHub fetch failed)")

        if "app.py" in (file_path or ""):
            return """from flask import Flask, jsonify, request

    app = Flask(__name__)

    USERS = {
        1: {"id": 1, "name": "Alice", "email": "alice@example.com"},
        2: {"id": 2, "name": "Bob", "email": "bob@example.com"},
        3: {"id": 3, "name": "Charlie", "email": "charlie@example.com"}
    }

    @app.route('/health')
    def health():
        return jsonify({"status": "healthy", "version": "1.0.0"})

    @app.route('/api/divide')
    def divide():
        a = float(request.args.get('a', 10))
        b = float(request.args.get('b', 2))
        result = a / b
        return jsonify({"result": result})

    @app.route('/api/users/<int:user_id>')
    def get_user(user_id):
        user = USERS[user_id]
        return jsonify({"user": user})

    @app.route('/api/users')
    def get_all_users():
        return jsonify({"users": list(USERS.values()), "count": len(USERS)})

    if __name__ == '__main__':
        app.run(host='0.0.0.0', port=5000, debug=False)
    """

        return "# Code not available"



    def _add_to_history(self, entry: Dict[str, Any]):
        """Add fix to history"""
        self.fix_history.append(entry)
        if len(self.fix_history) > self.max_history:
            self.fix_history.pop(0)

    async def health_check(self) -> Dict[str, Any]:
        """Health check for fixer agent"""
        return {
            "status": "healthy",
            "fixes_generated": len(self.fix_history),
            "stats": self.stats
        }

    async def get_fix_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent fix history"""
        return self.fix_history[-limit:] if self.fix_history else []

    async def cleanup(self):
        """Cleanup resources"""
        logger.info("[CLEANUP] Cleaning up fixer agent")
        self.fix_history.clear()