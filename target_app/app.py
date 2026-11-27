"""
Target Application - Flask app with intentional bugs
For Aegis.dev demonstration

This app simulates a production service with various bugs that Aegis will detect and fix.
"""
from flask import Flask, jsonify, request, abort
import sqlite3
import threading
import time
import random
import logging
import os
from datetime import datetime
from typing import List, Dict, Any, Optional
from prometheus_client import generate_latest, Counter, Histogram, Gauge, CONTENT_TYPE_LATEST

app = Flask(__name__)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ============================================================================
# PROMETHEUS METRICS
# ============================================================================

REQUEST_COUNT = Counter(
    'target_app_requests_total',
    'Total HTTP requests',
    ['endpoint', 'method', 'status']
)

REQUEST_LATENCY = Histogram(
    'target_app_request_duration_seconds',
    'HTTP request latency',
    ['endpoint'],
    buckets=(0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
)

ERROR_COUNT = Counter(
    'target_app_errors_total',
    'Total errors',
    ['type', 'endpoint']
)

ACTIVE_REQUESTS = Gauge(
    'target_app_active_requests',
    'Currently active requests'
)

MEMORY_USAGE = Gauge(
    'target_app_memory_usage_bytes',
    'Memory usage in bytes'
)

# ============================================================================
# APPLICATION STATE
# ============================================================================

# In-memory "database"
users_db: List[Dict[str, Any]] = [
    {"id": 1, "name": "Alice", "email": "alice@example.com", "active": True},
    {"id": 2, "name": "Bob", "email": "bob@example.com", "active": True},
    {"id": 3, "name": "Charlie", "email": "charlie@example.com", "active": False},
]

# Shared resource for race condition demo
shared_counter = 0
counter_lock = threading.Lock()

# Memory leak simulation
memory_leak_data: List[str] = []

# Database connection cache (simulated)
db_connections: List[sqlite3.Connection] = []

# Bug injection flags (can be toggled via API)
BUGS_ENABLED = {
    "null_pointer": False,      # Will be enabled during demo
    "division_by_zero": False,  # Will be enabled during demo
    "memory_leak": False,
    "race_condition": False,
    "slow_query": False,
    "random_failures": False
}

# ============================================================================
# MIDDLEWARE
# ============================================================================

@app.before_request
def before_request():
    """Record request start time and increment active requests"""
    request.start_time = time.time()
    ACTIVE_REQUESTS.inc()

@app.after_request
def after_request(response):
    """Record request metrics"""
    ACTIVE_REQUESTS.dec()

    # Calculate latency
    latency = time.time() - request.start_time

    # Record metrics
    endpoint = request.endpoint or request.path
    REQUEST_COUNT.labels(
        endpoint=endpoint,
        method=request.method,
        status=response.status_code
    ).inc()

    REQUEST_LATENCY.labels(endpoint=endpoint).observe(latency)

    # Add response headers
    response.headers['X-Response-Time'] = f"{latency:.4f}"
    response.headers['X-Service'] = 'target-app'

    return response

# ============================================================================
# CORE ENDPOINTS (These contain the bugs Aegis will fix)
# ============================================================================

@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "version": "1.0.0",
        "bugs_enabled": BUGS_ENABLED,
        "components": {
            "api": "operational",
            "database": "connected",
            "memory": f"{len(memory_leak_data)} items"
        }
    })

@app.route('/api/users')
def get_users():
    """
    Get all users.

    BUG: Random failures (when enabled)
    """
    # Random failure bug
    if BUGS_ENABLED["random_failures"] and random.random() < 0.15:
        logger.error("❌ Random failure in /api/users")
        ERROR_COUNT.labels(type="random_failure", endpoint="/api/users").inc()
        abort(500, description="Database connection failed")

    # Slow query bug
    if BUGS_ENABLED["slow_query"] and random.random() < 0.1:
        logger.warning("⏱️  Slow query in /api/users")
        time.sleep(3)

    return jsonify({
        "users": users_db,
        "count": len(users_db),
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/users/<int:user_id>')
def get_user(user_id):
    """
    Get specific user by ID.

    BUG: Division by zero when user_id=0
    FIX: Add check for user_id > 0
    """
    # INTENTIONAL BUG: Division by zero
    if BUGS_ENABLED["division_by_zero"]:
        # This will crash when user_id=0
        # Aegis should detect this and add: if user_id == 0: return error
        risk_score = 100 / user_id  # 🐛 BUG HERE
        logger.debug(f"Risk score calculated: {risk_score}")

    # Find user
    for user in users_db:
        if user["id"] == user_id:
            return jsonify({
                "user": user,
                "timestamp": datetime.now().isoformat()
            })

    return jsonify({"error": "User not found"}), 404

@app.route('/api/users/<int:user_id>/profile')
def get_user_profile(user_id):
    """
    Get user profile.

    BUG: Null pointer error when user not found
    FIX: Check if user exists before accessing properties
    """
    # INTENTIONAL BUG: Null pointer
    user = None
    for u in users_db:
        if u["id"] == user_id:
            user = u
            break

    if BUGS_ENABLED["null_pointer"]:
        # This will crash when user is None
        # Aegis should detect and add: if not user: return 404
        profile_name = user["name"]  # 🐛 BUG HERE
        profile_email = user["email"]

        return jsonify({
            "profile": {
                "name": profile_name,
                "email": profile_email,
                "active": user["active"]
            }
        })
    else:
        # Fixed version
        if not user:
            return jsonify({"error": "User not found"}), 404

        return jsonify({
            "profile": {
                "name": user["name"],
                "email": user["email"],
                "active": user["active"]
            }
        })

@app.route('/api/users', methods=['POST'])
def create_user():
    """
    Create new user.

    BUG: Missing email validation
    FIX: Add email format validation
    """
    data = request.json

    if not data:
        return jsonify({"error": "No data provided"}), 400

    # INTENTIONAL BUG: No email validation
    # Aegis should add email format checking
    email = data.get("email")

    # Missing validation allows invalid emails
    if not email:
        return jsonify({"error": "Email is required"}), 400

    new_user = {
        "id": len(users_db) + 1,
        "name": data.get("name", "Unknown"),
        "email": email,  # 🐛 No validation
        "active": data.get("active", True)
    }

    users_db.append(new_user)

    logger.info(f"✅ User created: {new_user['name']}")

    return jsonify({
        "user": new_user,
        "message": "User created successfully"
    }), 201

@app.route('/api/calculate')
def calculate():
    """
    Perform calculation.

    BUG: Division by zero
    FIX: Add zero check
    """
    numerator = int(request.args.get('numerator', 100))
    denominator = int(request.args.get('denominator', 10))

    if BUGS_ENABLED["division_by_zero"]:
        # INTENTIONAL BUG
        result = numerator / denominator  # 🐛 BUG: No zero check
    else:
        # Fixed version
        if denominator == 0:
            return jsonify({"error": "Division by zero"}), 400
        result = numerator / denominator

    return jsonify({
        "result": result,
        "operation": f"{numerator} / {denominator}"
    })

# ============================================================================
# DEMO CONTROL ENDPOINTS
# ============================================================================

@app.route('/api/demo/inject-bug/<bug_type>')
def inject_bug(bug_type):
    """
    Inject a specific bug (for demo).

    This simulates deploying buggy code.
    Aegis will detect and fix it.
    """
    if bug_type not in BUGS_ENABLED:
        return jsonify({
            "error": f"Unknown bug type: {bug_type}",
            "available_bugs": list(BUGS_ENABLED.keys())
        }), 400

    BUGS_ENABLED[bug_type] = True

    logger.warning(f"🐛 BUG INJECTED: {bug_type}")

    return jsonify({
        "status": "bug_injected",
        "bug_type": bug_type,
        "message": f"Bug '{bug_type}' is now active. Aegis should detect it.",
        "test_endpoint": get_test_endpoint_for_bug(bug_type),
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/demo/fix-bug/<bug_type>')
def fix_bug(bug_type):
    """
    Fix a specific bug (simulates Aegis's fix being deployed).
    """
    if bug_type not in BUGS_ENABLED:
        return jsonify({"error": f"Unknown bug type: {bug_type}"}), 400

    BUGS_ENABLED[bug_type] = False

    logger.info(f"✅ BUG FIXED: {bug_type}")

    return jsonify({
        "status": "bug_fixed",
        "bug_type": bug_type,
        "message": f"Bug '{bug_type}' has been fixed.",
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/demo/bugs')
def list_bugs():
    """List all bugs and their status"""
    return jsonify({
        "bugs": BUGS_ENABLED,
        "active_bugs": [bug for bug, enabled in BUGS_ENABLED.items() if enabled],
        "timestamp": datetime.now().isoformat()
    })

# ============================================================================
# UTILITY ENDPOINTS
# ============================================================================

@app.route('/api/leak')
def memory_leak():
    """Endpoint that leaks memory (for testing)"""
    global memory_leak_data

    # Add more data to leak
    chunk = "leak" * 256  # 1KB
    for _ in range(100):
        memory_leak_data.append(chunk)

    # Update memory usage metric
    MEMORY_USAGE.set(len(memory_leak_data) * 1024)

    return jsonify({
        "leaked_items": len(memory_leak_data),
        "estimated_memory_kb": len(memory_leak_data),
        "warning": "Memory leak in progress",
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/slow')
def slow_endpoint():
    """Endpoint that's intentionally slow"""
    delay = random.uniform(2, 4)
    time.sleep(delay)

    return jsonify({
        "message": "Slow response",
        "delay_seconds": round(delay, 2),
        "timestamp": datetime.now().isoformat()
    })

@app.route('/api/reset')
def reset():
    """Reset application state (for testing)"""
    global users_db, memory_leak_data, shared_counter, db_connections, BUGS_ENABLED

    # Reset to initial state
    users_db = [
        {"id": 1, "name": "Alice", "email": "alice@example.com", "active": True},
        {"id": 2, "name": "Bob", "email": "bob@example.com", "active": True},
        {"id": 3, "name": "Charlie", "email": "charlie@example.com", "active": False},
    ]

    memory_leak_data.clear()
    shared_counter = 0

    # Disable all bugs
    for bug in BUGS_ENABLED:
        BUGS_ENABLED[bug] = False

    # Close database connections
    for conn in db_connections:
        try:
            conn.close()
        except:
            pass
    db_connections.clear()

    logger.info("🔄 Application reset to initial state")

    return jsonify({
        "status": "reset",
        "timestamp": datetime.now().isoformat(),
        "message": "Application state reset. All bugs disabled."
    })

@app.route('/metrics')
def metrics():
    """Prometheus metrics endpoint"""
    # Update memory usage
    MEMORY_USAGE.set(len(memory_leak_data) * 1024)

    return generate_latest(), 200, {'Content-Type': CONTENT_TYPE_LATEST}

# ============================================================================
# ERROR HANDLERS
# ============================================================================

@app.errorhandler(404)
def not_found(error):
    """404 error handler"""
    return jsonify({
        "error": "Not Found",
        "message": str(error),
        "timestamp": datetime.now().isoformat()
    }), 404

@app.errorhandler(500)
def internal_error(error):
    """500 error handler"""
    logger.error(f"❌ Internal server error: {error}")
    ERROR_COUNT.labels(type="internal_error", endpoint=request.endpoint or "unknown").inc()

    return jsonify({
        "error": "Internal Server Error",
        "message": str(error),
        "timestamp": datetime.now().isoformat()
    }), 500

@app.errorhandler(ZeroDivisionError)
def handle_zero_division(error):
    """Handle division by zero errors"""
    logger.error(f"❌ Division by zero: {error}")
    ERROR_COUNT.labels(type="division_by_zero", endpoint=request.endpoint).inc()

    return jsonify({
        "error": "Division by zero",
        "message": "Cannot divide by zero",
        "timestamp": datetime.now().isoformat()
    }), 400

@app.errorhandler(AttributeError)
def handle_attribute_error(error):
    """Handle null pointer (AttributeError) errors"""
    logger.error(f"❌ Attribute error (null pointer): {error}")
    ERROR_COUNT.labels(type="null_pointer", endpoint=request.endpoint).inc()

    return jsonify({
        "error": "Null pointer error",
        "message": str(error),
        "timestamp": datetime.now().isoformat()
    }), 500

# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def get_test_endpoint_for_bug(bug_type: str) -> str:
    """Get the endpoint to test a specific bug"""
    endpoints = {
        "null_pointer": "/api/users/999/profile",
        "division_by_zero": "/api/users/0",
        "random_failures": "/api/users",
        "slow_query": "/api/users",
        "memory_leak": "/api/leak"
    }
    return endpoints.get(bug_type, "/health")

# ============================================================================
# MAIN
# ============================================================================

if __name__ == '__main__':
    logger.info("🚀 Starting Target Application with intentional bugs")
    logger.info("📊 Metrics available at: http://0.0.0.0:5000/metrics")
    logger.info("🐛 Bug injection available at: /api/demo/inject-bug/<bug_type>")

    app.run(
        debug=False,  # Don't use debug mode (hides real errors)
        host='0.0.0.0',
        port=5000,
        threaded=True
    )