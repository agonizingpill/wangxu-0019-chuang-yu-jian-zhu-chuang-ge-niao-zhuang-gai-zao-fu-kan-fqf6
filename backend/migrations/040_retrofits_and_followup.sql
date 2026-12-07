CREATE TABLE retrofit_orders (
    code text PRIMARY KEY,
    building_code text NOT NULL REFERENCES buildings(code),
    target_pane text NOT NULL,
    control_pane text NOT NULL,
    screening_id bigint NOT NULL,
    measure text NOT NULL CHECK (measure IN ('exterior_pattern','external_screen','opaque_panel')),
    purpose text NOT NULL CHECK (length(purpose) BETWEEN 8 AND 300),
    opened_by text NOT NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    installed_on date,
    installation_ref text UNIQUE,
    installed_by text,
    FOREIGN KEY (building_code, target_pane) REFERENCES facade_panes (building_code, code),
    FOREIGN KEY (building_code, control_pane) REFERENCES facade_panes (building_code, code),
    FOREIGN KEY (target_pane, screening_id) REFERENCES pane_screenings (pane_code, id),
    CHECK (target_pane<>control_pane),
    CHECK ((installed_on IS NULL) = (installation_ref IS NULL)),
    CHECK ((installed_on IS NULL) = (installed_by IS NULL))
);

CREATE TABLE followup_reports (
    order_code text PRIMARY KEY REFERENCES retrofit_orders(code),
    observed_effect double precision NOT NULL,
    disposition text NOT NULL CHECK (disposition IN ('close_out','follow_up')),
    paired_rounds jsonb NOT NULL CHECK (jsonb_typeof(paired_rounds) = 'array'),
    metrics jsonb NOT NULL CHECK (jsonb_typeof(metrics) = 'object'),
    signed_by text NOT NULL,
    signed_at timestamptz NOT NULL DEFAULT now()
);
