"""
Aegis.dev - Main Application
Autonomous self-healing agent for production systems
"""
import asyncio
import logging
import signal
import sys
import os
import requests
from contextlib import asynccontextmanager
from typing import Dict, Any, Optional
from datetime import datetime,timezone

from fastapi import FastAPI, HTTPException, BackgroundTasks, Header, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
import uvicorn

from core.config import settings
from core.database import init_db
from agents.observer_manager import MultiUserObserverManager
from agents.planner import PlannerAgent
from agents.observer_legacy import ObserverAgent
from llm.model_selector import ModelSelector

# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================
sys.stdout.reconfigure(encoding='utf-8')

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.value if hasattr(settings.LOG_LEVEL, 'value') else str(settings.LOG_LEVEL)),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(),
    ]
)
logger = logging.getLogger(__name__)

# ============================================================================
# GLOBAL COMPONENTS
# ============================================================================

planner = None
observer_manager = None
shutdown_event = asyncio.Event()

# ============================================================================
# LIFESPAN MANAGEMENT
# ============================================================================

FRONTEND_URL = "https://aegis-agent-six.vercel.app"

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and cleanup resources"""
    global planner, observer_manager

    try:
        logger.info("=" * 80)
        logger.info("Starting Aegis.dev Autonomous Healing Agent")
        logger.info("=" * 80)
        logger.info(f"Environment: {settings.ENVIRONMENT.value if hasattr(settings.ENVIRONMENT, 'value') else settings.ENVIRONMENT}")
        logger.info(f"Debug Mode: {settings.DEBUG}")
        logger.info(f"Database: {settings.DATABASE_URL}")
        logger.info("=" * 80)

        # Initialize database
        await init_db()
        logger.info("Database initialized")

        # Initialize model selector
        model_selector = ModelSelector()
        logger.info("Model selector initialized")

        # Initialize planner agent
        planner = PlannerAgent(model_selector)
        logger.info("Planner agent initialized")

        # NEW: Initialize multi-user observer manager
        global observer_manager
        observer_manager = MultiUserObserverManager(planner)
        logger.info("Multi-user observer manager initialized")

        # Start observer manager
        await observer_manager.start()
        logger.info("Multi-user observer manager started")

        # START PROMETHEUS METRICS SERVER (keep this)
        from agents.observer_legacy import ObserverAgent
        ObserverAgent.start_metrics_server()
        logger.info("Prometheus metrics server started on :9000")

        # Log initial monitoring status
        observers = observer_manager.get_active_observers()
        logger.info(f"Monitoring {len(observers)} repositories")
        for key, obs_info in observers.items():
            logger.info(f"  - {obs_info['username']}/{obs_info['repository']}")

        logger.info("=" * 80)
        logger.info("Aegis.dev is fully operational!")

        if settings.MONITORING_MODE == "github":
            logger.info(f"Monitoring: GitHub CI/CD ({settings.GITHUB_REPO})")
        elif settings.MONITORING_MODE == "local":
            logger.info(f"Monitoring: {settings.TARGET_APP_HOST}")
        elif settings.MONITORING_MODE == "both":
            logger.info(
                f"Monitoring: Local ({settings.TARGET_APP_HOST}) + GitHub ({settings.GITHUB_REPO})"
            )
        else:
            logger.warning(f"Monitoring: Unknown mode ({settings.MONITORING_MODE})")
        logger.info(f"API Docs: http://{settings.HOST}:{settings.PORT}/docs")
        logger.info("=" * 80)

        yield

        # Cleanup on shutdown
        logger.info("=" * 80)
        logger.info("Shutting down Aegis.dev...")
        logger.info("=" * 80)
        shutdown_event.set()

        if observer_manager:
            await observer_manager.stop()
            logger.info("Observer manager stopped")

        if planner:
            await planner.cleanup()
            logger.info("Planner agent cleaned up")

        logger.info("=" * 80)
        logger.info("Shutdown complete")
        logger.info("=" * 80)

    except Exception as e:
        logger.error("=" * 80)
        logger.error(f"Startup failed: {e}")
        logger.error("=" * 80)
        logger.exception(e)
        raise

# ============================================================================
# FASTAPI APPLICATION
# ============================================================================

app = FastAPI(
    title="Aegis.dev - Autonomous Healing Agent",
    description="""
    **Fully autonomous self-healing software agent for production systems**

    ## Features
    - Autonomous incident detection
    - Root cause analysis using Gemini Flash
    - Automated code fix generation
    - Test-driven verification
    - GitHub PR creation and deployment
    - **Autonomous rollback decisions**

    ## Quick Start
    1. Trigger test incident: `POST /api/trigger/test`
    2. Monitor progress: `GET /api/incidents`
    3. Check system status: `GET /status`

    ## Key Endpoints
    - `/health` - Health check
    - `/status` - System status
    - `/api/incidents` - List incidents
    - `/api/trigger/test` - Trigger test incident
    - `/api/metrics/summary` - Get metrics
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# AUTHENTICATION
# ============================================================================

async def get_current_user(authorization: Optional[str] = Header(None)):
    """Get current authenticated user from Bearer token"""
    from core.database import get_user_by_token

    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail="Not authenticated")

    token = authorization.replace('Bearer ', '')
    user = await get_user_by_token(token)

    if not user:
        raise HTTPException(status_code=401, detail="Invalid token")

    return user

# ============================================================================
# HEALTH & STATUS ENDPOINTS
# ============================================================================

@app.get("/", tags=["Health"])
async def root():
    """Root endpoint - API information"""
    return {
        "status": "operational",
        "service": "Aegis.dev",
        "version": "1.0.0",
        "description": "Autonomous production healing agent with LLM-powered rollback decisions",
        "key_features": [
            "Autonomous incident detection",
            "Root cause analysis (Gemini Flash)",
            "Automated code fixing",
            "GitHub PR deployment",
            "Autonomous rollback"
        ],
        "endpoints": {
            "health": "/health",
            "status": "/status",
            "docs": "/docs",
            "redoc": "/redoc",
            "incidents": "/api/incidents",
            "trigger_test": "/api/trigger/test",
            "metrics": "/api/metrics/summary"
        }
    }

@app.get("/health", tags=["Health"])
async def health():
    """
    Health check with component status

    Returns:
    - Component health status
    - Database connectivity
    - Agent readiness
    """
    if not planner or not observer_manager:
        raise HTTPException(status_code=503, detail="Agents not initialized")

    try:
        planner_health = await planner.health_check()
        observer_manager_health = await observer_manager.health_check()

        return {
            "status": "healthy",
            "timestamp": asyncio.get_event_loop().time(),
            "components": {
                "planner": planner_health,
                "observer_manager": observer_manager_health,
                "database": "connected"
            }
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(status_code=503, detail=f"Health check failed: {str(e)}")

@app.get("/status", tags=["Health"])
async def get_status():
    """
    Get detailed system status

    Returns:
    - Active incidents count
    - Agent status
    - Statistics
    - Configuration
    """
    if not planner or not observer_manager:
        raise HTTPException(status_code=503, detail="System not ready")

    try:

        planner_health = await planner.health_check()
        observer_manager_health = await observer_manager.health_check()

        return {
            "system": {
                "status": "operational",
                "active_incidents": planner_health.get("active_incidents", 0),
                "monitoring": observer_manager_health.get("running", False),
                "active_observers": observer_manager_health.get("active_observers", 0),
                "total_observers": observer_manager_health.get("total_observers", 0)
            },
            "agents": {
                "planner": planner_health,
                "observer_manager": observer_manager_health
            },
            "statistics": planner.stats,
            "configuration": {
                "confidence_threshold": settings.CONFIDENCE_THRESHOLD,
                "rollback_threshold": settings.ROLLBACK_THRESHOLD,
                "max_healing_attempts": settings.MAX_HEALING_ATTEMPTS,
                "environment": str(settings.ENVIRONMENT.value if hasattr(settings.ENVIRONMENT, 'value') else settings.ENVIRONMENT)
            }
        }
    except Exception as e:
        logger.error(f"Status check failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# INCIDENT ENDPOINTS
# ============================================================================

@app.get("/api/incidents", tags=["Incidents"])
async def list_incidents(limit: int = 10, status: str = None):
    """
    List recent incidents

    Args:
    - limit: Maximum number of incidents to return (default: 10)
    - status: Filter by status (optional)

    Returns:
    - List of incidents with details
    """
    from core.database import get_recent_incidents

    try:
        incidents = await get_recent_incidents(limit)

        return {
            "total": len(incidents),
            "limit": limit,
            "incidents": [inc.to_dict() for inc in incidents]
        }

    except Exception as e:
        logger.error(f"Failed to list incidents: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/incidents/{incident_id}", tags=["Incidents"])
async def get_incident_details(incident_id: str):
    """
    Get detailed incident information

    Args:
    - incident_id: Incident identifier

    Returns:
    - Incident details
    - Current status
    - Healing progress
    """
    from core.database import get_incident

    try:
        incident = await get_incident(incident_id)

        if not incident:
            raise HTTPException(status_code=404, detail="Incident not found")

        # Get incident status from planner if active
        incident_status = await planner.get_incident_status(incident_id)

        return {
            "incident": incident.to_dict(),
            "status": incident_status,
            "monitor_url": f"/api/incidents/{incident_id}"
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get incident {incident_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# TEST & TRIGGER ENDPOINTS
# ============================================================================

@app.post("/api/trigger/test", tags=["Testing"])
async def trigger_test_incident(
    scenario: str = "division_by_zero",
    severity: str = "high"
):
    """
    Trigger a test incident for demonstration

    Available scenarios:
    - division_by_zero: ZeroDivisionError in calculation
    - null_pointer: NoneType attribute access
    - key_error: Missing dictionary key
    - high_latency: Slow endpoint response

    Args:
    - scenario: Type of test incident (default: division_by_zero)
    - severity: Severity level (low, medium, high, critical)

    Returns:
    - Incident ID
    - Monitor URL
    """
    if not planner:
        raise HTTPException(status_code=503, detail="Planner not ready")

    # Create test incident data
    test_scenarios = {
        "division_by_zero": {
            "type": "division_by_zero",
            "error_message": "ZeroDivisionError: division by zero",
            "stack_trace": "  File \"app.py\", line 42, in divide\n    return a / b\nZeroDivisionError: division by zero",
            "file_path": "app.py",
            "function_name": "divide",
            "metadata": {
                "endpoint": "/api/divide",
                "params": {"a": 10, "b": 0}
            }
        },
        "null_pointer": {
            "type": "attribute_error",
            "error_message": "AttributeError: 'NoneType' object has no attribute 'name'",
            "stack_trace": "  File \"app.py\", line 56, in get_user\n    return user.name\nAttributeError: 'NoneType' object has no attribute 'name'",
            "file_path": "app.py",
            "function_name": "get_user",
            "metadata": {
                "endpoint": "/api/users/999",
                "user_id": 999
            }
        },
        "key_error": {
            "type": "key_error",
            "error_message": "KeyError: 'user_id'",
            "stack_trace": "  File \"app.py\", line 67, in process\n    user = users[user_id]\nKeyError: 'user_id'",
            "file_path": "app.py",
            "function_name": "process",
            "metadata": {
                "endpoint": "/api/process",
                "missing_key": "user_id"
            }
        },
        "high_latency": {
            "type": "high_latency",
            "error_message": "Request timeout after 5000ms",
            "file_path": "app.py",
            "function_name": "slow_endpoint",
            "metadata": {
                "endpoint": "/api/slow",
                "latency_ms": 5000,
                "threshold_ms": 1000
            }
        }
    }

    # Get scenario
    if scenario not in test_scenarios:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown scenario: {scenario}. Available: {', '.join(test_scenarios.keys())}"
        )

    test_data = test_scenarios[scenario]
    test_data["severity"] = severity

    try:
        # Trigger incident
        incident_id = await planner.process_incident(test_data)

        logger.info(f"Test incident triggered: {scenario} (ID: {incident_id})")

        return {
            "success": True,
            "incident_id": incident_id,
            "scenario": scenario,
            "severity": severity,
            "message": f"Test incident '{scenario}' triggered successfully",
            "monitor_url": f"/api/incidents/{incident_id}",
            "next_steps": [
                f"Monitor progress: GET /api/incidents/{incident_id}",
                "Check system status: GET /status",
                "View all incidents: GET /api/incidents"
            ]
        }

    except Exception as e:
        logger.error(f"Failed to trigger test incident: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/trigger/custom", tags=["Testing"])
async def trigger_custom_incident(data: Dict[str, Any]):
    """
    Trigger a custom incident

    Required fields:
    - type: Incident type
    - error_message: Error description
    - severity: Severity level (low, medium, high, critical)

    Optional fields:
    - stack_trace: Stack trace
    - file_path: Affected file
    - function_name: Affected function
    - metadata: Additional context

    Returns:
    - Incident ID
    - Monitor URL
    """
    if not planner:
        raise HTTPException(status_code=503, detail="Planner not ready")

    # Validate required fields
    required_fields = ["type", "error_message", "severity"]
    missing_fields = [f for f in required_fields if f not in data]

    if missing_fields:
        raise HTTPException(
            status_code=400,
            detail=f"Missing required fields: {', '.join(missing_fields)}"
        )

    try:
        # Trigger incident
        incident_id = await planner.process_incident(data)

        logger.info(f"Custom incident triggered: {data['type']} (ID: {incident_id})")

        return {
            "success": True,
            "incident_id": incident_id,
            "type": data["type"],
            "message": "Custom incident triggered successfully",
            "monitor_url": f"/api/incidents/{incident_id}"
        }

    except Exception as e:
        logger.error(f"Failed to trigger custom incident: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# CONTROL ENDPOINTS
# ============================================================================

@app.post("/api/control/pause", tags=["Control"])
async def pause_monitoring():
    """
    Pause ALL monitoring temporarily

    Use this to stop incident detection while maintaining system state.
    """
    if not observer_manager:
        raise HTTPException(status_code=503, detail="Observer manager not ready")

    try:
        # Stop all observers
        await observer_manager.stop()

        logger.info("All monitoring paused")

        return {
            "success": True,
            "status": "paused",
            "message": "All monitoring paused successfully"
        }

    except Exception as e:
        logger.error(f"Failed to pause monitoring: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/control/resume", tags=["Control"])
async def resume_monitoring():
    """
    Resume ALL monitoring

    Restart incident detection after being paused.
    """
    if not observer_manager:
        raise HTTPException(status_code=503, detail="Observer manager not ready")

    try:
        # Restart observer manager
        await observer_manager.start()

        logger.info("All monitoring resumed")

        return {
            "success": True,
            "status": "resumed",
            "message": "All monitoring resumed successfully"
        }

    except Exception as e:
        logger.error(f"Failed to resume monitoring: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# METRICS ENDPOINTS
# ============================================================================

@app.get("/api/metrics/summary", tags=["Metrics"])
async def get_metrics_summary(
    time_range_minutes: int = 5,
    user = Depends(get_current_user)
):
    """
    Get metrics summary for current user's observers

    Args:
    - time_range_minutes: Time range for metrics (default: 5)

    Returns:
    - User-specific observer metrics
    """
    if not observer_manager:
        raise HTTPException(status_code=503, detail="Observer manager not ready")

    try:
        # Get user's observer
        from core.database import get_user_config

        config = await get_user_config(user.id)
        if not config:
            return {"error": "No configuration found"}

        observer = await observer_manager.get_observer_for_user(user.id, config.repository)

        if not observer:
            return {"error": "Observer not running yet"}

        # Return metrics from user's observer
        return {
            "user_id": user.id,
            "repository": config.repository,
            "metrics": {
                "processed_runs": len(observer.processed_runs),
                "monitoring": observer.monitoring
            }
        }
    except Exception as e:
        logger.error(f"Failed to get metrics summary: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# AUTHENTICATION ENDPOINTS
# ============================================================================

@app.get("/api/github/callback", tags=["Auth"])
async def github_callback(code: str):
    """Handle GitHub OAuth callback"""
    from core.database import create_or_update_user

    try:
        response = requests.post(
            'https://github.com/login/oauth/access_token',
            headers={'Accept': 'application/json'},
            data={
                'client_id': settings.GITHUB_CLIENT_ID,
                'client_secret': settings.GITHUB_CLIENT_SECRET,
                'code': code
            }
        )

        data = response.json()
        access_token = data.get('access_token')

        if not access_token:
            raise HTTPException(status_code=400, detail="Failed to get access token")

        user_response = requests.get(
            'https://api.github.com/user',
            headers={'Authorization': f'Bearer {access_token}'}
        )

        if user_response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to get user info")

        user_data = user_response.json()

        user = await create_or_update_user({
            "id": str(user_data['id']),
            "username": user_data['login'],
            "email": user_data.get('email'),
            "name": user_data.get('name'),
            "avatar_url": user_data.get('avatar_url'),
            "github_token": access_token,
            "created_at": datetime.utcnow(),
            "last_login": datetime.utcnow()
        })

        logger.info(f"User {user.username} authenticated")

        redirect_url = (
            f"{FRONTEND_URL}/auth/github/callback"
            f"?token={access_token}"
        )

        return RedirectResponse(url=redirect_url, status_code=302)


    except Exception as e:
        logger.error(f"GitHub OAuth error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/auth/me", tags=["Auth"])
async def get_current_user_info(user = Depends(get_current_user)):
    """Get current user info"""
    return user.to_dict()


@app.post("/api/config", tags=["Configuration"])
async def save_configuration(
    config_data: Dict[str, Any],
    user = Depends(get_current_user)
):
    """Save user's monitoring configuration"""
    from core.database import save_user_config

    try:
        config = await save_user_config({
            "user_id": user.id,
            "repository": config_data.get("repository"),
            "gemini_api_key": config_data.get("gemini_key"),
            "enabled": True,
            "auto_merge": config_data.get("auto_merge", True)
        })

        # NEW: Force sync observers after config save
        if observer_manager:
            await observer_manager.force_sync()
            logger.info(f"Observer synced for user {user.username}")

        return {
            "success": True,
            "configuration": config.to_dict(),
            "message": "Configuration saved and monitoring started"
        }

    except Exception as e:
        logger.error(f"Failed to save configuration: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config", tags=["Configuration"])
async def get_configuration(user = Depends(get_current_user)):
    """Get user's configuration"""
    from core.database import get_user_config

    try:
        config = await get_user_config(user.id)

        if not config:
            return {"configurations": []}

        return {"configurations": [config.to_dict()]}

    except Exception as e:
        logger.error(f"Failed to get configuration: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/my/incidents", tags=["Incidents"])
async def get_my_incidents(
    limit: int = 10,
    user = Depends(get_current_user)
):
    """Get current user's incidents"""
    from core.database import get_user_incidents

    try:
        incidents = await get_user_incidents(user.id, limit)

        return {
            "total": len(incidents),
            "incidents": [inc.to_dict() for inc in incidents]
        }

    except Exception as e:
        logger.error(f"Failed to get incidents: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ============================================================================
# MONITORING ENDPOINTS
# ============================================================================

@app.get("/api/monitoring/active", tags=["Monitoring"])
async def get_active_monitoring(user = Depends(get_current_user)):
    """
    Get actively monitored repositories
    Shows which repos are being monitored in real-time
    """
    if not observer_manager:
        return {"active_observers": [], "total": 0, "error": "Observer manager not initialized"}

    all_observers = observer_manager.get_active_observers()

    # Filter to show only this user's observers (optional)
    user_observers = {
        key: obs for key, obs in all_observers.items()
        if obs['user_id'] == user.id
    }

    return {
        "user_observers": [
            {
                "repository": obs['repository'],
                "monitoring": obs['monitoring'],
                "processed_runs": obs['processed_runs']
            }
            for obs in user_observers.values()
        ],
        "total_user_observers": len(user_observers),
        "total_system_observers": len(all_observers),
        "system_wide_monitoring": list(all_observers.values()) if user.username == "admin" else None  # Admin only
    }


@app.get("/api/monitoring/status", tags=["Monitoring"])
async def get_monitoring_status(user = Depends(get_current_user)):
    """
    Get detailed monitoring status for current user
    """
    if not observer_manager:
        return {"error": "Observer manager not initialized"}

    # Get user's observer
    from core.database import get_user_config

    config = await get_user_config(user.id)

    if not config:
        return {
            "configured": False,
            "message": "No repository configured. Visit /settings to set up monitoring."
        }

    observer = await observer_manager.get_observer_for_user(user.id, config.repository)

    if not observer:
        return {
            "configured": True,
            "repository": config.repository,
            "monitoring": False,
            "message": "Observer starting soon... (syncs every 2 minutes)"
        }

    health = await observer.health_check()

    return {
        "configured": True,
        "repository": config.repository,
        "monitoring": health['monitoring'],
        "processed_runs": health['processed_runs'],
        "status": "active" if health['monitoring'] else "paused"
    }


@app.post("/api/monitoring/force-sync", tags=["Monitoring"])
async def force_sync_monitoring(user = Depends(get_current_user)):
    """
    Force immediate sync of monitoring configuration
    Useful after saving settings to start monitoring immediately
    """
    if not observer_manager:
        return {"error": "Observer manager not initialized"}

    await observer_manager.force_sync()

    # Get updated status
    observers = observer_manager.get_active_observers()
    user_observers = [obs for obs in observers.values() if obs['user_id'] == user.id]

    return {
        "success": True,
        "message": "Monitoring configuration synced",
        "active_observers": len(user_observers),
        "repositories": [obs['repository'] for obs in user_observers]
    }


@app.get("/api/monitoring/health", tags=["Monitoring"])
async def get_monitoring_health():
    """
    Get observer manager health (public endpoint)
    """
    if not observer_manager:
        return {"status": "not_initialized"}

    health = await observer_manager.health_check()

    return {
        "status": "healthy" if health['running'] else "stopped",
        "total_observers": health['total_observers'],
        "active_observers": health['active_observers']
    }


# ============================================================================
# LOGS ENDPOINTS
# ============================================================================

@app.get("/api/logs/stream", tags=["Logs"])
async def get_logs_stream(
    limit: int = 50,
    level: str = None
):
    """
    Get recent logs for dashboard

    Args:
    - limit: Maximum number of log entries (default: 50)
    - level: Filter by log level (optional: INFO, WARNING, ERROR)

    Returns:
    - Recent log entries
    """
    from core.database import get_agent_logs

    try:
        # Get recent agent logs
        logs = await get_agent_logs(limit=limit)

        return {
            "total": len(logs),
            "limit": limit,
            "logs": [log.to_dict() for log in logs]
        }

    except Exception as e:
        logger.error(f"Failed to get logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/logs/agent/{agent_name}", tags=["Logs"])
async def get_agent_logs_by_name(
    agent_name: str,
    limit: int = 50
):
    """
    Get logs for specific agent

    Args:
    - agent_name: Name of agent (planner, observer, fixer, etc.)
    - limit: Maximum number of entries

    Returns:
    - Agent-specific logs
    """
    from core.database import get_agent_logs

    try:
        logs = await get_agent_logs(agent_name=agent_name, limit=limit)

        return {
            "agent_name": agent_name,
            "total": len(logs),
            "logs": [log.to_dict() for log in logs]
        }

    except Exception as e:
        logger.error(f"Failed to get agent logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# EXCEPTION HANDLERS
# ============================================================================

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler"""
    logger.error(f"Unhandled exception on {request.url.path}: {exc}", exc_info=True)

    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": str(exc),
            "path": str(request.url.path),
            "type": type(exc).__name__
        }
    )

