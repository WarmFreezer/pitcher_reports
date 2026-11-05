// ── Color picker ─────────────────────────────────────────────────────────────

const COLOR_TOKENS = ['primary', 'secondary', 'tertiary', 'accent'];
const HEX_RE = /^#[0-9a-fA-F]{6}$/;

// Recomputes both the live page preview's --text-on-<token> (table headers,
// buttons, etc. that render elsewhere on the page against this color) and the
// swatch's own label/hex text, which sits directly on the color itself --
// otherwise either one can go right back to unreadable the moment a pick
// lands on a color the hardcoded default text doesn't contrast with.
function _updateColorText(token, value) {
    const textColor = readableTextColor(value);
    document.documentElement.style.setProperty('--text-on-' + token, textColor);
    document.getElementById('color-label-' + token).style.color = textColor;
    document.getElementById('color-' + token + '-text').style.color = textColor;
}

function syncColor(token, value) {
    document.getElementById('color-' + token + '-text').value = value;
    document.documentElement.style.setProperty('--' + token, value);
    document.getElementById('color-card-' + token).style.backgroundColor = value;
    _updateColorText(token, value);
}

function syncColorText(token, value) {
    if (HEX_RE.test(value)) {
        document.getElementById('color-' + token).value = value;
        document.documentElement.style.setProperty('--' + token, value);
        document.getElementById('color-card-' + token).style.backgroundColor = value;
        _updateColorText(token, value);
    }
}

// ── Save ─────────────────────────────────────────────────────────────────────

async function saveSubscription() {
    const colors = {};
    for (const token of COLOR_TOKENS) {
        const el = document.getElementById('color-' + token + '-text');
        if (!el) continue;
        const value = el.value.trim();
        if (!HEX_RE.test(value)) {
            toast(`Invalid hex color for ${token}: "${value}"`, 'error');
            return;
        }
        colors[token] = value;
    }

    // Fire all saves in parallel — each resolves to { ok, data, label } so errors can be reported by name
    const saves = [];

    if (Object.keys(colors).length === COLOR_TOKENS.length) {
        saves.push(
            fetch('/api/subscription/rebrand', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ colors })
            }).then(r => r.json().then(d => ({ ok: r.ok, data: d, label: 'Branding' })))
        );
    }

    const adminEmail = document.getElementById('admin-email');
    if (adminEmail) {
        saves.push(
            fetch('/api/subscription/settings', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ admin_email: adminEmail.value.trim() })
            }).then(r => r.json().then(d => ({ ok: r.ok, data: d, label: 'Settings' })))
        );
    }

    const rosterPayload = collectRoster();
    if (rosterPayload) {
        saves.push(
            fetch('/api/subscription/roster', {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(rosterPayload)
            }).then(r => r.json().then(d => ({ ok: r.ok, data: d, label: 'Roster' })))
        );
    }

    try {
        const results = await Promise.all(saves);
        const failed = results.filter(r => !r.ok);
        if (failed.length) {
            failed.forEach(r => toast(`${r.label}: ${r.data.error}`, 'error'));
        } else {
            toast('Saved successfully.', 'success');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

// ── Logo upload ───────────────────────────────────────────────────────────────

async function handleLogoUpload(event) {
    const file = event.target.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const response = await fetch('/api/subscription/logo', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();
        if (response.ok) {
            const url = data.logo_url + '?t=' + Date.now();
            const preview = document.getElementById('logo-preview');
            if (preview) preview.src = url;
            const headerLogo = document.querySelector('.header-right img');
            if (headerLogo) headerLogo.src = url;
            toast('Logo uploaded successfully.', 'success');
        } else {
            toast(data.error || 'Failed to upload logo.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }

    event.target.value = '';
}

// ── Roster table ──────────────────────────────────────────────────────────────

let _rosterColumns = [];

async function loadRoster() {
    const container = document.getElementById('roster-table-container');
    if (!container) return;
    try {
        const response = await fetch('/api/subscription/roster');
        const data = await response.json();
        if (response.ok) {
            _rosterColumns = data.columns;
            renderRosterTable(data.roster, data.columns);
        }
    } catch {
        container.innerHTML = '<p style="color:red;">Failed to load roster.</p>';
    }
}

function renderRosterTable(roster, columns) {
    const container = document.getElementById('roster-table-container');
    if (!container) return;

    if (!columns || columns.length === 0) {
        container.innerHTML = '<p style="color: var(--text-secondary); margin-bottom: 8px;">No roster uploaded yet.</p>';
        return;
    }

    const headerCells = ['Photo', ...columns, ''].map(c => `<th>${c}</th>`).join('');
    const rows = roster.map(row => buildRosterRow(row, columns)).join('');

    container.innerHTML = `
        <div class="roster-scroll">
            <table class="roster-table">
                <thead><tr>${headerCells}</tr></thead>
                <tbody id="roster-body">${rows}</tbody>
            </table>
        </div>`;
}

// Sanitise values before inserting into HTML attribute strings built with template literals
function escapeAttr(v) {
    return String(v ?? '').replace(/&/g, '&amp;').replace(/"/g, '&quot;');
}

function buildRosterRow(row, columns) {
    const trackmanId = row[columns[0]] ?? '';
    // Cache-busting timestamp prevents the browser from serving a stale 404 after a new pfp is uploaded
    const pfpUrl = `/storage/schools/${window._schoolId}/assets/players/${trackmanId}/pfp.png?t=${Date.now()}`;

    const pfpCell = `
        <td class="pfp-cell">
            <img class="player-pfp" src="${pfpUrl}" onerror="if(!this._triedSchool){this._triedSchool=true;this.src='/storage/schools/'+window._schoolId+'/assets/logo.png';}else{this.onerror=null;this.src='/static/resources/'+(document.documentElement.getAttribute('data-theme')==='dark'?'statline-logo':'statline-logo-light')+'.svg';}">
            <input type="file" accept=".png,.jpg,.jpeg" style="display:none"
                   onchange="uploadPlayerPfp('${trackmanId}', this)">
            <span class="pfp-edit" onclick="this.previousElementSibling.click()">✎</span>
        </td>`;

    const dataCells = columns.map(col =>
        `<td><input class="roster-input" value="${escapeAttr(row[col])}" data-col="${escapeAttr(col)}"></td>`
    ).join('');

    const deleteCell = `<td><button class="roster-delete-btn" onclick="deleteRosterRow(this)">×</button></td>`;

    return `<tr>${pfpCell}${dataCells}${deleteCell}</tr>`;
}

function addRosterRow() {
    const tbody = document.getElementById('roster-body');
    if (!tbody || _rosterColumns.length === 0) return;
    const emptyRow = Object.fromEntries(_rosterColumns.map(c => [c, '']));
    tbody.insertAdjacentHTML('beforeend', buildRosterRow(emptyRow, _rosterColumns));
}

function deleteRosterRow(btn) {
    btn.closest('tr').remove();
}

function collectRoster() {
    const tbody = document.getElementById('roster-body');
    if (!tbody || _rosterColumns.length === 0) return null;
    const rows = Array.from(tbody.querySelectorAll('tr')).map(tr => {
        const inputs = tr.querySelectorAll('.roster-input');
        const row = {};
        inputs.forEach(input => { row[input.dataset.col] = input.value; });
        return row;
    });
    return { columns: _rosterColumns, rows };
}

async function uploadPlayerPfp(playerId, fileInput) {
    if (!playerId || !fileInput.files[0]) return;
    const formData = new FormData();
    formData.append('file', fileInput.files[0]);
    try {
        const response = await fetch(`/api/subscription/roster/pfp/${playerId}`, {
            method: 'POST',
            body: formData
        });
        const data = await response.json();
        if (response.ok) {
            const img = fileInput.closest('td').querySelector('.player-pfp');
            if (img) img.src = data.pfp_url + '?t=' + Date.now();
            toast('Profile picture updated.', 'success');
        } else {
            toast(data.error || 'Failed to upload profile picture.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
    fileInput.value = '';
}

async function handleFolderUpload(event) {
    const files = Array.from(event.target.files).filter(f =>
        /\.(png|jpe?g)$/i.test(f.name)
    );
    if (!files.length) {
        toast('No PNG or JPG images found in the selected folder.', 'error');
        event.target.value = '';
        return;
    }

    const formData = new FormData();
    files.forEach(f => formData.append('files', f));

    try {
        const response = await fetch('/api/subscription/roster/pfp/bulk', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();
        if (response.ok) {
            let msg = data.message;
            if (data.unmatched && data.unmatched.length) {
                msg += `\n\nUnmatched:\n${data.unmatched.join('\n')}`;
            }
            toast(msg, data.unmatched?.length ? 'info' : 'success');
            loadRoster();
        } else {
            toast(data.error || 'Failed to upload photos.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }

    event.target.value = '';
}

async function uploadRoster() {
    const fileInput = document.getElementById('roster-upload');
    if (!fileInput) return;

    const file = fileInput.files[0];
    if (!file) return;

    const formData = new FormData();
    formData.append('file', file);
    try {
        const response = await fetch('/api/subscription/roster', {
            method: 'POST',
            body: formData
        });
        const data = await response.json();
        if (response.ok) {
            toast('Roster uploaded successfully.', 'success');
            loadRoster();
        } else {
            toast(data.error || 'Failed to upload roster.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }

    fileInput.value = '';
}

// ── Section toggle ────────────────────────────────────────────────────────────

function toggleSection(id, heading) {
    const el = document.getElementById(id);
    el.classList.toggle('open');
    heading.classList.toggle('open');
}

// ── Team members ────────────────────────────────────────────────────────────

async function updateUserRole(userId, role) {
    try {
        const response = await fetch(`/api/subscription/users/${userId}/role`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ role })
        });
        const data = await response.json();
        if (response.ok) {
            toast(data.message, 'success');
            setTimeout(() => window.location.reload(), 1000);
        } else {
            toast(data.error || 'Failed to update role.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

async function inviteRequest(url, method, body) {
    try {
        const response = await fetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: body && JSON.stringify(body)
        });
        const data = await response.json();
        if (response.ok) {
            toast(data.message, 'success');
            setTimeout(() => window.location.reload(), 1000);
        } else {
            toast(data.error || 'Invite request failed.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

function addInvite() {
    inviteRequest('/api/subscription/invites', 'POST', { email: document.getElementById('invite-email').value });
}

function deleteInvite(inviteId) {
    inviteRequest(`/api/subscription/invites/${inviteId}`, 'DELETE');
}

// ── Subscription management ───────────────────────────────────────────────────

async function startSubscription() {
    try {
        const response = await fetch('/api/subscription/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        if (response.ok) {
            if (data.reactivated) {
                // Subscription was still alive (cancel_at_period_end) — just undo the cancellation
                toast(data.message, 'success');
                setTimeout(() => window.location.reload(), 1500);
            } else {
                window.location.href = `/checkout?client_secret=${data.client_secret}`;
            }
        } else {
            toast(data.error || 'Failed to start subscription.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

async function changeTier() {
    const tier = parseInt(document.getElementById('tier-select-value').value, 10);
    try {
        const response = await fetch('/api/subscription/change-tier', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ tier })
        });
        const data = await response.json();
        if (response.ok) {
            toast(data.message, 'success');
            setTimeout(() => window.location.reload(), 1500);
        } else {
            toast(data.error || 'Failed to change plan.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

function showCancelForm() {
    document.getElementById('cancel-subscription-btn-wrap').style.display = 'none';
    document.getElementById('cancel-subscription-form').classList.add('open');
    document.getElementById('cancel-confirm-input').focus();
}

function hideCancelForm() {
    document.getElementById('cancel-subscription-btn-wrap').style.display = 'block';
    document.getElementById('cancel-subscription-form').classList.remove('open');
    document.getElementById('cancel-confirm-input').value = '';
}

async function cancelSubscription() {
    const confirmation = document.getElementById('cancel-confirm-input').value.trim();
    if (confirmation !== 'CANCEL') {
        toast('Please type CANCEL to confirm.', 'error');
        return;
    }
    try {
        const response = await fetch('/api/subscription/cancel', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });
        const data = await response.json();
        if (response.ok) {
            toast(data.message, data.permanent ? 'info' : 'success');
            if (!data.permanent) setTimeout(() => window.location.href = '/dashboard', 1500);
        } else {
            toast(data.error || 'Failed to cancel subscription.', 'error');
        }
    } catch {
        toast('An error occurred. Please try again.', 'error');
    }
}

// ── Init ──────────────────────────────────────────────────────────────────────

// Roster auto-load — reads school slug from the body data attribute set by the template
(function () {
    if (document.getElementById('roster-table-container')) {
        window._schoolId = document.body.dataset.schoolId || '';
        loadRoster();
    }
})();

// FAB-vs-footer positioning (core.js's loadFooter() calls positionFabAboveFooter()
// and wires up its own scroll/resize listeners) -- shared with the master panel,
// which has the identical .save-fab + #footer-placeholder pairing.
