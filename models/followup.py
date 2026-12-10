"""Client Follow Up — private follow-up notes (fully isolated module).

Notes for clients, contractors, new prospects and any custom categories that
the allowlisted user creates as **tabs** on the same page.  Every tab is an
isolated board with its own Pending / Completed cards, counters, search and
blocking alarm.

Each note carries a name (plain-text snapshot), what they asked for and a
follow-up time.  Actions: **snooze** (reschedule to a new time) and **mark
done** / reopen.

Isolation rules (same owner rules as Tasker / Payment Promises):

* only ``client_followup_*`` tables are ever written;
* NO foreign keys to clients or any other AMS domain — the client name is
  snapshotted as plain text (``client_ref_id`` is an optional integer hint,
  deliberately not a foreign key);
* tabs are strictly isolated from one another via ``client_followup_note.tab_id``;
* the client combo is a read-only SELECT for suggestions; free text is
  allowed for brand-new prospects / contractors / custom tabs;
* only the allowlisted user (``app.services.followup_access``) can read or
  write anything here — every route returns 403 for anyone else.

Overdue behaviour (owner rule 2026-12-03): a note whose follow-up time has
passed raises a FULL-SCREEN blocking popup with a looping siren that cannot
be dismissed until the note is snoozed or marked done.
"""
from .__base import *  # noqa


class ClientFollowupTab(db.Model):
    """One isolated tab (board) inside Client Follow Up."""

    __bind_key__ = 'tracking'
    __tablename__ = 'client_followup_tab'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), nullable=False)
    # Normalised casefolded name (collapsed whitespace) for duplicate guard.
    name_key = db.Column(db.String(120), nullable=False, unique=True, index=True)
    # URL-friendly unique identifier (e.g. 'clients', 'contractors', 'new-clients').
    slug = db.Column(db.String(80), nullable=False, unique=True, index=True)
    # Default name-entry mode in the New Note modal: 'list' or 'free'.
    entry_mode = db.Column(db.String(10), default='free', nullable=False)
    sort_order = db.Column(db.Integer, default=0, nullable=False, index=True)
    is_default = db.Column(db.Boolean, default=False, nullable=False)

    created_by = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, default=pk_model_now, index=True)
    updated_at = db.Column(db.DateTime, default=pk_model_now, onupdate=pk_model_now)

    notes = db.relationship(
        'ClientFollowupNote', backref='tab', lazy='select',
        cascade='all, delete-orphan',
    )


class ClientFollowupNote(db.Model):
    """One follow-up note belonging to a single isolated tab."""

    __bind_key__ = 'tracking'
    __tablename__ = 'client_followup_note'

    id = db.Column(db.Integer, primary_key=True)
    # Owning tab — nullable in DDL so schema._ensure_model_columns() can add
    # it cleanly to existing SQLite DBs via ALTER TABLE; ensure_tabs() assigns
    # any legacy NULL row to the default Clients tab.
    tab_id = db.Column(db.Integer, db.ForeignKey('client_followup_tab.id'),
                       nullable=True, index=True)
    # Permanent human-facing number, assigned at insert and never changed.
    note_no = db.Column(db.String(20), nullable=False, unique=True, index=True)

    # --- client snapshot (plain text; never follows master data) ----------
    # client_ref_id is an optional integer hint to the master row (read-only
    # lookup only).  It is deliberately NOT a foreign key.
    client_ref_id = db.Column(db.Integer, nullable=True)
    client_code = db.Column(db.String(50), default='', nullable=True)
    client_name = db.Column(db.String(160), nullable=False)

    # What the client asked for (required) + optional extra detail.
    subject = db.Column(db.String(300), nullable=False)
    details = db.Column(db.String(1000), default='', nullable=True)

    # When to follow up (naive Asia/Karachi like every AMS timestamp).
    follow_up_at = db.Column(db.DateTime, nullable=False, index=True)

    # OPEN (pending card) / DONE (completed card).
    status = db.Column(db.String(20), default='OPEN', nullable=False, index=True)

    # Optional missed-client flag; independent of the pending/completed status.
    missed_at = db.Column(db.DateTime, nullable=True, index=True)
    missed_reason = db.Column(db.String(1000), nullable=True)

    # Alarm state — recomputed on board reads and actions (no worker needed),
    # so the blocking popup stays consistent without a background sweep.
    alarm_on = db.Column(db.Boolean, default=False, nullable=False)
    overdue_since = db.Column(db.DateTime, nullable=True)
    snooze_count = db.Column(db.Integer, default=0, nullable=False)

    created_by = db.Column(db.String(80), nullable=True)
    created_at = db.Column(db.DateTime, default=pk_model_now, index=True)
    updated_at = db.Column(db.DateTime, default=pk_model_now, onupdate=pk_model_now)

    done_by = db.Column(db.String(80), nullable=True)
    done_at = db.Column(db.DateTime, nullable=True)

    events = db.relationship(
        'ClientFollowupEvent', backref='note', lazy='select',
        cascade='all, delete-orphan', order_by='ClientFollowupEvent.id',
    )


class ClientFollowupEvent(db.Model):
    """Self-contained audit trail of one note.  Never mixed into AMS logs."""

    __bind_key__ = 'tracking'
    __tablename__ = 'client_followup_event'

    id = db.Column(db.Integer, primary_key=True)
    note_id = db.Column(db.Integer, db.ForeignKey('client_followup_note.id'),
                        nullable=False, index=True)
    # CREATED / SNOOZED / DONE / REOPENED / ALARM_ON / ALARM_OFF
    event = db.Column(db.String(30), nullable=False)
    by_user = db.Column(db.String(80), nullable=True)
    at = db.Column(db.DateTime, default=pk_model_now, index=True)
    detail = db.Column(db.String(300), default='', nullable=True)
