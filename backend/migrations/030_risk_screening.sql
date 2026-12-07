CREATE TABLE reference_surveys (
    code text PRIMARY KEY,
    glazing text NOT NULL CHECK (glazing IN ('mirror','clear','tinted')),
    reflectance double precision NOT NULL CHECK (reflectance BETWEEN 0 AND 1),
    greenery_distance_m double precision NOT NULL CHECK (greenery_distance_m BETWEEN 0 AND 300),
    exposure_minutes integer NOT NULL CHECK (exposure_minutes BETWEEN 60 AND 3600),
    incidents integer NOT NULL CHECK (incidents BETWEEN 0 AND 500)
);

CREATE TABLE pane_screenings (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    pane_code text NOT NULL REFERENCES facade_panes(code),
    exposure_minutes integer NOT NULL CHECK (exposure_minutes BETWEEN 60 AND 3600),
    predicted_incidents double precision NOT NULL CHECK (predicted_incidents >= 0),
    training_digest text NOT NULL CHECK (length(training_digest) = 64),
    training_count integer NOT NULL CHECK (training_count >= 48),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (pane_code, id)
);
