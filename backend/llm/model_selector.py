"""
Model selector for Gemini Flash models
Intelligently chooses between available Gemini models
"""
from enum import Enum
from dataclasses import dataclass
from datetime import datetime
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

# ============================================================================
# ENUMS
# ============================================================================

class GeminiModel(Enum):
    """Available Gemini models - EXACT API NAMES"""
    FLASH_3 = "gemini-3-flash-preview"      # Gemini 3 (Preview)
    FLASH_2_5 = "gemini-2.5-flash"          # Gemini 2.5 Stable
    FLASH_LITE = "gemini-2.5-flash-lite"    # Gemini 2.5 Lite

class TaskComplexity(Enum):
    """Task complexity levels"""
    SIMPLE = "simple"      # Monitoring, alerting, basic analysis
    MEDIUM = "medium"      # Test generation, error analysis
    COMPLEX = "complex"    # Code fixing, planning, root cause
    CRITICAL = "critical"  # Production fixes, rollback decisions

class TaskCategory(Enum):
    """Task categories for model selection"""
    PLANNING = "planning"
    ANALYSIS = "analysis"
    CODE_GENERATION = "code_generation"
    TEST_GENERATION = "test_generation"
    MONITORING = "monitoring"
    VERIFICATION = "verification"
    DEPLOYMENT = "deployment"
    CONFIDENCE_SCORING = "confidence_scoring"

# ============================================================================
# TASK INFO
# ============================================================================

@dataclass
class TaskInfo:
    """Information about a task for model selection"""
    category: TaskCategory
    complexity: TaskComplexity
    estimated_tokens: int = 2000
    requires_code: bool = False
    requires_reasoning: bool = False
    time_sensitive: bool = False
    priority: int = 5  # 1-10, higher is more important

# ============================================================================
# MODEL SELECTOR
# ============================================================================

class ModelSelector:
    """
    Intelligent model selector for Gemini Flash models.

    Available models:
    - gemini-3-flash-preview: Best reasoning, planning (Preview)
    - gemini-2.5-flash: Stable, 1M tokens
    - gemini-2.5-flash-lite: Fastest, 10 RPM
    """

    def __init__(self):
        # Available models from your API
        self.available_models = {
            "gemini-3-flash-preview": {
                "tier": "preview",
                "capabilities": ["reasoning", "code", "analysis", "confidence"],
                "max_tokens": 8192,
                "rpm": 5,
                "daily_tokens": 250000,
                "best_for": ["critical_decisions", "root_cause", "rollback"]
            },
            "gemini-2.5-flash": {
                "tier": "stable",
                "capabilities": ["reasoning", "code", "analysis"],
                "max_tokens": 8192,
                "rpm": 5,
                "daily_tokens": 1000000,
                "best_for": ["code_generation", "complex_analysis"]
            },
            "gemini-2.5-flash-lite": {
                "tier": "stable",
                "capabilities": ["fast_reasoning", "simple_tasks"],
                "max_tokens": 8192,
                "rpm": 10,
                "daily_tokens": 250000,
                "best_for": ["monitoring", "quick_checks"]
            }
        }

        # Task to model priority mapping
        self.task_model_priority = {
            TaskCategory.PLANNING: [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5, GeminiModel.FLASH_LITE],
            TaskCategory.ANALYSIS: [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5, GeminiModel.FLASH_LITE],
            TaskCategory.CODE_GENERATION: [GeminiModel.FLASH_2_5, GeminiModel.FLASH_3, GeminiModel.FLASH_LITE],
            TaskCategory.TEST_GENERATION: [GeminiModel.FLASH_2_5, GeminiModel.FLASH_3, GeminiModel.FLASH_LITE],
            TaskCategory.MONITORING: [GeminiModel.FLASH_LITE, GeminiModel.FLASH_2_5, GeminiModel.FLASH_3],
            TaskCategory.VERIFICATION: [GeminiModel.FLASH_LITE, GeminiModel.FLASH_2_5, GeminiModel.FLASH_3],
            TaskCategory.DEPLOYMENT: [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5, GeminiModel.FLASH_LITE],
            TaskCategory.CONFIDENCE_SCORING: [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5, GeminiModel.FLASH_LITE]
        }

        # Model usage tracking
        self.model_usage = {
            model.value: {
                "success_count": 0,
                "error_count": 0,
                "total_tokens": 0,
                "avg_response_time": 0.0,
                "last_used": None
            }
            for model in GeminiModel
        }

        logger.info("[OK] Model selector initialized (Gemini 3, 2.5, 2.5 Lite)")

    def select_model(self, task_info: Optional[TaskInfo] = None, **kwargs) -> GeminiModel:
        """
        Select the best model for a task.

        Args:
            task_info: TaskInfo object with task details
            **kwargs: Alternative way to specify task parameters

        Returns:
            GeminiModel enum
        """
        # Handle both TaskInfo and kwargs
        if task_info is None:
            task_info = self._create_task_info_from_kwargs(**kwargs)

        # Get candidate models for this task (in priority order)
        candidates = self.task_model_priority.get(
            task_info.category,
            [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5, GeminiModel.FLASH_LITE]
        )

        # For critical tasks, always use Flash 3
        if task_info.complexity == TaskComplexity.CRITICAL:
            selected = GeminiModel.FLASH_3
        # For complex tasks, prefer Flash 3 or 2.5
        elif task_info.complexity == TaskComplexity.COMPLEX:
            selected = candidates[0] if candidates[0] in [GeminiModel.FLASH_3, GeminiModel.FLASH_2_5] else GeminiModel.FLASH_3
        # For simple tasks, prefer Lite
        elif task_info.complexity == TaskComplexity.SIMPLE:
            selected = GeminiModel.FLASH_LITE
        # For medium tasks, use first candidate
        else:
            selected = candidates[0]

        # Update usage tracking
        self.model_usage[selected.value]["last_used"] = datetime.now()

        logger.debug(f"Selected {selected.value} for {task_info.category.value}")

        return selected

    def _create_task_info_from_kwargs(self, **kwargs) -> TaskInfo:
        """Create TaskInfo from kwargs for convenience"""
        return TaskInfo(
            category=kwargs.get("category", TaskCategory.ANALYSIS),
            complexity=kwargs.get("complexity", TaskComplexity.MEDIUM),
            estimated_tokens=kwargs.get("estimated_tokens", 2000),
            requires_code=kwargs.get("requires_code", False),
            requires_reasoning=kwargs.get("requires_reasoning", False),
            time_sensitive=kwargs.get("time_sensitive", False),
            priority=kwargs.get("priority", 5)
        )

    def select_for_task(
        self,
        task_type: str,
        context_size: int = 0,
        complexity: str = "medium"
    ) -> GeminiModel:
        """
        Simplified model selection (for backward compatibility).

        Args:
            task_type: Type of task (e.g., "root_cause_analysis")
            context_size: Size of context in tokens
            complexity: "simple", "medium", "complex", or "critical"

        Returns:
            GeminiModel enum
        """
        # Map task_type to category
        category_map = {
            "root_cause_analysis": TaskCategory.ANALYSIS,
            "code_generation": TaskCategory.CODE_GENERATION,
            "test_generation": TaskCategory.TEST_GENERATION,
            "tool_call": TaskCategory.MONITORING,
            "structured_output": TaskCategory.MONITORING,
            "multi_step_planning": TaskCategory.PLANNING,
            "confidence_scoring": TaskCategory.CONFIDENCE_SCORING,
            "rollback_decision": TaskCategory.CONFIDENCE_SCORING,
            "monitoring": TaskCategory.MONITORING,
            "verification": TaskCategory.VERIFICATION
        }

        category = category_map.get(task_type, TaskCategory.ANALYSIS)

        # Map complexity string to enum
        complexity_map = {
            "simple": TaskComplexity.SIMPLE,
            "medium": TaskComplexity.MEDIUM,
            "complex": TaskComplexity.COMPLEX,
            "critical": TaskComplexity.CRITICAL,
            "high": TaskComplexity.COMPLEX,
            "low": TaskComplexity.SIMPLE
        }

        complexity_enum = complexity_map.get(complexity.lower(), TaskComplexity.MEDIUM)

        # Create task info
        task_info = TaskInfo(
            category=category,
            complexity=complexity_enum,
            estimated_tokens=context_size or 2000,
            requires_reasoning=complexity_enum in [TaskComplexity.COMPLEX, TaskComplexity.CRITICAL]
        )

        return self.select_model(task_info)

    # ========================================================================
    # AGENT-SPECIFIC MODEL GETTERS
    # ========================================================================

    def get_planner_model(self) -> GeminiModel:
        """Get model for planner agent (critical decisions)"""
        return GeminiModel.FLASH_3

    def get_fixer_model(self) -> GeminiModel:
        """Get model for code fixing"""
        return GeminiModel.FLASH_2_5

    def get_test_writer_model(self) -> GeminiModel:
        """Get model for test generation"""
        return GeminiModel.FLASH_2_5

    def get_observer_model(self) -> GeminiModel:
        """Get model for monitoring"""
        return GeminiModel.FLASH_LITE

    def get_analyzer_model(self) -> GeminiModel:
        """Get model for root cause analysis"""
        return GeminiModel.FLASH_3

    def get_verifier_model(self) -> GeminiModel:
        """Get model for verification"""
        return GeminiModel.FLASH_LITE

    def get_deployer_model(self) -> GeminiModel:
        """Get model for deployment decisions (always Flash 3)"""
        return GeminiModel.FLASH_3

    # ========================================================================
    # PERFORMANCE TRACKING
    # ========================================================================

    def record_model_performance(
        self,
        model: str,
        success: bool,
        tokens_used: int,
        response_time: float
    ):
        """Record model performance for tracking"""

        # Handle both string and enum
        if isinstance(model, GeminiModel):
            model = model.value

        if model not in self.model_usage:
            logger.warning(f"Unknown model: {model}")
            return

        usage = self.model_usage[model]

        if success:
            usage["success_count"] += 1
        else:
            usage["error_count"] += 1

        usage["total_tokens"] += tokens_used

        # Update average response time (exponential moving average)
        if usage["avg_response_time"] == 0:
            usage["avg_response_time"] = response_time
        else:
            usage["avg_response_time"] = 0.9 * usage["avg_response_time"] + 0.1 * response_time

        usage["last_used"] = datetime.now()

    def get_model_stats(self) -> Dict[str, Any]:
        """Get statistics for all models"""
        stats = {}

        for model_name, usage in self.model_usage.items():
            total_requests = usage["success_count"] + usage["error_count"]
            success_rate = (usage["success_count"] / total_requests * 100) if total_requests > 0 else 0

            model_info = self.available_models.get(model_name, {})

            stats[model_name] = {
                "success_rate": round(success_rate, 2),
                "total_requests": total_requests,
                "total_tokens": usage["total_tokens"],
                "avg_response_time": round(usage["avg_response_time"], 3),
                "last_used": usage["last_used"].isoformat() if usage["last_used"] else None,
                "capabilities": model_info.get("capabilities", []),
                "best_for": model_info.get("best_for", [])
            }

        return stats

    def get_usage_stats(self) -> Dict[str, Any]:
        """Get usage statistics (alias for compatibility)"""
        return self.get_model_stats()

    # ========================================================================
    # UTILITY METHODS
    # ========================================================================

    def get_model_info(self, model: GeminiModel) -> Dict[str, Any]:
        """Get information about a specific model"""
        return self.available_models.get(model.value, {})

    def get_all_models(self) -> list:
        """Get list of all available models"""
        return list(GeminiModel)

    def get_best_model_for_complexity(self, complexity: TaskComplexity) -> GeminiModel:
        """Get best model for a given complexity level"""
        if complexity == TaskComplexity.CRITICAL:
            return GeminiModel.FLASH_3
        elif complexity == TaskComplexity.COMPLEX:
            return GeminiModel.FLASH_3
        elif complexity == TaskComplexity.MEDIUM:
            return GeminiModel.FLASH_2_5
        else:  # SIMPLE
            return GeminiModel.FLASH_LITE

    def __repr__(self) -> str:
        return f"<ModelSelector models={[m.value for m in GeminiModel]}>"

# ============================================================================
# GLOBAL INSTANCE
# ============================================================================

_model_selector_instance = None

def get_model_selector() -> ModelSelector:
    """Get or create global model selector instance"""
    global _model_selector_instance
    if _model_selector_instance is None:
        _model_selector_instance = ModelSelector()
    return _model_selector_instance

# Convenience function
def select_model_for_task(task_type: str, **kwargs) -> GeminiModel:
    """
    Convenience function to select model for a task.

    Usage:
        model = select_model_for_task("root_cause_analysis", context_size=5000)
    """
    selector = get_model_selector()
    return selector.select_for_task(task_type, **kwargs)