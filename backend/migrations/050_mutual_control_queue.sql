-- 互为对照（E13 <-> E14）改造单的串行排队、对照重查与签字快照。
-- 两张交叉引用同一对窗格的改造单可以同时登记，但同一时刻只允许一张单
-- 持有“对照占用”；先签完的一张释放轮转，下一张轮到时重查对照窗是否已改造。

CREATE TABLE control_queue_pairs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    building_code text NOT NULL REFERENCES buildings(code),
    pair_key text NOT NULL UNIQUE,
    pane_a text NOT NULL,
    pane_b text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (pane_a < pane_b),
    UNIQUE (building_code, pane_a, pane_b),
    FOREIGN KEY (building_code, pane_a) REFERENCES facade_panes (building_code, code),
    FOREIGN KEY (building_code, pane_b) REFERENCES facade_panes (building_code, code)
);

CREATE TABLE control_queue_items (
    order_code text PRIMARY KEY REFERENCES retrofit_orders(code) ON DELETE CASCADE,
    pair_id bigint NOT NULL REFERENCES control_queue_pairs(id) ON DELETE CASCADE,
    position integer NOT NULL CHECK (position >= 1),
    queue_state text NOT NULL CHECK (queue_state IN ('waiting', 'active', 'completed')),
    reason_code text NOT NULL,
    reason text NOT NULL,
    peer_order_code text NOT NULL REFERENCES retrofit_orders(code),
    control_pane text NOT NULL,
    activated_at timestamptz,
    completed_at timestamptz,
    last_rechecked_at timestamptz,
    control_retrofitted boolean NOT NULL DEFAULT false,
    control_retrofit_order text REFERENCES retrofit_orders(code),
    control_installed_on date,
    recheck_detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (pair_id, position)
);

CREATE TABLE control_queue_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pair_id bigint NOT NULL REFERENCES control_queue_pairs(id) ON DELETE CASCADE,
    order_code text REFERENCES retrofit_orders(code) ON DELETE SET NULL,
    event text NOT NULL CHECK (event IN (
        'registered',
        'queued',
        'turn_activated',
        'control_rechecked',
        'control_retrofitted',
        'report_signed',
        'queue_advanced',
        'recheck_requested'
    )),
    reason_code text,
    detail jsonb NOT NULL DEFAULT '{}'::jsonb,
    actor text,
    happened_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX control_queue_events_pair_id ON control_queue_events (pair_id, id);
CREATE INDEX control_queue_items_pair_position ON control_queue_items (pair_id, position);
CREATE INDEX control_queue_items_state ON control_queue_items (queue_state);

-- 已签复勘必须冻结签字时使用的对照窗与对照状态；配对日已在 paired_rounds 中，
-- 这里再冗余一份对照快照，保证后续对照窗改造或排队变化都不影响已签报告。
ALTER TABLE followup_reports ADD COLUMN IF NOT EXISTS control_pane text;
ALTER TABLE followup_reports ADD COLUMN IF NOT EXISTS control_snapshot jsonb;
UPDATE followup_reports f
SET control_pane = r.control_pane
FROM retrofit_orders r
WHERE r.code = f.order_code AND f.control_pane IS NULL;
ALTER TABLE followup_reports ALTER COLUMN control_pane SET NOT NULL;
