# Bump with each schema change. backend/backup.py lists the required tables for every supported version.
CURRENT_VERSION = 2


def install_phase_two(db):
    db.execute("""CREATE TABLE facts (
        id TEXT NOT NULL, synthetic INTEGER NOT NULL, source TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')),
        version INTEGER NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY (id, synthetic)
    )""")
    db.execute("""CREATE TABLE evaluations (
        job_id TEXT NOT NULL REFERENCES jobs(id), fingerprint TEXT NOT NULL,
        evidence TEXT NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY (job_id, fingerprint)
    )""")
    db.execute("""CREATE TABLE deferred_evaluations (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id),
        fingerprint TEXT NOT NULL, reason TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE usage (
        attempt_id TEXT PRIMARY KEY, feature TEXT NOT NULL, pricing_version TEXT NOT NULL,
        central_day TEXT NOT NULL, central_month TEXT NOT NULL,
        reserved_cents INTEGER NOT NULL CHECK(reserved_cents >= 0),
        actual_cents INTEGER CHECK(actual_cents BETWEEN 0 AND reserved_cents),
        evaluation INTEGER NOT NULL CHECK(evaluation IN (0, 1))
    )""")
    db.execute("CREATE INDEX usage_by_date ON usage(central_month, central_day)")
    db.execute("PRAGMA user_version = 2")
