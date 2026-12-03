"""Client Follow Up — strictly private notes board (auto-loaded module).

Owner rules (2026-12-03):
* STRICTLY private — only the allowlisted admin user (Adnan Ahmed; case and
  ``ahmed``/``ahmad`` spelling tolerant).  EVERY route is wrapped in the
  follow-up gate and returns 403 for anyone else; the sidebar link, the page
  and all data are invisible to every other user;
* notes for clients who visited and asked for something: client + what they
  asked + a follow-up time;
* actions: snooze (reschedule the time) and mark done / reopen — the board
  is two big cards (Pending / Completed), same style as Tasker;
* overdue note => FULL-SCREEN blocking popup + looping siren that cannot be
  dismissed until the note is snoozed or marked done;
* fully isolated: ``client_followup_*`` tables only; client name is a plain
  text snapshot (read-only combo suggestions, free text for new prospects).

Routes (all under /client-follow-up):
    /client-follow-up                       the board page
    /client-follow-up/api/board             list + counters + overdue (poll)
    /client-follow-up/api/alarm_state       cheap blocker poll
    /client-follow-up/api/clients/search    read-only client combo
    /client-follow-up/api/notes             POST create
    /client-follow-up/api/notes/<id>/snooze POST reschedule (clears alarm)
    /client-follow-up/api/notes/<id>/done   POST mark done (clears alarm)
    /client-follow-up/api/notes/<id>/reopen POST back to pending
    /client-follow-up/api/notes/<id>/delete POST permanent delete
"""
from ._common import MODULE_CONFIG, client_followup_bp  # noqa: F401  (module loader reads these)

from . import views  # noqa: F401,E402  (routes attach to client_followup_bp)
from . import api    # noqa: F401,E402
