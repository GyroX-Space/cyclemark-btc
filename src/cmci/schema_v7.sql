-- CMCI schema, migration 7 (D3):
-- independent BTC halving event table, including protocol-scheduled future events.

CREATE TABLE IF NOT EXISTS btc_halving_events (
    halving_number        INTEGER PRIMARY KEY,
    block_height          INTEGER NOT NULL UNIQUE,
    block_time_utc        TEXT,
    event_date_utc        TEXT,
    subsidy_before_btc    REAL NOT NULL,
    subsidy_after_btc     REAL NOT NULL,
    source                TEXT NOT NULL,
    verification_status   TEXT NOT NULL CHECK (verification_status IN (
        'verified', 'estimated', 'protocol_scheduled'
    )),
    known_future_event    INTEGER NOT NULL CHECK (known_future_event IN (0, 1)),
    notes                 TEXT,
    created_at_utc        TEXT NOT NULL
);