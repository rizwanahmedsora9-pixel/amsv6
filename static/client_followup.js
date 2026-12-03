/* Client Follow Up — board JS (private page; only the allowlisted user
 * ever reaches it — the server returns 403 for everyone else).
 *
 * Two big cards (Pending / Completed), New Note + Snooze modals, and the
 * FULL-SCREEN blocking alarm: while any note is overdue the overlay covers
 * the whole page with a looping siren and cannot be dismissed until each
 * overdue note is snoozed to a future time or marked done.
 */
(function () {
    'use strict';

    var POLL_MS = 10000;
    var timer = null;
    var pollInFlight = false;
    var state = { pending: [], done: [], overdue: [], counts: {}, now: null };
    var searchTerm = '';
    var snoozeTargetId = null;
    var alarmTimer = null;

    function $(id) { return document.getElementById(id); }

    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }

    function fmtWhen(value) {
        if (!value) return '—';
        return String(value).replace('T', ' ').slice(0, 16);
    }

    function toLocalInput(dt) {
        var p = function (n) { return (n < 10 ? '0' : '') + n; };
        return dt.getFullYear() + '-' + p(dt.getMonth() + 1) + '-' + p(dt.getDate()) +
            'T' + p(dt.getHours()) + ':' + p(dt.getMinutes());
    }

    function fillQuick(inputId, minutes, tomorrow) {
        var el = $(inputId);
        if (!el) return;
        var now = new Date();
        var target;
        if (tomorrow) {
            target = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0, 0, 0);
        } else {
            target = new Date(now.getTime() + minutes * 60000);
        }
        el.value = toLocalInput(target);
    }

    // ---------------------------------------------------------------- sound
    function siren() { return window.AMSTaskerSiren || null; }

    function alarmStart() {
        var s = siren();
        if (s) s.start('followup');
        updateSoundButton();
        if (alarmTimer) return;
        // Browsers only allow audio after a user gesture — keep retrying.
        alarmTimer = setInterval(function () {
            var s2 = siren();
            if (s2) s2.start('followup');
            updateSoundButton();
        }, 1000);
    }

    function alarmStop() {
        if (alarmTimer) { clearInterval(alarmTimer); alarmTimer = null; }
        var s = siren();
        if (s) s.stop('followup');
        updateSoundButton();
    }

    function updateSoundButton() {
        var btn = $('fuSoundBtn');
        if (!btn) return;
        var on = siren() && siren().isRunning();
        btn.style.display = '';
        btn.classList.toggle('fu-siren-on', !!on);
        btn.innerHTML = on
            ? '<i class="bi bi-volume-up-fill me-1"></i> Siren ON'
            : '<i class="bi bi-volume-mute-fill me-1"></i> Enable siren';
    }

    // Browsers block audio until the first interaction — unlock on any click/key.
    ['pointerdown', 'keydown'].forEach(function (ev) {
        document.addEventListener(ev, function () {
            var s = siren();
            if (!s || !alarmTimer) return;
            s.unlock().then(function () {
                s.start('followup');
                updateSoundButton();
            });
        }, { passive: true });
    });

    // ------------------------------------------------------------- blocker
    function blockerOn() {
        return $('fuBlocker') && $('fuBlocker').classList.contains('fu-on');
    }

    var blockerIds = '';

    function renderBlocker() {
        var box = $('fuBlocker');
        var list = $('fuBlockerList');
        if (!box || !list) return;
        var overdue = state.overdue || [];
        if (!overdue.length) {
            blockerIds = '';
            box.classList.remove('fu-on');
            document.body.classList.remove('fu-blocked');
            alarmStop();
            return;
        }
        // Same overdue set as before → keep the DOM (a poll must not wipe a
        // time the user is typing into an inline snooze picker).
        var ids = overdue.map(function (n) { return n.id; }).join(',');
        if (box.classList.contains('fu-on') && ids === blockerIds && list.children.length) {
            return;
        }
        blockerIds = ids;
        list.innerHTML = overdue.map(function (n) {
            return '' +
                '<div class="fu-blocker-note" data-id="' + n.id + '">' +
                  '<div class="fu-bn-title">' + esc(n.note_no) + ' — ' + esc(n.client_name) + '</div>' +
                  '<div class="fu-bn-meta">' + esc(n.subject) + ' · due ' + esc(fmtWhen(n.follow_up_at)) + '</div>' +
                  '<div class="fu-blocker-actions">' +
                    '<input type="datetime-local" class="form-control fu-bn-time" data-id="' + n.id + '">' +
                    '<span class="fu-quick-chip" data-bn-min="15" data-id="' + n.id + '">+15m</span>' +
                    '<span class="fu-quick-chip" data-bn-min="60" data-id="' + n.id + '">+1h</span>' +
                    '<span class="fu-quick-chip" data-bn-min="180" data-id="' + n.id + '">+3h</span>' +
                    '<span class="fu-quick-chip" data-bn-tomorrow="1" data-id="' + n.id + '">Tomorrow 9:00</span>' +
                    '<button type="button" class="fu-btn fu-btn-amber fu-btn-sm fu-bn-snooze" data-id="' + n.id + '">' +
                      '<i class="bi bi-alarm me-1"></i>Snooze</button>' +
                    '<button type="button" class="fu-btn fu-btn-green fu-btn-sm fu-bn-done" data-id="' + n.id + '">' +
                      '<i class="bi bi-check2-circle me-1"></i>Mark Done</button>' +
                  '</div>' +
                '</div>';
        }).join('');
        box.classList.add('fu-on');
        document.body.classList.add('fu-blocked');
        alarmStart();
    }

    // Blocker has NO close button on purpose: Escape and backdrop clicks are
    // ignored — only Snooze / Mark Done per note resolve the alarm.
    document.addEventListener('keydown', function (e) {
        if (blockerOn() && e.key === 'Escape') e.stopPropagation();
    }, true);

    // ------------------------------------------------------------- render
    function matches(n) {
        if (!searchTerm) return true;
        var hay = [n.note_no, n.client_name, n.subject, n.details].join(' ').toLowerCase();
        return hay.indexOf(searchTerm) !== -1;
    }

    function pendingRow(n) {
        var over = n.overdue ? ' fu-row-over' : '';
        var whenCls = n.overdue ? 'fu-when fu-over' : 'fu-when';
        var snoozeBadge = n.snooze_count > 0
            ? '<span class="fu-chip fu-chip-snooze">snoozed ×' + n.snooze_count + '</span>' : '';
        return '' +
            '<div class="fu-row' + over + '" data-id="' + n.id + '">' +
              '<div class="fu-row-top">' +
                '<span class="fu-no">' + esc(n.note_no) + '</span>' +
                '<span class="fu-client">' + esc(n.client_name) + '</span>' +
                snoozeBadge +
                '<span class="' + whenCls + '"><i class="bi bi-clock me-1"></i>' +
                  esc(fmtWhen(n.follow_up_at)) + (n.overdue ? ' — OVERDUE' : '') + '</span>' +
                '<span class="fu-row-actions">' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-act-snooze" data-id="' + n.id + '">' +
                    '<i class="bi bi-alarm me-1"></i>Snooze</button>' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-btn-green fu-act-done" data-id="' + n.id + '">' +
                    '<i class="bi bi-check2-circle me-1"></i>Mark Done</button>' +
                '</span>' +
              '</div>' +
              '<div class="fu-subject">' + esc(n.subject) + '</div>' +
              (n.details ? '<div class="fu-details">' + esc(n.details) + '</div>' : '') +
            '</div>';
    }

    function doneRow(n) {
        return '' +
            '<div class="fu-row" data-id="' + n.id + '">' +
              '<div class="fu-row-top">' +
                '<span class="fu-no">' + esc(n.note_no) + '</span>' +
                '<span class="fu-client">' + esc(n.client_name) + '</span>' +
                '<span class="fu-when"><i class="bi bi-check2-circle me-1"></i>' +
                  esc(fmtWhen(n.done_at)) + '</span>' +
                '<span class="fu-row-actions">' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-act-reopen" data-id="' + n.id + '">' +
                    '<i class="bi bi-arrow-counterclockwise me-1"></i>Reopen</button>' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-btn-red fu-act-delete" data-id="' + n.id + '">' +
                    '<i class="bi bi-trash3 me-1"></i>Delete</button>' +
                '</span>' +
              '</div>' +
              '<div class="fu-subject">' + esc(n.subject) + '</div>' +
              (n.details ? '<div class="fu-details">' + esc(n.details) + '</div>' : '') +
            '</div>';
    }

    function render() {
        var pending = (state.pending || []).filter(matches);
        var done = (state.done || []).filter(matches);
        var c = state.counts || {};

        $('fucTotal').textContent = c.total || 0;
        $('fucPending').textContent = c.pending || 0;
        $('fucDone').textContent = c.done || 0;
        $('fucOverdue').textContent = c.overdue || 0;

        $('fuPendingCount').textContent = c.pending || 0;
        $('fuDoneCount').textContent = c.done || 0;
        $('fuPendingBody').innerHTML = pending.length
            ? pending.map(pendingRow).join('')
            : '<div class="fu-card-empty">No pending follow-ups.</div>';
        $('fuDoneBody').innerHTML = done.length
            ? done.map(doneRow).join('')
            : '<div class="fu-card-empty">Nothing completed yet.</div>';
        $('fuPendingSub').textContent = (c.overdue || 0) > 0
            ? (c.overdue + ' overdue — alarm active.')
            : 'Open follow-up notes.';
        $('fuDoneSub').textContent = 'Follow-ups marked done.';

        renderBlocker();
    }

    function api(url, opts) {
        return fetch(url, Object.assign({ credentials: 'same-origin' }, opts || {}))
            .then(function (r) {
                return r.json().catch(function () { return {}; }).then(function (data) {
                    if (!r.ok) throw new Error(data.error || ('HTTP ' + r.status));
                    return data;
                });
            });
    }

    function showFormError(elId, message) {
        var el = $(elId);
        if (!el) return;
        el.textContent = message || '';
        el.style.display = message ? '' : 'none';
    }

    function refresh() {
        if (pollInFlight) return;
        pollInFlight = true;
        api('/client-follow-up/api/board').then(function (data) {
            state = data;
            render();
        }).catch(function () { /* transient — next poll retries */ })
          .then(function () { pollInFlight = false; });
    }

    // ------------------------------------------------------------ actions
    function post(url, body) {
        return api(url, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body || {}),
        });
    }

    function act(url, body, errEl) {
        if (errEl) showFormError(errEl, '');
        return post(url, body).then(function () {
            refresh();
            return true;
        }).catch(function (e) {
            if (errEl) showFormError(errEl, e.message || 'Failed.');
            else window.alert(e.message || 'Failed.');
            return false;
        });
    }

    function snoozeNote(id, timeValue, errEl) {
        if (!timeValue) {
            if (errEl) showFormError(errEl, 'Pick a new follow-up time.');
            return Promise.resolve(false);
        }
        return act('/client-follow-up/api/notes/' + id + '/snooze',
                   { follow_up_at: timeValue }, errEl);
    }

    function doneNote(id) {
        return act('/client-follow-up/api/notes/' + id + '/done', {});
    }

    // ------------------------------------------------------------ wiring
    function bindQuickChips(scope) {
        (scope || document).querySelectorAll('.fu-quick-chip[data-target]').forEach(function (chip) {
            chip.addEventListener('click', function () {
                fillQuick(chip.dataset.target,
                          parseInt(chip.dataset.min || '0', 10),
                          chip.dataset.tomorrow === '1');
            });
        });
    }

    function wireEvents() {
        // Card actions (delegated)
        $('fuPendingBody').addEventListener('click', function (e) {
            var btn = e.target.closest('button');
            if (!btn) return;
            var id = btn.dataset.id;
            if (btn.classList.contains('fu-act-done')) {
                doneNote(id);
            } else if (btn.classList.contains('fu-act-snooze')) {
                openSnooze(id);
            }
        });
        $('fuDoneBody').addEventListener('click', function (e) {
            var btn = e.target.closest('button');
            if (!btn) return;
            var id = btn.dataset.id;
            if (btn.classList.contains('fu-act-reopen')) {
                act('/client-follow-up/api/notes/' + id + '/reopen', {});
            } else if (btn.classList.contains('fu-act-delete')) {
                if (window.confirm('Permanently delete this note?')) {
                    act('/client-follow-up/api/notes/' + id + '/delete', {});
                }
            }
        });

        // Blocker actions (delegated) — the ONLY ways out of the alarm.
        $('fuBlockerList').addEventListener('click', function (e) {
            var chip = e.target.closest('.fu-quick-chip');
            if (chip) {
                var timeEl = document.querySelector('.fu-bn-time[data-id="' + chip.dataset.id + '"]');
                if (timeEl) {
                    var now = new Date();
                    var target;
                    if (chip.dataset.bnTomorrow === '1') {
                        target = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 9, 0, 0, 0);
                    } else {
                        target = new Date(now.getTime() + parseInt(chip.dataset.bnMin || '0', 10) * 60000);
                    }
                    timeEl.value = toLocalInput(target);
                }
                return;
            }
            var btn = e.target.closest('button');
            if (!btn) return;
            if (btn.classList.contains('fu-bn-snooze')) {
                var t = document.querySelector('.fu-bn-time[data-id="' + btn.dataset.id + '"]');
                snoozeNote(btn.dataset.id, t ? t.value : '');
            } else if (btn.classList.contains('fu-bn-done')) {
                doneNote(btn.dataset.id);
            }
        });
        $('fuSoundBtn').addEventListener('click', function () {
            var s = siren();
            if (!s) return;
            s.unlock().then(function () {
                s.start('followup');
                updateSoundButton();
            });
        });
        $('fuTestSirenBtn').addEventListener('click', function () {
            var s = siren();
            if (!s) return;
            s.unlock().then(function () {
                s.start('followup');
                updateSoundButton();
                setTimeout(function () { if (!blockerOn()) { s.stop('followup'); updateSoundButton(); } }, 3000);
            });
        });

        // Search
        $('fuSearch').addEventListener('input', function () {
            searchTerm = this.value.trim().toLowerCase();
            render();
        });

        // New Note modal
        $('fuNewBtn').addEventListener('click', function () {
            showFormError('fuNewError', '');
            $('fuSubject').value = '';
            $('fuDetails').value = '';
            $('fuClientInput').value = '';
            $('fuClientList').style.display = 'none';
            fillQuick('fuFollowUpAt', 60, false);
            bootstrap.Modal.getOrCreateInstance($('fuNewModal')).show();
        });
        $('fuSaveBtn').addEventListener('click', function () {
            var body = {
                client_name: $('fuClientInput').value.trim(),
                subject: $('fuSubject').value.trim(),
                details: $('fuDetails').value.trim(),
                follow_up_at: $('fuFollowUpAt').value,
            };
            if (!body.client_name) { showFormError('fuNewError', 'Client name is required.'); return; }
            if (!body.subject) { showFormError('fuNewError', 'What they asked for is required.'); return; }
            if (!body.follow_up_at) { showFormError('fuNewError', 'Pick a follow-up time.'); return; }
            showFormError('fuNewError', '');
            post('/client-follow-up/api/notes', body).then(function () {
                bootstrap.Modal.getInstance($('fuNewModal')).hide();
                refresh();
            }).catch(function (e) {
                showFormError('fuNewError', e.message || 'Failed to save.');
            });
        });

        // Snooze modal
        $('fuSnoozeSaveBtn').addEventListener('click', function () {
            snoozeNote(snoozeTargetId, $('fuSnoozeAt').value, 'fuSnoozeError')
                .then(function (ok) {
                    if (ok) bootstrap.Modal.getInstance($('fuSnoozeModal')).hide();
                });
        });
    }

    function openSnooze(id) {
        var n = (state.pending || []).filter(function (x) { return String(x.id) === String(id); })[0];
        if (!n) return;
        snoozeTargetId = id;
        $('fuSnoozeNo').textContent = n.note_no;
        $('fuSnoozeClient').textContent = n.client_name;
        $('fuSnoozeSubject').textContent = n.subject;
        showFormError('fuSnoozeError', '');
        fillQuick('fuSnoozeAt', 60, false);
        bootstrap.Modal.getOrCreateInstance($('fuSnoozeModal')).show();
    }

    // ------------------------------------------------- client combo box
    function wireCombo() {
        var input = $('fuClientInput');
        var list = $('fuClientList');
        var timerId = null;
        var active = false;

        function hide() { active = false; list.style.display = 'none'; }

        function show(rows) {
            if (!rows.length) { hide(); return; }
            active = true;
            list.innerHTML = rows.map(function (c) {
                return '<div class="fu-combo-item" data-name="' + esc(c.name) + '">' +
                    '<span>' + esc(c.name) + '</span>' +
                    '<small>' + esc(c.code || '') + '</small></div>';
            }).join('');
            list.style.display = 'block';
        }

        input.addEventListener('input', function () {
            if (timerId) clearTimeout(timerId);
            var q = this.value.trim();
            if (!q) { hide(); return; }
            timerId = setTimeout(function () {
                api('/client-follow-up/api/clients/search?q=' + encodeURIComponent(q))
                    .then(function (data) { show(data.clients || []); })
                    .catch(function () { hide(); });
            }, 220);
        });
        list.addEventListener('mousedown', function (e) {
            var item = e.target.closest('.fu-combo-item');
            if (!item) return;
            e.preventDefault();
            input.value = item.dataset.name || '';
            hide();
        });
        input.addEventListener('blur', function () { setTimeout(hide, 150); });
        input.addEventListener('focus', function () { if (active) list.style.display = 'block'; });
    }

    // ---------------------------------------------------------------- boot
    function boot() {
        bindQuickChips();
        wireEvents();
        wireCombo();
        refresh();
        timer = setInterval(function () {
            if (!document.hidden) refresh();
        }, POLL_MS);
        document.addEventListener('visibilitychange', function () {
            if (!document.hidden) refresh();
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
