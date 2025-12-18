# CLAUDE.md - crdt-agents-api

## Project Overview

Python/FastAPI backend for the CRDT Agents platform. Provides REST API for:
- Managing data source integrations (Stripe, PostgreSQL)
- Running AI-powered analysis agents
- Storing and querying findings
- User/organization management via Clerk

**Related Repository**: `crdt-agents-app` (Next.js frontend)

## Tech Stack

| Component | Technology | Purpose |
|-----------|------------|---------|
| Framework | FastAPI 0.100+ | Async REST API |
| Database | Supabase (PostgreSQL) | Persistent storage, RLS |
| Auth | Clerk JWT | Token verification |
| CRDT | Custom Python | Agent coordination |
| LLM | Anthropic Claude | AI-powered analysis |
| Encryption | Fernet (cryptography) | Credential storage |

## Skills Required

| Skill | Level | Purpose |
|-------|-------|---------|
| Python async/await | Expert | FastAPI, asyncio, agent execution |
| FastAPI | Strong | REST API design, dependency injection |
| PostgreSQL | Strong | Supabase queries, raw SQL |
| JWT/Auth | Intermediate | Clerk token verification |
| Cryptography | Basic | Fernet encryption for credentials |
| CRDT Theory | Intermediate | Understand merge semantics |

## Project Structure

```
src/
├── api/
│   ├── main.py              # FastAPI app entry point
│   ├── dependencies.py      # Dependency injection
│   └── routes/
│       ├── auth.py          # /api/auth/* endpoints
│       ├── integrations.py  # /api/integrations/* endpoints
│       ├── findings.py      # /api/findings/* endpoints
│       ├── agents.py        # /api/agents/* endpoints
│       ├── indicators.py    # /api/indicators/* endpoints
│       └── webhooks.py      # /api/webhooks/* (Clerk)
├── core/
│   ├── config.py            # Environment settings
│   ├── security.py          # JWT verification, encryption
│   └── exceptions.py        # Custom HTTP exceptions
├── db/
│   ├── supabase.py          # Supabase client
│   ├── models.py            # Pydantic models
│   └── repositories/        # Data access layer
├── services/
│   ├── credential_service.py
│   ├── agent_service.py
│   └── sync_service.py
├── crdt/                    # Core CRDT implementations
│   ├── state.py             # G-Set, G-Counter, LWW, FWW
│   └── store.py             # Redis + InMemory stores
├── agents/                  # Analysis agents
│   ├── base.py              # BaseAgent abstract class
│   ├── stripe_agent.py      # Stripe revenue analysis
│   └── postgres_agent.py    # PostgreSQL analysis
└── llm/
    └── claude.py            # Claude AI integration
```

## Key Files

| File | Purpose |
|------|---------|
| src/api/main.py | FastAPI app, CORS, route registration |
| src/core/config.py | Settings from environment |
| src/core/security.py | Clerk JWT verification, Fernet encryption |
| src/db/models.py | Pydantic models for all entities |
| src/crdt/state.py | G-Set, G-Counter, LWW, FWW implementations |
| src/agents/base.py | BaseAgent abstract class |

## Environment Variables

```bash
# Supabase
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_KEY=eyJ...
SUPABASE_SERVICE_KEY=eyJ...

# Clerk
CLERK_SECRET_KEY=sk_test_...
CLERK_WEBHOOK_SECRET=whsec_...

# Encryption
ENCRYPTION_KEY=your-32-byte-fernet-key

# LLM
ANTHROPIC_API_KEY=sk-ant-...

# Redis (optional)
REDIS_URL=redis://localhost:6379
```

## API Endpoints

### Authentication
All routes except `/api/webhooks/*` require Clerk JWT:
```
Authorization: Bearer <clerk_session_token>
```

### Routes

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/webhooks/clerk | Clerk user sync webhook |
| GET | /api/auth/me | Get current user + orgs |
| GET | /api/integrations | List marketplace |
| GET | /api/me/integrations | User's connected integrations |
| POST | /api/me/integrations/{slug}/connect | Connect integration |
| DELETE | /api/me/integrations/{slug} | Disconnect |
| GET | /api/findings | List findings (paginated) |
| PATCH | /api/findings/{id} | Mark read/dismissed |
| GET | /api/agents/status | Agent statuses |
| POST | /api/agents/{type}/run | Trigger agent run |
| GET | /api/indicators | List indicator configs |
| PUT | /api/indicators/{type} | Update threshold |

## Commands

```bash
# Development
uvicorn src.api.main:app --reload --port 8000

# Run tests
pytest tests/ -v

# Type checking
mypy src/

# Lint
ruff check src/

# Format
ruff format src/
```

## CRDT Invariants

These must ALWAYS hold after any merge:

```python
# 1. Findings never decrease (G-Set)
assert len(merged.findings) >= len(original.findings)

# 2. Progress never decreases (G-Counter)
assert merged.get_progress(source) >= original.get_progress(source)

# 3. First claim wins (FWW-Map)
# If task claimed at t1 by agent1, claim at t2 > t1 by agent2 fails

# 4. Merge is idempotent
state.merge(state) == state
```

## Code Standards

- Type hints required on all functions
- Pydantic models for request/response
- Repository pattern for database access
- Never log or store plaintext credentials
- Async/await everywhere
- Use `logging` module, never `print()`

## Interaction with Frontend

The frontend (`crdt-agents-app`) handles:
1. User authentication via Clerk SDK
2. Getting session token from Clerk
3. Sending token in `Authorization: Bearer` header
4. Rendering UI based on API responses

The backend:
1. Verifies Clerk JWT on each request
2. Extracts user ID from token claims
3. Queries data scoped to user's organization
4. Returns JSON responses

## Database Schema

See `supabase/schema.sql` for full schema. Key tables:
- `users` - Synced from Clerk webhooks
- `organizations` - Multi-tenant isolation
- `integrations` - Marketplace catalog
- `user_integrations` - Connected integrations
- `credentials` - Encrypted API keys
- `findings` - Analysis results
- `indicator_configs` - User thresholds

## Security Considerations

- Credentials encrypted with Fernet before storage
- Row-level security enforced in Supabase
- Clerk JWT verified on every request
- CORS restricted to frontend origin
- Rate limiting on agent runs
