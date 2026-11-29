/* Isolated tracker: no payment or ledger operations. */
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
        api(url, body).then(function() { bootstrap.Modal.getInstance(el(modal)).hide(); form.reset(); refresh(); }).catch(function(e) { showError(err,e.message); }).finally(function() { busy=false; btn.disabled=false; });
    }
    el('ppSearch').addEventListener('input', render);
    var create=el('ppCreateForm');
    if (create) create.addEventListener('submit', function(e) { e.preventDefault(); submit(create,'/payment-promises/api/promises',{party_name:el('ppName').value,party_type:el('ppType').value,amount:el('ppAmount').value,due_at:el('ppDue').value,note:el('ppNote').value},'ppCreateError','ppCreateModal'); });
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
