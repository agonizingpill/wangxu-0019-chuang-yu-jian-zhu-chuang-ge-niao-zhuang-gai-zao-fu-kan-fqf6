CREATE TABLE buildings (
    code text PRIMARY KEY CHECK (code ~ '^[A-Z0-9-]{3,32}$'),
    name text NOT NULL CHECK (length(name) BETWEEN 3 AND 96),
    timezone text NOT NULL
);

CREATE TABLE facade_panes (
    code text PRIMARY KEY CHECK (code ~ '^[A-Z0-9-]{3,32}$'),
    building_code text NOT NULL REFERENCES buildings(code),
    facade text NOT NULL CHECK (facade IN ('north','east','south','west')),
    glazing text NOT NULL CHECK (glazing IN ('mirror','clear','tinted')),
    area_m2 double precision NOT NULL CHECK (area_m2 BETWEEN .25 AND 50),
    reflectance double precision NOT NULL CHECK (reflectance BETWEEN 0 AND 1),
    greenery_distance_m double precision NOT NULL CHECK (greenery_distance_m BETWEEN 0 AND 300),
    UNIQUE (building_code, code)
);
