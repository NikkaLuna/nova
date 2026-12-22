# Bump with each schema change. backend/backup.py lists the required tables for every supported version.
CURRENT_VERSION = 13


def install_outlook_discovery(db):
    db.execute("""CREATE TABLE outlook_processed (
        mailbox TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('message', 'listing')),
        identifier TEXT NOT NULL, PRIMARY KEY (mailbox, kind, identifier)
    )""")
    db.execute("PRAGMA user_version = 13")


def recover_discovery_origins(db):
    """Recover legacy intake only when a whole, independently counted run reconciles."""
    runs = db.execute("""SELECT r.id, r.started_at, r.finished_at, r.added FROM discovery_runs r
        WHERE r.added > 0 AND r.status IN ('complete', 'partial') AND r.finished_at IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM discovery_runs other
              WHERE other.id != r.id AND other.finished_at IS NOT NULL
                AND substr(other.started_at, 1, 19) <= substr(r.finished_at, 1, 19)
                AND substr(other.finished_at, 1, 19) >= substr(r.started_at, 1, 19))""").fetchall()
    for run_id, started_at, finished_at, added in runs:
        # Legacy insert timestamps and run clocks are in UTC. Insert timestamps have second precision.
        # Include aliases because consolidation preserves the original physical rows.
        rows = db.execute("""SELECT j.id, EXISTS (
                SELECT 1 FROM discovery_sources s WHERE s.run_id = ? AND s.availability = 'verified'
                AND s.job_id = COALESCE(j.merged_into, j.id)
                AND json_extract(j.snapshot, '$.url') IN
                    (s.url, s.employer_url, json_extract(s.snapshot, '$.url'))) AS linked
            FROM jobs j WHERE j.synthetic = 0
              AND substr(j.first_seen, 1, 19) BETWEEN substr(?, 1, 19) AND substr(?, 1, 19)""",
                          (run_id, started_at, finished_at)).fetchall()
        if len(rows) == added and all(linked for _, linked in rows):
            db.executemany("""UPDATE jobs SET discovered = 1 WHERE id = ? AND discovered = 0
                AND NOT EXISTS (SELECT 1 FROM decisions WHERE job_id = jobs.id AND action = 'updated'
                                AND note = 'Added manually from expired discovery.')""",
                           [(job_id,) for job_id, _ in rows])
    db.execute("PRAGMA user_version = 12")


def install_interview_workspaces(db):
    db.execute("""CREATE TABLE interview_workspaces (
        job_id TEXT PRIMARY KEY REFERENCES jobs(id),
        sections TEXT NOT NULL DEFAULT '{}', progress TEXT NOT NULL DEFAULT '{}',
        attempts TEXT NOT NULL DEFAULT '[]', notes TEXT NOT NULL DEFAULT ''
    )""")
    db.execute("PRAGMA user_version = 11")


def install_discovery_summary(db):
    db.execute("ALTER TABLE discovery_runs ADD COLUMN summary TEXT")
    db.execute("PRAGMA user_version = 10")


def remove_sample_jobs(db):
    # Keep any unexpected records with user artifacts, or supporting a genuine consolidated job.
    ids = [row[0] for row in db.execute("""SELECT j.id FROM jobs j WHERE j.synthetic = 1
        AND j.merged_into IS NULL
        AND NOT EXISTS (SELECT 1 FROM jobs alias WHERE alias.merged_into = j.id)
        AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.job_id = j.id)
        AND NOT EXISTS (SELECT 1 FROM applications a WHERE a.job_id = j.id)""")]
    params = [(job_id,) for job_id in ids]
    for table in ("decisions", "evaluations", "deferred_evaluations"):
        db.executemany(f"DELETE FROM {table} WHERE job_id = ?", params)
    db.executemany("UPDATE discovery_sources SET job_id = NULL WHERE job_id = ?", params)
    db.executemany("DELETE FROM jobs WHERE id = ? AND synthetic = 1", params)
    return len(ids)


def install_job_consolidation(db):
    db.execute("ALTER TABLE jobs ADD COLUMN merged_into TEXT REFERENCES jobs(id)")
    db.execute("CREATE INDEX jobs_merged_into ON jobs(merged_into)")
    db.execute("PRAGMA user_version = 8")


def install_discovery_lifecycle(db):
    # Old source links do not prove how a job first entered Nova. Leave those jobs protected.
    db.execute("ALTER TABLE jobs ADD COLUMN discovered INTEGER NOT NULL DEFAULT 0")
    db.execute("ALTER TABLE jobs ADD COLUMN archived_at TEXT")
    db.execute("ALTER TABLE discovery_sources ADD COLUMN provider_job_id INTEGER")
    db.execute("CREATE INDEX jobs_discovery_cleanup ON jobs(discovered, archived_at, first_seen)")
    for table in ("applications", "documents"):
        db.execute(f"""CREATE TRIGGER protect_archived_job_{table} AFTER INSERT ON {table}
            BEGIN UPDATE jobs SET archived_at = NULL WHERE id = NEW.job_id AND archived_at IS NOT NULL; END""")
    db.execute("PRAGMA user_version = 7")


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


def install_phase_three(db):
    db.execute("""CREATE TABLE profile_items (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK(kind IN ('name', 'contact', 'summary', 'skill', 'position', 'engagement',
                                          'project', 'certification', 'education')),
        value TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('pending', 'approved', 'rejected')),
        version INTEGER NOT NULL, sort INTEGER NOT NULL, sources TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE templates (
        id TEXT PRIMARY KEY, filename TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE, path TEXT NOT NULL,
        bytes INTEGER NOT NULL, structure TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0,
        imported_at TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE documents (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id),
        kind TEXT NOT NULL CHECK(kind IN ('resume', 'cover_letter')),
        template_id TEXT NOT NULL REFERENCES templates(id), created_at TEXT NOT NULL,
        UNIQUE(job_id, kind)
    )""")
    db.execute("""CREATE TABLE document_revisions (
        id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id),
        revision INTEGER NOT NULL, content TEXT NOT NULL, origin TEXT NOT NULL,
        page_check TEXT, ats TEXT, approved_at TEXT, file_path TEXT, sha256 TEXT,
        created_at TEXT NOT NULL, UNIQUE(document_id, revision)
    )""")
    db.execute("""CREATE TABLE document_facts (
        revision_id INTEGER NOT NULL REFERENCES document_revisions(id),
        fact_id TEXT NOT NULL, fact_version INTEGER NOT NULL,
        PRIMARY KEY (revision_id, fact_id)
    )""")
    db.execute("CREATE INDEX revisions_by_document ON document_revisions(document_id, revision)")
    db.execute("PRAGMA user_version = 3")


def install_phase_four(db):
    db.execute("""CREATE TABLE discovery_runs (
        id INTEGER PRIMARY KEY, slot TEXT UNIQUE, trigger TEXT NOT NULL, started_at TEXT NOT NULL,
        finished_at TEXT, status TEXT NOT NULL, added INTEGER NOT NULL DEFAULT 0,
        checked INTEGER NOT NULL DEFAULT 0, notices TEXT NOT NULL DEFAULT '[]', search_usage TEXT
    )""")
    db.execute("""CREATE TABLE discovery_sources (
        run_id INTEGER NOT NULL REFERENCES discovery_runs(id), url TEXT NOT NULL, provider TEXT NOT NULL,
        job_id TEXT REFERENCES jobs(id), employer_url TEXT, availability TEXT NOT NULL,
        snapshot TEXT, notes TEXT NOT NULL, attempt_id TEXT REFERENCES usage(attempt_id),
        PRIMARY KEY (run_id, url, provider)
    )""")
    db.execute("CREATE INDEX discovery_by_job ON discovery_sources(job_id, run_id)")
    db.execute("PRAGMA user_version = 4")


def install_phase_four_b(db):
    # Freshness bounds for each source row, automatically found employer boards and provider credit use.
    db.execute("ALTER TABLE discovery_sources ADD COLUMN published_earliest TEXT")
    db.execute("ALTER TABLE discovery_sources ADD COLUMN published_latest TEXT")
    db.execute("ALTER TABLE discovery_sources ADD COLUMN date_evidence TEXT NOT NULL DEFAULT '[]'")
    db.execute("""CREATE TABLE discovery_boards (
        provider TEXT NOT NULL, board TEXT NOT NULL, origin TEXT NOT NULL, added_at TEXT NOT NULL,
        last_checked TEXT, last_status TEXT, company TEXT, PRIMARY KEY (provider, board)
    )""")
    db.execute("""CREATE TABLE provider_credits (
        id INTEGER PRIMARY KEY, provider TEXT NOT NULL, run_id INTEGER REFERENCES discovery_runs(id),
        recorded_at TEXT NOT NULL, central_month TEXT NOT NULL, requested INTEGER NOT NULL,
        returned INTEGER NOT NULL, charged INTEGER NOT NULL, remaining INTEGER, watermark TEXT,
        job_ids TEXT NOT NULL DEFAULT '[]'
    )""")
    db.execute("PRAGMA user_version = 5")


STAGES = ("saved", "resume_prepared", "applied", "recruiter_contacted", "phone_screening", "assessment",
          "technical_interview", "final_interview", "offer_received", "rejected", "withdrawn", "no_response",
          "offer_accepted")


def install_phase_five(db):
    # Application tracking. Events are never deleted, only marked removed, so corrections keep their history.
    stages = ", ".join(f"'{stage}'" for stage in STAGES)
    db.execute("""CREATE TABLE applications (
        id TEXT PRIMARY KEY, job_id TEXT NOT NULL UNIQUE REFERENCES jobs(id), created_at TEXT NOT NULL,
        posting_snapshot TEXT NOT NULL, frozen_score INTEGER, contacts TEXT NOT NULL DEFAULT '',
        salary_notes TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
        submitted_documents TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL
    )""")
    db.execute(f"""CREATE TABLE application_events (
        id INTEGER PRIMARY KEY, application_id TEXT NOT NULL REFERENCES applications(id),
        stage TEXT NOT NULL CHECK(stage IN ({stages})), occurred_on TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        recorded_at TEXT NOT NULL, removed_at TEXT
    )""")
    db.execute("""CREATE TABLE reminders (
        id INTEGER PRIMARY KEY, application_id TEXT NOT NULL REFERENCES applications(id),
        due_on TEXT NOT NULL, note TEXT NOT NULL, origin TEXT NOT NULL CHECK(origin IN ('auto', 'manual')),
        state TEXT NOT NULL CHECK(state IN ('open', 'done', 'dismissed')), snoozed_until TEXT,
        updated_at TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE interview_prep (
        id INTEGER PRIMARY KEY, application_id TEXT NOT NULL REFERENCES applications(id),
        content TEXT NOT NULL, origin TEXT NOT NULL, created_at TEXT NOT NULL
    )""")
    db.execute("CREATE INDEX events_by_application ON application_events(application_id, occurred_on, id)")
    db.execute("CREATE INDEX reminders_by_state ON reminders(state, due_on)")
    db.execute("PRAGMA user_version = 6")
