-- Run this once in your Supabase project's SQL editor
-- (Dashboard → SQL Editor → New query)
--
-- If you already created the runs table without the admixture columns,
-- run this migration instead of the full CREATE TABLE below:
--
--   ALTER TABLE runs ADD COLUMN IF NOT EXISTS accelerant_flow_ml_min REAL;
--   ALTER TABLE runs ADD COLUMN IF NOT EXISTS vma_flow_ml_min REAL;

CREATE TABLE IF NOT EXISTS baselines (
    baseline_id  INTEGER PRIMARY KEY,
    setup_name   TEXT    NOT NULL,
    timestamp    TIMESTAMPTZ NOT NULL,
    current_a    REAL    NOT NULL,
    rpm          TEXT,
    notes        TEXT    DEFAULT ''
);

CREATE TABLE IF NOT EXISTS runs (
    run_id                 INTEGER PRIMARY KEY,
    timestamp              TIMESTAMPTZ NOT NULL,
    baseline_id            INTEGER REFERENCES baselines(baseline_id),
    setup_name             TEXT,
    mix_id                 TEXT,
    loaded_current_a       REAL,
    viscosity_index        REAL,
    power_w                REAL,
    temp_c                 REAL,
    humidity_pct           REAL,
    accelerant_flow_ml_min REAL,
    vma_flow_ml_min        REAL,
    notes                  TEXT DEFAULT ''
);

-- Row Level Security: allow public read/write with the anon key
-- (appropriate for a shared lab tool on a private network)
ALTER TABLE baselines ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs      ENABLE ROW LEVEL SECURITY;

CREATE POLICY "public_all" ON baselines FOR ALL USING (true) WITH CHECK (true);
CREATE POLICY "public_all" ON runs      FOR ALL USING (true) WITH CHECK (true);
