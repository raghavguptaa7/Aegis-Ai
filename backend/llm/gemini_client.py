"""
Gemini client for available models:
- gemini-3-flash (5 RPM, 250K tokens/day)
- gemini-2.5-flash (5 RPM, 250K tokens/day)
- gemini-2.5-flash-lite (10 RPM, 250K tokens/day)
"""
import json
import asyncio
from datetime import datetime, timedelta
from typing import Dict, List, Any, Optional, Union, TYPE_CHECKING
import logging

import google.generativeai as genai
from google.generativeai.types import HarmCategory, HarmBlockThreshold

from core.config import settings
from core.tools import async_retry

# Type checking import to avoid circular dependency
if TYPE_CHECKING:
    from llm.model_selector import GeminiModel

logger = logging.getLogger(__name__)

# ============================================================================
# GEMINI CLIENT
# ============================================================================

class GeminiClient:
    """
    Client for Gemini Flash models with rate limiting and fallback.

    Available models:
    - gemini-3-flash (5 RPM, 250K tokens/day)
    - gemini-2.5-flash (5 RPM, 250K tokens/day)
    - gemini-2.5-flash-lite (10 RPM, 250K tokens/day)
    """

    def __init__(self, api_key: str = None):
        self.api_key = api_key or getattr(settings, 'GEMINI_API_KEY', None)

        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required. Set in .env file")

        # Configure Gemini
        genai.configure(api_key=self.api_key)

        # Available models - EXACT NAMES
        self.available_models = {
            "gemini-3-flash-preview": {
                "model_name": "gemini-3-flash-preview",
                "display_name": "Gemini 3 Flash Preview",
                "rpm": 5,
                "daily_tokens": 250000,
                "max_tokens": 8192,
                "cost": 0.0,
                "best_for": ["planning", "analysis", "reasoning", "code_generation", "confidence_scoring"]
            },
            "gemini-2.5-flash": {
                "model_name": "gemini-2.5-flash",
                "display_name": "Gemini 2.5 Flash",
                "rpm": 5,
                "daily_tokens": 250000,
                "max_tokens": 8192,
                "cost": 0.0,
                "best_for": ["code_generation", "analysis", "general"]
            },
            "gemini-2.5-flash-lite": {
                "model_name": "gemini-2.5-flash-lite",
                "display_name": "Gemini 2.5 Flash Lite",
                "rpm": 10,
                "daily_tokens": 250000,
                "max_tokens": 8192,
                "cost": 0.0,
                "best_for": ["monitoring", "simple_analysis", "verification"]
            }
        }

        # Usage tracking
        self.usage = {
            model: {
                "requests_today": 0,
                "tokens_today": 0,
                "last_reset": datetime.now().date(),
                "errors": 0
            }
            for model in self.available_models
        }

        # Request timestamps for RPM limiting
        self.request_timestamps = {model: [] for model in self.available_models}

        logger.info(f" Gemini client initialized: {list(self.available_models.keys())}")

    def _reset_daily_usage_if_needed(self):
        """Reset daily usage counters if it's a new day"""
        today = datetime.now().date()

        for model in self.available_models:
            if self.usage[model]["last_reset"] != today:
                self.usage[model]["requests_today"] = 0
                self.usage[model]["tokens_today"] = 0
                self.usage[model]["errors"] = 0
                self.usage[model]["last_reset"] = today
                logger.info(f"Reset daily usage for {model}")

    def _can_use_model(self, model_name: str, estimated_tokens: int = 1000) -> bool:
        """Check if model can be used within rate limits"""
        self._reset_daily_usage_if_needed()

        model_info = self.available_models.get(model_name)
        if not model_info:
            logger.warning(f"Unknown model: {model_name}")
            return False

        # Check daily token limit
        daily_limit = model_info["daily_tokens"]
        tokens_used = self.usage[model_name]["tokens_today"]

        if tokens_used + estimated_tokens > daily_limit:
            logger.warning(f"Daily token limit exceeded for {model_name}: {tokens_used}/{daily_limit}")
            return False

        # Check RPM limit
        now = datetime.now()
        minute_ago = now - timedelta(seconds=60)

        self.request_timestamps[model_name] = [
            ts for ts in self.request_timestamps[model_name]
            if ts > minute_ago
        ]

        recent_requests = len(self.request_timestamps[model_name])

        if recent_requests >= model_info["rpm"]:
            logger.warning(f"RPM limit reached for {model_name}: {recent_requests}/{model_info['rpm']}")
            return False

        return True

    def _normalize_model_name(self, model: Union[str, Any]) -> str:
        """
        Convert model input to internal model name.

        Handles both string and enum inputs.
        """
        # Handle enum by getting its value
        if hasattr(model, 'value'):
            model = model.value

        # Convert to string
        model = str(model)

        # Validate
        if model not in self.available_models:
            logger.warning(f"Unknown model '{model}', using gemini-3-flash-preview")
            return "gemini-3-flash-preview"

        return model

    @async_retry(max_attempts=3, delay=1.0, backoff=2.0)
    async def generate(
        self,
        prompt: str,
        system_prompt: Optional[str] = None,
        model: Union[str, Any] = "gemini-3-flash-preview",
        temperature: float = 0.1,
        max_tokens: int = 2000,
        json_mode: bool = False
    ) -> Any:
        """
        Generate response using Gemini.

        Args:
            prompt: User prompt
            system_prompt: System instructions
            model: Model to use (string or GeminiModel enum)
            temperature: 0.0-1.0
            max_tokens: Max output tokens
            json_mode: Return JSON format

        Returns:
            Response text or dict
        """
        # Normalize model name
        model_name = self._normalize_model_name(model)

        # Check if we can use this model
        if not self._can_use_model(model_name, estimated_tokens=max_tokens):
            # Try fallback models
            fallback_priority = ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"]
            fallback_priority = [m for m in fallback_priority if m != model_name]

            for fallback in fallback_priority:
                if self._can_use_model(fallback, estimated_tokens=max_tokens):
                    logger.info(f"Rate limited on {model_name}, using fallback: {fallback}")
                    model_name = fallback
                    break
            else:
                logger.error("All models rate limited")
                return self._create_fallback_response(prompt, json_mode)

        # Get API model name
        api_model_name = self.available_models[model_name]["model_name"]

        # Update usage tracking
        self.usage[model_name]["requests_today"] += 1
        estimated_tokens_used = len(prompt) // 4 + max_tokens // 2
        self.usage[model_name]["tokens_today"] += estimated_tokens_used
        self.request_timestamps[model_name].append(datetime.now())

        try:
            # Configure model
            generation_config = {
                "temperature": temperature,
                "max_output_tokens": min(max_tokens, self.available_models[model_name]["max_tokens"]),
            }

            # Create model instance
            model_instance = genai.GenerativeModel(
                model_name=api_model_name,
                generation_config=generation_config,
                safety_settings={
                    HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
                    HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
                    HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
                    HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
                }
            )

            # Prepare content
            if system_prompt:
                full_prompt = f"{system_prompt}\n\n{prompt}"
            else:
                full_prompt = prompt

            # Generate
            logger.debug(f"Calling {api_model_name} with {len(full_prompt)} chars")

            response = await model_instance.generate_content_async(full_prompt)

            # Check response
            if not hasattr(response, 'text') or not response.text:
                logger.warning(f"Empty response from {api_model_name}")
                return self._create_fallback_response(prompt, json_mode)

            # Parse response
            if json_mode:
                try:
                    return json.loads(response.text)
                except json.JSONDecodeError as e:
                    logger.warning(f"Failed to parse JSON: {e}")
                    return self._extract_json_from_text(response.text)
            else:
                return response.text

        except Exception as e:
            logger.error(f"Gemini API error for {api_model_name}: {e}", exc_info=True)
            self.usage[model_name]["errors"] += 1

            # Try fallback
            fallback_priority = ["gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-3-flash-preview"]
            fallback_priority = [m for m in fallback_priority if m != model_name]

            for fallback in fallback_priority:
                if self._can_use_model(fallback) and self.usage[model_name]["errors"] < 3:
                    logger.info(f"Error on {model_name}, trying fallback: {fallback}")
                    return await self.generate(
                        prompt=prompt,
                        system_prompt=system_prompt,
                        model=fallback,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        json_mode=json_mode
                    )

            return self._create_fallback_response(prompt, json_mode)

    def _extract_json_from_text(self, text: str) -> Dict[str, Any]:
        """Extract JSON from text response"""
        import re

        text = text.replace("```json", "").replace("```", "")

        json_match = re.search(r'\{.*\}', text, re.DOTALL)
        if json_match:
            try:
                return json.loads(json_match.group())
            except:
                pass

        return {"raw_response": text[:500], "error": "Could not parse JSON"}

    def _create_fallback_response(self, prompt: str, json_mode: bool = False) -> Union[str, Dict[str, Any]]:
        """Create fallback response when models fail"""
        logger.warning("Creating fallback response")

        prompt_lower = prompt.lower()

        if json_mode or "confidence" in prompt_lower or "rollback" in prompt_lower:
            if "confidence" in prompt_lower and "score" in prompt_lower:
                return {
                    "confidence_score": 75,
                    "confidence_level": "moderate",
                    "recommendation": {"action": "MONITOR"},
                    "note": "Fallback - LLM unavailable"
                }

            if "rollback" in prompt_lower:
                return {
                    "rollback_decision": False,
                    "rollback_recommended": False,
                    "reasoning": "Insufficient data. Manual review required.",
                    "decision_confidence": 50
                }

            return {
                "status": "fallback",
                "message": "AI models temporarily unavailable.",
                "recommendation": "Please review manually."
            }
        else:
            return "AI models are rate limited. Please try again later."

    async def generate_structured(
        self,
        prompt: str,
        schema: Dict[str, Any],
        system_prompt: Optional[str] = None,
        model: Union[str, Any] = "gemini-3-flash-preview"
    ) -> Dict[str, Any]:
        """Generate structured JSON response matching schema"""
        schema_prompt = f"""
You MUST respond with valid JSON matching this exact schema:

{json.dumps(schema, indent=2)}

IMPORTANT:
- Return ONLY the JSON, no other text
- Ensure all required fields are present
- Use correct data types
"""

        full_prompt = f"{schema_prompt}\n\n{prompt}"

        response = await self.generate(
            prompt=full_prompt,
            system_prompt=system_prompt,
            model=model,
            json_mode=True
        )

        if isinstance(response, dict):
            return response
        else:
            return self._extract_json_from_text(str(response))

    async def batch_generate(
        self,
        prompts: List[str],
        system_prompt: Optional[str] = None,
        model: Union[str, Any] = "gemini-3-flash-preview",
        max_concurrent: int = 3
    ) -> List[str]:
        """Generate responses for multiple prompts concurrently"""
        semaphore = asyncio.Semaphore(max_concurrent)

        async def generate_with_semaphore(prompt: str) -> str:
            async with semaphore:
                return await self.generate(
                    prompt=prompt,
                    system_prompt=system_prompt,
                    model=model
                )

        tasks = [generate_with_semaphore(prompt) for prompt in prompts]
        return await asyncio.gather(*tasks, return_exceptions=True)

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get usage statistics for all models"""
        self._reset_daily_usage_if_needed()

        stats = {}
        for model_name, model_info in self.available_models.items():
            usage = self.usage[model_name]
            stats[model_name] = {
                "requests_today": usage["requests_today"],
                "tokens_today": usage["tokens_today"],
                "errors": usage["errors"],
                "daily_limit": model_info["daily_tokens"],
                "rpm_limit": model_info["rpm"],
                "available": self._can_use_model(model_name),
                "usage_percentage": round((usage["tokens_today"] / model_info["daily_tokens"]) * 100, 2)
            }

        return stats

    def __repr__(self) -> str:
        return f"<GeminiClient models={list(self.available_models.keys())}>"

# ============================================================================
# GLOBAL INSTANCE
# ============================================================================

_gemini_client_instance = None

def get_gemini_client() -> GeminiClient:
    """Get or create global Gemini client instance"""
    global _gemini_client_instance
    if _gemini_client_instance is None:
        _gemini_client_instance = GeminiClient()
    return _gemini_client_instance
