CREATE TABLE patrol_rounds (
    code text PRIMARY KEY,
    building_code text NOT NULL REFERENCES buildings(code),
    survey_date date NOT NULL,
    band text NOT NULL CHECK (band IN ('morning','midday','evening')),
    weather text NOT NULL CHECK (weather IN ('bright','overcast','wet')),
    recorded_by text NOT NULL,
    UNIQUE (building_code, survey_date, band),
    UNIQUE (building_code, code)
);

CREATE TABLE pane_observations (
    round_code text NOT NULL,
    pane_code text NOT NULL,
    building_code text NOT NULL,
    search_minutes integer NOT NULL CHECK (search_minutes BETWEEN 1 AND 120),
    coverage_pct integer NOT NULL CHECK (coverage_pct BETWEEN 1 AND 100),
    incidents integer NOT NULL CHECK (incidents BETWEEN 0 AND 50),
    PRIMARY KEY (round_code, pane_code),
    FOREIGN KEY (building_code, round_code) REFERENCES patrol_rounds (building_code, code),
    FOREIGN KEY (building_code, pane_code) REFERENCES facade_panes (building_code, code)
);
