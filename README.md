# CRDT Agents API

Python/FastAPI backend for the CRDT Agents platform - AI-powered business data analysis.

## Overview

This API provides:
- Integration marketplace (connect Stripe, PostgreSQL, etc.)
- AI-powered analysis agents
- Findings storage and querying
- User/organization management via Clerk

## Quick Start

### 1. Install Dependencies

```bash
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows
pip install -r requirements.txt
```

### 2. Set Up Environment

```bash
cp .env.example .env
# Edit .env with your credentials
```

Required environment variables:
- `SUPABASE_URL` - Your Supabase project URL
- `SUPABASE_KEY` - Supabase anon key
- `SUPABASE_SERVICE_KEY` - Supabase service role key
- `CLERK_SECRET_KEY` - Clerk backend API key
- `CLERK_WEBHOOK_SECRET` - Clerk webhook signing secret
- `ENCRYPTION_KEY` - Fernet key for credential encryption

### 3. Set Up Database

Run the schema in your Supabase SQL Editor:
```bash
cat supabase/schema.sql
```

### 4. Run the Server

```bash
uvicorn src.api.main:app --reload --port 8000
```

API will be available at `http://localhost:8000`

## API Documentation

- Swagger UI: http://localhost:8000/api/docs
- ReDoc: http://localhost:8000/api/redoc
- OpenAPI JSON: http://localhost:8000/api/openapi.json

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                   crdt-agents-api (FastAPI)                     │
│  ┌──────────┐ ┌──────────────┐ ┌──────────┐ ┌────────────────┐ │
│  │  Clerk   │ │    Agent     │ │ Findings │ │   Credential   │ │
│  │  JWT     │ │    Service   │ │   Sync   │ │    Service     │ │
│  └──────────┘ └──────────────┘ └──────────┘ └────────────────┘ │
│  ┌────────────────────────────────────────────────────────────┐ │
│  │  CRDT Core | StripeAgent | PostgresAgent | Claude LLM     │ │
│  └────────────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                    ┌─────────────────┐
                    │    Supabase     │
                    │   PostgreSQL    │
                    └─────────────────┘
```

## Project Structure

```
src/
├── api/           # FastAPI app and routes
├── core/          # Config, security, exceptions
├── db/            # Supabase client and models
├── services/      # Business logic
├── crdt/          # CRDT state implementations
├── agents/        # Analysis agents
└── llm/           # Claude AI integration
```

## Development

```bash
# Run tests
pytest tests/ -v

# Type checking
mypy src/

# Lint
ruff check src/

# Format
ruff format src/
```

## Related

- [crdt-agents-app](../crdt-agents-app) - Next.js frontend

## License

MIT
