"""Client Follow Up — page route (the private board)."""
from __future__ import annotations

from flask import render_template
from flask_login import login_required

from ._common import client_followup_bp, require_followup


@client_followup_bp.route('/', strict_slashes=False)
@login_required
def board():
    """The Client Follow Up board — allowlisted user only, 403 otherwise."""
    guard = require_followup()
    if guard is not None:
        return guard
    return render_template('client_followup.html')
