"""Tracking-database helpers — Tasker, Payment Promises and Client Follow Up.

These three conversation-tracking modules own eleven ``tasker_*`` /
``payment_promise*`` / ``client_followup_*`` tables.  At runtime they live in
their **own SQLite file** (``ams_tracking.db`` next to the main database) so
they can never mix with accounting, stock or any other AMS business data.

Backup artifacts (daily ``.db`` files, ``backup_*/database.sqlite3`` folders
and ``.amsdb`` snapshots) stay single, self-contained SQLite files.  Two
mechanical operations bridge the two layouts:

``merge_tracking_tables(dest, tracking)``
    copy the tracking tables INTO a database file (backup/export time), so one
    artifact carries every table again — exactly the layout older AMS
    installations used.

``split_tracking_tables(src, tracking)``
    pull the tracking tables back OUT of a database file into the tracking
    file and drop them from ``src`` (restore/import/boot-migration time), so
    the live database is separated again.

Everything here is pure ``sqlite3`` — no Flask, no SQLAlchemy — so the
snapshot engine, the CLI tools and the app can all share it.

Implementation note: source and destination are never mixed on one SQLite
connection.  An unqualified ``DROP TABLE t`` while another database is
ATTACHed can resolve ``t`` to the *attached* table and silently delete the
source.  Two plain connections with streamed rows keep every statement's
target unambiguous.
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

LOG = logging.getLogger("tracking_db")

TRACKING_DB_NAME = "ams_tracking.db"

#: Every table owned by the three tracking modules, children first so a
#: straight ``DELETE`` sweep can never trip a foreign key.  Keep in sync with
#: the models carrying ``__bind_key__ = "tracking"`` (pinned by
#: tests/test_tracking_db.py::test_registry_matches_models).
TRACKING_TABLES: Tuple[str, ...] = (
    "tasker_item",
    "tasker_event",
    "tasker_deadline_reset",
    "tasker_cleanup_log",
    "tasker_task",
    "tasker_setting",
    "payment_promise_event",
    "payment_promise",
    "client_followup_event",
    "client_followup_note",
    "client_followup_tab",
)

_BATCH_SIZE = 500


def _q(identifier: str) -> str:
    return '"' + str(identifier).replace('"', '""') + '"'


def discover_tracking_db(beside) -> Optional[Path]:
    """The tracking file that belongs to the database file *beside*.

    Returns the conventional ``ams_tracking.db`` path when that file exists,
    otherwise ``None`` (legacy single-file installs keep their embedded
    tables until the next boot migrates them out).
    """
    candidate = Path(beside).expanduser().resolve().parent / TRACKING_DB_NAME
    if candidate.is_file():
        return candidate
    return None


def _connect(path, mode: str = "rw", timeout: float = 60.0) -> sqlite3.Connection:
    if mode == "ro":
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=timeout)
    else:
        con = sqlite3.connect(str(path), timeout=timeout)
    con.execute("PRAGMA busy_timeout=60000")
    return con


def tables_present(con: sqlite3.Connection) -> Dict[str, int]:
    """``{table: rows}`` for the tracking tables that exist in *con*."""
    out: Dict[str, int] = {}
    for name in TRACKING_TABLES:
        row = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
        if row:
            out[name] = int(
                con.execute(f"SELECT COUNT(*) FROM {_q(name)}").fetchone()[0]
            )
    return out


def tracking_row_counts(tracking_db) -> Dict[str, int]:
    path = Path(tracking_db)
    if not path.is_file():
        return {}
    con = _connect(path, mode="ro", timeout=15.0)
    try:
        return tables_present(con)
    finally:
        con.close()


def _table_ddl(con: sqlite3.Connection, table: str) -> list:
    """The CREATE statements of *table* (table first, then its indexes)."""
    return [
        sql
        for _kind, sql in con.execute(
            "SELECT type, sql FROM sqlite_master "
            "WHERE tbl_name=? AND sql IS NOT NULL "
            "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END",
            (table,),
        ).fetchall()
    ]


def _replace_table(src_con: sqlite3.Connection, dst_con: sqlite3.Connection,
                   table: str) -> int:
    """Replace *table* in *dst_con* with the schema + rows of *src_con*'s.

    The destination table is created with the source DDL, so rows always match
    their columns exactly — even when the source carries an older schema that
    ``_ensure_model_columns`` upgrades on the next boot.
    """
    dst_con.execute(f"DROP TABLE IF EXISTS {_q(table)}")
    for sql in _table_ddl(src_con, table):
        dst_con.execute(sql)
    cur = src_con.execute(f"SELECT * FROM {_q(table)}")
    columns = [d[0] for d in cur.description]
    marks = ", ".join("?" for _ in columns)
    ins = f"INSERT INTO {_q(table)} VALUES ({marks})"
    total = 0
    while batch := cur.fetchmany(_BATCH_SIZE):
        dst_con.executemany(ins, batch)
        total += len(batch)
    return total


def merge_tracking_tables(dest_db, tracking_db) -> Dict[str, int]:
    """Copy the tracking tables from *tracking_db* INTO *dest_db*.

    Any same-named tables already in *dest_db* (a legacy copy that still has
    them embedded) are replaced, so the artifact always carries the live
    tracking state.  Tables absent from the tracking file are left untouched.
    """
    tracking_path = Path(tracking_db)
    if not tracking_path.is_file():
        return {}
    dest_path = Path(dest_db)
    src_con = _connect(tracking_path, mode="ro")
    dst_con = _connect(dest_path)
    copied: Dict[str, int] = {}
    try:
        dst_con.execute("PRAGMA foreign_keys=OFF")
        dst_con.execute("BEGIN")
        present = tables_present(src_con)
        for table in TRACKING_TABLES:
            if table in present:
                copied[table] = _replace_table(src_con, dst_con, table)
        dst_con.commit()
    except Exception:
        dst_con.rollback()
        raise
    finally:
        src_con.close()
        dst_con.close()
    if copied:
        LOG.info("Tracking tables merged into %s: %s", dest_path, copied)
    return copied


def split_tracking_tables(src_db, tracking_db, *, missing: str = "clear",
                          drop_source: bool = True) -> Dict[str, int]:
    """Move the embedded tracking tables of *src_db* into *tracking_db*.

    Every tracking table present in *src_db* replaces its counterpart in the
    tracking file; afterwards the embedded copies are dropped from *src_db*
    (unless ``drop_source=False``, for read-only sources such as snapshot
    files).  Tables absent from *src_db* are dropped from the tracking file
    when ``missing="clear"`` (the source file defines the full state — restore
    and import semantics) and kept when ``missing="keep"`` (boot-migration
    semantics: only move what is actually embedded).
    """
    if missing not in ("clear", "keep"):
        raise ValueError(f"unknown missing mode: {missing!r}")
    src_path = Path(src_db)
    tracking_path = Path(tracking_db)
    tracking_path.parent.mkdir(parents=True, exist_ok=True)
    src_con = _connect(src_path, mode="ro")
    dst_con = _connect(tracking_path)
    copied: Dict[str, int] = {}
    try:
        dst_con.execute("PRAGMA foreign_keys=OFF")
        dst_con.execute("BEGIN")
        present = tables_present(src_con)
        for table in TRACKING_TABLES:
            if table in present:
                copied[table] = _replace_table(src_con, dst_con, table)
            elif missing == "clear":
                dst_con.execute(f"DROP TABLE IF EXISTS {_q(table)}")
        dst_con.commit()
    except Exception:
        dst_con.rollback()
        raise
    finally:
        src_con.close()
        dst_con.close()

    # Drop the embedded copies from the source only after the tracking file
    # holds the rows: a crash in between leaves both copies, and the next
    # boot migration re-runs the move.  Read-only sources (snapshot files)
    # keep their embedded copies — ``drop_source=False``.
    if copied and drop_source:
        drop_tracking_tables(src_path)
    if copied:
        LOG.info("Tracking tables split out of %s into %s: %s",
                 src_path, tracking_path, copied)
    return copied


def append_tracking_tables(src_db, tracking_db) -> Dict[str, int]:
    """Append the embedded tracking rows of *src_db* into *tracking_db*.

    Rows whose primary key already exists in the tracking file are skipped
    (append-mode import semantics).  ``src_db`` is never modified.
    """
    src_path = Path(src_db)
    tracking_path = Path(tracking_db)
    tracking_path.parent.mkdir(parents=True, exist_ok=True)
    src_con = _connect(src_path, mode="ro")
    dst_con = _connect(tracking_path)
    added: Dict[str, int] = {}
    try:
        dst_con.execute("PRAGMA foreign_keys=OFF")
        dst_con.execute("BEGIN")
        present = tables_present(src_con)
        for table in TRACKING_TABLES:
            if table not in present:
                continue
            exists = dst_con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not exists:
                for sql in _table_ddl(src_con, table):
                    dst_con.execute(sql)
            before = int(
                dst_con.execute(f"SELECT COUNT(*) FROM {_q(table)}").fetchone()[0]
            )
            cur = src_con.execute(f"SELECT * FROM {_q(table)}")
            marks = ", ".join("?" for _ in cur.description)
            ins = f"INSERT OR IGNORE INTO {_q(table)} VALUES ({marks})"
            while batch := cur.fetchmany(_BATCH_SIZE):
                dst_con.executemany(ins, batch)
            after = int(
                dst_con.execute(f"SELECT COUNT(*) FROM {_q(table)}").fetchone()[0]
            )
            added[table] = after - before
        dst_con.commit()
    except Exception:
        dst_con.rollback()
        raise
    finally:
        src_con.close()
        dst_con.close()
    if added:
        LOG.info("Tracking rows appended into %s: %s", tracking_path, added)
    return added


def drop_tracking_tables(db_file) -> Dict[str, int]:
    """Drop any embedded tracking tables from *db_file* (schema + rows)."""
    path = Path(db_file)
    if not path.is_file():
        return {}
    con = _connect(path)
    dropped: Dict[str, int] = {}
    try:
        con.execute("PRAGMA foreign_keys=OFF")
        con.execute("BEGIN")
        present = tables_present(con)
        for table in TRACKING_TABLES:
            if table in present:
                con.execute(f"DROP TABLE IF EXISTS {_q(table)}")
                dropped[table] = present[table]
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    return dropped


def wipe_tracking_tables(tracking_db) -> Dict[str, int]:
    """Delete every row from the tracking tables; schema stays in place.

    ``TRACKING_TABLES`` is children-first, so the sweep order can never trip a
    foreign key.  Used by the data wipes — wiping business data clears the
    three tracking modules too.
    """
    path = Path(tracking_db)
    if not path.is_file():
        return {}
    con = _connect(path)
    deleted: Dict[str, int] = {}
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.execute("BEGIN")
        for table in TRACKING_TABLES:
            exists = con.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            if not exists:
                continue
            cur = con.execute(f"DELETE FROM {_q(table)}")
            deleted[table] = int(cur.rowcount or 0)
        try:
            con.execute(
                "DELETE FROM sqlite_sequence WHERE name IN (%s)"
                % ", ".join("?" for _ in TRACKING_TABLES),
                tuple(TRACKING_TABLES),
            )
        except sqlite3.OperationalError:
            pass  # no AUTOINCREMENT tables — nothing to reset
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()
    if deleted:
        LOG.info("Tracking tables wiped in %s: %s", path, deleted)
    return deleted


def archive_tracking_db(tracking_db) -> Optional[Path]:
    """Copy a non-empty tracking file aside; returns the archive path."""
    path = Path(tracking_db)
    if not path.is_file():
        return None
    counts = tracking_row_counts(path)
    if not any(counts.values()):
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive = path.with_name(f"{path.stem}.archived-{stamp}{path.suffix}")
    shutil.copy2(path, archive)
    LOG.warning("Previous tracking database archived to %s", archive)
    return archive
