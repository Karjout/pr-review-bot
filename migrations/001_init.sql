CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TYPE review_status AS ENUM ('pending', 'running', 'completed', 'failed');
CREATE TYPE finding_severity AS ENUM ('info', 'warning', 'error', 'security');

CREATE TABLE repos (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    full_name TEXT UNIQUE NOT NULL,
    config_json JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE reviews (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    repo_id UUID NOT NULL REFERENCES repos(id),
    pr_number INTEGER NOT NULL,
    commit_sha TEXT NOT NULL,
    status review_status NOT NULL DEFAULT 'pending',
    error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    UNIQUE (repo_id, pr_number, commit_sha)
);

CREATE TABLE findings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    review_id UUID NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    file_path TEXT NOT NULL,
    line INTEGER,
    severity finding_severity NOT NULL,
    category TEXT NOT NULL,
    message TEXT NOT NULL,
    resolved BOOLEAN NOT NULL DEFAULT false
);

CREATE TABLE usage (
    review_id UUID PRIMARY KEY REFERENCES reviews(id) ON DELETE CASCADE,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    cost_estimate NUMERIC(10, 4) NOT NULL DEFAULT 0
);

CREATE INDEX idx_reviews_repo_pr ON reviews (repo_id, pr_number);
CREATE INDEX idx_findings_review ON findings (review_id);
