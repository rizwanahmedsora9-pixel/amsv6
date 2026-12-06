/* Client Follow Up — board JS (private page; only the allowlisted user
 * ever reaches it — the server returns 403 for everyone else).
 *
 * Isolated tabs (Clients, Contractors, New Clients, plus custom tabs created
 * from the same page).  Each tab has its own counters, search filter, two big
 * cards (Pending / Completed), default name-entry mode (list vs free text),
 * and FULL-SCREEN blocking alarm + looping siren for overdue notes in that tab.
 */
(function () {
    'use strict';

    var POLL_MS = 10000;
    var LS_TAB_KEY = 'ams_fu_active_tab_id';
    var timer = null;
    var pollInFlight = false;
    var requestSeq = 0;

    var activeTabId = null;
    var activeTabSlug = null;
    var state = { active_tab: null, tabs: [], pending: [], done: [], overdue: [], counts: {}, now: null };
    var searchByTab = {};
    var modeByTab = {};

    var createTargetTabId = null;
    var snoozeTargetId = null;
    var snoozeTargetTabId = null;
    var tabEditId = null;
    var tabModalMode = 'free';
    var deleteTargetTab = null;
    var deleteRequiresForce = false;
    var missedTarget = null;

    // "Save in tab" chooser inside the New Note modal.  The options are rebuilt
    // from the live tab list (state.tabs) on every render, so tabs created,
    // renamed or deleted anywhere on the board appear here automatically.
    var NEW_TAB_VALUE = '__new__';
    var saveTabOptionsSignature = '';
    var tabForNoteInFlight = false;    // "+ New tab…" chosen inside New Note
    var tabModalOpenedForNote = false;
    var tabForNotePrevTabId = null;    // selection before "+ New tab…"
    var tabForNoteSavedId = null;      // tab just created for this note

    var alarmTimer = null;
    var blockerKey = '';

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

    // --------------------------------------------------- active tab storage
    function readStoredTabId() {
        try {
            var raw = window.localStorage.getItem(LS_TAB_KEY);
            var n = parseInt(raw || '', 10);
            return (n && n > 0) ? n : null;
        } catch (e) {
            return null;
        }
    }

    function writeStoredTabId(id) {
        try {
            if (id && id > 0) window.localStorage.setItem(LS_TAB_KEY, String(id));
            else window.localStorage.removeItem(LS_TAB_KEY);
        } catch (e) { /* ignore storage restrictions */ }
    }

    function readInitialTabFromUrl() {
        try {
            var params = new URLSearchParams(window.location.search || '');
            var rawId = params.get('tab_id');
            if (rawId && /^\d+$/.test(rawId.trim())) {
                var parsed = parseInt(rawId.trim(), 10);
                if (parsed > 0) {
                    activeTabId = parsed;
                    activeTabSlug = null;
                    return;
                }
            }
            var rawSlug = (params.get('tab') || '').trim();
            if (rawSlug) {
                activeTabSlug = rawSlug;
                activeTabId = null;
                return;
            }
        } catch (e) { /* ignore */ }
        activeTabId = readStoredTabId();
        activeTabSlug = null;
    }

    function syncUrlToTab(tab) {
        if (!tab) return;
        writeStoredTabId(tab.id);
        try {
            var url = new URL(window.location.href);
            url.searchParams.delete('tab_id');
            if (tab.slug) url.searchParams.set('tab', tab.slug);
            else url.searchParams.delete('tab');
            window.history.replaceState(null, '', url.pathname + url.search + url.hash);
        } catch (e) { /* ignore */ }
    }

    function currentTab() {
        if (state.active_tab) return state.active_tab;
        var tabs = state.tabs || [];
        if (activeTabId != null) {
            var hit = tabs.filter(function (t) { return String(t.id) === String(activeTabId); })[0];
            if (hit) return hit;
        }
        return tabs[0] || null;
    }

    function currentSearchTerm() {
        var key = activeTabId != null ? String(activeTabId) : '_';
        return (searchByTab[key] || '').trim().toLowerCase();
    }

    function syncSearchInputToTab() {
        var el = $('fuSearch');
        if (!el) return;
        var key = activeTabId != null ? String(activeTabId) : '_';
        var raw = searchByTab[key] || '';
        if (el.value !== raw) el.value = raw;
        var tab = currentTab();
        el.placeholder = tab
            ? ('Search inside ' + tab.name + '…')
            : 'Search note no / name / subject…';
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

    function renderBlocker() {
        var box = $('fuBlocker');
        var list = $('fuBlockerList');
        if (!box || !list) return;
        var overdue = state.overdue || [];
        if (!overdue.length) {
            blockerKey = '';
            box.classList.remove('fu-on');
            document.body.classList.remove('fu-blocked');
            alarmStop();
            return;
        }
        var tab = currentTab();
        var tabBadge = $('fuBlockerTab');
        if (tabBadge) {
            if (tab && tab.name) {
                tabBadge.textContent = tab.name;
                tabBadge.style.display = '';
            } else {
                tabBadge.style.display = 'none';
            }
        }
        var sub = $('fuBlockerSub');
        if (sub) {
            sub.textContent = tab
                ? ('Follow-up time(s) missed in "' + tab.name +
                   '". Snooze to a new time or mark done to unlock this tab.')
                : 'Follow-up time(s) missed. Snooze to a new time or mark done to continue.';
        }

        // Same tab + overdue set → keep the DOM (a poll must not wipe a time
        // the user is typing into an inline snooze picker).
        var key = (tab ? tab.id : '') + ':' + overdue.map(function (n) { return n.id; }).join(',');
        if (box.classList.contains('fu-on') && key === blockerKey && list.children.length) {
            return;
        }
        blockerKey = key;
        list.innerHTML = overdue.map(function (n) {
            var tid = n.tab_id != null ? n.tab_id : (tab ? tab.id : '');
            return '' +
                '<div class="fu-blocker-note" data-id="' + n.id + '" data-tab-id="' + esc(tid) + '">' +
                  '<div class="fu-bn-title">' + esc(n.note_no) + ' — ' + esc(n.client_name) + '</div>' +
                  '<div class="fu-bn-meta">' + esc(n.subject) + ' · due ' + esc(fmtWhen(n.follow_up_at)) + '</div>' +
                  '<div class="fu-blocker-actions">' +
                    '<input type="datetime-local" class="form-control fu-bn-time" data-id="' + n.id + '">' +
                    '<span class="fu-quick-chip" data-bn-min="15" data-id="' + n.id + '">+15m</span>' +
                    '<span class="fu-quick-chip" data-bn-min="60" data-id="' + n.id + '">+1h</span>' +
                    '<span class="fu-quick-chip" data-bn-min="180" data-id="' + n.id + '">+3h</span>' +
                    '<span class="fu-quick-chip" data-bn-tomorrow="1" data-id="' + n.id + '">Tomorrow 9:00</span>' +
                    '<button type="button" class="fu-btn fu-btn-amber fu-btn-sm fu-bn-snooze" data-id="' + n.id + '" data-tab-id="' + esc(tid) + '">' +
                      '<i class="bi bi-alarm me-1"></i>Snooze</button>' +
                    '<button type="button" class="fu-btn fu-btn-green fu-btn-sm fu-bn-done" data-id="' + n.id + '" data-tab-id="' + esc(tid) + '">' +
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

    // ------------------------------------------- "Save in tab" chooser
    // The New Note modal ASKs which tab to save in: a <select> rebuilt from
    // the live tab list every time tabs change (create / rename / delete /
    // poll refresh), defaulting to the board's active tab.  Choosing the
    // "+ New tab…" entry creates a tab first and then returns to the note
    // being written with the new tab pre-selected.
    function tabById(tabId) {
        var id = parseInt(tabId, 10);
        if (!(id > 0)) return null;
        var tabs = state.tabs || [];
        for (var i = 0; i < tabs.length; i++) {
            if (tabs[i].id === id) return tabs[i];
        }
        return null;
    }

    function updateClientFieldLabel(tab) {
        var lbl = $('fuClientFieldLabel');
        if (!lbl || !tab) return;
        var labelText = (tab.slug === 'clients') ? 'Client' : 'Name / Client';
        lbl.innerHTML = esc(labelText) + ' <span class="text-danger">*</span>';
    }

    function updateSaveTabHint(tab) {
        var hint = $('fuSaveTabHint');
        if (hint) {
            hint.textContent = tab
                ? ('This note will be saved in "' + tab.name + '" — with its own pending list, ' +
                   'counters and alarm. Pick a different tab above, or choose "+ New tab…" to create one now.')
                : 'No tabs available yet — choose "+ New tab…" to create one.';
        }
        var btn = $('fuSaveBtn');
        if (btn) {
            btn.innerHTML = '<i class="bi bi-check-lg me-1"></i> ' +
                (tab ? ('Save in "' + esc(tab.name) + '"') : 'Save Note');
        }
    }

    function renderSaveTabOptions(preferredId) {
        var el = $('fuSaveTabSelect');
        if (!el) return;
        var tabs = state.tabs || [];

        var desired = null;
        if (preferredId != null && preferredId !== '') {
            desired = parseInt(preferredId, 10);
        } else if (el.value && el.value !== NEW_TAB_VALUE) {
            desired = parseInt(el.value, 10);
        }
        if (!(desired > 0)) {
            desired = createTargetTabId || activeTabId ||
                (currentTab() ? currentTab().id : null) ||
                (tabs[0] ? tabs[0].id : null);
        }
        if (desired && !tabById(desired)) {
            // Selected tab was deleted elsewhere — fall back to the active
            // tab (when it still exists), otherwise the first tab.
            var active = currentTab();
            desired = (active && tabById(active.id) ? active.id : null) ||
                (tabs[0] ? tabs[0].id : null);
        }

        var signature = tabs.map(function (t) {
            var c = t.counts || {};
            return t.id + ':' + t.name + ':' + (c.pending || 0);
        }).join('|') + '::' + (desired || '');
        if (signature === saveTabOptionsSignature && el.options.length) return;
        saveTabOptionsSignature = signature;

        el.innerHTML = tabs.map(function (t) {
            var c = t.counts || {};
            var pend = c.pending || 0;
            var label = t.name + (pend > 0 ? ' (' + pend + ' pending)' : '');
            return '<option value="' + t.id + '"' +
                (t.id === desired ? ' selected' : '') + '>' + esc(label) + '</option>';
        }).join('') + '<option value="' + NEW_TAB_VALUE + '">+ New tab…</option>';
        if (desired) el.value = String(desired);
        updateSaveTabHint(tabById(desired));
    }

    function applySaveTabSelection(tabId, applyMode) {
        var tab = tabById(tabId) || currentTab();
        if (!tab) return null;
        createTargetTabId = tab.id;
        var badge = $('fuNewTabBadge');
        if (badge) badge.textContent = tab.name;
        updateClientFieldLabel(tab);
        updateSaveTabHint(tab);
        if (applyMode) {
            // Follow the chosen tab's remembered/default name-entry mode
            // (e.g. Contractors → free text, Clients → client list).
            var preferredMode = modeByTab[String(tab.id)] || tab.entry_mode || 'list';
            setClientMode(preferredMode, false);
        }
        return tab;
    }

    function reopenNewNoteModalAfterTab() {
        if (!tabForNoteInFlight) return;
        tabForNoteInFlight = false;
        tabModalOpenedForNote = false;
        var savedId = tabForNoteSavedId;
        tabForNoteSavedId = null;
        var prevId = tabForNotePrevTabId;
        tabForNotePrevTabId = null;
        if (savedId) {
            renderSaveTabOptions(savedId);
            applySaveTabSelection(savedId, true);
        } else if (prevId) {
            // Tab creation cancelled — back to the note with its previous tab.
            renderSaveTabOptions(prevId);
            applySaveTabSelection(prevId, false);
        }
        bootstrap.Modal.getOrCreateInstance($('fuNewModal')).show();
    }

    // ------------------------------------------------------------- render
    function renderTabs() {
        var bar = $('fuTabBar');
        if (!bar) return;
        var tabs = state.tabs || [];
        var active = currentTab();
        if (!tabs.length) {
            bar.innerHTML = '<span style="font-size:.82rem; color:var(--fu-text-muted); padding:.3rem .4rem;">No tabs.</span>';
            return;
        }
        bar.innerHTML = tabs.map(function (t) {
            var isActive = active && String(t.id) === String(active.id);
            var counts = t.counts || {};
            var pend = counts.pending || 0;
            var over = counts.overdue || 0;
            var pendCls = pend > 0 ? 'fu-tab-count has-pending' : 'fu-tab-count';
            var overBadge = over > 0
                ? '<span class="fu-tab-over" title="' + over + ' overdue alarm(s) in ' + esc(t.name) + '">' +
                    '<i class="bi bi-bell-fill"></i>' + over + '</span>'
                : '';
            return '' +
                '<button type="button" role="tab" id="fu-tab-' + t.id + '"' +
                  ' class="fu-tab' + (isActive ? ' active' : '') + '"' +
                  ' aria-selected="' + (isActive ? 'true' : 'false') + '"' +
                  ' data-tab-id="' + t.id + '" title="' + esc(t.name) + ' (' + pend + ' pending, ' + (counts.done || 0) + ' done)">' +
                  '<span class="fu-tab-label">' + esc(t.name) + '</span>' +
                  '<span class="' + pendCls + '" title="' + pend + ' pending">' + pend + '</span>' +
                  overBadge +
                '</button>';
        }).join('');

        var panel = $('fuTabPanel');
        if (panel && active) panel.setAttribute('aria-labelledby', 'fu-tab-' + active.id);

        var badge = $('fuActiveTabLabel');
        if (badge) {
            var span = badge.querySelector('span');
            if (span) span.textContent = active ? active.name : '—';
        }
        var editBtn = $('fuEditTabBtn');
        if (editBtn) editBtn.disabled = !active;
        var delBtn = $('fuDeleteTabBtn');
        if (delBtn) {
            var onlyOne = tabs.length <= 1;
            delBtn.disabled = !active || onlyOne;
            delBtn.title = onlyOne
                ? 'Cannot delete the last remaining tab'
                : ('Delete the "' + (active ? active.name : '') + '" tab');
        }
        var newBtn = $('fuNewBtn');
        if (newBtn) {
            newBtn.disabled = !active;
            newBtn.title = active
                ? ('New follow-up note — choose the tab to save in (defaults to ' + active.name + ')')
                : 'New Note';
        }
        // Auto-update the New Note "Save in tab" choices whenever the tab
        // list changes (created / renamed / deleted / poll refresh).
        renderSaveTabOptions();
    }

    function matches(n) {
        var from = $('fuMissedFrom').value, to = $('fuMissedTo').value;
        var only = $('fuMissedFilter').value === 'flagged';
        var day = (n.missed_at || '').slice(0, 10);
        if ((only || from || to) && (!day || (from && day < from) || (to && day > to))) return false;
        var term = currentSearchTerm();
        if (!term) return true;
        var hay = [n.note_no, n.client_name, n.subject, n.details].join(' ').toLowerCase();
        return hay.indexOf(term) !== -1;
    }

    function missedBadge(n) {
        return n.missed_at ? '<span class="fu-chip">Flagged ' + esc(n.missed_at.slice(0, 10)) + '</span>' : '';
    }
    function missedReason(n) {
        return n.missed_at ? '<div class="fu-details"><strong>Missed reason:</strong> ' + esc(n.missed_reason) + '</div>' : '';
    }
    function missedButtons(n) {
        return '<button type="button" class="fu-btn fu-btn-sm fu-act-missed" data-id="' + n.id + '">' +
            (n.missed_at ? 'Edit flag' : 'Flag missed') + '</button>' +
            (n.missed_at ? '<button type="button" class="fu-btn fu-btn-sm fu-act-unflag" data-id="' + n.id + '">Clear flag</button>' : '');
    }
    function renderMissedAnalysis() {
        var from = $('fuMissedFrom').value, to = $('fuMissedTo').value;
        if (from && to && from > to) {
            $('fuMissedAnalysis').textContent = 'Start date must be on or before end date.';
            return;
        }
        var all = (state.missed_analysis || []).filter(function (n) {
            var day = (n.missed_at || '').slice(0, 10);
            return day && (!from || day >= from) && (!to || day <= to);
        });
        var current = all.filter(function (n) { return String(n.tab_id) === String(activeTabId); });
        function reasons(rows) {
            var counts = Object.create(null);
            rows.forEach(function (n) { var r = n.reason || '(No reason)'; counts[r] = (counts[r] || 0) + 1; });
            var keys = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a] || a.localeCompare(b); });
            return keys.length ? keys.map(function (k) { return esc(k) + ' (' + counts[k] + ')'; }).join('; ') : 'None';
        }
        $('fuMissedAnalysis').innerHTML = '<div><strong>Current tab: ' + current.length + '</strong> — ' + reasons(current) + '</div>' +
            '<div><strong>All tabs: ' + all.length + '</strong> — ' + reasons(all) + '</div>';
    }
    function handleMissedAction(btn) {
        var id = btn.dataset.id;
        var note = (state.pending || []).concat(state.done || []).filter(function (n) { return String(n.id) === String(id); })[0];
        if (!note) return false;
        if (btn.classList.contains('fu-act-missed')) {
            missedTarget = {id: id, tabId: note.tab_id};
            $('fuMissedReason').value = note.missed_reason || '';
            showFormError('fuMissedError', '');
            bootstrap.Modal.getOrCreateInstance($('fuMissedModal')).show();
            return true;
        }
        if (btn.classList.contains('fu-act-unflag')) {
            if (window.confirm('Clear this flag? It will no longer appear in missed analysis.'))
                act('/client-follow-up/api/notes/' + id + '/missed', withTab({clear: true}, note.tab_id));
            return true;
        }
        return false;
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
                snoozeBadge + missedBadge(n) +
                '<span class="' + whenCls + '"><i class="bi bi-clock me-1"></i>' +
                  esc(fmtWhen(n.follow_up_at)) + (n.overdue ? ' — OVERDUE' : '') + '</span>' +
                '<span class="fu-row-actions">' +
                  missedButtons(n) +
                  '<button type="button" class="fu-btn fu-btn-sm fu-act-snooze" data-id="' + n.id + '">' +
                    '<i class="bi bi-alarm me-1"></i>Snooze</button>' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-btn-green fu-act-done" data-id="' + n.id + '">' +
                    '<i class="bi bi-check2-circle me-1"></i>Mark Done</button>' +
                '</span>' +
              '</div>' +
              '<div class="fu-subject">' + esc(n.subject) + '</div>' + missedReason(n) +
              (n.details ? '<div class="fu-details">' + esc(n.details) + '</div>' : '') +
            '</div>';
    }

    function doneRow(n) {
        return '' +
            '<div class="fu-row" data-id="' + n.id + '">' +
              '<div class="fu-row-top">' +
                '<span class="fu-no">' + esc(n.note_no) + '</span>' +
                '<span class="fu-client">' + esc(n.client_name) + '</span>' +
                missedBadge(n) + '<span class="fu-when"><i class="bi bi-check2-circle me-1"></i>' +
                  esc(fmtWhen(n.done_at)) + '</span>' +
                '<span class="fu-row-actions">' +
                  (n.missed_at ? missedButtons(n) : '') +
                  '<button type="button" class="fu-btn fu-btn-sm fu-act-reopen" data-id="' + n.id + '">' +
                    '<i class="bi bi-arrow-counterclockwise me-1"></i>Reopen</button>' +
                  '<button type="button" class="fu-btn fu-btn-sm fu-btn-red fu-act-delete" data-id="' + n.id + '">' +
                    '<i class="bi bi-trash3 me-1"></i>Delete</button>' +
                '</span>' +
              '</div>' +
              '<div class="fu-subject">' + esc(n.subject) + '</div>' + missedReason(n) +
              (n.details ? '<div class="fu-details">' + esc(n.details) + '</div>' : '') +
            '</div>';
    }

    function render() {
        renderTabs();
        syncSearchInputToTab();
        renderMissedAnalysis();

        var tab = currentTab();
        var tabLabel = tab ? tab.name : 'this tab';
        var term = currentSearchTerm();
        var filtering = term || $('fuMissedFilter').value === 'flagged' || $('fuMissedFrom').value || $('fuMissedTo').value;
        var pending = (state.pending || []).filter(matches);
        var done = (state.done || []).filter(matches);
        var c = state.counts || {};

        $('fucTotal').textContent = c.total || 0;
        $('fucPending').textContent = c.pending || 0;
        $('fucDone').textContent = c.done || 0;
        $('fucOverdue').textContent = c.overdue || 0;

        $('fuPendingCount').textContent = pending.length;
        $('fuDoneCount').textContent = done.length;
        $('fuPendingBody').innerHTML = pending.length
            ? pending.map(pendingRow).join('')
            : ('<div class="fu-card-empty">' +
               (filtering ? ('No pending notes match in ' + esc(tabLabel) + '.')
                     : ('No pending follow-ups in ' + esc(tabLabel) + '.')) +
               '</div>');
        $('fuDoneBody').innerHTML = done.length
            ? done.map(doneRow).join('')
            : ('<div class="fu-card-empty">' +
               (filtering ? ('No completed notes match in ' + esc(tabLabel) + '.')
                     : ('Nothing completed yet in ' + esc(tabLabel) + '.')) +
               '</div>');
        $('fuPendingSub').textContent = (c.overdue || 0) > 0
            ? (c.overdue + ' overdue in ' + tabLabel + ' — alarm active.')
            : ('Open follow-up notes in ' + tabLabel + '.');
        $('fuDoneSub').textContent = 'Completed follow-ups in ' + tabLabel + '.';

        renderBlocker();
    }

    function api(url, opts) {
        return fetch(url, Object.assign({ credentials: 'same-origin' }, opts || {}))
            .then(function (r) {
                return r.json().catch(function () { return {}; }).then(function (data) {
                    if (!r.ok) {
                        var err = new Error(data.error || ('HTTP ' + r.status));
                        err.status = r.status;
                        err.data = data;
                        throw err;
                    }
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

    function boardUrl() {
        if (activeTabId != null) {
            return '/client-follow-up/api/board?tab_id=' + encodeURIComponent(activeTabId);
        }
        if (activeTabSlug) {
            return '/client-follow-up/api/board?tab=' + encodeURIComponent(activeTabSlug);
        }
        return '/client-follow-up/api/board';
    }

    function refresh(force) {
        if (pollInFlight && !force) return;
        pollInFlight = true;
        var seq = ++requestSeq;
        var hadExplicit = (activeTabId != null || !!activeTabSlug);

        api(boardUrl()).then(function (data) {
            if (seq !== requestSeq) return;
            state = data;
            if (data.active_tab) {
                activeTabId = data.active_tab.id;
                activeTabSlug = data.active_tab.slug || null;
                syncUrlToTab(data.active_tab);
            }
            render();
        }).catch(function (err) {
            if (seq !== requestSeq) return;
            // If a bookmarked/stored tab was deleted elsewhere, fall back to default tab.
            if (err && err.status === 404 && hadExplicit) {
                activeTabId = null;
                activeTabSlug = null;
                writeStoredTabId(null);
                pollInFlight = false;
                refresh(true);
            }
            /* otherwise transient — next poll retries */
        }).then(function () {
            if (seq === requestSeq) pollInFlight = false;
        });
    }

    function switchTab(tabId) {
        var id = parseInt(tabId, 10);
        if (!id || id <= 0) return;
        if (activeTabId === id && state.active_tab && state.active_tab.id === id) return;
        activeTabId = id;
        activeTabSlug = null;
        var match = (state.tabs || []).filter(function (t) { return t.id === id; })[0];
        if (match) {
            state.active_tab = match;
            state.counts = match.counts || { pending: 0, done: 0, overdue: 0, total: 0 };
            syncUrlToTab(match);
        } else {
            state.counts = { pending: 0, done: 0, overdue: 0, total: 0 };
        }
        state.pending = [];
        state.done = [];
        state.overdue = [];
        renderTabs();
        syncSearchInputToTab();
        renderMissedAnalysis();
        $('fucTotal').textContent = state.counts.total || 0;
        $('fucPending').textContent = state.counts.pending || 0;
        $('fucDone').textContent = state.counts.done || 0;
        $('fucOverdue').textContent = state.counts.overdue || 0;
        $('fuPendingCount').textContent = state.counts.pending || 0;
        $('fuDoneCount').textContent = state.counts.done || 0;
        $('fuPendingBody').innerHTML = '<div class="fu-card-empty">Loading…</div>';
        $('fuDoneBody').innerHTML = '<div class="fu-card-empty">Loading…</div>';
        refresh(true);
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
            refresh(true);
            return true;
        }).catch(function (e) {
            if (errEl) showFormError(errEl, e.message || 'Failed.');
            else window.alert(e.message || 'Failed.');
            return false;
        });
    }

    function withTab(body, explicitTabId) {
        var tid = explicitTabId != null && explicitTabId !== ''
            ? parseInt(explicitTabId, 10)
            : activeTabId;
        if (tid && tid > 0) return Object.assign({}, body || {}, { tab_id: tid });
        return Object.assign({}, body || {});
    }

    function snoozeNote(id, timeValue, errEl, tabId) {
        if (!timeValue) {
            if (errEl) showFormError(errEl, 'Pick a new follow-up time.');
            else window.alert('Pick a new follow-up time.');
            return Promise.resolve(false);
        }
        return act('/client-follow-up/api/notes/' + id + '/snooze',
                   withTab({ follow_up_at: timeValue }, tabId), errEl);
    }

    function doneNote(id, tabId) {
        return act('/client-follow-up/api/notes/' + id + '/done',
                   withTab({}, tabId));
    }

    // --------------------------------------------------------- tab modals
    function setTabModalMode(mode) {
        tabModalMode = (mode === 'list') ? 'list' : 'free';
        $('fuTabModeFreeBtn').classList.toggle('active', tabModalMode === 'free');
        $('fuTabModeListBtn').classList.toggle('active', tabModalMode === 'list');
    }

    function openNewTabModal() {
        tabEditId = null;
        $('fuTabModalTitle').innerHTML = '<i class="bi bi-folder-plus me-2"></i>New Tab';
        $('fuTabSaveBtn').innerHTML = '<i class="bi bi-check-lg me-1"></i> Create Tab';
        $('fuTabName').value = '';
        setTabModalMode('free');
        showFormError('fuTabError', '');
        bootstrap.Modal.getOrCreateInstance($('fuTabModal')).show();
    }

    function openEditTabModal() {
        var tab = currentTab();
        if (!tab) return;
        tabEditId = tab.id;
        $('fuTabModalTitle').innerHTML = '<i class="bi bi-pencil me-2"></i>Rename / Edit Tab';
        $('fuTabSaveBtn').innerHTML = '<i class="bi bi-check-lg me-1"></i> Save Changes';
        $('fuTabName').value = tab.name || '';
        setTabModalMode(tab.entry_mode || 'free');
        showFormError('fuTabError', '');
        bootstrap.Modal.getOrCreateInstance($('fuTabModal')).show();
    }

    function saveTabModal() {
        var name = $('fuTabName').value.replace(/\s+/g, ' ').trim();
        if (!name) {
            showFormError('fuTabError', 'Tab name is required.');
            $('fuTabName').focus();
            return;
        }
        var btn = $('fuTabSaveBtn');
        btn.disabled = true;
        showFormError('fuTabError', '');

        var isEdit = tabEditId != null;
        var url = isEdit
            ? ('/client-follow-up/api/tabs/' + tabEditId + '/update')
            : '/client-follow-up/api/tabs';
        post(url, { name: name, entry_mode: tabModalMode }).then(function (data) {
            bootstrap.Modal.getOrCreateInstance($('fuTabModal')).hide();
            var saved = data.tab;
            var forNote = tabForNoteInFlight && !isEdit && !!saved;
            if (saved) {
                if (isEdit) {
                    // Apply the newly saved default mode on this tab.
                    delete modeByTab[String(saved.id)];
                } else {
                    searchByTab[String(saved.id)] = '';
                }
                if (forNote) {
                    // Created from inside the New Note modal ("+ New tab…"):
                    // stay on the current board tab, remember the new tab as
                    // the note's chosen tab, and return to the note when the
                    // tab modal finishes hiding (hidden.bs.modal handler).
                    tabForNoteSavedId = saved.id;
                    setTimeout(reopenNewNoteModalAfterTab, 700); // fallback if hidden event is missed
                } else {
                    activeTabId = saved.id;
                    activeTabSlug = saved.slug || null;
                    syncUrlToTab(saved);
                }
            }
            if (data.tabs) state.tabs = data.tabs;
            if (forNote) renderSaveTabOptions(tabForNoteSavedId);
            refresh(true);
        }).catch(function (e) {
            showFormError('fuTabError', e.message || 'Failed to save tab.');
        }).then(function () {
            btn.disabled = false;
        });
    }

    function renderDeleteTabWarning(tab, overrideTotal) {
        var c = (tab && tab.counts) ? tab.counts : {};
        var total = overrideTotal != null ? overrideTotal : (c.total || 0);
        var msg = $('fuDeleteTabMsg');
        var btn = $('fuDeleteTabConfirmBtn');
        deleteRequiresForce = total > 0;

        if (total <= 0) {
            msg.className = 'mb-1';
            msg.textContent = 'This tab is empty. Deleting it will not affect any other tab.';
            btn.innerHTML = '<i class="bi bi-trash3 me-1"></i> Delete Tab';
        } else {
            msg.className = 'fu-warn-box mb-1';
            var detail = (overrideTotal == null)
                ? ((c.pending || 0) + ' pending and ' + (c.done || 0) + ' completed note(s) (' + total + ' total)')
                : (total + ' note(s)');
            msg.textContent = 'This tab has ' + detail + '. Deleting it will permanently remove ONLY the notes inside "' +
                tab.name + '". All other tabs will stay completely untouched.';
            btn.innerHTML = '<i class="bi bi-trash3 me-1"></i> Delete Tab & ' + total + ' Note' + (total === 1 ? '' : 's');
        }
    }

    function openDeleteTabModal() {
        var tab = currentTab();
        if (!tab || (state.tabs || []).length <= 1) return;
        deleteTargetTab = tab;
        $('fuDeleteTabName').textContent = tab.name;
        showFormError('fuDeleteTabError', '');
        renderDeleteTabWarning(tab, null);
        bootstrap.Modal.getOrCreateInstance($('fuDeleteTabModal')).show();
    }

    function confirmDeleteTab() {
        if (!deleteTargetTab) return;
        var target = deleteTargetTab;
        var btn = $('fuDeleteTabConfirmBtn');
        btn.disabled = true;
        showFormError('fuDeleteTabError', '');

        post('/client-follow-up/api/tabs/' + target.id + '/delete', {
            force: deleteRequiresForce === true,
        }).then(function (data) {
            bootstrap.Modal.getOrCreateInstance($('fuDeleteTabModal')).hide();
            delete searchByTab[String(target.id)];
            delete modeByTab[String(target.id)];
            deleteTargetTab = null;
            if (data.tabs) state.tabs = data.tabs;
            activeTabId = data.fallback_tab_id || null;
            activeTabSlug = null;
            refresh(true);
        }).catch(function (e) {
            if (e && e.data && e.data.requires_force && e.data.note_count > 0) {
                renderDeleteTabWarning(target, e.data.note_count);
                showFormError('fuDeleteTabError', 'New notes were found in this tab — click again to permanently delete them.');
            } else {
                showFormError('fuDeleteTabError', e.message || 'Failed to delete tab.');
            }
        }).then(function () {
            btn.disabled = false;
        });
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
        // Tab bar click (delegated)
        $('fuTabBar').addEventListener('click', function (e) {
            var tabBtn = e.target.closest('.fu-tab[data-tab-id]');
            if (!tabBtn) return;
            switchTab(tabBtn.dataset.tabId);
        });
        $('fuNewTabBtn').addEventListener('click', openNewTabModal);
        $('fuEditTabBtn').addEventListener('click', openEditTabModal);
        $('fuDeleteTabBtn').addEventListener('click', openDeleteTabModal);

        // Tab Create / Edit modal
        $('fuTabModeFreeBtn').addEventListener('click', function () { setTabModalMode('free'); });
        $('fuTabModeListBtn').addEventListener('click', function () { setTabModalMode('list'); });
        $('fuTabSaveBtn').addEventListener('click', saveTabModal);
        $('fuTabName').addEventListener('keydown', function (e) {
            if (e.key === 'Enter') { e.preventDefault(); saveTabModal(); }
        });
        $('fuTabModal').addEventListener('shown.bs.modal', function () {
            var input = $('fuTabName');
            input.focus();
            if (tabEditId != null && input.select) input.select();
        });

        // Delete Tab modal
        $('fuDeleteTabConfirmBtn').addEventListener('click', confirmDeleteTab);

        // Card actions (delegated — always scoped to activeTabId)
        $('fuPendingBody').addEventListener('click', function (e) {
            var btn = e.target.closest('button');
            if (!btn) return;
            var id = btn.dataset.id;
            if (handleMissedAction(btn)) return;
            if (btn.classList.contains('fu-act-done')) {
                doneNote(id, activeTabId);
            } else if (btn.classList.contains('fu-act-snooze')) {
                openSnooze(id);
            }
        });
        $('fuDoneBody').addEventListener('click', function (e) {
            var btn = e.target.closest('button');
            if (!btn) return;
            var id = btn.dataset.id;
            if (handleMissedAction(btn)) return;
            if (btn.classList.contains('fu-act-reopen')) {
                act('/client-follow-up/api/notes/' + id + '/reopen', withTab({}, activeTabId));
            } else if (btn.classList.contains('fu-act-delete')) {
                if (window.confirm('Permanently delete this note?')) {
                    act('/client-follow-up/api/notes/' + id + '/delete', withTab({}, activeTabId));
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
            var noteTabId = btn.dataset.tabId || activeTabId;
            if (btn.classList.contains('fu-bn-snooze')) {
                var t = document.querySelector('.fu-bn-time[data-id="' + btn.dataset.id + '"]');
                snoozeNote(btn.dataset.id, t ? t.value : '', null, noteTabId);
            } else if (btn.classList.contains('fu-bn-done')) {
                doneNote(btn.dataset.id, noteTabId);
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

        ['fuMissedFilter', 'fuMissedFrom', 'fuMissedTo'].forEach(function (id) {
            $(id).addEventListener('change', render);
        });
        $('fuMissedReset').addEventListener('click', function () {
            $('fuMissedFilter').value = 'all'; $('fuMissedFrom').value = ''; $('fuMissedTo').value = '';
            render();
        });
        $('fuMissedSave').addEventListener('click', function () {
            if (!missedTarget) return;
            var reason = $('fuMissedReason').value.trim();
            if (!reason) { showFormError('fuMissedError', 'Please enter a reason or observation.'); return; }
            var btn = this; btn.disabled = true;
            post('/client-follow-up/api/notes/' + missedTarget.id + '/missed',
                withTab({reason: reason}, missedTarget.tabId)).then(function () {
                    bootstrap.Modal.getOrCreateInstance($('fuMissedModal')).hide();
                    refresh(true);
                }).catch(function (err) { showFormError('fuMissedError', err.message); })
                .then(function () { btn.disabled = false; });
        });

        // Search (isolated per tab)
        $('fuSearch').addEventListener('input', function () {
            var key = activeTabId != null ? String(activeTabId) : '_';
            searchByTab[key] = this.value;
            render();
        });

        // New Note modal — ASKs which tab to save in (the "Save in tab"
        // select defaults to the active tab and auto-updates with new tabs).
        $('fuNewBtn').addEventListener('click', function () {
            var tab = currentTab();
            if (!tab) return;
            createTargetTabId = tab.id;
            showFormError('fuNewError', '');
            $('fuSubject').value = '';
            $('fuDetails').value = '';
            $('fuClientInput').value = '';
            clientPick = null;
            renderSaveTabOptions(tab.id);
            applySaveTabSelection(tab.id, true);
            fillQuick('fuFollowUpAt', 60, false);
            bootstrap.Modal.getOrCreateInstance($('fuNewModal')).show();
        });

        // "Save in tab" chooser inside the New Note modal.
        $('fuSaveTabSelect').addEventListener('change', function () {
            var val = this.value;
            if (val === NEW_TAB_VALUE) {
                // Create a tab first, then come back to this very note with
                // the new tab selected (typed fields are preserved).
                tabForNotePrevTabId = createTargetTabId;
                tabForNoteSavedId = null;
                tabForNoteInFlight = true;
                tabModalOpenedForNote = false;
                if (tabForNotePrevTabId != null) this.value = String(tabForNotePrevTabId);
                bootstrap.Modal.getOrCreateInstance($('fuNewModal')).hide();
                setTimeout(function () {
                    if (tabForNoteInFlight && !tabModalOpenedForNote) {
                        tabModalOpenedForNote = true;
                        openNewTabModal();
                    }
                }, 700); // fallback if hidden.bs.modal is missed
                return;
            }
            var tid = parseInt(val, 10);
            if (tid > 0) applySaveTabSelection(tid, true);
        });

        // New Note hidden → open the tab creator (after its transition).
        $('fuNewModal').addEventListener('hidden.bs.modal', function () {
            if (tabForNoteInFlight && !tabModalOpenedForNote) {
                tabModalOpenedForNote = true;
                openNewTabModal();
            }
        });

        // Tab creator hidden → return to the New Note being written.
        $('fuTabModal').addEventListener('hidden.bs.modal', reopenNewNoteModalAfterTab);
        $('fuSaveBtn').addEventListener('click', function () {
            var client = clientFieldBody();
            if (!client.ok) { showFormError('fuNewError', client.error); return; }
            // The tab the user picked in "Save this follow-up in tab".
            var saveTabId = parseInt(($('fuSaveTabSelect') || {}).value, 10);
            if (!(saveTabId > 0)) {
                showFormError('fuNewError',
                    'Choose a tab to save this follow-up in — or pick "+ New tab…" to create one.');
                return;
            }
            createTargetTabId = saveTabId;
            var body = withTab(Object.assign({}, client.body, {
                subject: $('fuSubject').value.trim(),
                details: $('fuDetails').value.trim(),
                follow_up_at: $('fuFollowUpAt').value,
            }), saveTabId);
            if (!body.subject) { showFormError('fuNewError', 'What they asked for is required.'); return; }
            if (!body.follow_up_at) { showFormError('fuNewError', 'Pick a follow-up time.'); return; }
            var btn = $('fuSaveBtn');
            btn.disabled = true;
            showFormError('fuNewError', '');
            post('/client-follow-up/api/notes', body).then(function (data) {
                bootstrap.Modal.getOrCreateInstance($('fuNewModal')).hide();
                var savedTabId = (data && data.note && data.note.tab_id) || saveTabId;
                if (String(savedTabId) !== String(activeTabId)) {
                    // Saved into a different tab than the one being viewed:
                    // switch the board to it so the new note is right there.
                    delete searchByTab[String(savedTabId)];
                    switchTab(savedTabId);
                } else {
                    refresh(true);
                }
            }).catch(function (e) {
                showFormError('fuNewError', e.message || 'Failed to save.');
                // e.g. the chosen tab was deleted elsewhere — rebuild the
                // "Save in tab" choices from the fresh tab list.
                if (e && e.status === 404) refresh(true);
            }).then(function () {
                btn.disabled = false;
            });
        });

        // Snooze modal
        $('fuSnoozeSaveBtn').addEventListener('click', function () {
            var btn = $('fuSnoozeSaveBtn');
            btn.disabled = true;
            snoozeNote(snoozeTargetId, $('fuSnoozeAt').value, 'fuSnoozeError', snoozeTargetTabId)
                .then(function (ok) {
                    if (ok) bootstrap.Modal.getOrCreateInstance($('fuSnoozeModal')).hide();
                })
                .then(function () {
                    btn.disabled = false;
                });
        });
    }

    function openSnooze(id) {
        var n = (state.pending || []).filter(function (x) { return String(x.id) === String(id); })[0];
        if (!n) return;
        var tab = currentTab();
        snoozeTargetId = id;
        snoozeTargetTabId = n.tab_id != null ? n.tab_id : (tab ? tab.id : activeTabId);
        $('fuSnoozeNo').textContent = n.note_no;
        $('fuSnoozeClient').textContent = n.client_name;
        $('fuSnoozeSubject').textContent = n.subject;
        var badge = $('fuSnoozeTabBadge');
        if (badge) {
            var label = n.tab_name || (tab ? tab.name : '');
            badge.textContent = label;
            badge.style.display = label ? '' : 'none';
        }
        showFormError('fuSnoozeError', '');
        fillQuick('fuSnoozeAt', 60, false);
        bootstrap.Modal.getOrCreateInstance($('fuSnoozeModal')).show();
    }

    // ------------------------------------------------- client entry field
    // Two modes behind a toggle (remembered independently per tab):
    //   'list' — searchable LIST-STYLE combo box over the existing clients
    //            (browse on focus, live filter, ↑↓/Enter keyboard picking);
    //   'free' — plain text for a brand-new prospect / contractor / custom entry.
    var clientMode = 'list';
    var clientPick = null;             // {id, code, name} when a row was clicked
    var comboRows = [];                // last rendered rows (for exact-match pick)
    var comboActiveIdx = -1;
    var comboTimer = null;
    var comboHideTimer = null;

    var CLIENT_HINTS = {
        list: 'Searchable list — click a client to pick it (↑ ↓ to move, Enter to select).',
        free: 'Plain text — not linked to any existing client master record.',
    };
    var CLIENT_PLACEHOLDERS = {
        list: 'Type to search the client list…',
        free: 'Type the name (contractor, new client, prospect)…',
    };

    function comboListEl() { return $('fuClientList'); }

    function hideCombo() {
        var list = comboListEl();
        if (list) list.style.display = 'none';
        comboActiveIdx = -1;
    }

    function setClientMode(mode, remember) {
        clientMode = (mode === 'free') ? 'free' : 'list';
        if (remember !== false && createTargetTabId != null) {
            modeByTab[String(createTargetTabId)] = clientMode;
        }
        $('fuModeListBtn').classList.toggle('active', clientMode === 'list');
        $('fuModeFreeBtn').classList.toggle('active', clientMode === 'free');
        $('fuClientInput').placeholder = CLIENT_PLACEHOLDERS[clientMode];
        $('fuClientHint').textContent = CLIENT_HINTS[clientMode];
        if (clientMode === 'free') {
            clientPick = null;
            hideCombo();
        } else {
            // Back to combo mode → refresh the list so picking is one click away.
            loadCombo($('fuClientInput').value.trim());
        }
    }

    function renderCombo(rows) {
        var list = comboListEl();
        comboRows = rows || [];
        comboActiveIdx = -1;
        if (!comboRows.length) {
            list.innerHTML = '<div class="fu-combo-empty">No client matches — ' +
                'switch to “Free text (new prospect)” to use this name.</div>';
            list.style.display = 'block';
            return;
        }
        list.innerHTML = comboRows.map(function (c, i) {
            var picked = clientPick && String(clientPick.id) === String(c.id);
            return '<div class="fu-combo-item' + (picked ? ' fu-combo-picked' : '') +
                '" data-idx="' + i + '" data-id="' + c.id + '" data-name="' + esc(c.name) +
                '" data-code="' + esc(c.code || '') + '">' +
                '<span>' + esc(c.name) + '</span>' +
                '<small>' + esc(c.code || '') + '</small></div>';
        }).join('');
        list.style.display = 'block';
    }

    function loadCombo(q) {
        if (clientMode !== 'list') return;
        if (comboTimer) clearTimeout(comboTimer);
        comboTimer = setTimeout(function () {
            api('/client-follow-up/api/clients/search?q=' + encodeURIComponent(q || ''))
                .then(function (data) {
                    if (clientMode === 'list') renderCombo(data.clients || []);
                })
                .catch(function () { hideCombo(); });
        }, q ? 200 : 0);
    }

    function pickComboItem(item) {
        if (!item) return;
        var idx = parseInt(item.dataset.idx, 10);
        clientPick = {
            id: item.dataset.id,
            code: item.dataset.code || '',
            name: item.dataset.name || '',
        };
        $('fuClientInput').value = clientPick.name;
        if (!isNaN(idx) && comboRows[idx]) renderCombo(comboRows);
        hideCombo();
    }

    function moveComboActive(delta) {
        var list = comboListEl();
        if (!list || list.style.display === 'none' || !comboRows.length) return;
        comboActiveIdx = (comboActiveIdx + delta + comboRows.length) % comboRows.length;
        list.querySelectorAll('.fu-combo-item').forEach(function (el, i) {
            el.classList.toggle('fu-combo-active', i === comboActiveIdx);
            if (i === comboActiveIdx && el.scrollIntoView) {
                el.scrollIntoView({ block: 'nearest' });
            }
        });
    }

    function wireClientEntry() {
        var input = $('fuClientInput');
        var list = comboListEl();

        $('fuModeListBtn').addEventListener('click', function () { setClientMode('list', true); });
        $('fuModeFreeBtn').addEventListener('click', function () { setClientMode('free', true); });

        input.addEventListener('focus', function () {
            if (clientMode !== 'list') return;
            if (comboHideTimer) { clearTimeout(comboHideTimer); comboHideTimer = null; }
            loadCombo(input.value.trim());
        });
        input.addEventListener('input', function () {
            if (clientMode !== 'list') return;
            if (clientPick && this.value.trim() !== clientPick.name) clientPick = null;
            loadCombo(this.value.trim());
        });
        input.addEventListener('keydown', function (e) {
            if (clientMode !== 'list') return;
            var visible = list.style.display !== 'none';
            if (e.key === 'ArrowDown') { e.preventDefault(); if (!visible) loadCombo(this.value.trim()); else moveComboActive(1); }
            else if (e.key === 'ArrowUp') { e.preventDefault(); if (visible) moveComboActive(-1); }
            else if (e.key === 'Enter') {
                if (visible && comboActiveIdx >= 0) {
                    e.preventDefault();
                    pickComboItem(list.querySelectorAll('.fu-combo-item')[comboActiveIdx]);
                }
            } else if (e.key === 'Escape') { hideCombo(); }
        });
        // mousedown (not click) so the input's blur does not close the list first.
        list.addEventListener('mousedown', function (e) {
            var item = e.target.closest('.fu-combo-item');
            if (!item) return;
            e.preventDefault();
            pickComboItem(item);
        });
        input.addEventListener('blur', function () {
            comboHideTimer = setTimeout(hideCombo, 160);
        });
    }

    /* Resolve the client field for Save.  Returns {ok, body} or {ok:false, error}.
     * list mode → an exact list match auto-counts as a pick; anything else must
     *             be picked from the list (or the user switches to free text). */
    function clientFieldBody() {
        var raw = $('fuClientInput').value.trim();
        if (!raw) return { ok: false, error: 'Name is required.' };
        if (clientMode === 'free') {
            return { ok: true, body: { client_name: raw, client_code: '', client_ref_id: null } };
        }
        if (clientPick && clientPick.name === raw) {
            return { ok: true, body: { client_name: raw, client_code: clientPick.code,
                                       client_ref_id: parseInt(clientPick.id, 10) || null } };
        }
        var match = comboRows.filter(function (c) { return c.name === raw; })[0];
        if (match) {
            return { ok: true, body: { client_name: raw, client_code: match.code || '',
                                       client_ref_id: match.id } };
        }
        return { ok: false, error: 'Click a client from the list to pick it — or switch to ' +
                 '“Free text (new prospect)” if this name is not in the client list.' };
    }

    // ---------------------------------------------------------------- boot
    function boot() {
        readInitialTabFromUrl();
        bindQuickChips();
        wireEvents();
        wireClientEntry();
        refresh(true);
        timer = setInterval(function () {
            if (!document.hidden) refresh(false);
        }, POLL_MS);
        document.addEventListener('visibilitychange', function () {
            if (!document.hidden) refresh(false);
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', boot);
    } else {
        boot();
    }
})();
