-- CRDT Agents Platform - Supabase Schema
-- Run this in your Supabase SQL Editor

-- ============================================================================
-- Users (synced from Clerk webhook)
-- ============================================================================

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    clerk_id TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    name TEXT,
    avatar_url TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- Organizations (multi-tenant)
-- ============================================================================

CREATE TABLE IF NOT EXISTS organizations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    owner_id UUID REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- Organization members
-- ============================================================================

CREATE TABLE IF NOT EXISTS organization_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'admin', 'member')),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(organization_id, user_id)
);

-- ============================================================================
-- Integration catalog (marketplace)
-- ============================================================================

CREATE TABLE IF NOT EXISTS integrations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    icon_url TEXT,
    category TEXT NOT NULL,
    auth_type TEXT NOT NULL CHECK (auth_type IN ('oauth', 'api_key', 'connection_string')),
    config_schema JSONB,
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- User's connected integrations
-- ============================================================================

CREATE TABLE IF NOT EXISTS user_integrations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    integration_id UUID REFERENCES integrations(id) ON DELETE CASCADE,
    status TEXT DEFAULT 'pending' CHECK (status IN ('pending', 'connected', 'error', 'disconnected')),
    last_sync_at TIMESTAMPTZ,
    error_message TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(organization_id, integration_id)
);

-- ============================================================================
-- Encrypted credentials
-- ============================================================================

CREATE TABLE IF NOT EXISTS credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_integration_id UUID REFERENCES user_integrations(id) ON DELETE CASCADE UNIQUE,
    encrypted_data TEXT NOT NULL,  -- Hex-encoded encrypted bytes
    key_version INTEGER DEFAULT 1,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- Findings (synced from CRDT store)
-- ============================================================================

CREATE TABLE IF NOT EXISTS findings (
    id UUID PRIMARY KEY,
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    user_integration_id UUID REFERENCES user_integrations(id) ON DELETE SET NULL,
    source TEXT NOT NULL,
    type TEXT NOT NULL CHECK (type IN ('insight', 'anomaly', 'trend', 'alert')),
    content TEXT NOT NULL,
    confidence DECIMAL(3,2) CHECK (confidence >= 0 AND confidence <= 1),
    metadata JSONB DEFAULT '{}',
    is_read BOOLEAN DEFAULT false,
    is_dismissed BOOLEAN DEFAULT false,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- ============================================================================
-- Indicator configs (user thresholds)
-- ============================================================================

CREATE TABLE IF NOT EXISTS indicator_configs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    indicator_type TEXT NOT NULL,
    threshold_value DECIMAL NOT NULL,
    comparison TEXT NOT NULL CHECK (comparison IN ('gt', 'gte', 'lt', 'lte', 'eq')),
    severity TEXT DEFAULT 'warning' CHECK (severity IN ('info', 'warning', 'critical')),
    is_enabled BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE(organization_id, indicator_type)
);

-- ============================================================================
-- Agent run history
-- ============================================================================

CREATE TABLE IF NOT EXISTS agent_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(id) ON DELETE CASCADE,
    user_integration_id UUID REFERENCES user_integrations(id) ON DELETE CASCADE,
    agent_type TEXT NOT NULL,
    status TEXT DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed')),
    findings_count INTEGER DEFAULT 0,
    started_at TIMESTAMPTZ DEFAULT NOW(),
    completed_at TIMESTAMPTZ,
    error_message TEXT
);

-- ============================================================================
-- Indexes
-- ============================================================================

CREATE INDEX IF NOT EXISTS idx_users_clerk_id ON users(clerk_id);
CREATE INDEX IF NOT EXISTS idx_findings_org ON findings(organization_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_findings_type ON findings(organization_id, type);
CREATE INDEX IF NOT EXISTS idx_findings_source ON findings(organization_id, source);
CREATE INDEX IF NOT EXISTS idx_user_integrations_org ON user_integrations(organization_id);
CREATE INDEX IF NOT EXISTS idx_agent_runs_org ON agent_runs(organization_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_agent_runs_status ON agent_runs(user_integration_id, status);

-- ============================================================================
-- Seed integration catalog
-- ============================================================================

INSERT INTO integrations (slug, name, description, category, auth_type, config_schema) VALUES
(
    'stripe',
    'Stripe',
    'Payment processing and revenue analytics. Analyze MRR, churn, payment failures, and customer metrics.',
    'payments',
    'api_key',
    '{"type": "object", "properties": {"api_key": {"type": "string", "title": "Stripe API Key", "description": "Your Stripe secret key (starts with sk_)"}}, "required": ["api_key"]}'
),
(
    'postgres',
    'PostgreSQL',
    'Database structure and data quality analysis. Discover schema issues, NULL rates, and growth trends.',
    'database',
    'connection_string',
    '{"type": "object", "properties": {"connection_string": {"type": "string", "title": "Connection URL", "description": "PostgreSQL connection string (postgresql://user:pass@host:5432/db)"}}, "required": ["connection_string"]}'
)
ON CONFLICT (slug) DO NOTHING;

-- ============================================================================
-- Row-Level Security (RLS)
-- ============================================================================

-- Enable RLS on all tables
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_integrations ENABLE ROW LEVEL SECURITY;
ALTER TABLE credentials ENABLE ROW LEVEL SECURITY;
ALTER TABLE findings ENABLE ROW LEVEL SECURITY;
ALTER TABLE indicator_configs ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_runs ENABLE ROW LEVEL SECURITY;

-- Note: For backend API access, use the service_role key which bypasses RLS.
-- These policies are for direct Supabase client access if needed.

-- Allow service role to bypass RLS (used by backend API)
-- The backend uses SUPABASE_SERVICE_KEY to bypass RLS

-- Public read access to integration catalog
CREATE POLICY "Public can view integrations" ON integrations
    FOR SELECT USING (is_active = true);
