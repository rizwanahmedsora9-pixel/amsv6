"""App glue for the isolated tracking database.

Tasker, Payment Promises and Client Follow Up — the three conversation-
tracking modules — store their eleven tables in a dedicated SQLite file
(``ams_tracking.db`` beside the main database, configured as the SQLAlchemy
bind ``tracking``).  Nothing in the main business database can ever join,
reference or mix with them, and no tracking table has a foreign key to any
other AMS domain.

This module wires that file into the application lifecycle:

* ``ensure_tracking_runtime()`` — create/prepare the file at boot (journal
  mode + busy timeout, mirroring the main database).
* ``migrate_embedded_tracking_tables()`` — one-shot boot move of legacy
  embedded tables (older single-file installations, or a main database file
  replaced by hand from an old backup) into the tracking file.  The embedded
  copy wins and any previous non-empty tracking file is archived first, so
  no rows are ever destroyed silently.
* ``wipe_tracking_rows()`` — clear all three modules through the ORM session
  (same transaction as the caller's wipe).

Backup artifacts stay single files: the helpers in :mod:`full_db_sync.tracking`
merge the tables into each backup/snapshot and split them back out on
restore/import, so "backup carries it, wipe clears it, restore brings it
back" holds for every backup surface.
"""
from __future__ import annotations

import logging
import os
import sqlite3
from pathlib import Path

from full_db_sync.tracking import (
    TRACKING_DB_NAME,
    TRACKING_TABLES,
    archive_tracking_db,
    merge_tracking_tables,
    split_tracking_tables,
    tracking_row_counts,
)

LOG = logging.getLogger("tracking_db")

#: SQLAlchemy bind key used by the tracking models (``__bind_key__``).
TRACKING_BIND = "tracking"

#: Children-first delete order for ORM wipes (mirrors TRACKING_TABLES).
_ORM_WIPE_ORDER = (
    "TaskerItem",
    "TaskerEvent",
    "TaskerDeadlineReset",
    "TaskerCleanupLog",
    "TaskerTask",
    "TaskerSetting",
    "PaymentPromiseEvent",
    "PaymentPromise",
    "ClientFollowupEvent",
    "ClientFollowupNote",
    "ClientFollowupTab",
)


def default_tracking_db_path(main_db_path) -> Path:
    """Conventional tracking file location: beside the main database."""
    return Path(main_db_path).expanduser().resolve().parent / TRACKING_DB_NAME


def tracking_db_path(app=None) -> Path:
    """The configured tracking database file.

    Uses the given app (or the current application) so maintenance tools that
    hold an app object but no app context work too.
    """
    if app is None:
        from flask import current_app

        app = current_app
    configured = app.config.get("TRACKING_DB_PATH")
    if configured:
        return Path(configured)
    return default_tracking_db_path(app.config.get("APP_DB_PATH"))


def ensure_tracking_runtime(path, journal_mode: str = "WAL") -> bool:
    """Create the tracking file if missing and apply the runtime pragmas.

    Mirrors ``instance_files.ensure_instance_runtime`` for the main database:
    an existing file is left alone apart from connection pragmas; a missing
    file is created empty (``create_all`` fills in the schema later).
    """
    file_path = Path(path).expanduser()
    file_path.parent.mkdir(parents=True, exist_ok=True)
    created = not file_path.is_file()
    con = sqlite3.connect(str(file_path), timeout=30)
    try:
        con.execute("PRAGMA busy_timeout=15000")
        mode = str(journal_mode or "WAL").strip().upper() or "WAL"
        try:
            con.execute(f"PRAGMA journal_mode={mode}")
        except sqlite3.Error:
            LOG.warning("Could not set journal_mode=%s on %s", mode, file_path)
        con.execute("PRAGMA user_version = 1")
        con.commit()
    finally:
        con.close()
    return created


def migrate_embedded_tracking_tables() -> dict:
    """Move legacy embedded tracking tables from the main DB into the tracking DB.

    Runs at every bootstrap; a no-op when the main database carries no
    tracking tables (the normal state after the first migration).  When
    embedded copies are found — an older installation, or a main file
    restored/replaced by hand from a pre-separation backup — their rows are
    moved into the tracking file and the embedded tables are dropped.

    Conflict policy: if the tracking file already holds rows, it is archived
    to ``ams_tracking.archived-<stamp>.db`` first; the embedded (just-
    restored) state then wins, because replacing the main database file is
    an explicit "go back to this backup" action.
    """
    from flask import current_app

    main_db = Path(str(current_app.config.get("APP_DB_PATH") or "")).expanduser()
    tracking = tracking_db_path()
    if not main_db.is_file():
        return {"migrated": False, "reason": "main database missing"}

    con = sqlite3.connect(str(main_db), timeout=30)
    try:
        embedded = {
            row[0]
            for row in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name IN (%s)" % ", ".join("?" for _ in TRACKING_TABLES),
                tuple(TRACKING_TABLES),
            ).fetchall()
        }
    finally:
        con.close()
    if not embedded:
        return {"migrated": False, "reason": "no embedded tracking tables"}

    archived = archive_tracking_db(tracking)
    copied = split_tracking_tables(main_db, tracking, missing="keep")
    LOG.warning(
        "Migrated embedded tracking tables out of the main database into %s: %s"
        "%s",
        tracking,
        copied,
        f" (previous tracking file archived to {archived.name})" if archived else "",
    )
    return {
        "migrated": True,
        "tables": copied,
        "archived": str(archived) if archived else None,
    }


def wipe_tracking_rows(session) -> dict:
    """Delete every tracking row through *session* (children first).

    Part of the caller's transaction: one commit covers the main database and
    the tracking file together, so a data wipe can never leave one half of a
    reset behind.
    """
    from models import db  # noqa: F401  (models resolve through the session)

    import models as models_pkg

    deleted: dict = {}
    for name in _ORM_WIPE_ORDER:
        model = getattr(models_pkg, name)
        deleted[model.__tablename__] = session.query(model).delete()
    session.flush()
    return deleted


__all__ = [
    "TRACKING_BIND",
    "TRACKING_DB_NAME",
    "TRACKING_TABLES",
    "default_tracking_db_path",
    "ensure_tracking_runtime",
    "migrate_embedded_tracking_tables",
    "merge_tracking_tables",
    "split_tracking_tables",
    "tracking_db_path",
    "tracking_row_counts",
    "wipe_tracking_rows",
]
