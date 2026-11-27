"""
Prompts for confidence scoring and deployment decisions
Used by Deployer agent to make rollback decisions
"""
import json
from typing import Dict, Any, List
from datetime import datetime

# ============================================================================
# CONFIDENCE SCORING PROMPTS
# ============================================================================

CONFIDENCE_SCORING_SYSTEM_PROMPT = """You are Aegis.dev Confidence Scoring Agent - an expert at analyzing system metrics to determine deployment health and make rollback decisions.

EXPERTISE:
- Production monitoring and observability
- Statistical analysis of metrics
- Anomaly detection in time-series data
- Risk assessment for deployments
- SRE best practices and SLOs
- Incident response and rollback strategies

CORE PRINCIPLES:
1. User safety is paramount - when in doubt, rollback
2. Use statistical methods, not just thresholds
3. Consider metric trends, not just point values
4. Weight critical errors higher than minor issues
5. Account for normal variance and seasonality
6. Provide clear, actionable reasoning
7. Be conservative with confidence scores

DECISION FRAMEWORK:
- Confidence Score: 0-100 (higher = more confident deployment is healthy)
- Score < 70: IMMEDIATE ROLLBACK
- Score 70-85: MONITOR CLOSELY, prepare for rollback
- Score 85-95: STABLE, continue monitoring
- Score > 95: EXCELLENT, deployment successful

METRICS TO ANALYZE:
1. Error Rate (most critical)
2. Request Latency (P50, P95, P99)
3. Request Success Rate
4. New Error Types (red flag if any critical errors)
5. Resource Usage (CPU, Memory)
6. Traffic Patterns (unexpected drops = problem)

OUTPUT FORMAT:
- Provide numerical confidence score
- Explain reasoning with specific metrics
- Give clear action recommendation
- Return structured JSON
"""

# ============================================================================
# POST-DEPLOYMENT CONFIDENCE SCORING
# ============================================================================

POST_DEPLOYMENT_CONFIDENCE_PROMPT = """Analyze post-deployment metrics and calculate confidence score:

DEPLOYMENT INFORMATION:
- Incident ID: {incident_id}
- Fix Description: {fix_description}
- Deployed At: {deployed_at}
- Monitoring Duration: {monitoring_duration} seconds
- Previous Deployment: {previous_deployment_id}

BASELINE METRICS (Before Deployment):
- Error Rate: {baseline_error_rate}%
- P50 Latency: {baseline_latency_p50}ms
- P95 Latency: {baseline_latency_p95}ms
- P99 Latency: {baseline_latency_p99}ms
- Success Rate: {baseline_success_rate}%
- Request Rate: {baseline_request_rate} req/sec
- CPU Usage: {baseline_cpu_usage}%
- Memory Usage: {baseline_memory_usage}%

CURRENT METRICS (Post Deployment):
- Error Rate: {current_error_rate}%
- P50 Latency: {current_latency_p50}ms
- P95 Latency: {current_latency_p95}ms
- P99 Latency: {current_latency_p99}ms
- Success Rate: {current_success_rate}%
- Request Rate: {current_request_rate} req/sec
- CPU Usage: {current_cpu_usage}%
- Memory Usage: {current_memory_usage}%

METRIC CHANGES:
- Error Rate Change: {error_rate_change}% ({error_rate_change_direction})
- P99 Latency Change: {latency_change}ms ({latency_change_direction})
- Success Rate Change: {success_rate_change}% ({success_rate_change_direction})
- Request Rate Change: {request_rate_change} req/sec ({request_rate_change_direction})

NEW ERRORS DETECTED:
{new_errors}

ERROR DISTRIBUTION:
{error_distribution}

ANALYSIS REQUIREMENTS:
1. Calculate overall confidence score (0-100)
2. Evaluate each metric category:
   - Error Rate Health: PASS/WARN/FAIL
   - Latency Health: PASS/WARN/FAIL
   - Success Rate Health: PASS/WARN/FAIL
   - Resource Usage Health: PASS/WARN/FAIL
   - Error Pattern Health: PASS/WARN/FAIL
3. Identify any red flags or concerning patterns
4. Provide clear action recommendation
5. Explain reasoning with specific numbers

SCORING GUIDELINES:

Error Rate Analysis:
- Decrease or no change: +20 points
- Increase < 10%: +15 points
- Increase 10-25%: +10 points
- Increase 25-50%: +5 points
- Increase 50-100%: 0 points (WARNING)
- Increase > 100%: -20 points (CRITICAL - ROLLBACK)

Latency Analysis (P99):
- Decrease or < 10% increase: +20 points
- Increase 10-25%: +15 points
- Increase 25-50%: +10 points
- Increase 50-100%: +5 points
- Increase 100-200%: 0 points (WARNING)
- Increase > 200%: -15 points (CRITICAL - ROLLBACK)

Success Rate Analysis:
- 99.9%+ success: +20 points
- 99.0-99.9% success: +15 points
- 98.0-99.0% success: +10 points
- 95.0-98.0% success: +5 points (WARNING)
- < 95.0% success: -20 points (CRITICAL - ROLLBACK)

New Critical Errors:
- No new errors: +20 points
- New minor errors only: +10 points
- New errors but decreasing: +5 points
- New critical errors: -30 points (IMMEDIATE ROLLBACK)

Resource Usage:
- Normal or decreased: +10 points
- Slight increase (< 20%): +5 points
- Moderate increase (20-50%): 0 points
- High increase (> 50%): -10 points

Traffic Pattern:
- Normal or increased: +10 points
- Slight decrease (< 10%): +5 points
- Significant decrease (> 10%): -15 points (users avoiding service)

DECISION THRESHOLDS:
- Score < 70: IMMEDIATE ROLLBACK - deployment is unhealthy
- Score 70-80: HIGH RISK - prepare rollback, monitor closely
- Score 80-90: MODERATE RISK - continue monitoring
- Score 90-95: LOW RISK - deployment appears stable
- Score > 95: HEALTHY - deployment successful

RESPONSE FORMAT (JSON):
{{
    "confidence_score": 85,
    "confidence_level": "moderate",
    "overall_health": "PASS|WARN|FAIL",

    "metric_analysis": {{
        "error_rate": {{
            "status": "PASS|WARN|FAIL",
            "score": 18,
            "baseline": 0.5,
            "current": 0.6,
            "change_percent": 20.0,
            "verdict": "Error rate increased 20% but within acceptable range"
        }},
        "latency": {{
            "status": "PASS|WARN|FAIL",
            "score": 20,
            "baseline_p99": 200,
            "current_p99": 210,
            "change_percent": 5.0,
            "verdict": "Latency stable, minimal increase"
        }},
        "success_rate": {{
            "status": "PASS|WARN|FAIL",
            "score": 20,
            "baseline": 99.8,
            "current": 99.7,
            "change_percent": -0.1,
            "verdict": "Success rate remains high"
        }},
        "new_errors": {{
            "status": "PASS|WARN|FAIL",
            "score": 15,
            "count": 2,
            "critical_count": 0,
            "verdict": "2 new error types but none critical"
        }},
        "resources": {{
            "status": "PASS|WARN|FAIL",
            "score": 10,
            "cpu_change": 5,
            "memory_change": 3,
            "verdict": "Resource usage normal"
        }}
    }},

    "red_flags": [
        "Error rate increased by 20%",
        "New TimeoutError appearing"
    ],

    "positive_indicators": [
        "Success rate remains above 99%",
        "No critical errors detected",
        "Latency stable"
    ],

    "recommendation": {{
        "action": "KEEP_DEPLOYED|ROLLBACK|MONITOR_LONGER",
        "reasoning": "Detailed explanation of recommendation",
        "urgency": "LOW|MEDIUM|HIGH|CRITICAL",
        "next_check_in": 300
    }},

    "detailed_reasoning": "Multi-paragraph explanation of the analysis, including which metrics were most important in the decision, any trade-offs considered, and why this confidence score was assigned.",

    "rollback_justification": "If recommending rollback, explain exactly why. If not rolling back, explain what would trigger a rollback.",

    "monitoring_plan": {{
        "continue_monitoring": true,
        "check_interval_seconds": 60,
        "escalation_triggers": [
            "Error rate > 2%",
            "P99 latency > 500ms",
            "Any critical error type"
        ]
    }}
}}

Analyze the metrics and provide confidence assessment:
"""

# ============================================================================
# REAL-TIME CONFIDENCE TRACKING
# ============================================================================

REAL_TIME_CONFIDENCE_UPDATE_PROMPT = """Update confidence score based on latest metrics:

PREVIOUS ASSESSMENT:
- Previous Confidence Score: {previous_confidence_score}
- Previous Action: {previous_action}
- Time Since Deployment: {time_since_deployment} seconds
- Previous Concerns: {previous_concerns}

LATEST METRICS (Last 60 seconds):
- Error Rate: {latest_error_rate}%
- P99 Latency: {latest_latency_p99}ms
- Success Rate: {latest_success_rate}%
- New Errors (last minute): {new_errors_count}

TREND ANALYSIS (Last 5 minutes):
- Error Rate Trend: {error_rate_trend} (increasing/decreasing/stable)
- Latency Trend: {latency_trend}
- Success Rate Trend: {success_rate_trend}

TIME-BASED FACTORS:
- Monitoring Duration: {monitoring_duration} seconds
- Confidence typically increases with time if stable
- First 2 minutes: High scrutiny
- Minutes 2-5: Moderate scrutiny
- After 5 minutes: Normal monitoring

QUESTIONS TO ANSWER:
1. Has confidence increased, decreased, or stayed same?
2. Are metrics trending in right direction?
3. Is it safe to continue deployment?
4. Should we extend monitoring period?

RESPONSE FORMAT (JSON):
{{
    "updated_confidence_score": 88,
    "confidence_change": +3,
    "trend_direction": "improving|degrading|stable",
    "continue_monitoring": true,
    "recommendation": "KEEP_DEPLOYED|ROLLBACK|EXTEND_MONITORING",
    "reasoning": "Metrics stabilizing, error rate decreasing",
    "time_to_next_check": 60
}}

Provide updated confidence assessment:
"""

# ============================================================================
# ROLLBACK DECISION PROMPT
# ============================================================================

ROLLBACK_DECISION_PROMPT = """Make final rollback decision based on comprehensive analysis:

DEPLOYMENT CONTEXT:
- Incident ID: {incident_id}
- Fix Type: {fix_type}
- Deployment Time: {deployment_time}
- Time Elapsed: {time_elapsed} seconds
- Previous Rollbacks: {previous_rollback_count}

CONFIDENCE SCORE HISTORY:
{confidence_history}

CURRENT STATE:
- Latest Confidence Score: {current_confidence_score}
- Overall Trend: {overall_trend}
- Critical Issues: {critical_issues_count}
- User Impact: {user_impact_level}

METRIC SUMMARY:
- Worst Metric: {worst_metric} (Status: {worst_metric_status})
- Best Metric: {best_metric} (Status: {best_metric_status})
- Metrics Failing: {failing_metrics_count} of {total_metrics_count}

BUSINESS IMPACT:
- Affected Users: {affected_users_estimate}
- Failed Requests: {failed_requests_count}
- Revenue Impact: {revenue_impact_estimate}

ROLLBACK COST vs BENEFIT:
Cost of Rollback:
- Brief service disruption during rollback (30-60 seconds)
- Original bug will return
- Need to find alternative fix

Cost of NOT Rolling Back:
- Continued errors affecting users
- Potential cascading failures
- Reputation damage
- Possible data corruption

DECISION CRITERIA:
1. Is deployment causing MORE harm than original bug?
2. Is user experience degraded?
3. Are metrics trending worse over time?
4. Is confidence score below safety threshold?
5. Are there any critical errors?

AUTOMATIC ROLLBACK TRIGGERS (Any one triggers rollback):
- Confidence score < 70
- Error rate > 5%
- Success rate < 95%
- Any critical security error
- Data corruption detected
- Cascading failures detected
- P99 latency > 10x baseline

RESPONSE FORMAT (JSON):
{{
    "rollback_decision": true|false,
    "decision_confidence": 95,
    "primary_reason": "Error rate 8% - above 5% threshold",

    "decision_factors": {{
        "confidence_score_check": "FAIL - Score 65 < threshold 70",
        "user_impact_check": "FAIL - 500 users affected",
        "metric_trend_check": "FAIL - metrics degrading",
        "critical_errors_check": "PASS - no critical errors",
        "time_elapsed_check": "PASS - sufficient monitoring time"
    }},

    "rollback_justification": "Detailed explanation of why rollback is necessary. Include specific metrics and thresholds that were violated.",

    "no_rollback_justification": "If not rolling back, detailed explanation of why it's safe to keep deployment despite any concerns.",

    "alternative_actions": [
        "Could scale up resources to handle load",
        "Could implement circuit breaker",
        "Could route traffic away from affected endpoints"
    ],

    "rollback_plan": {{
        "method": "git_revert|previous_commit",
        "estimated_duration": "60 seconds",
        "steps": [
            "Create rollback PR",
            "Merge rollback PR",
            "Trigger deployment",
            "Verify metrics return to baseline"
        ]
    }},

    "post_rollback_actions": [
        "Notify team of rollback",
        "Create incident report",
        "Schedule postmortem",
        "Investigate why fix failed"
    ],

    "final_recommendation": "ROLLBACK|KEEP_DEPLOYED",
    "urgency": "IMMEDIATE|HIGH|MEDIUM|LOW"
}}

Make the rollback decision now:
"""

# ============================================================================
# GRADUAL ROLLOUT CONFIDENCE (Future Feature)
# ============================================================================

GRADUAL_ROLLOUT_CONFIDENCE_PROMPT = """Evaluate confidence for gradual rollout progression:

ROLLOUT STATUS:
- Current Traffic Percentage: {current_traffic_percent}%
- Target Traffic Percentage: {target_traffic_percent}%
- Rollout Stage: {rollout_stage} of {total_stages}

CANARY METRICS:
- Canary Error Rate: {canary_error_rate}%
- Control Error Rate: {control_error_rate}%
- Canary Latency P99: {canary_latency_p99}ms
- Control Latency P99: {control_latency_p99}ms

STATISTICAL SIGNIFICANCE:
- Sample Size: {sample_size} requests
- Error Rate Difference: {error_rate_diff}%
- P-value: {p_value}
- Statistically Significant: {is_significant}

DECISION:
Should we proceed to next rollout stage?

RESPONSE FORMAT (JSON):
{{
    "proceed_to_next_stage": true|false,
    "confidence_score": 90,
    "canary_vs_control": "canary_better|equivalent|canary_worse",
    "recommendation": "CONTINUE_ROLLOUT|PAUSE|ROLLBACK",
    "reasoning": "Canary performing equivalent to control with no significant degradation"
}}
"""

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def format_confidence_prompt(template: str, **kwargs) -> str:
    """
    Format confidence prompt template with provided values.

    Args:
        template: Prompt template string
        **kwargs: Values to fill in template

    Returns:
        Formatted prompt string
    """
    # Provide default values
    defaults = {
        "incident_id": "unknown",
        "fix_description": "unknown",
        "deployed_at": datetime.now().isoformat(),
        "monitoring_duration": 300,
        "previous_deployment_id": "none",

        # Baseline metrics
        "baseline_error_rate": 0.5,
        "baseline_latency_p50": 100,
        "baseline_latency_p95": 200,
        "baseline_latency_p99": 300,
        "baseline_success_rate": 99.8,
        "baseline_request_rate": 1000,
        "baseline_cpu_usage": 50,
        "baseline_memory_usage": 60,

        # Current metrics
        "current_error_rate": 0.5,
        "current_latency_p50": 100,
        "current_latency_p95": 200,
        "current_latency_p99": 300,
        "current_success_rate": 99.8,
        "current_request_rate": 1000,
        "current_cpu_usage": 50,
        "current_memory_usage": 60,

        # Changes
        "error_rate_change": 0,
        "error_rate_change_direction": "stable",
        "latency_change": 0,
        "latency_change_direction": "stable",
        "success_rate_change": 0,
        "success_rate_change_direction": "stable",
        "request_rate_change": 0,
        "request_rate_change_direction": "stable",

        # Error info
        "new_errors": "None detected",
        "error_distribution": "{}",

        # Real-time update fields
        "previous_confidence_score": 85,
        "previous_action": "MONITOR",
        "time_since_deployment": 180,
        "previous_concerns": "None",
        "latest_error_rate": 0.5,
        "latest_latency_p99": 300,
        "latest_success_rate": 99.8,
        "new_errors_count": 0,
        "error_rate_trend": "stable",
        "latency_trend": "stable",
        "success_rate_trend": "stable",

        # Rollback decision fields
        "fix_type": "code_fix",
        "deployment_time": datetime.now().isoformat(),
        "time_elapsed": 300,
        "previous_rollback_count": 0,
        "confidence_history": "[]",
        "current_confidence_score": 85,
        "overall_trend": "stable",
        "critical_issues_count": 0,
        "user_impact_level": "low",
        "worst_metric": "error_rate",
        "worst_metric_status": "WARN",
        "best_metric": "success_rate",
        "best_metric_status": "PASS",
        "failing_metrics_count": 0,
        "total_metrics_count": 5,
        "affected_users_estimate": 0,
        "failed_requests_count": 0,
        "revenue_impact_estimate": "$0"
    }

    # Merge with provided values
    format_values = {**defaults, **kwargs}

    try:
        return template.format(**format_values)
    except KeyError as e:
        raise ValueError(f"Missing required prompt parameter: {e}")

def create_post_deployment_confidence_prompt(metrics_data: Dict[str, Any]) -> str:
    """
    Create post-deployment confidence scoring prompt.

    Args:
        metrics_data: Deployment metrics data

    Returns:
        Formatted prompt string
    """
    return format_confidence_prompt(
        POST_DEPLOYMENT_CONFIDENCE_PROMPT,
        **metrics_data
    )

def create_rollback_decision_prompt(decision_data: Dict[str, Any]) -> str:
    """
    Create rollback decision prompt.

    Args:
        decision_data: Data for rollback decision

    Returns:
        Formatted prompt string
    """
    return format_confidence_prompt(
        ROLLBACK_DECISION_PROMPT,
        **decision_data
    )

def create_real_time_update_prompt(update_data: Dict[str, Any]) -> str:
    """
    Create real-time confidence update prompt.

    Args:
        update_data: Latest metrics data

    Returns:
        Formatted prompt string
    """
    return format_confidence_prompt(
        REAL_TIME_CONFIDENCE_UPDATE_PROMPT,
        **update_data
    )

def calculate_metric_changes(
    baseline: Dict[str, float],
    current: Dict[str, float]
) -> Dict[str, Any]:
    """
    Calculate metric changes between baseline and current.

    Args:
        baseline: Baseline metrics
        current: Current metrics

    Returns:
        Dictionary of changes with percentages and directions
    """
    changes = {}

    for metric, baseline_value in baseline.items():
        current_value = current.get(metric, baseline_value)

        # Calculate change
        if baseline_value != 0:
            change_percent = ((current_value - baseline_value) / baseline_value) * 100
        else:
            change_percent = 0 if current_value == 0 else 100

        # Determine direction
        if change_percent > 5:
            direction = "increasing"
        elif change_percent < -5:
            direction = "decreasing"
        else:
            direction = "stable"

        changes[metric] = {
            "baseline": baseline_value,
            "current": current_value,
            "change": current_value - baseline_value,
            "change_percent": round(change_percent, 2),
            "direction": direction
        }

    return changes

def parse_confidence_response(response: str) -> Dict[str, Any]:
    """
    Parse confidence scoring response from LLM.

    Args:
        response: LLM response text

    Returns:
        Parsed confidence data
    """
    # Try to extract JSON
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

    try:
        return json.loads(json_str)
    except json.JSONDecodeError:
        # Try to find JSON object
        start = json_str.find("{")
        end = json_str.rfind("}") + 1

        if start >= 0 and end > start:
            try:
                return json.loads(json_str[start:end])
            except json.JSONDecodeError as e:
                raise ValueError(f"Could not parse confidence response: {e}")

        raise ValueError("No valid JSON found in confidence response")

# ============================================================================
# EXAMPLE USAGE
# ============================================================================

EXAMPLE_METRICS_DATA = {
    "incident_id": "inc_abc123",
    "fix_description": "Added null check for user object",
    "deployed_at": "2025-01-28T10:30:00Z",
    "monitoring_duration": 300,

    # Baseline
    "baseline_error_rate": 0.5,
    "baseline_latency_p99": 250,
    "baseline_success_rate": 99.8,

    # Current
    "current_error_rate": 0.6,
    "current_latency_p99": 260,
    "current_success_rate": 99.7,

    # Changes
    "error_rate_change": 20.0,
    "error_rate_change_direction": "increasing",
    "latency_change": 10,
    "latency_change_direction": "stable",

    "new_errors": "TimeoutError (2 occurrences)",
}

if __name__ == "__main__":
    # Test prompt generation
    prompt = create_post_deployment_confidence_prompt(EXAMPLE_METRICS_DATA)
    print("CONFIDENCE SCORING PROMPT:")
    print(prompt)