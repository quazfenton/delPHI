# delPHI Oracle - Technical Implementation Plan

**Date:** March 3, 2026  
**Author:** Senior Engineering AI Agent  
**Status:** Ready for Implementation  
**Based On:** Comprehensive deep code review (docs/review-results.md)

---

## Executive Summary

This technical plan outlines the prioritized implementation roadmap for addressing all findings from the comprehensive code review. The plan is organized into epics and tickets with estimated complexity, risk assessment, and rollout strategy.

**Total Issues Found:** 35 across 9 files reviewed  
**Critical:** 4 | **High:** 7 | **Medium:** 13 | **Low:** 11  
**Estimated Total Effort:** 80-120 hours

---

## Prioritization Framework

| Priority | Criteria | Response Time |
|----------|----------|---------------|
| **P0** | Security vulnerabilities, production blockers | Immediate (this week) |
| **P1** | High severity, core functionality | 1-2 weeks |
| **P2** | Medium severity, quality improvements | 2-4 weeks |
| **P3** | Low severity, nice-to-have | 1-2 months |

---

## Epic 1: Critical Security Fixes (P0)

**Goal:** Address all critical security vulnerabilities that block production deployment  
**Estimated Effort:** 12 hours  
**Risk:** Low (isolated changes)  
**Rollout:** Immediate deployment after testing

### Ticket 1.1: Fix Nitter API Endpoints

**Priority:** P0  
**Complexity:** High  
**Risk:** Medium (core functionality change)  
**Estimated Effort:** 8 hours

**Problem:** Nitter client uses non-existent `/api/v1/*` endpoints. Nitter doesn't have a formal REST API.

**Solution:** Implement RSS-based fetching and HTML scraping

**Tasks:**
1. Replace `_make_request` method with RSS/HTML approach
2. Implement `_fetch_user_rss` method using feedparser
3. Implement `_search_html` method using BeautifulSoup
4. Update health check to use root path `/`
5. Add tests for RSS fetching

**Code Changes:**
- `src/ingestion/nitter_client.py` - Major rewrite of request methods
- `requirements.txt` - Add `feedparser==6.0.10`

**Tests:**
- `tests/ingestion/test_nitter_rss.py` - Test RSS feed parsing
- `tests/ingestion/test_nitter_html_search.py` - Test HTML search

**Migration:** No migration needed (internal implementation change)

**Rollback Plan:** Revert to previous commit if RSS parsing fails

---

### Ticket 1.2: Strengthen JWT Secret Validation

**Priority:** P0  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** Weak default JWT secret `"default-secret-change-in-production"`

**Solution:** Require strong JWT secret in production

**Code Changes:**
```diff
# src/core/security.py
@@ -55,7 +55,11 @@ def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -
 
     to_encode.update({"exp": expire})
 
-    secret_key = get_api_key("jwt_secret") or "default-secret-change-in-production"
+    secret_key = get_api_key("jwt_secret")
+    if not secret_key or secret_key == "default-secret-change-in-production":
+        if os.getenv("DELPHI_PRODUCTION") == "true":
+            raise SecurityError("DELPHI_JWT_SECRET must be set in production")
+        secret_key = "dev-secret-not-for-production"
 
     encoded_jwt = jwt.encode(to_encode, secret_key, algorithm="HS256")
```

**Tests:**
- `tests/core/test_jwt_security.py` - Assert error in production without secret

**Migration:** 
```bash
# Generate JWT secret
openssl rand -hex 32 > .jwt_secret
export DELPHI_JWT_SECRET=$(cat .jwt_secret)
```

---

### Ticket 1.3: Remove Default Neo4j Password

**Priority:** P0  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** Default password `"delPHI2025"` hardcoded in config

**Solution:** Require environment variable

**Code Changes:**
```diff
# src/core/config.py
@@ -43,7 +43,7 @@ class StorageConfig(BaseModel):
     neo4j: Dict[str, str] = Field(default={
         "uri": "bolt://localhost:7687",
         "user": "neo4j",
-        "password": "delPHI2025"
+        "password": "${NEO4J_PASSWORD}"  # Must be set in environment
     })
```

**Tests:**
- `tests/core/test_config_security.py` - Assert no plaintext secrets

**Migration:**
```bash
export NEO4J_PASSWORD=<generate-secure-password>
```

---

### Ticket 1.4: Add Request Timeouts to LLM Providers

**Priority:** P0  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 2 hours

**Problem:** Hardcoded timeouts may cause hangs

**Solution:** Configurable timeouts via environment variables

**Code Changes:**
- `src/core/llm_provider.py` - Add timeout configuration to all providers

**Environment Variables:**
```bash
DELPHI_OPENAI_TIMEOUT_MS=60000
DELPHI_OLLAMA_TIMEOUT_MS=120000
DELPHI_ANTHROPIC_TIMEOUT_MS=60000
DELPHI_GEMINI_TIMEOUT_MS=60000
```

**Tests:**
- `tests/core/test_llm_provider_timeout.py` - Assert timeouts respected

---

## Epic 2: High Priority Security & Stability (P1)

**Goal:** Address high severity issues and add critical stability features  
**Estimated Effort:** 16 hours  
**Risk:** Low-Medium  
**Rollout:** Staged deployment over 1-2 weeks

### Ticket 2.1: Fix Pydantic v1 Validator Syntax

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** Using `@validator` (v1) instead of `@field_validator` (v2)

**Solution:** Update to Pydantic v2 syntax

**Code Changes:**
```diff
# src/core/config.py
@@ -5,7 +5,7 @@ from typing import List, Optional, Dict, Any
-from pydantic import BaseModel, Field, validator
+from pydantic import BaseModel, Field, field_validator
 from pydantic_settings import BaseSettings
 
@@ -140,7 +140,7 @@ class DelPHIConfig(BaseSettings):
         case_sensitive = False
 
-    @validator('api_keys', pre=True)
+    @field_validator('api_keys', mode='before')
     def load_api_keys_from_env(cls, v):
```

**Tests:**
- `tests/core/test_config_validation.py` - Assert validation works

---

### Ticket 2.2: Add Token Expiration Validation

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 2 hours

**Problem:** JWT token expiration not validated

**Solution:** Add explicit expiration validation

**Code Changes:**
```diff
# src/core/security.py
@@ -67,9 +71,15 @@ def verify_token(token: str) -> Optional[dict]:
     try:
         secret_key = get_api_key("jwt_secret") or "default-secret-change-in-production"
-        payload = jwt.decode(token, secret_key, algorithms=["HS256"])
+        payload = jwt.decode(
+            token,
+            secret_key,
+            algorithms=["HS256"],
+            options={"require": ["exp"], "verify_exp": True}
+        )
         return payload
     except JWTError as e:
+        logger.warning("Token validation failed", error=str(e))
         return None
```

**Tests:**
- `tests/core/test_token_expiration.py` - Assert expired tokens rejected

---

### Ticket 2.3: Add Salt to Anonymization Hash

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 2 hours

**Problem:** SHA256 hash without salt vulnerable to rainbow table attack

**Solution:** Add configurable salt

**Code Changes:**
```diff
# src/core/security.py
@@ -76,5 +86,8 @@ def anonymize_user_id(user_id: str) -> str:
+    salt = os.getenv("DELPHI_ANONYMIZATION_SALT", "")
+    if not salt and os.getenv("DELPHI_PRODUCTION") == "true":
+        raise SecurityError("DELPHI_ANONYMIZATION_SALT required in production")
-    return hashlib.sha256(user_id.encode()).hexdigest()[:16]
+    return hashlib.sha256(f"{salt}{user_id}".encode()).hexdigest()[:16]
```

**Tests:**
- `tests/core/test_anonymization.py` - Assert salted hashing

**Migration:**
```bash
openssl rand -hex 16 > .anonymization_salt
export DELPHI_ANONYMIZATION_SALT=$(cat .anonymization_salt)
```

---

### Ticket 2.4: Add Retry Logic to LLM Providers

**Priority:** P1  
**Complexity:** Medium  
**Risk:** Low  
**Estimated Effort:** 4 hours

**Problem:** Single failed request raises error immediately

**Solution:** Add retry with exponential backoff using tenacity

**Code Changes:**
```diff
# src/core/llm_provider.py
@@ -10,6 +10,7 @@ from dataclasses import dataclass
 from datetime import datetime
 import httpx
 import json
+from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
 
 from ..core.config import config, get_api_key
 from ..core.logging import logger, monitor_performance, ProcessingError
@@ -138,6 +139,13 @@ class OpenAIProvider(LLMProviderBase):
         }.get(self.default_model, {"input": 0.001, "output": 0.002})
 
+    @retry(
+        stop=stop_after_attempt(3),
+        wait=wait_exponential(multiplier=1, min=4, max=10),
+        retry=retry_if_exception_type((httpx.TimeoutException, httpx.ConnectError))
+    )
     @monitor_performance("openai_generate")
     async def generate(self, request: LLMRequest, model: Optional[str] = None) -> LLMResponse:
```

**Tests:**
- `tests/core/test_llm_provider_retry.py` - Assert retry behavior

---

### Ticket 2.5: Fix HTTPS Redirect for Development

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** HTTPS redirect middleware always active, breaks local dev

**Solution:** Only enable in production

**Code Changes:**
```diff
# src/api/main_secure.py
@@ -106,7 +106,8 @@ app.include_router(extended_router)
 app.include_router(extended_router)
 
 # Security middleware
-if os.getenv("DELPHI_PRODUCTION") == "true":
+if os.getenv("DELPHI_PRODUCTION", "false").lower() == "true":
     app.add_middleware(HTTPSRedirectMiddleware)
```

**Tests:**
- `tests/api/test_https_redirect.py` - Assert only in production

---

### Ticket 2.6: Fix Nitter Health Check Endpoint

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** `/api/v1/status` endpoint doesn't exist

**Solution:** Use root path `/` for health check

**Code Changes:**
```diff
# src/ingestion/nitter_client.py
@@ -133,7 +133,7 @@ class NitterInstanceManager:
             async with httpx.AsyncClient(timeout=5.0) as client:
                 response = await client.get(
-                    f"{instance.url}/api/v1/status",
+                    f"{instance.url}/",
                     headers=instance.get_headers()
                 )
```

**Tests:**
- `tests/ingestion/test_nitter_health_check.py`

---

### Ticket 2.7: Add Input Validation to Reworder

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** No validation on input content

**Solution:** Add length and content validation

**Code Changes:**
```diff
# src/synthesis/reworder.py
@@ -109,6 +109,11 @@ class AdvancedReworder:
     @monitor_performance("content_reword")
     async def reword_content(self, request: RewordingRequest) -> RewordedContent:
+        if not request.original_content or not request.original_content.strip():
+            raise ProcessingError("Content cannot be empty")
+        if len(request.original_content) > 10000:
+            raise ProcessingError("Content exceeds maximum length of 10000 characters")
+        
         start_time = datetime.utcnow()
```

**Tests:**
- `tests/synthesis/test_reworder_validation.py`

---

### Ticket 2.8: Add Request ID Tracing

**Priority:** P1  
**Complexity:** Medium  
**Risk:** Low  
**Estimated Effort:** 2 hours

**Problem:** No request ID for tracing across logs

**Solution:** Add middleware to generate and log request ID

**Code Changes:**
```python
# src/api/main_secure.py
import uuid

@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    
    logger.info("Request processed",
               request_id=request_id,
               method=request.method,
               path=request.url.path)
    
    return response
```

**Tests:**
- `tests/api/test_request_id.py`

---

### Ticket 2.9: Add Request Size Limit

**Priority:** P1  
**Complexity:** Low  
**Risk:** Low  
**Estimated Effort:** 1 hour

**Problem:** No max body size limit (DoS risk)

**Solution:** Add middleware to check request size

**Code Changes:**
```python
# src/api/main_secure.py
MAX_BODY_SIZE = 10 * 1024 * 1024  # 10MB

@app.middleware("http")
async def check_request_size(request: Request, call_next):
    if request.headers.get("content-length"):
        content_length = int(request.headers["content-length"])
        if content_length > MAX_BODY_SIZE:
            return JSONResponse(
                status_code=413,
                content={"detail": "Request body too large"}
            )
    return await call_next(request)
```

**Tests:**
- `tests/api/test_request_size_limit.py`

**Environment:**
```bash
DELPHI_MAX_BODY_SIZE_MB=10
```

---

## Epic 3: Medium Priority Improvements (P2)

**Goal:** Improve code quality, add missing features  
**Estimated Effort:** 24 hours  
**Risk:** Low  
**Rollout:** Staged over 2-4 weeks

### Ticket 3.1: Add Event Schema Validation

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 2 hours

**Problem:** No validation of event types before construction

**Solution:** Validate event type in `Event.from_dict`

**Code Changes:** `src/core/event_bus.py`

**Tests:** `tests/core/test_event_validation.py`

---

### Ticket 3.2: Add Event Persistence

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 4 hours

**Problem:** Events lost on restart

**Solution:** Optional event persistence to SQLite

**Code Changes:** `src/core/event_bus.py`

**Environment:**
```bash
DELPHI_PERSIST_EVENTS=false
```

**Tests:** `tests/core/test_event_persistence.py`

---

### Ticket 3.3: Add Circuit Breaker to LLM Router

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 4 hours

**Problem:** No circuit breaker for repeated provider failures

**Solution:** Implement circuit breaker pattern

**Code Changes:** `src/core/llm_provider.py`

**Tests:** `tests/core/test_circuit_breaker.py`

---

### Ticket 3.4: Add Timeout Configuration to Bluesky Client

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 1 hour

**Code Changes:** `src/ingestion/bluesky_client.py`

**Environment:**
```bash
DELPHI_BLUESKY_TIMEOUT_MS=30000
```

**Tests:** `tests/ingestion/test_bluesky_timeout.py`

---

### Ticket 3.5: Add Event Handler Timeout Configuration

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 1 hour

**Code Changes:** `src/core/event_bus.py`

**Environment:**
```bash
DELPHI_EVENT_HANDLER_TIMEOUT=30
```

**Tests:** `tests/core/test_event_timeout.py`

---

### Ticket 3.6: Implement Streaming for Anthropic/Gemini

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 4 hours

**Problem:** `NotImplementedError` for streaming

**Solution:** Implement streaming using provider APIs

**Code Changes:** 
- `src/core/llm_provider.py` - AnthropicProvider.generate_stream
- `src/core/llm_provider.py` - GeminiProvider.generate_stream

**Tests:** 
- `tests/core/test_anthropic_stream.py`
- `tests/core/test_gemini_stream.py`

---

### Ticket 3.7: Add Config Validation for Production

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 2 hours

**Problem:** No validation of required production config

**Solution:** Add model validator

**Code Changes:** `src/core/config.py`

**Tests:** `tests/core/test_production_requirements.py`

---

### Ticket 3.8: Fix Event History Memory Leak

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 2 hours

**Problem:** List-based history could grow unbounded

**Solution:** Use `collections.deque` with maxlen

**Code Changes:** `src/core/event_bus.py`

**Tests:** `tests/core/test_event_history_memory.py`

---

### Ticket 3.9: Add Rate Limiting to Bluesky Client

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 2 hours

**Problem:** No rate limit handling

**Solution:** Add rate limit tracking

**Code Changes:** `src/ingestion/bluesky_client.py`

**Tests:** `tests/ingestion/test_bluesky_rate_limit.py`

---

### Ticket 3.10: Fix Import Order

**Priority:** P2  
**Complexity:** Low  
**Estimated Effort:** 2 hours

**Problem:** Inconsistent import ordering

**Solution:** Reorder imports following PEP 8

**Code Changes:** Multiple files

**Tests:** N/A (code quality)

---

## Epic 4: Low Priority Improvements (P3)

**Goal:** Code quality, documentation, nice-to-have features  
**Estimated Effort:** 16 hours  
**Risk:** Very Low  
**Rollout:** As time permits over 1-2 months

### Ticket 4.1: Implement Streaming for Anthropic

**Priority:** P3  
**Complexity:** Medium  
**Estimated Effort:** 2 hours

---

### Ticket 4.2: Implement Streaming for Gemini

**Priority:** P3  
**Complexity:** Medium  
**Estimated Effort:** 2 hours

---

### Ticket 4.3: Remove Dead Code (Ollama list_models/pull_model)

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

---

### Ticket 4.4: Remove Elasticsearch/Neo4j Config

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

**Problem:** Configured but never used

**Solution:** Remove or implement

---

### Ticket 4.5: Fix Hardcoded Reading Speed

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

---

### Ticket 4.6: Fix Redis Cache Key Collision

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

---

### Ticket 4.7: Move Imports to Module Top

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 2 hours

---

### Ticket 4.8: Add Token Counting for Gemini

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

---

### Ticket 4.9: Fix Import Order in All Files

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 3 hours

---

### Ticket 4.10: Add Anthropic Version Configuration

**Priority:** P3  
**Complexity:** Low  
**Estimated Effort:** 1 hour

**Environment:**
```bash
DELPHI_ANTHROPIC_VERSION=2023-06-01
```

---

## Epic 5: Testing & Documentation (Ongoing)

**Goal:** Achieve 80% test coverage, comprehensive documentation  
**Estimated Effort:** 40 hours  
**Risk:** Low  
**Rollout:** Continuous

### Ticket 5.1: Add Unit Tests for Core Modules

**Priority:** P1  
**Complexity:** High  
**Estimated Effort:** 16 hours

**Tests to Add:**
- `tests/core/test_llm_provider_timeout.py`
- `tests/core/test_llm_provider_retry.py`
- `tests/core/test_jwt_security.py`
- `tests/core/test_token_expiration.py`
- `tests/core/test_config_security.py`
- `tests/core/test_config_validation.py`
- `tests/core/test_anonymization.py`
- `tests/core/test_event_validation.py`
- `tests/core/test_event_persistence.py`
- `tests/core/test_circuit_breaker.py`

---

### Ticket 5.2: Add Integration Tests

**Priority:** P1  
**Complexity:** High  
**Estimated Effort:** 12 hours

**Tests to Add:**
- `tests/ingestion/test_nitter_rss.py`
- `tests/ingestion/test_bluesky_timeout.py`
- `tests/api/test_https_redirect.py`
- `tests/api/test_request_id.py`
- `tests/api/test_auth_flow.py`
- `tests/synthesis/test_reworder_validation.py`

---

### Ticket 5.3: Create SDK Documentation

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 8 hours

**Files to Create:**
- `docs/sdk/openai-llms.txt`
- `docs/sdk/anthropic-llms.txt`
- `docs/sdk/ollama-llms.txt`
- `docs/sdk/gemini-llms.txt`
- `docs/sdk/bluesky-llms.txt`

---

### Ticket 5.4: Update Documentation

**Priority:** P2  
**Complexity:** Medium  
**Estimated Effort:** 4 hours

**Files to Update:**
- `DEPLOYMENT.md` - Add JWT secret, Neo4j password generation
- `SECURITY.md` - Add credential management
- `README.md` - Add retry/timeout configuration
- `ARCHITECTURE.md` - Update with new patterns
- `docs/api-reference.md` - Complete API docs

---

### Ticket 5.5: Update Environment Example

**Priority:** P1  
**Complexity:** Low  
**Estimated Effort:** 1 hour

**File:** `.env.example`

**Variables to Add:**
```bash
# LLM Timeouts
DELPHI_OPENAI_TIMEOUT_MS=60000
DELPHI_OLLAMA_TIMEOUT_MS=120000
DELPHI_ANTHROPIC_TIMEOUT_MS=60000
DELPHI_GEMINI_TIMEOUT_MS=60000
DELPHI_BLUESKY_TIMEOUT_MS=30000

# LLM Versions
DELPHI_ANTHROPIC_VERSION=2023-06-01

# Security
DELPHI_JWT_SECRET=
DELPHI_ANONYMIZATION_SALT=
DELPHI_ALLOWED_ORIGINS=http://localhost:3000,http://localhost:8000

# Event System
DELPHI_PERSIST_EVENTS=false
DELPHI_EVENT_HANDLER_TIMEOUT=30

# Database
NEO4J_PASSWORD=

# API
DELPHI_MAX_BODY_SIZE_MB=10
DELPHI_PRODUCTION=false
```

---

## CI/CD Changes

### GitHub Actions Workflow Updates

```yaml
# .github/workflows/ci.yml
name: CI

on: [push, pull_request]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python-version: [3.10, 3.11]
    
    steps:
    - uses: actions/checkout@v3
    
    - name: Set up Python
      uses: actions/setup-python@v4
      with:
        python-version: ${{ matrix.python-version }}
    
    - name: Install dependencies
      run: |
        pip install -r requirements.txt
        pip install pytest pytest-cov pytest-asyncio
    
    - name: Lint with flake8
      run: |
        flake8 src/ tests/
    
    - name: Type check with mypy
      run: |
        mypy src/
    
    - name: Test with pytest
      run: |
        pytest tests/ -v --cov=src --cov-report=xml --cov-report=html
    
    - name: Upload coverage
      uses: codecov/codecov-action@v3
      with:
        file: ./coverage.xml
```

### Pre-commit Hooks

```yaml
# .pre-commit-config.yaml
repos:
- repo: https://github.com/pre-commit/pre-commit-hooks
  rev: v4.4.0
  hooks:
  - id: trailing-whitespace
  - id: end-of-file-fixer
  - id: check-yaml
  - id: check-added-large-files

- repo: https://github.com/psf/black
  rev: 23.11.0
  hooks:
  - id: black

- repo: https://github.com/pycqa/flake8
  rev: 6.1.0
  hooks:
  - id: flake8

- repo: https://github.com/pre-commit/mirrors-mypy
  rev: v1.7.0
  hooks:
  - id: mypy
    additional_dependencies: [pydantic, types-requests]
```

---

## Test Coverage Goals

| Module | Current | Target | Priority |
|--------|---------|--------|----------|
| Core (config, security, logging) | 65% | 90% | P1 |
| LLM Provider | 60% | 85% | P1 |
| Ingestion (Nitter, Bluesky) | 55% | 80% | P1 |
| Processing (NLP, analytics) | 60% | 80% | P2 |
| Storage (SQLite, Redis, Vector) | 65% | 85% | P1 |
| API Endpoints | 50% | 80% | P1 |
| Scheduler | 40% | 75% | P2 |
| Integrations | 30% | 70% | P3 |
| **Overall** | **55%** | **80%** | **P1** |

---

## Rollout Strategy

### Phase 1: Critical Security (Week 1)
- Deploy all P0 tickets
- Run security audit
- Monitor for issues

### Phase 2: High Priority (Weeks 2-3)
- Deploy P1 tickets in batches
- Add comprehensive tests
- Update documentation

### Phase 3: Medium Priority (Weeks 4-6)
- Deploy P2 tickets
- Add integration tests
- Performance testing

### Phase 4: Low Priority (Weeks 7-8)
- Deploy P3 tickets
- Code quality improvements
- Final documentation pass

### Phase 5: Production Hardening (Ongoing)
- Monitor production metrics
- Add observability
- Continuous improvement

---

## Migration & Rollback Plan

### Migration Steps

1. **Before Deployment:**
   ```bash
   # Generate required secrets
   openssl rand -hex 32 > .jwt_secret
   openssl rand -hex 16 > .anonymization_salt
   
   # Set environment variables
   export DELPHI_JWT_SECRET=$(cat .jwt_secret)
   export DELPHI_ANONYMIZATION_SALT=$(cat .anonymization_salt)
   export NEO4J_PASSWORD=<secure-password>
   ```

2. **Database Migrations:**
   ```bash
   # Run Alembic migrations
   alembic upgrade head
   ```

3. **Deploy in Stages:**
   - Stage 1: Deploy to staging environment
   - Stage 2: Run integration tests
   - Stage 3: Deploy to production (canary)
   - Stage 4: Full rollout

### Rollback Plan

1. **Immediate Rollback (Critical Issues):**
   ```bash
   # Revert to previous commit
   git revert HEAD
   git push
   
   # Redeploy previous version
   ./scripts/deploy.sh --rollback
   ```

2. **Feature Flags (Non-Critical):**
   - Disable problematic features via environment variables
   - Gradual re-enablement after fixes

3. **Data Rollback:**
   - Restore from backup if data corruption
   - Use database migration rollback: `alembic downgrade -1`

---

## Success Metrics

### Security
- [ ] 0 critical security vulnerabilities
- [ ] All secrets rotated
- [ ] JWT validation working correctly
- [ ] No plaintext credentials in code

### Stability
- [ ] 99.9% uptime
- [ ] <1% error rate
- [ ] All retries succeed within 3 attempts
- [ ] Circuit breakers functioning

### Quality
- [ ] 80%+ test coverage
- [ ] All type checks pass
- [ ] No linting errors
- [ ] Documentation complete

### Performance
- [ ] P95 latency < 500ms
- [ ] P99 latency < 1s
- [ ] No memory leaks
- [ ] Efficient resource usage

---

## Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Breaking changes in production | Low | High | Staged rollout, feature flags |
| Test coverage gaps | Medium | Medium | Comprehensive test plan |
| Performance regression | Low | Medium | Load testing before deployment |
| Security vulnerability | Low | High | Security audit, penetration testing |
| Data loss | Very Low | Critical | Backups, migration testing |

---

## Appendix: Quick Reference

### Environment Variables Checklist

```bash
# Required for Production
export DELPHI_JWT_SECRET=<32-char-hex>
export DELPHI_ANONYMIZATION_SALT=<16-char-hex>
export NEO4J_PASSWORD=<secure-password>
export DELPHI_PRODUCTION=true

# Recommended
export DELPHI_OPENAI_TIMEOUT_MS=60000
export DELPHI_OLLAMA_TIMEOUT_MS=120000
export DELPHI_ANTHROPIC_VERSION=2023-06-01
export DELPHI_MAX_BODY_SIZE_MB=10
export DELPHI_ALLOWED_ORIGINS=https://yourdomain.com

# Optional
export DELPHI_PERSIST_EVENTS=false
export DELPHI_EVENT_HANDLER_TIMEOUT=30
export DELPHI_BLUESKY_TIMEOUT_MS=30000
```

### Test Commands

```bash
# Run all tests
pytest tests/ -v

# Run with coverage
pytest tests/ -v --cov=src --cov-report=html

# Run specific test file
pytest tests/core/test_jwt_security.py -v

# Run specific test function
pytest tests/core/test_jwt_security.py::test_weak_jwt_secret_rejected -v
```

### Deployment Commands

```bash
# Deploy to staging
./scripts/deploy.sh --environment staging

# Deploy to production
./scripts/deploy.sh --environment production

# Rollback
./scripts/deploy.sh --rollback
```

---

**Document Status:** Ready for Implementation  
**Last Updated:** March 3, 2026  
**Next Review:** After P0 deployment complete
