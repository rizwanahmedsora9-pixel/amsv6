/* Isolated tracker: no payment or ledger operations. The party picker only
   reads running balances to help decide; saving still stores a plain name. */
(function () {
    'use strict';
    var rows = [], isAdmin = false, resetId = null, busy = false, fingerprint = null;
    function el(id) { return document.getElementById(id); }
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function(c) { return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]; }); }
    function when(s) { return s ? esc(s.replace('T', ' ').slice(0, 16)) : '—'; }
    function showError(id, msg) { var box = el(id); if (!box) return; box.textContent = msg || ''; box.classList.toggle('d-none', !msg); }
    function api(url, body) {
        return fetch(url, {method: body ? 'POST' : 'GET', credentials:'same-origin', headers: body ? {'Content-Type':'application/json'} : {}, body: body ? JSON.stringify(body) : undefined})
            .then(function(r) { return r.json().then(function(data) { if (!r.ok) throw new Error(data.error || 'Request failed'); return data; }); });
    }
    function money(n) {
        var v = Number(n || 0);
        return v.toLocaleString('en-PK', {minimumFractionDigits: 2, maximumFractionDigits: 2});
    }
    function balClass(status) { return status === 'Payable' ? 'payable' : status === 'Advance' ? 'advance' : 'settled'; }
    function rowHTML(r) {
        var history = r.events.map(function(e) { return '<div>' + when(e.at) + ' · ' + esc(e.by) + ' · ' + esc(e.action) + (e.detail ? ' — ' + esc(e.detail) : '') + '</div>'; }).join('');
        var buttons = r.status === 'PENDING' ? '<button class="btn btn-sm btn-success" data-action="complete" data-id="' + r.id + '">Mark fulfilled</button> ' + (isAdmin ? '<button class="btn btn-sm btn-outline-primary" data-action="reset" data-id="' + r.id + '">Reschedule</button> ' : '') : '';
        if (isAdmin) buttons += '<button class="btn btn-sm btn-outline-danger" data-action="delete" data-id="' + r.id + '">Delete</button>';
        return '<article class="pp-row ' + (r.overdue ? 'overdue' : '') + '"><div class="d-flex flex-wrap justify-content-between gap-2"><div><div class="pp-title">' + esc(r.party_name) + '</div><div class="pp-meta">' + esc(r.number) + ' · ' + esc(r.party_type) + '</div></div><div class="text-end"><div class="pp-amount">Rs ' + esc(r.amount) + '</div><span class="pp-tag ' + (r.overdue ? 'late' : r.status === 'COMPLETED' ? 'done' : '') + '">' + (r.overdue ? 'OVERDUE — ALARM' : r.status === 'COMPLETED' ? 'Fulfilled' : 'Pending') + '</span></div></div><div class="mt-2"><strong>Promised:</strong> ' + when(r.due_at) + ' PKT</div>' + (r.completed_at ? '<div class="pp-meta">Marked fulfilled ' + when(r.completed_at) + ' by ' + esc(r.completed_by) + '</div>' : '') + (r.note ? '<div class="pp-note mt-2">' + esc(r.note) + '</div>' : '') + '<div class="d-flex flex-wrap gap-2 mt-3">' + buttons + '</div><details class="pp-history mt-2"><summary>History</summary>' + history + '</details></article>';
    }
    function render() {
        var q = el('ppSearch').value.trim().toLowerCase();
        ['PENDING', 'COMPLETED'].forEach(function(status) {
            var filtered = rows.filter(function(r) { return r.status === status && [r.number,r.party_name,r.note,r.party_type].join(' ').toLowerCase().indexOf(q) !== -1; });
            var key = status === 'PENDING' ? 'Pending' : 'Completed';
            el('pp' + key + 'Count').textContent = filtered.length;
            el('pp' + key).innerHTML = filtered.length ? filtered.map(rowHTML).join('') : '<div class="pp-empty">No ' + key.toLowerCase() + ' promises' + (q ? ' match your search' : ' yet') + '.</div>';
        });
    }
    function refresh() {
        return api('/payment-promises/api/board').then(function(d) { var next=JSON.stringify([d.promises,d.is_admin]); if (next !== fingerprint) { rows=d.promises; isAdmin=d.is_admin; fingerprint=next; render(); } showError('ppError',''); }).catch(function(e) { showError('ppError', 'Could not load promises: ' + e.message); });
    }
    function submit(form, url, body, err, modal) {
        if (busy) return;
        busy = true; var btn=form.querySelector('[type=submit]'); btn.disabled=true; showError(err,'');
        api(url, body).then(function() { bootstrap.Modal.getInstance(el(modal)).hide(); form.reset(); clearPartyPick(); refresh(); }).catch(function(e) { showError(err,e.message); }).finally(function() { busy=false; btn.disabled=false; });
    }
    el('ppSearch').addEventListener('input', render);

    /* ---- searchable party picker with running balances (read-only) ---- */
    var selectedParty = null, comboItems = [], comboActive = -1, comboTimer = null, comboSeq = 0;
    function partyType() { var t = el('ppType'); return t ? t.value : 'Supplier'; }
    function setHint(html) { var h = el('ppPartyHint'); if (h) h.innerHTML = html || ''; }
    function clearPartyPick() {
        selectedParty = null;
        var name = el('ppName'); if (name) name.value = '';
        hideCombo();
        setHint('');
    }
    function hideCombo() {
        var list = el('ppPartyList');
        if (list) list.style.display = 'none';
        var name = el('ppName'); if (name) name.setAttribute('aria-expanded', 'false');
        comboActive = -1;
    }
    function comboRowHTML(it, i) {
        var sub = [it.party_type, it.role || '', it.phone || ''].filter(Boolean).join(' · ');
        var pend = it.pending_count ? '<div class="pp-combo-sub">Pending promise: Rs ' + esc(money(it.pending_promised)) + ' (' + it.pending_count + ')</div>' : '';
        return '<div class="pp-combo-item' + (i === comboActive ? ' pp-active' : '') + '" data-i="' + i + '" role="option"><div><div class="pp-combo-name">' + esc(it.name) + '</div><div class="pp-combo-sub">' + esc(sub) + '</div>' + pend + '</div><div class="text-end"><div class="pp-combo-bal ' + balClass(it.status) + '">Rs ' + esc(money(it.balance)) + '</div><div class="pp-combo-sub">' + esc(it.status) + '</div></div></div>';
    }
    function showCombo() {
        var list = el('ppPartyList'); if (!list) return;
        if (!comboItems.length) { hideCombo(); return; }
        list.innerHTML = comboItems.map(comboRowHTML).join('');
        list.style.display = 'block';
        var name = el('ppName'); if (name) name.setAttribute('aria-expanded', 'true');
    }
    function fetchParties() {
        var name = el('ppName'); if (!name) return;
        var q = name.value.trim();
        var seq = ++comboSeq;
        var list = el('ppPartyList');
        if (list) { list.innerHTML = '<div class="pp-combo-empty">Searching…</div>'; list.style.display = 'block'; }
        api('/payment-promises/api/parties/search?q=' + encodeURIComponent(q) + '&party_type=' + encodeURIComponent(partyType()))
            .then(function(found) {
                if (seq !== comboSeq) return; /* a newer keystroke already won */
                comboItems = found || [];
                comboActive = comboItems.length ? 0 : -1;
                if (!comboItems.length && q) {
                    if (list) { list.innerHTML = '<div class="pp-combo-empty">No master match for “' + esc(q) + '” — it will be saved as a custom name.</div>'; list.style.display = 'block'; }
                    var n = el('ppName'); if (n) n.setAttribute('aria-expanded', 'true');
                    return;
                }
                showCombo();
            })
            .catch(function() { if (seq === comboSeq) hideCombo(); });
    }
    function pickParty(it) {
        if (!it) return;
        selectedParty = it;
        var name = el('ppName'); if (name) name.value = it.name;
        var type = el('ppType'); if (type && it.party_type) type.value = it.party_type;
        hideCombo();
        var pend = it.pending_count ? ' · <span class="text-warning-emphasis">Pending promise Rs ' + esc(money(it.pending_promised)) + ' (' + it.pending_count + ')</span>' : '';
        setHint('<i class="bi bi-check-circle-fill text-success"></i> Selected: <strong>' + esc(it.name) + '</strong> · Running balance <span class="bal ' + balClass(it.status) + '">Rs ' + esc(money(it.balance)) + ' (' + esc(it.status) + ')</span>' + pend);
    }
    function initPartyCombo() {
        var name = el('ppName'), list = el('ppPartyList'), type = el('ppType');
        if (!name || !list) return;
        name.addEventListener('input', function() {
            selectedParty = null;
            setHint(name.value.trim() ? 'Custom name — no master balance. Pick from the list to see a running balance.' : '');
            clearTimeout(comboTimer); comboTimer = setTimeout(fetchParties, 220);
        });
        name.addEventListener('focus', fetchParties);
        name.addEventListener('keydown', function(e) {
            if (list.style.display === 'none') { if (e.key === 'ArrowDown') fetchParties(); return; }
            if (e.key === 'ArrowDown') { comboActive = Math.min(comboActive + 1, comboItems.length - 1); showCombo(); e.preventDefault(); }
            else if (e.key === 'ArrowUp') { comboActive = Math.max(comboActive - 1, 0); showCombo(); e.preventDefault(); }
            else if (e.key === 'Enter') { if (comboActive >= 0 && comboItems[comboActive]) { pickParty(comboItems[comboActive]); e.preventDefault(); } }
            else if (e.key === 'Escape') { hideCombo(); }
        });
        list.addEventListener('mousedown', function(e) {
            var item = e.target.closest('.pp-combo-item'); if (!item) return;
            var it = comboItems[parseInt(item.getAttribute('data-i'), 10)];
            if (it) pickParty(it);
            e.preventDefault();
        });
        name.addEventListener('blur', function() { setTimeout(hideCombo, 150); });
        if (type) type.addEventListener('change', function() {
            selectedParty = null;
            name.value = '';
            setHint('');
            hideCombo();
            fetchParties();
        });
        var modal = el('ppCreateModal');
        if (modal) modal.addEventListener('shown.bs.modal', function() { clearPartyPick(); name.focus(); });
    }
    initPartyCombo();

    var create=el('ppCreateForm');
    if (create) create.addEventListener('submit', function(e) { e.preventDefault(); submit(create,'/payment-promises/api/promises',{party_name:el('ppName').value.trim(),party_type:el('ppType').value,amount:el('ppAmount').value,due_at:el('ppDue').value,note:el('ppNote').value},'ppCreateError','ppCreateModal'); });
    var reset=el('ppResetForm');
    if (reset) reset.addEventListener('submit', function(e) { e.preventDefault(); submit(reset,'/payment-promises/api/promises/'+resetId+'/reset',{due_at:el('ppResetDue').value,reason:el('ppReason').value},'ppResetError','ppResetModal'); });
    document.querySelector('.pp-wrap').addEventListener('click',function(e) {
        var b=e.target.closest('[data-action]'); if (!b || b.disabled) return;
        var id=Number(b.dataset.id), action=b.dataset.action, r=rows.find(function(x) { return x.id === id; }); if (!r) return;
        if (action === 'reset') { resetId=id; reset.reset(); showError('ppResetError',''); el('ppResetLabel').textContent=r.number+' · '+r.party_name; el('ppResetDue').value=r.due_at.slice(0,16); bootstrap.Modal.getOrCreateInstance(el('ppResetModal')).show(); return; }
        var msg=action === 'complete' ? 'Mark this promise fulfilled? This does not record a payment.' : 'Permanently delete this promise and its history?';
        if (!confirm(msg)) return;
        b.disabled=true; api('/payment-promises/api/promises/'+id+'/'+(action === 'complete' ? 'complete' : 'delete'),action === 'delete' ? {confirm:'DELETE'} : {}).then(refresh).catch(function(err) { showError('ppError',err.message); b.disabled=false; });
    });
    refresh(); setInterval(function() { if (!document.hidden && !document.querySelector('.modal.show')) refresh(); },5000);
})();
