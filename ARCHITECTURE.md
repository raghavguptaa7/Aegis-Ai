# 🛡️ Aegis.dev - System Architecture

## 🎯 High-Level Architecture

Aegis is a **fully autonomous self-healing agent** that detects, diagnoses, fixes, and deploys production bugs with **autonomous rollback capability**.
```mermaid
flowchart TB
    subgraph Production["🎯 Production System"]
        TA["Target Application
        (Flask API)"]
        DB["Database
        (SQLite/PostgreSQL)"]
    end

    subgraph Monitoring["👁️ Monitoring Layer"]
        OBS["Observer Agent
        • Health Checks (HTTP)
        • System Metrics (CPU/Memory)
        • Error Rate Tracking
        • Latency Monitoring"]
        PROM["Prometheus Metrics
        • Request Count
        • Error Rate
        • Latency P95/P99
        • Health Score"]
    end

    subgraph Core["🧠 Aegis Core"]
        PLAN["Planner Agent
        • Orchestrates Workflow
        • Manages Incidents
        • Tracks State"]
        
        DB2["SQLite Database
        • Incidents
        • Fixes
        • Deployments
        • Agent Logs"]
    end

    subgraph Agents["🤖 Healing Agents"]
        FIX["Fixer Agent
        • Code Generation
        • Template Fixes
        • Validation"]
        
        VER["Verifier Agent
        • Test Execution
        • Coverage Analysis
        • Quality Checks"]
        
        DEP["Deployer Agent
        • GitHub PR Creation
        • CI/CD Integration
        • Post-Deploy Monitoring
        ⭐ AUTONOMOUS ROLLBACK"]
    end

    subgraph LLM["🤖 LLM Layer"]
        GEM["Gemini Flash Models
        • gemini-3-flash
        • gemini-2.5-flash
        • gemini-2.5-flash-lite"]
        
        SEL["Model Selector
        • Task-Based Routing
        • Rate Limit Management
        • Cost Optimization"]
        
        PROMPT["Prompt Engineering
        • Fixer Prompts
        • Confidence Scoring
        • Rollback Decisions"]
    end

    subgraph External["🔗 External Systems"]
        GH["GitHub
        • PR Creation
        • Code Review
        • CI/CD Triggers"]
        
        CI["CI/CD (Optional)
        • GitHub Actions
        • Test Execution
        • Quality Gates"]
    end

    %% Connections
    TA --> OBS
    OBS --> PROM
    OBS --> PLAN
    PLAN --> DB2
    
    PLAN --> FIX
    PLAN --> VER
    PLAN --> DEP
    
    FIX --> GEM
    VER --> GEM
    DEP --> GEM
    
    GEM --> SEL
    SEL --> PROMPT
    
    DEP --> GH
    GH --> CI
    CI --> DEP
    
    DEP --> TA
```

---

## 🔄 Healing Workflow

### **Complete Autonomous Healing Process**
```mermaid
sequenceDiagram
    participant Target as Target App
    participant Observer as Observer Agent
    participant Planner as Planner Agent
    participant Fixer as Fixer Agent
    participant Verifier as Verifier Agent
    participant Deployer as Deployer Agent
    participant LLM as Gemini Flash
    participant GitHub as GitHub

    %% Detection Phase
    Target->>Observer: Health checks (every 30s)
    Observer->>Observer: Calculate metrics
    Observer->>Observer: Detect anomaly
    Observer->>Planner: Trigger incident
    
    %% Analysis Phase
    Planner->>LLM: Analyze root cause
    LLM->>Planner: Root cause + confidence
    
    %% Fixing Phase
    Planner->>Fixer: Generate fix
    Fixer->>LLM: Request code fix
    LLM->>Fixer: Fixed code
    Fixer->>Fixer: Validate syntax
    Fixer->>Planner: Return fix
    
    %% Verification Phase
    Planner->>Verifier: Verify fix
    Verifier->>Verifier: Run tests
    Verifier->>Verifier: Check coverage
    Verifier->>Planner: Verification result
    
    %% Deployment Phase
    Planner->>Deployer: Deploy fix
    Deployer->>GitHub: Create PR
    GitHub->>Deployer: PR created
    Deployer->>GitHub: Merge PR
    GitHub->>Target: Deploy code
    
    %% Monitoring Phase
    Deployer->>Target: Monitor metrics (5 min)
    Deployer->>LLM: Calculate confidence
    LLM->>Deployer: Confidence score
    
    alt Confidence >= 70%
        Deployer->>Planner: Deployment successful
        Planner->>Planner: Mark incident resolved
    else Confidence < 70%
        Deployer->>LLM: Analyze rollback decision
        LLM->>Deployer: ROLLBACK recommended
        Deployer->>GitHub: Create revert PR
        GitHub->>Deployer: Revert PR merged
        Deployer->>Target: Code rolled back
        Deployer->>Planner: Rollback complete
    end
```

---

## 🏗️ Component Details

### **1. Observer Agent** 👁️

**Responsibilities:**
- Monitor target application health
- Collect system metrics (CPU, memory, disk)
- Track error rates and latency
- Detect anomalies and trigger incidents

**Implementation:**
- HTTP health checks every 30 seconds
- Prometheus metrics collection
- Alert cooldown (5 minutes) to prevent spam
- Configurable thresholds (error rate, latency)

**Triggers:**
- Error rate > 5%
- Latency P95 > 1000ms
- Endpoint failures
- High CPU/memory usage

---

### **2. Planner Agent** 🧠

**Responsibilities:**
- Orchestrate the entire healing workflow
- Manage incident lifecycle
- Coordinate between agents
- Track healing progress

**Workflow Steps:**
1. **Analyzing** - Root cause analysis using LLM
2. **Reproducing** - Attempt to reproduce in sandbox (optional)
3. **Fixing** - Generate code fix
4. **Verifying** - Run tests and validate
5. **Deploying** - Deploy to production
6. **Monitoring** - Post-deployment monitoring
7. **Resolved** - Mark as fixed

**State Management:**
- SQLite database for incident tracking
- Active incidents in memory
- Complete audit trail

---

### **3. Fixer Agent** 🔧

**Responsibilities:**
- Generate code fixes using LLM
- Apply template-based fixes as fallback
- Validate generated code
- Calculate fix confidence

**Fix Generation:**
```python
# Uses Gemini Flash for code generation
prompt = f"""Fix this error:
Error: {error_message}
Stack trace: {stack_trace}
Current code: {current_code}

Generate fixed code."""

fixed_code = await llm.generate(prompt, model=GeminiModel.FLASH_3)
```

**Fallback Templates:**
- Division by zero → Add zero check
- NoneType errors → Add None checks
- KeyError → Use `.get()` method
- Generic → Add try-except

---

### **4. Verifier Agent** ✅

**Responsibilities:**
- Run tests on fixed code
- Calculate code coverage
- Perform quality checks
- Compute verification confidence

**Verification Process:**
1. Setup temporary test environment
2. Apply code changes
3. Run pytest with coverage
4. Check for security issues
5. Calculate confidence score

**Confidence Calculation:**
- Test pass rate (40%)
- Code coverage (30%)
- Quality checks (30%)

---

### **5. Deployer Agent** 🚀

**Responsibilities:**
- Create GitHub pull requests
- Wait for CI to pass
- Merge PRs automatically
- **Monitor post-deployment**
- **Make autonomous rollback decisions** ⭐

**Deployment Flow:**
```python
1. Create branch: aegis/fix-{incident_id}
2. Commit changes
3. Create PR with auto-generated description
4. Wait for CI (timeout: 10 minutes)
5. Merge PR (squash merge)
6. Monitor for 5 minutes
7. Calculate confidence every minute
8. If confidence < 70%:
   → LLM analyzes trend
   → If rollback recommended:
      → Create revert PR
      → Merge immediately
      → Verify rollback succeeded
```

**Autonomous Rollback Decision:**
```python
# LLM analyzes metrics and decides
rollback_prompt = f"""
Baseline metrics: {baseline}
Current metrics: {current}
Confidence history: {history}

Should we rollback? Analyze trend and recommend.
"""

decision = await llm.generate(rollback_prompt)
# Returns: rollback_recommended: true/false
```

---

### **6. LLM Layer** 🤖

**Model Strategy:**

| Task | Model | Reason |
|------|-------|--------|
| Root Cause Analysis | gemini-3-flash | Complex reasoning |
| Code Generation | gemini-3-flash | High quality needed |
| Confidence Scoring | gemini-3-flash | Critical decisions |
| Rollback Decisions | gemini-3-flash | Critical decisions |
| Simple Monitoring | gemini-2.5-flash-lite | Fast, frequent |

**Model Selector:**
- Intelligent routing based on task complexity
- Rate limit management (5-10 RPM)
- Automatic fallback to lighter models
- 100% free tier usage

**Prompt Engineering:**
- Role-specific system prompts
- Few-shot examples for consistency
- Structured JSON outputs
- Temperature tuning (0.05-0.2 for code)

---

## 💾 Data Models

### **Incident Model**
```python
class Incident:
    id: str                    # inc_123456789
    type: str                  # division_by_zero, null_pointer, etc.
    severity: str              # low, medium, high, critical
    status: str                # detected, analyzing, fixing, resolved
    error_message: str
    stack_trace: str
    root_cause: str
    root_cause_confidence: float
    detected_at: datetime
    resolved_at: datetime
```

### **Fix Model**
```python
class Fix:
    id: str                    # fix_123456789
    incident_id: str
    fix_type: str
    files_modified: dict
    code_changes: str
    confidence_score: float
    status: str                # generated, tested, deployed
```

### **Deployment Model**
```python
class Deployment:
    id: str                    # deploy_123456789
    incident_id: str
    pr_number: int
    pr_url: str
    status: str                # deploying, deployed, rolled_back
    confidence_score: float
    rolled_back: bool
    rollback_reason: str
```

---

## 🎯 Key Differentiators

### **1. Autonomous Rollback** ⭐
- **Problem:** Most systems use simple thresholds for rollback
- **Solution:** LLM analyzes metrics, trends, and context to make informed rollback decisions
- **Impact:** Reduces false positives, prevents unnecessary rollbacks

### **2. Zero Cost**
- **Problem:** LLM costs can be prohibitive
- **Solution:** Intelligent routing to free Gemini Flash models
- **Impact:** Sustainable for continuous operation

### **3. End-to-End Automation**
- **Problem:** Most tools require human approval
- **Solution:** Fully autonomous from detection to rollback
- **Impact:** True self-healing without human intervention

### **4. Production Ready**
- **Problem:** Many demos are proof-of-concepts
- **Solution:** Full error handling, logging, metrics, database
- **Impact:** Actually deployable to production

---

## 🔧 Technology Stack

### **Backend**
- **Framework:** FastAPI (async, high performance)
- **Language:** Python 3.11+
- **Database:** SQLAlchemy + SQLite (prod: PostgreSQL)
- **HTTP:** aiohttp (async requests)

### **LLM**
- **Provider:** Google Gemini
- **Models:** Flash 3, Flash 2.5, Flash 2.5 Lite
- **SDK:** google-generativeai

### **Monitoring**
- **Metrics:** Prometheus client
- **System:** psutil
- **Logging:** Python logging

### **CI/CD** (Optional)
- **VCS:** GitHub
- **SDK:** PyGithub
- **CI:** GitHub Actions

---

## 📊 Metrics & Observability

### **System Metrics**
- Incidents detected
- Fixes generated
- Deployments completed
- Rollbacks triggered
- Average healing time
- Success rate

### **Health Metrics**
- Error rate (%)
- Latency P95/P99 (ms)
- Success rate (%)
- CPU usage (%)
- Memory usage (%)

### **Confidence Metrics**
- Fix confidence (0-100%)
- Deployment confidence (0-100%)
- Verification confidence (0-100%)

---

## 🚀 Deployment Options

### **Option 1: Docker Compose** (Recommended for Demo)
```bash
docker-compose up
```

### **Option 2: Manual**
```bash
# Terminal 1: Target App
cd target_app && python app.py

# Terminal 2: Aegis Backend
cd backend && python main.py
```

### **Option 3: Production**
- Deploy backend to Railway/Render/Fly.io
- Deploy target app separately
- Use PostgreSQL instead of SQLite
- Add Redis for caching (optional)

---

## 📈 Scalability

### **Current Limits:**
- Monitors 1 target application
- Handles ~10 concurrent incidents
- Gemini free tier: 15 RPM, 1.5M tokens/day

### **Scale Improvements:**
- Add Redis for distributed state
- Use PostgreSQL for persistence
- Implement job queue (Celery/RQ)
- Multi-tenancy support

---
