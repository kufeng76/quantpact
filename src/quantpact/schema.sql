CREATE TABLE evidence (
    day TEXT, pool_id TEXT, pool_version TEXT NOT NULL, revision TEXT,
    members TEXT NOT NULL, expected_symbols TEXT NOT NULL, PRIMARY KEY(day, pool_id)
);
CREATE TABLE market_batch (
    day TEXT, pool_id TEXT, state TEXT NOT NULL, expected_rows INTEGER NOT NULL,
    reason TEXT, PRIMARY KEY(day, pool_id)
);
CREATE TABLE trend_batch (
    day TEXT, pool_id TEXT, state TEXT NOT NULL, expected_rows INTEGER NOT NULL,
    reason TEXT, PRIMARY KEY(day, pool_id)
);
CREATE TABLE market_flags (
    day TEXT, pool_id TEXT, symbol TEXT, direction TEXT NOT NULL CHECK(direction IN ('UP','DOWN','FLAT')),
    PRIMARY KEY(day, pool_id, symbol)
);
CREATE TABLE trend_flags (
    day TEXT, pool_id TEXT, symbol TEXT, eligible INTEGER NOT NULL CHECK(eligible IN (0,1)),
    above INTEGER NOT NULL CHECK(above IN (0,1) AND above <= eligible),
    PRIMARY KEY(day, pool_id, symbol)
);
