/* Tasker board — isolated tracking page.
 *
 * Talks ONLY to /tasker/api/*.  No other AMS module is read or written.
 * Alarm: looping Web Audio beep while any deadline is overdue; it stops only
 * when an admin resets the missed deadline (or the board reports none).
 */
(function () {
    'use strict';
    window.TASKER_PAGE_ACTIVE = true;

    var board = { counters: {}, tasks: [], is_admin: false };
    var filter = 'all';
    var searchQ = '';
    var expanded = {};
    var selected = {};          // task id -> true (ticked rows, admin cleanup)
    var detailData = {};        // task id -> full detail payload (items + timeline)
    var movedId = null;         // task id just delivered — green flash in Completed
    var salePick = null;        // sale-type key chosen in the Open in Sale modal
    var pollTimer = null;
    var tickTimer = null;
    var cleanNoticeUntil = 0;
    var cleanNoticeText = '';

    // ------------------------------------------------------------------ dom
    function $(id) { return document.getElementById(id); }
    function findTask(id) {
        for (var i = 0; i < board.tasks.length; i++) {
            if (String(board.tasks[i].id) === String(id)) return board.tasks[i];
        }
        return null;
    }
    function selectedIds() {
        return Object.keys(selected).filter(function (k) { return selected[k]; }).map(Number);
    }
    function setText(id, value) {
        var el = $(id);
        if (el) el.textContent = value;
    }
    // The delete chrome only exists for admins, so every lookup here is
    // null-safe: on a plain user's page the elements are simply absent.
    function updateSelectionUI() {
        var ids = selectedIds();
        setText('tkSelCount', ids.length);
        setText('tkCleanSelCount', ids.length);
        var selectedBtn = $('tkCleanSelectedBtn');
        if (selectedBtn) selectedBtn.style.display = (board.is_admin && ids.length) ? '' : 'none';
        var deleteBtn = $('tkDeleteSelectedBtn');
        if (deleteBtn) deleteBtn.disabled = ids.length === 0;
        var boxes = document.querySelectorAll('.tk-select');
        var allChecked = boxes.length > 0;
        boxes.forEach(function (cb) { if (!cb.checked) allChecked = false; });
        var all = $('tkSelectAll');
        if (all) { all.checked = allChecked; all.disabled = boxes.length === 0; }
    }
    function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
            return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
    }
    function fmtWhen(value) {
        if (!value) return '—';
        return String(value).replace('T', ' ').slice(0, 16);
    }

    // ---------------------------------------------------------------- sound
    var alarmTimer = null;
    function alarmStart() {
        if (window.AMSTaskerSiren) window.AMSTaskerSiren.start('board');
        updateSoundButton();
        if (alarmTimer) return;
        // Browsers only allow audio after a user gesture — keep retrying.
        alarmTimer = setInterval(function () {
            if (window.AMSTaskerSiren) window.AMSTaskerSiren.start('board');
            updateSoundButton();
        }, 1000);
    }
    function alarmStop() {
        if (alarmTimer) { clearInterval(alarmTimer); alarmTimer = null; }
        if (window.AMSTaskerSiren) window.AMSTaskerSiren.stop('board');
        updateSoundButton();
    }
    function updateSoundButton() {
        var btn = $('tkSoundBtn');
        if (!btn) return;
        var on = window.AMSTaskerSiren && window.AMSTaskerSiren.isRunning();
        btn.style.display = on ? 'none' : '';
        btn.innerHTML = on
            ? '<i class="bi bi-volume-up-fill me-1"></i> Siren ON'
            : '<i class="bi bi-volume-mute-fill me-1"></i> Enable siren';
    }
    // Browsers block audio until the first interaction — unlock on any click/key.
    ['pointerdown', 'keydown'].forEach(function (ev) {
        document.addEventListener(ev, function () {
            if (!window.AMSTaskerSiren || !alarmTimer) return;
            window.AMSTaskerSiren.unlock().then(function () {
                window.AMSTaskerSiren.start('board');
                updateSoundButton();
            });
        }, { passive: true });
    });

    // ------------------------------------------------------------- countdown
    function fmtDelta(ms) {
        var neg = ms < 0; ms = Math.abs(ms);
        var m = Math.floor(ms / 60000);
        var d = Math.floor(m / 1440); m -= d * 1440;
        var h = Math.floor(m / 60); m -= h * 60;
        var s = Math.floor((ms % 60000) / 1000);
        var out = d > 0 ? (d + 'd ' + h + 'h') : (h > 0 ? (h + 'h ' + m + 'm') : (m + 'm ' + s + 's'));
        return neg ? ('+' + out + ' OVERDUE') : ('− ' + out);
    }
    function tick() {
        var now = Date.now();
        var anyLiveOverdue = false;
        document.querySelectorAll('.tk-count[data-dl]').forEach(function (el) {
            var dl = Date.parse(el.getAttribute('data-dl'));
            if (isNaN(dl)) { el.textContent = '—'; return; }
            if (dl < now && el.getAttribute('data-live-alarm') === '1') anyLiveOverdue = true;
            var txt = fmtDelta(dl - now);
            el.textContent = txt;
            el.classList.toggle('tk-count-danger', dl < now);
            el.classList.toggle('tk-count-warn', dl >= now && (dl - now) < 30 * 60000);
        });
        // Start the siren the second a live deadline passes, without waiting
        // for the next board poll.
        if (anyLiveOverdue) alarmStart();
    }

    // ----------------------------------------------------------------- api
    function api(url, opts) {
        opts = opts || {};
        if (opts.body) {
            opts.headers = { 'Content-Type': 'application/json' };
            opts.body = JSON.stringify(opts.body);
        }
        return fetch(url, opts).then(function (r) {
            return r.json().catch(function () { return {}; }).then(function (data) {
                if (!r.ok) {
                    var err = new Error((data && data.error) || 'Request failed (' + r.status + ')');
                    err.status = r.status;
                    throw err;
                }
                return data;
            });
        });
    }

    // --------------------------------------------------------------- board
    function statusChip(t) {
        var chips = '<span class="tk-chip tk-chip-' + esc(t.status) + '">' + esc(t.status) + '</span> ';
        if (t.note_overdue) chips += '<span class="tk-chip tk-chip-OVERDUE">NOTE LATE</span> ';
        if (t.delivery_overdue) chips += '<span class="tk-chip tk-chip-OVERDUE">DELIVERY LATE</span>';
        return chips;
    }
    function itemsSummary(t) {
        var items = t.items || [];
        if (!items.length) return '—';
        var first = items[0];
        var txt = esc(first.material_name) + ' ×' + esc(first.qty) + ' ' + esc(first.unit || '');
        txt += ' <span class="text-secondary">(wty: ' + esc(first.warranty || 'n/a') + ')</span>';
        if (items.length > 1) {
            txt += ' <span class="tk-link tk-detail-toggle" data-id="' + t.id + '">+' + (items.length - 1) + ' more</span>';
        }
        return txt;
    }
    function lastAction(t) {
        var s = t.stamps || {};
        var order = [
            ['delivered_at', 'Delivered', s.delivered_by],
            ['dispatched_at', 'Dispatched', s.dispatched_by],
            ['loaded_at', 'Loaded', s.loaded_by],
            ['noted_at', 'Noted', s.noted_by],
        ];
        for (var i = 0; i < order.length; i++) {
            if (s[order[i][0]]) {
                return esc(order[i][1] + ' by ' + (order[i][2] || '?')) +
                    ' · ' + esc(fmtWhen(s[order[i][0]]));
            }
        }
        if (t.status === 'CANCELLED') {
            return esc('Cancelled by ' + (t.cancelled_by || '?')) + ' · ' + esc(fmtWhen(t.cancelled_at));
        }
        return esc('Created by ' + (t.created_by || '?')) + ' · ' + esc(fmtWhen(t.created_at));
    }
    function saleMark(t) {
        var so = t.sale_open;
        if (!so) return '';
        return '<span class="tk-entry-sale"><i class="bi bi-receipt me-1"></i>Sale: ' +
            esc(so.label || 'Sale') + ' · ' + esc(so.by_user || '?') + ' · ' + esc(fmtWhen(so.at)) + '</span>';
    }
    function actionButtons(t) {
        var btns = [];
        var next = {
            NEW: ['noted', 'Noted', 'tk-btn-noted'],
            NOTED: ['loaded', 'Loaded', 'tk-btn-loaded'],
            LOADED: ['dispatched', 'Dispatched', 'tk-btn-dispatched'],
            DISPATCHED: ['delivered', 'Delivered', 'tk-btn-delivered'],
        }[t.status];
        if (next) {
            btns.push('<button class="btn btn-sm tk-btn ' + next[2] + ' tk-act" data-id="' + t.id +
                '" data-action="' + next[0] + '">' + next[1] + '</button>');
        }
        if (t.status === 'DELIVERED' && board.can_open_sale) {
            var saleCls = t.sale_open ? 'tk-btn-sale-again' : 'tk-btn-sale';
            btns.push('<button class="btn btn-sm tk-btn ' + saleCls + ' tk-open-sale" data-id="' + t.id + '">' +
                (t.sale_open ? '<i class="bi bi-arrow-repeat me-1"></i>Sale again' : '<i class="bi bi-receipt me-1"></i>Open in Sale') +
                '</button>');
        }
        if (board.is_admin) {
            if (t.status !== 'DELIVERED') {
                btns.push('<button class="btn btn-sm tk-btn tk-btn-reset tk-reset" data-id="' + t.id + '">Reset time</button>');
            }
            if (t.status !== 'CANCELLED' && t.status !== 'DELIVERED') {
                btns.push('<button class="btn btn-sm tk-btn tk-btn-danger-soft tk-act" data-id="' + t.id + '" data-action="cancel">Cancel</button>');
            }
            if (t.status === 'CANCELLED') {
                btns.push('<button class="btn btn-sm tk-btn tk-btn-reopen tk-act" data-id="' + t.id + '" data-action="reopen">Reopen</button>');
            }
            btns.push('<button class="btn btn-sm tk-btn tk-btn-danger-soft tk-del" data-id="' + t.id + '" title="Delete task (admin only)"><i class="bi bi-trash3"></i></button>');
        }
        btns.push('<button class="btn btn-sm tk-btn tk-btn-detail tk-detail-toggle" data-id="' + t.id + '">Detail</button>');
        return btns.join(' ');
    }

    function fmtTimingDuration(absSec, includeTotalMins) {
        absSec = Math.max(0, Math.round(absSec));
        if (absSec === 0) return '0 mins';
        if (absSec < 60) return absSec + ' sec';
        var totalMins = Math.floor((absSec + 30) / 60);
        if (totalMins < 60) return totalMins + (totalMins === 1 ? ' min' : ' mins');
        if (totalMins < 1440) {
            var h = Math.floor(totalMins / 60);
            var m = totalMins % 60;
            var base = m ? (h + 'h ' + m + 'm') : (h + 'h');
            return includeTotalMins ? (base + ' (' + totalMins + ' mins)') : base;
        }
        var d = Math.floor(totalMins / 1440);
        var rem = totalMins % 1440;
        var dh = Math.floor(rem / 60);
        var dm = rem % 60;
        var parts = [d + 'd'];
        if (dh) parts.push(dh + 'h');
        if (dm) parts.push(dm + 'm');
        return parts.join(' ');
    }

    function resolveTiming(serverTiming, deadlineIso, actualIso, verb, includeTotalMins) {
        if (serverTiming && serverTiming.label) return serverTiming;
        if (!actualIso) return null;
        if (!deadlineIso) {
            return {
                state: 'no_deadline',
                at: actualIso,
                deadline_at: null,
                label: verb + ' (no deadline)',
                short_label: verb + ' · no deadline',
            };
        }
        var dlMs = Date.parse(deadlineIso);
        var actMs = Date.parse(actualIso);
        if (isNaN(dlMs) || isNaN(actMs)) {
            return { state: 'no_deadline', at: actualIso, deadline_at: deadlineIso, label: verb, short_label: verb };
        }
        var diffSec = Math.round((actMs - dlMs) / 1000);
        if (diffSec === 0) {
            return {
                state: 'on_time',
                at: actualIso,
                deadline_at: deadlineIso,
                label: verb + ' on time',
                short_label: 'On time',
            };
        }
        var dur = fmtTimingDuration(Math.abs(diffSec), includeTotalMins);
        var before = diffSec < 0;
        return {
            state: before ? 'before' : 'after',
            at: actualIso,
            deadline_at: deadlineIso,
            label: verb + ' ' + dur + (before ? ' before deadline' : ' after deadline'),
            short_label: dur + (before ? ' before deadline' : ' after deadline'),
        };
    }

    function timingTooltip(timing, verb) {
        if (!timing) return '';
        var bits = [];
        if (timing.deadline_at) bits.push('Deadline: ' + fmtWhen(timing.deadline_at));
        if (timing.at) bits.push(verb + ': ' + fmtWhen(timing.at));
        return bits.join(' · ');
    }

    function deliveryTimingBadge(t) {
        var s = t.stamps || {};
        var timing = resolveTiming(t.delivery_timing, t.delivery_deadline_at, s.delivered_at, 'Delivered', true);
        if (!timing) {
            return '<span class="tk-timing-pill tk-timing-neutral"><i class="bi bi-check-circle-fill"></i>Delivered</span>';
        }
        var cls = 'tk-timing-neutral';
        var icon = 'bi-check-circle-fill';
        if (timing.state === 'before' || timing.state === 'on_time') {
            cls = 'tk-timing-early';
            icon = 'bi-check-circle-fill';
        } else if (timing.state === 'after') {
            cls = 'tk-timing-late';
            icon = 'bi-exclamation-circle-fill';
        }
        var tip = timingTooltip(timing, 'Delivered');
        return '<span class="tk-timing-pill ' + cls + '"' +
            (tip ? ' title="' + esc(tip) + '"' : '') +
            '><i class="bi ' + icon + '"></i>' + esc(timing.label) + '</span>';
    }

    function noteTimingBadge(t) {
        var s = t.stamps || {};
        var timing = resolveTiming(t.note_timing, t.note_deadline_at, s.noted_at, 'Noted', false);
        if (!timing) return '';
        var cls = 'tk-note-neutral';
        var icon = 'bi-check2';
        if (timing.state === 'before' || timing.state === 'on_time') {
            cls = 'tk-note-early';
            icon = 'bi-check2-circle';
        } else if (timing.state === 'after') {
            cls = 'tk-note-late';
            icon = 'bi-exclamation-circle';
        }
        var tip = timingTooltip(timing, 'Noted');
        return '<span class="tk-note-timing ' + cls + '"' +
            (tip ? ' title="' + esc(tip) + '"' : '') +
            '><i class="bi ' + icon + '"></i>' + esc(timing.label) + '</span>';
    }

    function deadlineCell(label, icon, iso, live) {
        if (!iso) {
            return '<span class="tk-dl-item"><i class="bi ' + icon + ' me-1"></i>' + label +
                ' <span class="text-secondary">—</span></span>';
        }
        return '<span class="tk-dl-item"><i class="bi ' + icon + ' me-1"></i>' + label +
            ' <span class="tk-count" data-dl="' + esc(iso) + '" data-live-alarm="' + (live ? '1' : '0') + '"></span></span>';
    }

    function noteTimingCell(t) {
        var s = t.stamps || {};
        // Once noted, stop the note clock and show frozen before/after deadline.
        if (t.note_timing || s.noted_at) {
            return noteTimingBadge(t);
        }
        // Terminal tasks without a note stamp stay stopped (never tick).
        if (t.status === 'DELIVERED') {
            return '<span class="tk-timing-stopped"><i class="bi bi-hourglass me-1"></i>Note —</span>';
        }
        if (t.status === 'CANCELLED') {
            return '<span class="tk-timing-stopped"><i class="bi bi-pause-circle me-1"></i>Note stopped' +
                (t.note_deadline_at ? ' (' + esc(fmtWhen(t.note_deadline_at)) + ')' : '') + '</span>';
        }
        return deadlineCell('Note', 'bi-hourglass', t.note_deadline_at, true);
    }

    function deliveryTimingCell(t) {
        // When delivered, STOP the clock and keep showing how many minutes
        // before or after the deadline the delivery finished.
        if (t.status === 'DELIVERED') {
            return deliveryTimingBadge(t);
        }
        if (t.status === 'CANCELLED') {
            return '<span class="tk-timing-stopped"><i class="bi bi-pause-circle me-1"></i>Deliver stopped' +
                (t.delivery_deadline_at ? ' (' + esc(fmtWhen(t.delivery_deadline_at)) + ')' : '') + '</span>';
        }
        return deadlineCell('Deliver', 'bi-truck', t.delivery_deadline_at, true);
    }

    // ------------------------------------------------------ plan vs actual
    // The four stages with their planned time (the two admin deadlines plus the
    // two interpolated mid-steps, computed server-side) and their actual stamp.
    var STAGE_ORDER = ['noted', 'loaded', 'dispatched', 'delivered'];
    var STAGE_ICON = {
        noted: 'bi-eye', loaded: 'bi-box-seam',
        dispatched: 'bi-truck', delivered: 'bi-check2-circle'
    };

    function planRows(t) {
        var plan = t.plan || {};
        return (plan.rows || []).slice().sort(function (a, b) {
            return STAGE_ORDER.indexOf(a.key) - STAGE_ORDER.indexOf(b.key);
        });
    }

    function stageStateClass(row) {
        if (row.status === 'done' && row.timing) {
            if (row.timing.state === 'after') return 'tk-st-late';
            if (row.timing.state === 'before' || row.timing.state === 'on_time') return 'tk-st-early';
            return 'tk-st-early';
        }
        if (row.status === 'late') return 'tk-st-late';
        if (row.status === 'stopped') return 'tk-st-stopped';
        if (row.status === 'no_plan') return 'tk-st-noplan';
        return 'tk-st-pending';
    }

    // One compact dot per stage: green done on/before plan, red done after plan
    // or not done at all, grey not reached yet.  Hover carries the detail.
    function stageStrip(t) {
        var rows = planRows(t);
        if (!rows.length) return '';
        var dots = rows.map(function (row) {
            var cls = stageStateClass(row);
            var bits = [row.label];
            if (row.planned_at) {
                bits.push('plan ' + fmtWhen(row.planned_at) + (row.plan_derived ? ' (derived)' : ''));
            }
            if (row.actual_at) bits.push('actual ' + fmtWhen(row.actual_at));
            if (row.timing && row.timing.short_label) bits.push(row.timing.short_label);
            if (row.step_duration) bits.push('step ' + row.step_duration);
            if (row.status === 'late') bits.push('plan time passed — not stamped yet');
            if (row.status === 'stopped') bits.push('stopped (task cancelled)');
            var icon = row.status === 'done'
                ? (row.timing && row.timing.state === 'after' ? 'bi-exclamation-lg' : 'bi-check-lg')
                : (row.status === 'late' ? 'bi-exclamation-lg' : '');
            return '<span class="tk-st-dot ' + cls + '" title="' + esc(bits.join(' · ')) + '">' +
                '<i class="bi ' + (icon || STAGE_ICON[row.key] || 'bi-dot') + '"></i>' +
                '<span class="tk-st-dot-name">' + esc(row.label) + '</span></span>';
        }).join('<span class="tk-st-sep"></span>');
        return '<div class="tk-stage-strip">' + dots + '</div>';
    }

    function planTimingPill(row) {
        var tm = row.timing;
        if (!tm) {
            if (row.status === 'late') {
                return '<span class="tk-timing-pill tk-timing-late">late</span>';
            }
            if (row.status === 'stopped') return '<span class="tk-timing-stopped">stopped</span>';
            return '';
        }
        var cls = 'tk-timing-neutral';
        if (tm.state === 'before' || tm.state === 'on_time') cls = 'tk-timing-early';
        else if (tm.state === 'after') cls = 'tk-timing-late';
        return '<span class="tk-timing-pill ' + cls + '">' + esc(tm.short_label) + '</span>';
    }

    // Full table shown inside Detail: planned, actual, who, before/after, step.
    function planTable(t) {
        var rows = planRows(t);
        if (!rows.length) return '';
        var body = rows.map(function (row) {
            var planned = row.planned_at
                ? esc(fmtWhen(row.planned_at)) + (row.plan_derived ? ' <span class="tk-plan-tag">derived</span>' : '')
                : '<span class="text-secondary">no plan</span>';
            var actual = row.actual_at
                ? esc(fmtWhen(row.actual_at)) +
                  (row.by_user ? ' <span class="text-secondary">· ' + esc(row.by_user) + '</span>' : '')
                : (row.status === 'late'
                    ? '<span class="tk-plan-late">not yet — plan time passed</span>'
                    : '<span class="text-secondary">—</span>');
            return '<tr class="' + stageStateClass(row) + '">' +
                '<td><i class="bi ' + (STAGE_ICON[row.key] || 'bi-dot') + ' me-1"></i>' + esc(row.label) + '</td>' +
                '<td class="tk-plan-time">' + planned + '</td>' +
                '<td class="tk-plan-time">' + actual + '</td>' +
                '<td>' + planTimingPill(row) + '</td>' +
                '<td class="tk-plan-time">' + (row.step_duration ? esc(row.step_duration) : '<span class="text-secondary">—</span>') + '</td>' +
                '</tr>';
        }).join('');
        var plan = t.plan || {};
        var foot = '';
        if (plan.window_seconds != null || plan.total_duration) {
            foot = '<div class="tk-plan-foot">' +
                (plan.window_seconds != null
                    ? 'Admin window: <strong>' + esc(fmtTimingDuration(plan.window_seconds, false)) + '</strong>'
                    : '') +
                (plan.total_duration
                    ? ' · Created → delivered: <strong>' + esc(plan.total_duration) + '</strong>'
                    : '') +
                '</div>';
        }
        return '<div class="tk-plan-block">' +
            '<div class="fw-bold mb-1"><i class="bi bi-clock-history me-1"></i>Plan vs actual</div>' +
            '<table class="table table-sm mb-0 tk-plan-table"><thead><tr>' +
            '<th>Stage</th><th>Plan</th><th>Actual</th><th>Before / after</th><th>Step</th>' +
            '</tr></thead><tbody>' + body + '</tbody></table>' + foot + '</div>';
    }

    function entryDetail(t) {
        var s = t.stamps || {};
        var timingRows = [];
        if (t.delivery_deadline_at || s.delivered_at) {
            var dRow = '<div><strong>Delivery:</strong> ' +
                (t.delivery_deadline_at ? 'Deadline ' + esc(fmtWhen(t.delivery_deadline_at)) : 'No deadline');
            if (s.delivered_at) dRow += ' · Delivered ' + esc(fmtWhen(s.delivered_at));
            if (t.status === 'DELIVERED') dRow += ' ' + deliveryTimingBadge(t);
            dRow += '</div>';
            timingRows.push(dRow);
        }
        if (t.note_deadline_at || s.noted_at) {
            var nRow = '<div><strong>Note:</strong> ' +
                (t.note_deadline_at ? 'Deadline ' + esc(fmtWhen(t.note_deadline_at)) : 'No deadline');
            if (s.noted_at) nRow += ' · Noted ' + esc(fmtWhen(s.noted_at)) + ' ' + noteTimingBadge(t);
            nRow += '</div>';
            timingRows.push(nRow);
        }
        var timingBar = timingRows.length
            ? '<div class="tk-detail-timing">' + timingRows.join('') + '</div>'
            : '';

        var items = (t.items || []).map(function (it, i) {
            return '<tr><td>' + (i + 1) + '</td><td>' + esc(it.material_name) +
                (it.material_code ? ' <span class="text-secondary">(' + esc(it.material_code) + ')</span>' : '') +
                '</td><td class="tk-item-qty">' + esc(it.qty) + ' ' + esc(it.unit || '') + '</td><td>' +
                esc(it.warranty || '—') + '</td><td>' + esc(it.note || '') + '</td></tr>';
        }).join('');
        var events = (t.events || []).slice().reverse().map(function (e) {
            return '<div class="tk-timeline-item"><strong>' + esc(e.event) + '</strong> — ' +
                esc(e.by_user || 'system') + ' <span class="text-secondary">· ' + esc(fmtWhen(e.at)) + '</span>' +
                (e.detail ? '<div class="text-secondary">' + esc(e.detail) + '</div>' : '') + '</div>';
        }).join('');
        var resets = (t.deadline_resets || []).map(function (r) {
            return '<div style="font-size:.78rem;">' + esc(r.kind) + ': ' + esc(String(r.old_deadline || '—').replace('T', ' ')) +
                ' → ' + esc(String(r.new_deadline || 'cleared').replace('T', ' ')) + ' by ' + esc(r.by_user || '?') +
                (r.reason ? ' (' + esc(r.reason) + ')' : '') + '</div>';
        }).join('');
        var cancelNote = (t.status === 'CANCELLED' && t.cancel_reason)
            ? '<div class="mt-2 text-danger" style="font-size:.82rem;"><i class="bi bi-x-octagon me-1"></i><strong>Cancel reason:</strong> ' + esc(t.cancel_reason) + '</div>'
            : '';
        return '<div class="tk-detail-box">' +
            timingBar +
            planTable(t) +
            '<div class="row g-3"><div class="col-md-6">' +
            '<div class="fw-bold mb-1">Items</div><table class="table table-dark table-sm mb-0"><thead><tr><th>#</th><th>Material / brand</th><th>Qty</th><th>Warranty</th><th>Note</th></tr></thead><tbody>' +
            (items || '<tr><td colspan="5" class="text-secondary">No items</td></tr>') + '</tbody></table>' +
            (t.task_note ? '<div class="mt-2 text-secondary" style="font-size:.82rem;"><i class="bi bi-sticky me-1"></i>' + esc(t.task_note) + '</div>' : '') +
            cancelNote +
            (resets ? '<div class="mt-2"><div class="fw-bold" style="font-size:.82rem;">Deadline resets (admin)</div>' + resets + '</div>' : '') +
            '</div><div class="col-md-6"><div class="fw-bold mb-1">Timeline</div><div class="tk-timeline">' + (events || '—') + '</div></div>' +
            '</div></div>';
    }

    function entry(t) {
        var overdue = !!(t.note_overdue || t.delivery_overdue);
        var cls = ['tk-entry'];
        if (overdue) cls.push('tk-entry-overdue');
        if (t.status === 'CANCELLED') cls.push('tk-entry-cancelled');
        if (t.status === 'DELIVERED') {
            var dt = resolveTiming(t.delivery_timing, t.delivery_deadline_at, (t.stamps || {}).delivered_at, 'Delivered', true);
            cls.push(dt && dt.state === 'after' ? 'tk-entry-done-late' : 'tk-entry-done-ontime');
        }
        if (movedId != null && String(movedId) === String(t.id)) cls.push('tk-entry-moved');
        var footTiming = t.status === 'DELIVERED'
            ? (deliveryTimingCell(t) + noteTimingCell(t))
            : (noteTimingCell(t) + deliveryTimingCell(t));
        var html = '<div class="' + cls.join(' ') + '" data-row="' + t.id + '" data-id="' + t.id + '">' +
            '<div class="tk-entry-top">' +
            (board.is_admin ? '<div class="pt-1"><input type="checkbox" class="tk-select" data-id="' + t.id + '"' +
                (selected[t.id] ? ' checked' : '') + '></div>' : '') +
            '<div class="tk-entry-main">' +
            '<div class="d-flex flex-wrap align-items-center gap-2">' +
            '<span class="tk-entry-no tk-detail-toggle" data-id="' + t.id + '">' + esc(t.task_no) + '</span>' +
            statusChip(t) +
            '<span class="tk-entry-client">' + esc(t.client_name) + '</span>' +
            (t.client_code ? '<span class="tk-entry-code">' + esc(t.client_code) + '</span>' : '') +
            '</div>' +
            '<div class="tk-entry-items">' + itemsSummary(t) + '</div>' +
            '</div>' +
            '<div class="tk-entry-actions">' + actionButtons(t) + '</div>' +
            '</div>' +
            stageStrip(t) +
            '<div class="tk-entry-foot">' +
            footTiming +
            '<span><i class="bi bi-arrow-repeat me-1"></i>resets: ' + esc(t.deadline_reset_count || 0) + '</span>' +
            '<span class="flex-grow-1" style="min-width:140px;"><i class="bi bi-clock-history me-1"></i>' + lastAction(t) + '</span>' +
            saleMark(t) +
            '</div>' +
            (expanded[t.id] && detailData[t.id] ? entryDetail(detailData[t.id]) : '') +
            '</div>';
        return html;
    }

    function sortPending(a, b) {
        var ac = a.status === 'CANCELLED' ? 1 : 0;
        var bc = b.status === 'CANCELLED' ? 1 : 0;
        if (ac !== bc) return ac - bc;
        var ao = (a.note_alarm_on || a.delivery_alarm_on || a.note_overdue || a.delivery_overdue) ? 0 : 1;
        var bo = (b.note_alarm_on || b.delivery_alarm_on || b.note_overdue || b.delivery_overdue) ? 0 : 1;
        if (ao !== bo) return ao - bo;
        var ad = a.delivery_deadline_at ? Date.parse(a.delivery_deadline_at) : Infinity;
        var bd = b.delivery_deadline_at ? Date.parse(b.delivery_deadline_at) : Infinity;
        if (ad !== bd) return ad - bd;
        return Number(b.id) - Number(a.id);
    }
    function sortCompleted(a, b) {
        var ad = a.stamps && a.stamps.delivered_at ? Date.parse(a.stamps.delivered_at) : 0;
        var bd = b.stamps && b.stamps.delivered_at ? Date.parse(b.stamps.delivered_at) : 0;
        if (ad !== bd) return bd - ad;
        return Number(b.id) - Number(a.id);
    }

    function render() {
        var c = board.counters || {};
        setText('tkcTotal', c.total || 0);
        setText('tkcNew', c.new || 0);
        setText('tkcProgress', (c.noted || 0) + (c.loaded || 0) + (c.dispatched || 0));
        setText('tkcDelivered', c.delivered || 0);
        setText('tkcOverdue', c.overdue || 0);
        var overdueCard = $('tkcOverdueCard');
        if (overdueCard) overdueCard.classList.toggle('tk-stat-danger-active', (c.overdue || 0) > 0);

        var alarmBar = $('tkAlarmBar');
        if (c.overdue > 0) {
            var labels = (board.overdue_tasks || []).map(function (t) {
                return t.task_no + ' (' + (t.kinds || []).join('+') + ')';
            });
            setText('tkAlarmText', c.overdue + ' deadline(s) missed — ' +
                (labels.length ? labels.join(', ') : 'admin must reset the time'));
            if (document.getElementById('amsTaskerAlarmBanner')) {
                // The fixed global banner already carries the message and the
                // sound button; avoid showing the same alarm twice.
                if (alarmBar) alarmBar.style.display = 'none';
            } else if (alarmBar) {
                alarmBar.style.display = 'flex';
            }
            alarmStart();
        } else if (alarmBar) {
            alarmBar.style.display = 'none';
            alarmStop();
        }
        var adminOnly = function (id, show) { var el = $(id); if (el) el.style.display = show ? '' : 'none'; };
        adminOnly('tkNewTaskBtn', board.is_admin);
        adminOnly('tkCleanBtn', board.is_admin);
        adminOnly('tkTestSirenBtn', board.is_admin);
        if (board.cleanup && board.cleanup.deleted > 0) {
            cleanNoticeUntil = Date.now() + 60000;
            cleanNoticeText = 'Auto-clean removed ' + board.cleanup.deleted +
                ' closed task(s). See Clean up → Recent cleanups for the permanent log.';
        }
        var notice = $('tkCleanNotice');
        if (notice) {
            if (cleanNoticeText && Date.now() < cleanNoticeUntil) {
                notice.style.display = 'block';
                notice.textContent = cleanNoticeText;
            } else {
                notice.style.display = 'none';
            }
        }

        // ---- split: COMPLETED = DELIVERED only; everything else (CANCELLED
        // included) stays on the pending side of the board.
        var pending = board.tasks.filter(function (t) { return t.status !== 'DELIVERED'; });
        var completed = board.tasks.filter(function (t) { return t.status === 'DELIVERED'; });
        pending.sort(sortPending);
        completed.sort(sortCompleted);

        // Drop ticks for tasks that are no longer on the board.
        var live = {};
        board.tasks.forEach(function (t) { live[t.id] = true; });
        Object.keys(selected).forEach(function (id) { if (!live[id]) delete selected[id]; });

        var pendingBody = $('tkPendingBody');
        var completedBody = $('tkCompletedBody');
        var filtered = (filter !== 'all' || !!searchQ);
        if (pendingBody) {
            pendingBody.innerHTML = pending.length
                ? pending.map(entry).join('')
                : '<div class="tk-card-empty">' + (filtered
                    ? 'No pending tasks match this filter.'
                    : 'No pending tasks — the floor is clear.') + '</div>';
        }
        if (completedBody) {
            completedBody.innerHTML = completed.length
                ? completed.map(entry).join('')
                : '<div class="tk-card-empty">' + (filtered
                    ? 'No completed tasks match this filter.'
                    : 'Nothing completed yet.') + '</div>';
        }

        var cancelledN = pending.filter(function (t) { return t.status === 'CANCELLED'; }).length;
        var overdueN = pending.filter(function (t) {
            return !!(t.note_alarm_on || t.delivery_alarm_on || t.note_overdue || t.delivery_overdue);
        }).length;
        var openN = pending.length - cancelledN;
        setText('tkPendingCount', pending.length);
        setText('tkCompletedCount', completed.length);
        var sub = openN + ' open';
        if (cancelledN) sub += ' · ' + cancelledN + ' cancelled';
        if (overdueN) sub += ' · ' + overdueN + ' overdue';
        setText('tkPendingSub', sub);
        var doneOnTime = 0;
        var doneLate = 0;
        completed.forEach(function (t) {
            var dt = resolveTiming(t.delivery_timing, t.delivery_deadline_at, (t.stamps || {}).delivered_at, 'Delivered', true);
            if (!dt) return;
            if (dt.state === 'before' || dt.state === 'on_time') doneOnTime += 1;
            else if (dt.state === 'after') doneLate += 1;
        });
        var completedSub = 'Delivered tasks — the sale is opened from here.';
        if (completed.length) {
            var timingParts = [];
            if (doneOnTime) timingParts.push(doneOnTime + ' on time');
            if (doneLate) timingParts.push(doneLate + ' late');
            completedSub = completed.length + ' delivered' +
                (timingParts.length ? ' (' + timingParts.join(' · ') + ')' : '') +
                ' — open the sale from here.';
        }
        setText('tkCompletedSub', completedSub);

        var pendingCard = $('tkPendingCard');
        if (pendingCard) pendingCard.classList.toggle('tk-card-has-alarm', c.overdue > 0);

        updateSelectionUI();
        tick();
    }

    function scheduleMovedClear() {
        if (movedId == null) return;
        var id = movedId;
        setTimeout(function () {
            if (String(movedId) !== String(id)) return;
            movedId = null;
            var el = document.querySelector('.tk-entry-moved[data-row="' + id + '"]');
            if (el) el.classList.remove('tk-entry-moved');
        }, 2600);
    }

    function loadBoard() {
        var url = '/tasker/api/board?filter=' + encodeURIComponent(filter) +
            (searchQ ? '&q=' + encodeURIComponent(searchQ) : '');
        api(url).then(function (data) {
            board = data;
            render();
            refreshOpenDetails();
            scheduleMovedClear();
        }).catch(function () { /* transient — next poll retries */ });
    }

    function refreshOpenDetails() {
        var ids = Object.keys(expanded).filter(function (k) { return expanded[k]; });
        if (!ids.length) return;
        Promise.all(ids.map(function (id) {
            return fetch('/tasker/api/tasks/' + id).then(function (r) { return r.json(); })
                .then(function (t) { if (t && t.id != null) detailData[id] = t; })
                .catch(function () {});
        })).then(function () { render(); });
    }

    function loadDetail(id) {
        api('/tasker/api/tasks/' + id).then(function (t) {
            expanded[id] = true;
            detailData[id] = t;
            render();
        }).catch(function () {});
    }

    // ------------------------------------------------------------- combo box
    function makeCombo(input, list, url, onPick, renderRow) {
        var active = -1, items = [], timer = null;
        function hide() { list.style.display = 'none'; active = -1; }
        function show() {
            if (!items.length) { hide(); return; }
            list.innerHTML = items.map(function (it, i) {
                return '<div class="tk-combo-item' + (i === active ? ' tk-active' : '') + '" data-i="' + i + '">' +
                    renderRow(it) + '</div>';
            }).join('');
            list.style.display = 'block';
        }
        function fetchList() {
            var q = input.value.trim();
            api(url + '?q=' + encodeURIComponent(q)).then(function (rows) {
                items = rows || []; active = items.length ? 0 : -1; show();
            }).catch(function () { items = []; show(); });
        }
        input.addEventListener('input', function () {
            clearTimeout(timer); timer = setTimeout(fetchList, 220);
        });
        input.addEventListener('focus', fetchList);
        input.addEventListener('keydown', function (e) {
            if (list.style.display === 'none') { if (e.key === 'ArrowDown') fetchList(); return; }
            if (e.key === 'ArrowDown') { active = Math.min(active + 1, items.length - 1); show(); e.preventDefault(); }
            else if (e.key === 'ArrowUp') { active = Math.max(active - 1, 0); show(); e.preventDefault(); }
            else if (e.key === 'Enter') {
                if (active >= 0 && items[active]) { onPick(items[active]); hide(); e.preventDefault(); }
            } else if (e.key === 'Escape') { hide(); }
        });
        list.addEventListener('mousedown', function (e) {
            var el = e.target.closest('.tk-combo-item');
            if (!el) return;
            var it = items[parseInt(el.getAttribute('data-i'), 10)];
            if (it) { onPick(it); hide(); }
            e.preventDefault();
        });
        input.addEventListener('blur', function () { setTimeout(hide, 150); });
    }

    // ---------------------------------------------------------- new task modal
    var selectedClient = null;
    var itemSeq = 0;
    var createRequestId = null;

    function localInputValue(d) {
        var pad = function (n) { return String(n).padStart(2, '0'); };
        return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()) +
            'T' + pad(d.getHours()) + ':' + pad(d.getMinutes());
    }

    function addItemRow() {
        itemSeq += 1;
        var div = document.createElement('div');
        div.className = 'row g-2 align-items-end tk-item-row mb-2';
        div.innerHTML =
            '<div class="col-md-4 tk-combo-wrap">' +
            '  <input class="form-control tk-item-name" autocomplete="off" placeholder="Material / brand…" data-row="' + itemSeq + '">' +
            '  <div class="tk-combo-list"></div>' +
            '</div>' +
            '<div class="col-4 col-md-2"><input type="number" step="any" min="0" class="form-control tk-item-qty-in" placeholder="Qty" value=""></div>' +
            '<div class="col-4 col-md-2"><input class="form-control tk-item-unit" placeholder="Unit"></div>' +
            '<div class="col-4 col-md-2"><input class="form-control tk-item-wty" placeholder="Warranty"></div>' +
            '<div class="col-4 col-md-1"><input class="form-control tk-item-note" placeholder="Note"></div>' +
            '<div class="col-4 col-md-1"><button type="button" class="btn btn-sm tk-btn tk-btn-danger-soft tk-item-remove w-100"><i class="bi bi-x-lg"></i></button></div>';
        $('tkItemRows').appendChild(div);
        var nameInput = div.querySelector('.tk-item-name');
        var list = div.querySelector('.tk-combo-list');
        makeCombo(nameInput, list, '/tasker/api/materials/search', function (m) {
            nameInput.value = m.name;
            nameInput.dataset.ref = m.id;
            nameInput.dataset.code = m.code || '';
            var unitEl = div.querySelector('.tk-item-unit');
            if (!unitEl.value && m.unit) unitEl.value = m.unit;
        }, function (m) {
            return esc(m.name) + '<span class="tk-combo-code">' + esc(m.code || '') + ' · ' + esc(m.unit || '') + '</span>';
        });
        div.querySelector('.tk-item-remove').addEventListener('click', function () {
            div.remove();
        });
    }

    function collectItems() {
        var rows = document.querySelectorAll('.tk-item-row');
        var out = [];
        rows.forEach(function (row) {
            var nameEl = row.querySelector('.tk-item-name');
            var name = nameEl.value.trim();
            if (!name) return;
            out.push({
                material_ref_id: nameEl.dataset.ref ? parseInt(nameEl.dataset.ref, 10) : null,
                material_code: nameEl.dataset.code || '',
                material_name: name,
                qty: parseFloat(row.querySelector('.tk-item-qty-in').value || '0') || 0,
                unit: row.querySelector('.tk-item-unit').value.trim(),
                warranty: row.querySelector('.tk-item-wty').value.trim(),
                note: row.querySelector('.tk-item-note').value.trim(),
            });
        });
        return out;
    }

    function showError(id, msg) {
        var el = $(id);
        el.textContent = msg || '';
        el.style.display = msg ? 'block' : 'none';
    }

    // ------------------------------------------------------------- wiring
    document.addEventListener('DOMContentLoaded', function () {
        // filters
        document.querySelectorAll('.tk-filter-btn').forEach(function (b) {
            b.addEventListener('click', function () {
                document.querySelectorAll('.tk-filter-btn').forEach(function (x) { x.classList.remove('active'); });
                b.classList.add('active');
                filter = b.getAttribute('data-filter');
                loadBoard();
            });
        });
        var searchTimer = null;
        $('tkSearch').addEventListener('input', function (e) {
            clearTimeout(searchTimer);
            searchTimer = setTimeout(function () { searchQ = e.target.value.trim(); loadBoard(); }, 300);
        });

        // board actions (delegated to the two-card container)
        var cardsEl = $('tkCards');
        if (cardsEl) cardsEl.addEventListener('click', function (e) {
            var saleBtn = e.target.closest('.tk-open-sale');
            if (saleBtn) {
                openSaleModal(saleBtn.getAttribute('data-id'));
                return;
            }
            var act = e.target.closest('.tk-act');
            if (act) {
                var id = act.getAttribute('data-id');
                var action = act.getAttribute('data-action');
                var note = '';
                if (action === 'delivered') {
                    note = window.prompt('Delivery confirmation note (optional):') || '';
                } else if (action === 'cancel') {
                    if (!window.prompt('Type YES to cancel this task (reason next):')) return;
                    note = window.prompt('Cancel reason (optional):') || '';
                }
                act.disabled = true;
                api('/tasker/api/tasks/' + id + '/action', { method: 'POST', body: { action: action, note: note } })
                    .then(function () {
                        if (action === 'delivered') {
                            // The entry must land at the top of Completed with a
                            // green flash, and its detail must collapse.
                            expanded[id] = false;
                            delete detailData[id];
                            movedId = id;
                        }
                        loadBoard();
                    })
                    .catch(function (err) { alert(err.message || 'Action failed'); act.disabled = false; });
                return;
            }
            var del = e.target.closest('.tk-del');
            if (del) {
                openDeleteModal(del.getAttribute('data-id'));
                return;
            }
            var rst = e.target.closest('.tk-reset');
            if (rst) {
                openReset(rst.getAttribute('data-id'));
                return;
            }
            var det = e.target.closest('.tk-detail-toggle');
            if (det) {
                var did = det.getAttribute('data-id');
                if (expanded[did]) {
                    expanded[did] = false;
                    delete detailData[did];
                    render();
                } else {
                    loadDetail(did);
                }
            }
        });

        // row selection (admin cleanup)
        if (cardsEl) cardsEl.addEventListener('change', function (e) {
            var cb = e.target.closest('.tk-select');
            if (!cb) return;
            var id = cb.getAttribute('data-id');
            if (cb.checked) selected[id] = true;
            else delete selected[id];
            updateSelectionUI();
        });
        var selectAll = $('tkSelectAll');
        if (selectAll) {
            selectAll.addEventListener('change', function () {
                var checked = selectAll.checked;
                document.querySelectorAll('.tk-select').forEach(function (cb) {
                    cb.checked = checked;
                    var id = cb.getAttribute('data-id');
                    if (checked) selected[id] = true;
                    else delete selected[id];
                });
                updateSelectionUI();
            });
        }

        // The global alarm widget owns the fixed red banner; hide the inline
        // bar while it is showing so the message is not duplicated.
        document.addEventListener('tasker:alarm-banner', function (e) {
            if (e.detail && e.detail.active) $('tkAlarmBar').style.display = 'none';
        });

        // sound unlock (browsers require a click before Web Audio can play)
        var soundBtn = $('tkSoundBtn');
        if (soundBtn) {
            soundBtn.addEventListener('click', function () {
                if (!window.AMSTaskerSiren) return;
                window.AMSTaskerSiren.unlock().then(function () {
                    window.AMSTaskerSiren.start('board');
                    updateSoundButton();
                });
            });
        }
        var testSirenBtn = $('tkTestSirenBtn');
        if (testSirenBtn) {
            testSirenBtn.addEventListener('click', function () {
                if (!window.AMSTaskerSiren) return;
                window.AMSTaskerSiren.unlock().then(function () {
                    window.AMSTaskerSiren.start('board');
                    updateSoundButton();
                    // A test burst only — never silence a real alarm.
                    setTimeout(function () {
                        if (!alarmTimer) {
                            window.AMSTaskerSiren.stop('board');
                            updateSoundButton();
                        }
                    }, 2500);
                });
            });
        }

        // new task modal
        $('tkNewTaskBtn').addEventListener('click', function () {
            selectedClient = null;
            // One id per opening of the New Task form: every send from this
            // form carries it, so a double click or a retry cannot create a
            // second task (the server returns the one already made).
            createRequestId = 'rq-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 10);
            $('tkClientInput').value = '';
            $('tkClientHint').textContent = 'Start typing to search…';
            $('tkItemRows').innerHTML = '';
            addItemRow();
            var now = new Date();
            $('tkNoteDeadline').value = localInputValue(new Date(now.getTime() + 30 * 60000));
            $('tkDeliveryDeadline').value = localInputValue(new Date(now.getTime() + 4 * 3600000));
            $('tkTaskNote').value = '';
            showError('tkCreateError', '');
            new bootstrap.Modal($('tkNewModal')).show();
        });
        makeCombo($('tkClientInput'), $('tkClientList'), '/tasker/api/clients/search', function (c) {
            selectedClient = c;
            $('tkClientInput').value = c.name;
            $('tkClientHint').innerHTML = '<i class="bi bi-check-circle-fill text-success"></i> Selected: ' +
                esc(c.name) + (c.code ? ' (' + esc(c.code) + ')' : '');
        }, function (c) {
            return esc(c.name) + '<span class="tk-combo-code">' + esc(c.code || '') + '</span>';
        });
        $('tkAddItem').addEventListener('click', addItemRow);

        document.querySelectorAll('.tk-quick-chip').forEach(function (chip) {
            chip.addEventListener('click', function () {
                var d = new Date();
                if (chip.dataset.min) d = new Date(d.getTime() + parseInt(chip.dataset.min, 10) * 60000);
                else if (chip.dataset.eod) d.setHours(20, 0, 0, 0);
                else if (chip.dataset.tomorrow) { d.setDate(d.getDate() + 1); d.setHours(10, 0, 0, 0); }
                var target = chip.dataset.kind === 'note' ? $('tkNoteDeadline') : $('tkDeliveryDeadline');
                target.value = localInputValue(d);
            });
        });

        $('tkCreateSave').addEventListener('click', function () {
            showError('tkCreateError', '');
            if (!selectedClient) { showError('tkCreateError', 'Please pick a client from the search list.'); return; }
            var items = collectItems();
            if (!items.length) { showError('tkCreateError', 'Add at least one item.'); return; }
            if (!$('tkNoteDeadline').value || !$('tkDeliveryDeadline').value) {
                showError('tkCreateError', 'Both deadlines are required.'); return;
            }
            var btn = this; btn.disabled = true;
            api('/tasker/api/tasks', {
                method: 'POST',
                body: {
                    client_ref_id: selectedClient.id,
                    client_code: selectedClient.code || '',
                    client_name: selectedClient.name,
                    items: items,
                    note_deadline_at: $('tkNoteDeadline').value,
                    delivery_deadline_at: $('tkDeliveryDeadline').value,
                    task_note: $('tkTaskNote').value.trim(),
                    request_id: createRequestId || '',
                }
            }).then(function () {
                btn.disabled = false;
                bootstrap.Modal.getInstance($('tkNewModal')).hide();
                loadBoard();
            }).catch(function (err) {
                btn.disabled = false;
                showError('tkCreateError', err.message || 'Could not create task.');
            });
        });

        // reset modal
        $('tkResetSave').addEventListener('click', function () {
            var id = $('tkResetModal').dataset.taskId;
            showError('tkResetError', '');
            var body = { reason: $('tkResetReason').value.trim() };
            if ($('tkResetNoteClear').checked) body.note_deadline_at = null;
            else if ($('tkResetNote').value) body.note_deadline_at = $('tkResetNote').value;
            if ($('tkResetDeliveryClear').checked) body.delivery_deadline_at = null;
            else if ($('tkResetDelivery').value) body.delivery_deadline_at = $('tkResetDelivery').value;
            if (!('note_deadline_at' in body) && !('delivery_deadline_at' in body)) {
                showError('tkResetError', 'Set at least one new deadline (or tick a clear box).'); return;
            }
            var btn = this; btn.disabled = true;
            api('/tasker/api/tasks/' + id + '/reset_deadline', { method: 'POST', body: body })
                .then(function () {
                    btn.disabled = false;
                    bootstrap.Modal.getInstance($('tkResetModal')).hide();
                    loadBoard();
                }).catch(function (err) {
                    btn.disabled = false;
                    showError('tkResetError', err.message || 'Reset failed.');
                });
        });

        // ---------------------------------------------------- cleanup (admin)
        // The selection chrome exists only on an admin's page — bind defensively.
        var cleanBtn = $('tkCleanBtn');
        if (cleanBtn) cleanBtn.addEventListener('click', openCleanModal);
        var cleanSelectedBtn = $('tkCleanSelectedBtn');
        if (cleanSelectedBtn) cleanSelectedBtn.addEventListener('click', function () {
            openCleanModal();
            setTimeout(function () {
                var btn = $('tkDeleteSelectedBtn');
                if (btn) btn.focus();
            }, 450);
        });

        $('tkDeleteConfirm').addEventListener('input', function () {
            $('tkDeleteSave').disabled = this.value.trim().toUpperCase() !== 'DELETE';
        });
        $('tkDeleteSave').addEventListener('click', function () {
            var id = $('tkDeleteModal').dataset.taskId;
            showError('tkDeleteError', '');
            var btn = this; btn.disabled = true;
            api('/tasker/api/tasks/' + id + '/delete', {
                method: 'POST',
                body: { confirm: 'DELETE', reason: $('tkDeleteReason').value.trim() },
            }).then(function () {
                btn.disabled = false;
                bootstrap.Modal.getInstance($('tkDeleteModal')).hide();
                delete selected[id];
                loadBoard();
            }).catch(function (err) {
                btn.disabled = false;
                showError('tkDeleteError', err.message || 'Delete failed.');
            });
        });

        var deleteSelectedBtn = $('tkDeleteSelectedBtn');
        if (deleteSelectedBtn) deleteSelectedBtn.addEventListener('click', function () {
            var ids = selectedIds();
            if (!ids.length) return;
            var answer = window.prompt('Type DELETE to permanently delete ' + ids.length + ' selected task(s):');
            if (!answer || answer.trim().toUpperCase() !== 'DELETE') return;
            showError('tkSelectedError', '');
            var btn = this; btn.disabled = true;
            api('/tasker/api/tasks/bulk_delete', {
                method: 'POST',
                body: {
                    task_ids: ids,
                    confirm: 'DELETE',
                    reason: $('tkSelectedReason').value.trim(),
                },
            }).then(function (data) {
                btn.disabled = false;
                selected = {};
                updateSelectionUI();
                if (data.deleted) {
                    $('tkSelectedError').className = 'text-success mt-2';
                    $('tkSelectedError').textContent = data.deleted + ' task(s) deleted permanently.';
                    $('tkSelectedError').style.display = 'block';
                }
                loadBoard();
                loadCleanSettings();
            }).catch(function (err) {
                btn.disabled = false;
                $('tkSelectedError').className = 'text-danger mt-2';
                $('tkSelectedError').textContent = err.message || 'Delete failed.';
                $('tkSelectedError').style.display = 'block';
            });
        });

        $('tkSaveSettings').addEventListener('click', function () {
            var btn = this; btn.disabled = true;
            api('/tasker/api/settings', {
                method: 'POST',
                body: {
                    auto_clean_enabled: $('tkAutoCleanEnabled').checked,
                    auto_clean_days: parseInt($('tkAutoCleanDays').value, 10) || 30,
                    auto_clean_include_cancelled: $('tkAutoCleanCancelled').checked,
                },
            }).then(function (data) {
                btn.disabled = false;
                $('tkSettingsMsg').className = 'text-success';
                $('tkSettingsMsg').textContent = 'Saved — auto-clean is ' +
                    (data.settings.auto_clean_enabled ? 'ON' : 'OFF') + '.';
            }).catch(function (err) {
                btn.disabled = false;
                $('tkSettingsMsg').className = 'text-danger';
                $('tkSettingsMsg').textContent = err.message || 'Save failed.';
            });
        });

        $('tkCleanPreviewBtn').addEventListener('click', function () {
            showError('tkCleanError', '');
            var btn = this; btn.disabled = true;
            api('/tasker/api/cleanup', { method: 'POST', body: cleanupBody(true) }).then(function (data) {
                btn.disabled = false;
                $('tkCleanPreview').className = data.matched ? 'mt-2 text-warning' : 'mt-2 text-secondary';
                $('tkCleanPreview').innerHTML = '<strong>' + data.matched + '</strong> closed task(s) match.' +
                    (data.matched ? ' Press Delete matched to remove them permanently.' : '');
            }).catch(function (err) {
                btn.disabled = false;
                showError('tkCleanError', err.message || 'Preview failed.');
            });
        });

        $('tkCleanConfirm').addEventListener('input', function () {
            $('tkCleanRunBtn').disabled = this.value.trim().toUpperCase() !== 'DELETE';
        });
        // Changing the sweep after typing DELETE must re-arm the confirmation.
        ['tkCleanDays', 'tkCleanDelivered', 'tkCleanCancelled'].forEach(function (id) {
            $(id).addEventListener('input', function () {
                $('tkCleanConfirm').value = '';
                $('tkCleanRunBtn').disabled = true;
                $('tkCleanPreview').className = 'mt-2 text-secondary';
                $('tkCleanPreview').textContent = 'Press Preview to see how many closed tasks match.';
            });
            $(id).addEventListener('change', function () {
                $('tkCleanConfirm').value = '';
                $('tkCleanRunBtn').disabled = true;
                $('tkCleanPreview').className = 'mt-2 text-secondary';
                $('tkCleanPreview').textContent = 'Press Preview to see how many closed tasks match.';
            });
        });
        $('tkCleanRunBtn').addEventListener('click', function () {
            showError('tkCleanError', '');
            var btn = this; btn.disabled = true;
            api('/tasker/api/cleanup', { method: 'POST', body: cleanupBody(false) }).then(function (data) {
                btn.disabled = false;
                $('tkCleanPreview').className = 'mt-2 text-success';
                $('tkCleanPreview').innerHTML = '<strong>' + data.deleted + '</strong> task(s) deleted permanently.';
                $('tkCleanConfirm').value = '';
                $('tkCleanRunBtn').disabled = true;
                loadCleanSettings();
                loadBoard();
            }).catch(function (err) {
                btn.disabled = false;
                showError('tkCleanError', err.message || 'Cleanup failed.');
            });
        });

        // open in sale modal (delivered tasks only)
        var saleTypesEl = $('tkSaleTypes');
        if (saleTypesEl) saleTypesEl.addEventListener('change', function (e) {
            var radio = e.target.closest('input[name="tkSaleType"]');
            if (!radio) return;
            salePick = radio.value;
            showError('tkSaleError', '');
            renderSaleTypes();
        });
        var saleOpenBtn = $('tkSaleOpenBtn');
        if (saleOpenBtn) saleOpenBtn.addEventListener('click', confirmSale);

        // live updates
        loadBoard();
        tickTimer = setInterval(tick, 1000);
        pollTimer = setInterval(function () {
            if (!document.hidden) loadBoard();
        }, 10000);
        document.addEventListener('visibilitychange', function () {
            if (!document.hidden) loadBoard();
        });

        // Auto-refresh the Tasker page every 60 seconds.  Never while a dialog
        // is open (New Task, reset, cleanup…) — a reload would throw away what
        // the user is typing — so it waits until the dialog is closed.
        (function scheduleAutoRefresh() {
            setTimeout(function () {
                if (document.querySelector('.modal.show')) {
                    setTimeout(scheduleAutoRefresh, 5000);
                    return;
                }
                window.location.reload();
            }, 60000);
        })();
    });

    // --------------------------------------------------- open in sale modal
    function renderSaleTypes() {
        var types = board.sale_types || [];
        $('tkSaleTypes').innerHTML = types.map(function (t) {
            var on = salePick === t.key;
            return '<label class="tk-sale-type' + (on ? ' tk-sale-type-active' : '') + '" data-key="' + esc(t.key) + '">' +
                '<input type="radio" name="tkSaleType" value="' + esc(t.key) + '"' + (on ? ' checked' : '') + '>' +
                '<span class="tk-sale-type-body">' +
                '<span class="tk-sale-type-label">' + esc(t.label) +
                (t.paid ? ' <span class="tk-chip tk-chip-DELIVERED" style="font-size:.66rem;">paid now</span>' : '') +
                '</span>' +
                '<span class="tk-sale-type-hint">' + esc(t.hint || '') + '</span>' +
                '</span></label>';
        }).join('');
        $('tkSaleOpenBtn').disabled = !salePick;
        var label = '';
        (types || []).forEach(function (t) { if (t.key === salePick) label = t.label; });
        $('tkSaleOpenBtn').innerHTML = '<i class="bi bi-box-arrow-up-right me-1"></i> ' +
            (label ? 'Open in Sales — ' + esc(label) : 'Open in Sales');
    }

    function openSaleModal(id) {
        var t = findTask(id);
        if (!t) return;
        salePick = null;
        $('tkSaleModal').dataset.taskId = id;
        $('tkSaleTaskNo').textContent = t.task_no || ('#' + id);
        $('tkSaleClient').textContent = (t.client_name || '—') + (t.client_code ? ' (' + t.client_code + ')' : '');
        var items = t.items || [];
        $('tkSaleItems').innerHTML = items.length
            ? items.map(function (it) {
                return '<div><i class="bi bi-box-seam me-1"></i>' + esc(it.material_name) +
                    ' × ' + esc(it.qty) + ' ' + esc(it.unit || '') + '</div>';
            }).join('')
            : '<div class="text-warning">No item lines on this task — the sheet will open empty.</div>';
        var prev = $('tkSalePrev');
        if (t.sale_open) {
            prev.style.display = 'block';
            prev.innerHTML = '<i class="bi bi-receipt me-1"></i>Previously opened as <strong>' +
                esc(t.sale_open.label || 'Sale') + '</strong> by ' + esc(t.sale_open.by_user || '?') +
                ' · ' + esc(fmtWhen(t.sale_open.at));
        } else {
            prev.style.display = 'none';
            prev.innerHTML = '';
        }
        showError('tkSaleError', '');
        renderSaleTypes();
        new bootstrap.Modal($('tkSaleModal')).show();
    }

    function confirmSale() {
        var id = $('tkSaleModal').dataset.taskId;
        if (!salePick) {
            showError('tkSaleError', 'Choose a sale type first.');
            return;
        }
        showError('tkSaleError', '');
        var btn = $('tkSaleOpenBtn');
        btn.disabled = true;
        var original = btn.innerHTML;
        btn.innerHTML = 'Opening…';
        api('/tasker/api/tasks/' + id + '/open_sale', { method: 'POST', body: { sale_type: salePick } })
            .then(function (data) {
                if (!data || !data.url) throw new Error('The Sales link could not be built.');
                // Same tab on purpose: a new tab is blocked inside the
                // sandboxed preview iframe.
                window.location.assign(data.url);
            })
            .catch(function (err) {
                btn.disabled = false;
                btn.innerHTML = original;
                showError('tkSaleError', err.message || 'Could not open the sale.');
            });
    }

    // ------------------------------------------------------- cleanup helpers
    function cleanupBody(dryRun) {
        var statuses = [];
        if ($('tkCleanDelivered').checked) statuses.push('DELIVERED');
        if ($('tkCleanCancelled').checked) statuses.push('CANCELLED');
        return {
            statuses: statuses,
            older_than_days: parseInt($('tkCleanDays').value, 10) || 0,
            dry_run: !!dryRun,
            reason: $('tkCleanReason').value.trim(),
            confirm: dryRun ? undefined : 'DELETE',
        };
    }

    function openDeleteModal(id) {
        var t = findTask(id);
        $('tkDeleteModal').dataset.taskId = id;
        $('tkDeleteTaskNo').textContent = t ? t.task_no : ('#' + id);
        $('tkDeleteSummary').innerHTML = t
            ? '<div><strong>' + esc(t.client_name || '—') + '</strong> · ' + statusChip(t) + '</div>' +
              '<div class="text-secondary">Items: ' + (t.items || []).length +
              ' · deadline resets: ' + esc(t.deadline_reset_count || 0) + '</div>'
            : '';
        $('tkDeleteReason').value = '';
        $('tkDeleteConfirm').value = '';
        $('tkDeleteSave').disabled = true;
        showError('tkDeleteError', '');
        new bootstrap.Modal($('tkDeleteModal')).show();
    }

    function openCleanModal() {
        updateSelectionUI();
        $('tkCleanPreview').className = 'mt-2 text-secondary';
        $('tkCleanPreview').textContent = 'Press Preview to see how many closed tasks match.';
        $('tkCleanConfirm').value = '';
        $('tkCleanRunBtn').disabled = true;
        $('tkCleanError').style.display = 'none';
        $('tkSelectedError').style.display = 'none';
        $('tkSelectedError').textContent = '';
        $('tkSettingsMsg').textContent = '';
        $('tkSettingsMsg').className = 'text-secondary';
        $('tkRecentCleanups').textContent = 'Loading…';
        new bootstrap.Modal($('tkCleanModal')).show();
        loadCleanSettings();
    }

    function loadCleanSettings() {
        api('/tasker/api/settings').then(function (data) {
            var s = data.settings || {};
            $('tkAutoCleanEnabled').checked = !!s.auto_clean_enabled;
            $('tkAutoCleanDays').value = s.auto_clean_days || 30;
            $('tkAutoCleanCancelled').checked = s.auto_clean_include_cancelled !== false;
            var rows = data.recent_cleanups || [];
            $('tkRecentCleanups').innerHTML = rows.map(function (c) {
                return '<div class="tk-recent-cleanup"><strong>' + esc(c.task_no) + '</strong> · ' +
                    esc(c.client_name || '—') + ' · ' + esc(c.status || '') +
                    ' <span class="text-secondary">— removed by ' + esc(c.deleted_by || '—') +
                    ' · ' + esc(String(c.deleted_at || '').replace('T', ' ')) + '</span>' +
                    (c.reason ? '<div class="text-secondary">' + esc(c.reason) + '</div>' : '') +
                    '</div>';
            }).join('') || '<div class="text-secondary">No cleanups yet.</div>';
        }).catch(function () {
            $('tkRecentCleanups').textContent = 'Could not load cleanup history.';
        });
    }

    function openReset(id) {
        var t = null;
        for (var i = 0; i < board.tasks.length; i++) {
            if (String(board.tasks[i].id) === String(id)) { t = board.tasks[i]; break; }
        }
        $('tkResetModal').dataset.taskId = id;
        $('tkResetTaskNo').textContent = t ? t.task_no : ('#' + id);
        $('tkResetNote').value = t && t.note_deadline_at ? localInputValue(new Date(t.note_deadline_at)) : '';
        $('tkResetDelivery').value = t && t.delivery_deadline_at ? localInputValue(new Date(t.delivery_deadline_at)) : '';
        $('tkResetNoteClear').checked = false;
        $('tkResetDeliveryClear').checked = false;
        $('tkResetReason').value = '';
        showError('tkResetError', '');
        new bootstrap.Modal($('tkResetModal')).show();
    }
})();
