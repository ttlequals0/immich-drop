// Admin dashboard logic for immich-drop
// Admin-only templates escape all values via escAttr().

(function () {
  var albumSelectWrap = document.getElementById('albumSelectWrap');
  var albumSelect = document.getElementById('albumSelect');
  var albumInputWrap = document.getElementById('albumInputWrap');
  var albumInput = document.getElementById('albumInput');
  var albumHint = document.getElementById('albumHint');
  var btnCreateAlbum = document.getElementById('btnCreateAlbum');
  var btnCreate = document.getElementById('btnCreate');
  var usage = document.getElementById('usage');
  var days = document.getElementById('days');
  var result = document.getElementById('result');
  var linkOut = document.getElementById('linkOut');
  var btnCopy = document.getElementById('btnCopy');
  var qrImg = document.getElementById('qrImg');
  var passwordInput = document.getElementById('password');

  function toast(text, kind) {
    if (window.__header && window.__header.showToast) {
      window.__header.showToast(text, kind || 'ok');
    }
  }

  function escAttr(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/"/g, '&quot;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
  }

  var PLATFORM_LABELS = {
    tiktok: 'TikTok',
    instagram: 'Instagram',
    reddit: 'Reddit',
    youtube: 'YouTube',
    twitter: 'X / Twitter',
    facebook: 'Facebook',
    flickr: 'Flickr',
    tumblr: 'Tumblr',
    imgur: 'Imgur',
    artstation: 'ArtStation',
    deviantart: 'DeviantArt',
    pixiv: 'Pixiv',
    danbooru: 'Danbooru',
    bluesky: 'Bluesky',
    pinterest: 'Pinterest',
  };

  function platformLabel(p) {
    var k = String(p || '').toLowerCase();
    return PLATFORM_LABELS[k] || (k ? k.charAt(0).toUpperCase() + k.slice(1) : '');
  }

  // Accessible modal helper (role="dialog", Escape key, focus restore)
  function openModal(titleText, bodyEl, small, triggerEl) {
    var dlg = document.createElement('div');
    dlg.className = 'modal-overlay';
    dlg.setAttribute('role', 'dialog');
    dlg.setAttribute('aria-modal', 'true');

    var panel = document.createElement('div');
    panel.className = 'modal-panel' + (small ? ' modal-panel--sm' : '');

    var hdr = document.createElement('div');
    hdr.className = 'modal-header';

    var titleId = 'modal-title-' + Date.now();
    var h3 = document.createElement('h3');
    h3.id = titleId;
    h3.textContent = titleText;
    dlg.setAttribute('aria-labelledby', titleId);

    var closeBtn = document.createElement('button');
    closeBtn.type = 'button';
    closeBtn.className = 'btn btn--sm';
    closeBtn.textContent = 'Close';

    function close() {
      document.removeEventListener('keydown', onKey);
      dlg.remove();
      if (triggerEl && triggerEl.focus) {
        try { triggerEl.focus(); } catch (e) {}
      }
    }

    function onKey(e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        close();
      }
    }

    closeBtn.onclick = close;
    dlg.onclick = function (e) {
      if (e.target === dlg) close();
    };
    document.addEventListener('keydown', onKey);

    hdr.appendChild(h3);
    hdr.appendChild(closeBtn);
    panel.appendChild(hdr);
    panel.appendChild(bodyEl);
    dlg.appendChild(panel);
    document.body.appendChild(dlg);
    closeBtn.focus();
  }

  // --- Albums & Create Link ---
  async function loadAlbums(selectId) {
    try {
      var r = await fetch('/api/albums');
      if (r.status === 403) {
        albumHint.textContent = 'Cannot list albums with this login. Enter an album name or leave blank.';
        albumInputWrap.classList.remove('hidden');
        return;
      }
      if (!r.ok) throw new Error('load');
      var list = await r.json();
      if (Array.isArray(list)) {
        var opts = [{ id: '', name: 'No album' }].concat(
          list.map(function (a) {
            return { id: a.id, name: a.albumName || a.title || a.id };
          })
        );
        albumSelect.innerHTML = opts
          .map(function (a) {
            return '<option value="' + escAttr(a.id) + '">' + escAttr(a.name) + '</option>';
          })
          .join('');
        if (selectId) albumSelect.value = selectId;
        albumSelectWrap.classList.remove('hidden');
        albumInputWrap.classList.remove('hidden');
        albumHint.textContent = 'Select an album or create a new one.';
      }
    } catch (e) {
      albumInputWrap.classList.remove('hidden');
      albumHint.textContent = 'Could not load albums. Enter an album name or leave blank.';
    }
  }

  btnCreateAlbum.onclick = async function () {
    var name = albumInput.value.trim();
    if (!name) {
      toast('Enter an album name.', 'warn');
      albumInput.focus();
      return;
    }
    btnCreateAlbum.disabled = true;
    btnCreateAlbum.textContent = 'Creating...';
    try {
      var r = await fetch('/api/albums', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ name: name }),
      });
      var j = await r.json().catch(function () { return {}; });
      if (!r.ok) {
        toast('Could not create album.', 'err');
        return;
      }
      albumInput.value = '';
      toast('Album "' + name + '" created.', 'ok');
      await loadAlbums(j && j.id ? j.id : '');
    } catch (err) {
      toast('Could not create album.', 'err');
    } finally {
      btnCreateAlbum.disabled = false;
      btnCreateAlbum.textContent = 'Create album';
    }
  };

  btnCreate.onclick = async function () {
    var albumId = null;
    var albumName = null;
    if (!albumSelectWrap.classList.contains('hidden') && albumSelect.value) {
      albumId = albumSelect.value;
      var selectedOption = albumSelect.options[albumSelect.selectedIndex];
      albumName = selectedOption ? selectedOption.text : null;
    } else if (albumInput.value.trim()) {
      albumName = albumInput.value.trim();
    }
    var payload = { maxUses: parseInt(usage.value, 10) };
    var d = days.value.trim();
    if (d) payload.expiresDays = parseInt(d, 10);
    if (albumName) payload.albumName = albumName;
    if (albumId) payload.albumId = albumId;
    var pw = passwordInput && passwordInput.value ? passwordInput.value.trim() : '';
    if (pw) payload.password = pw;
    var allowUrl = document.getElementById('allowUrl');
    if (allowUrl && allowUrl.checked) payload.allowUrlUploads = true;

    btnCreate.disabled = true;
    btnCreate.textContent = 'Creating...';
    try {
      var r = await fetch('/api/invites', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify(payload),
      });
      var j = await r.json().catch(function () { return {}; });
      if (!r.ok) {
        toast('Could not create invite link.', 'err');
        return;
      }
      var link = j.absoluteUrl || location.origin + j.url;
      linkOut.value = link;
      qrImg.src = '/api/qr?text=' + encodeURIComponent(link);
      result.classList.remove('hidden');
      toast('Invite link created.', 'ok');
      if (j && j.token) LAST_CREATED_TOKEN = j.token;
      await loadInvites();
      days.value = '';
      passwordInput.value = '';
      if (allowUrl) allowUrl.checked = false;
    } catch (err) {
      toast('Could not create invite link.', 'err');
    } finally {
      btnCreate.disabled = false;
      btnCreate.textContent = 'Create link';
    }
  };

  btnCopy.onclick = async function () {
    var text = linkOut.value || '';
    if (!text) return;
    var ok = await window.__header.copyText(text);
    if (ok) {
      btnCopy.textContent = 'Copied';
      setTimeout(function () { btnCopy.textContent = 'Copy'; }, 1200);
    } else {
      toast('Copy failed. Select the link manually.', 'err');
    }
  };

  loadAlbums();

  // --- Manage Links ---
  var searchQ = document.getElementById('searchQ');
  var sortSel = document.getElementById('sortSel');
  var btnRefresh = document.getElementById('btnRefresh');
  var invitesTBody = document.getElementById('invitesTBody');
  var chkAll = document.getElementById('chkAll');
  var btnDisableSel = document.getElementById('btnDisableSel');
  var btnEnableSel = document.getElementById('btnEnableSel');
  var btnDeleteSel = document.getElementById('btnDeleteSel');
  var INVITES = [];
  var LAST_CREATED_TOKEN = null;

  function updateBulkButtons() {
    var count = invitesTBody.querySelectorAll('.chkRow:checked').length;
    var suffix = count > 0 ? ' (' + count + ')' : '';
    btnDisableSel.disabled = count === 0;
    btnEnableSel.disabled = count === 0;
    btnDeleteSel.disabled = count === 0;
    btnDisableSel.textContent = 'Disable' + suffix;
    btnEnableSel.textContent = 'Enable' + suffix;
    btnDeleteSel.textContent = 'Delete' + suffix;
  }

  async function loadInvites() {
    var params = new URLSearchParams();
    var q = (searchQ.value || '').trim();
    if (q) params.set('q', q);
    var sort = (sortSel.value || '').trim();
    if (sort) params.set('sort', sort);
    try {
      var r = await fetch('/api/invites?' + params.toString());
      var j = await r.json();
      INVITES = j && j.items ? j.items : [];
    } catch (e) {
      INVITES = [];
    }
    renderInvites();
  }

  function statusBadge(row) {
    var inactive = String(row.inactiveReason || '');
    if (/expired|claimed|exhausted/i.test(inactive)) {
      var label = inactive === 'claimed' || inactive === 'exhausted' ? 'Used' : 'Expired';
      return '<span class="badge badge--red">' + escAttr(label) + '</span>';
    }
    if (row.active) return '<span class="badge badge--green">Active</span>';
    if (/disabled/i.test(inactive)) return '<span class="badge badge--amber">Disabled</span>';
    return '<span class="badge">Inactive</span>';
  }

  function formatBytes(bytes) {
    var b = Number(bytes || 0);
    if (!b) return '0 B';
    var units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var i = Math.floor(Math.log(b) / Math.log(1024));
    var value = b / Math.pow(1024, i);
    return value.toFixed(value >= 10 || i === 0 ? 0 : 1) + ' ' + units[i];
  }

  function renderInvites() {
    if (!INVITES.length) {
      var emptyMsg = (searchQ.value || '').trim() ? 'No matching links.' : 'No invite links yet.';
      invitesTBody.innerHTML = '<tr><td colspan="8" class="table-empty">' + escAttr(emptyMsg) + '</td></tr>';
      if (chkAll) chkAll.checked = false;
      updateBulkButtons();
      return;
    }

    var rows = '';
    for (var i = 0; i < INVITES.length; i++) {
      var row = INVITES[i];
      var status = statusBadge(row);
      var uses = row.maxUses < 0 ? String(row.used || 0) + ' / Unlimited' : (row.used || 0) + ' / ' + row.maxUses;
      var url = location.origin + '/invite/' + row.token;
      var nameEsc = escAttr(row.name);
      var expVal = row.expiresAt ? new Date(row.expiresAt).toISOString().slice(0, 10) : '';
      var expTitle = row.expiresAt ? new Date(row.expiresAt).toLocaleString() : 'Never expires';
      rows +=
        '<tr data-token="' + escAttr(row.token) + '">'
        + '<td class="td-checkbox"><input class="chkRow" type="checkbox" data-token="' + escAttr(row.token) + '" aria-label="Select ' + nameEsc + '"/></td>'
        + '<td class="td-name" data-label="Name"><input class="inName input input--compact" data-token="' + escAttr(row.token) + '" value="' + nameEsc + '" title="' + nameEsc + '" aria-label="Link name"/></td>'
        + '<td data-label="Status">' + status + '</td>'
        + '<td data-label="Uses" style="white-space:nowrap;">' + escAttr(uses) + '</td>'
        + '<td data-label="Expires"><input class="inExpires input input--compact input--date" type="date" data-token="' + escAttr(row.token) + '" value="' + escAttr(expVal) + '" title="' + escAttr(expTitle) + '" aria-label="Expiry date"/></td>'
        + '<td data-label="Album">' + escAttr(row.albumName || 'None') + '</td>'
        + '<td data-label="URLs"><input class="chkUrl" type="checkbox" data-token="' + escAttr(row.token) + '"' + (row.allowUrlUploads ? ' checked' : '') + ' aria-label="Allow URL uploads"/></td>'
        + '<td class="td-actions">'
        + '<div class="row-actions">'
        + '<button type="button" class="btnDetails btn btn--sm btn--icon has-tooltip" data-token="' + escAttr(row.token) + '" aria-label="Uploads"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" width="16" height="16" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg><span class="btn-label">Uploads</span><span class="tooltip">Uploads</span></button>'
        + '<button type="button" class="btnQR btn btn--sm btn--icon has-tooltip" data-url="' + escAttr(url) + '" aria-label="QR code"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M3 3h8v8H3V3zm2 2v4h4V5H5zm8-2h8v8h-8V3zm2 2v4h4V5h-4zM3 13h8v8H3v-8zm2 2v4h4v-4H5zm12 0h-2v2h2v2h-4v2h6v-6h-2v0zm-4-2h2v2h-2v-2zm6-2h2v2h-2v-2z"/></svg><span class="btn-label">QR</span><span class="tooltip">QR code</span></button>'
        + '<a class="btn btn--sm btn--icon has-tooltip" target="_blank" rel="noopener" href="' + escAttr(url) + '" aria-label="Open link"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M14 3h7v7h-2V6.414l-9.293 9.293-1.414-1.414L17.586 5H14V3z"/><path d="M5 5h6v2H7v10h10v-4h2v6H5V5z"/></svg><span class="btn-label">Open</span><span class="tooltip">Open</span></a>'
        + '<button type="button" class="btnCopyLink btn btn--sm btn--icon has-tooltip" data-url="' + escAttr(url) + '" aria-label="Copy link"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M16 1H4a2 2 0 0 0-2 2v12h2V3h12V1zm3 4H8a2 2 0 0 0-2 2v14h13a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm0 16H8V7h11v14z"/></svg><span class="btn-label">Copy</span><span class="tooltip">Copy</span></button>'
        + '<button type="button" class="btnSave btn btn--sm btn--icon has-tooltip" data-token="' + escAttr(row.token) + '" aria-label="Save changes" disabled><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17z"/></svg><span class="btn-label">Save</span><span class="tooltip">Save</span></button>'
        + '</div></td></tr>';
    }
    invitesTBody.innerHTML = rows;

    function updateSaveState(token) {
      var inName = invitesTBody.querySelector('.inName[data-token="' + token + '"]');
      var inExp = invitesTBody.querySelector('.inExpires[data-token="' + token + '"]');
      var btn = invitesTBody.querySelector('.btnSave[data-token="' + token + '"]');
      var chkUrl = invitesTBody.querySelector('.chkUrl[data-token="' + token + '"]');
      if (!inName || !inExp || !chkUrl || !btn) return;
      var changed =
        (inName.value || '').trim() !== (inName.getAttribute('data-original') || '') ||
        (inExp.value || '') !== (inExp.getAttribute('data-original') || '') ||
        chkUrl.checked !== chkUrl.defaultChecked;
      btn.disabled = !changed;
      btn.classList.toggle('btn-save--dirty', changed);
    }

    INVITES.forEach(function (row) {
      var token = row.token;
      var inName = invitesTBody.querySelector('.inName[data-token="' + token + '"]');
      var inExp = invitesTBody.querySelector('.inExpires[data-token="' + token + '"]');
      if (inName) inName.setAttribute('data-original', (row.name || '').trim());
      var dStr = row.expiresAt ? new Date(row.expiresAt).toISOString().slice(0, 10) : '';
      if (inExp) inExp.setAttribute('data-original', dStr);
      if (inName) inName.addEventListener('input', function () { updateSaveState(token); });
      if (inExp) inExp.addEventListener('change', function () { updateSaveState(token); });
      var chkUrl = invitesTBody.querySelector('.chkUrl[data-token="' + token + '"]');
      if (chkUrl) chkUrl.addEventListener('change', function () { updateSaveState(token); });
      updateSaveState(token);
    });

    invitesTBody.querySelectorAll('.chkRow').forEach(function (chk) {
      chk.addEventListener('change', function () {
        var all = invitesTBody.querySelectorAll('.chkRow');
        var checked = invitesTBody.querySelectorAll('.chkRow:checked');
        if (chkAll) chkAll.checked = all.length > 0 && checked.length === all.length;
        updateBulkButtons();
      });
    });

    invitesTBody.querySelectorAll('.btnSave').forEach(function (btn) {
      btn.onclick = async function () {
        var token = btn.getAttribute('data-token');
        if (btn.disabled) return;
        var name = invitesTBody.querySelector('.inName[data-token="' + token + '"]').value.trim();
        var expVal = invitesTBody.querySelector('.inExpires[data-token="' + token + '"]').value;
        var payload = { name: name, allowUrlUploads: invitesTBody.querySelector('.chkUrl[data-token="' + token + '"]').checked };
        if (expVal) {
          var dt = new Date(expVal);
          dt.setHours(23, 59, 59, 999);
          payload.expiresAt = dt.toISOString().slice(0, 19);
        } else {
          payload.expiresAt = null;
        }
        btn.disabled = true;
        try {
          var r = await fetch('/api/invite/' + token, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify(payload),
          });
          if (!r.ok) throw new Error('Update failed');
          toast('Link updated.', 'ok');
          await loadInvites();
        } catch (e) {
          toast('Could not update link.', 'err');
          updateSaveState(token);
        }
      };
    });

    invitesTBody.querySelectorAll('.btnDetails').forEach(function (btn) {
      btn.onclick = async function () {
        var token = btn.getAttribute('data-token');
        try {
          var r = await fetch('/api/invite/' + token + '/uploads');
          if (!r.ok) throw new Error('fetch');
          var j = await r.json();
          var items = j && j.items ? j.items : [];
          var body = document.createElement('div');
          body.className = 'modal-body-scroll';
          if (items.length) {
            var tbl =
              '<table class="data-table data-table--responsive"><thead><tr><th>When</th><th>IP</th><th>Filename</th><th>Size</th></tr></thead><tbody>';
            items.forEach(function (it) {
              tbl +=
                '<tr>'
                + '<td data-label="When">' + escAttr(new Date(it.uploadedAt).toLocaleString()) + '</td>'
                + '<td data-label="IP" class="text-mono text-xs">' + escAttr(it.ip || '-') + '</td>'
                + '<td data-label="File" style="overflow-wrap:anywhere;">' + escAttr(it.filename) + '</td>'
                + '<td data-label="Size" style="white-space:nowrap;">' + escAttr(formatBytes(it.size || 0)) + '</td>'
                + '</tr>';
            });
            tbl += '</tbody></table>';
            body.innerHTML = tbl;
          } else {
            body.className = 'text-sm text-secondary';
            body.textContent = 'No uploads yet.';
          }
          openModal('Uploads', body, false, btn);
        } catch (e) {
          toast('Could not load upload log.', 'err');
        }
      };
    });

    invitesTBody.querySelectorAll('.btnQR').forEach(function (btn) {
      btn.onclick = function () {
        var url = btn.getAttribute('data-url');
        var body = document.createElement('div');
        body.className = 'qr-modal-body';
        var frame = document.createElement('div');
        frame.className = 'qr-frame';
        var img = document.createElement('img');
        img.src = '/api/qr?text=' + encodeURIComponent(url);
        img.alt = 'Invite QR code';
        frame.appendChild(img);
        var linkEl = document.createElement('div');
        linkEl.className = 'qr-modal-url';
        linkEl.textContent = url;
        body.appendChild(frame);
        body.appendChild(linkEl);
        openModal('QR code', body, true, btn);
      };
    });

    invitesTBody.querySelectorAll('.btnCopyLink').forEach(function (btn) {
      btn.onclick = async function () {
        var url = btn.getAttribute('data-url');
        var origHTML = btn.innerHTML;
        var ok = await window.__header.copyText(url);
        if (ok) {
          btn.innerHTML =
            '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41L9 16.17z"/></svg><span class="btn-label">Copied</span>';
          setTimeout(function () { btn.innerHTML = origHTML; }, 1100);
        } else {
          toast('Copy failed.', 'err');
        }
      };
    });

    if (chkAll) chkAll.checked = false;
    updateBulkButtons();

    if (LAST_CREATED_TOKEN) {
      var tr = invitesTBody.querySelector('tr[data-token="' + LAST_CREATED_TOKEN + '"]');
      if (tr) {
        tr.classList.add('row-highlight');
        try { tr.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch (e2) {}
        setTimeout(function () { tr.classList.remove('row-highlight'); }, 1600);
      }
      LAST_CREATED_TOKEN = null;
    }
  }

  btnRefresh.onclick = loadInvites;
  searchQ.oninput = function () {
    clearTimeout(searchQ._t);
    searchQ._t = setTimeout(loadInvites, 250);
  };
  sortSel.onchange = loadInvites;
  chkAll.onchange = function () {
    invitesTBody.querySelectorAll('.chkRow').forEach(function (c) {
      c.checked = chkAll.checked;
    });
    updateBulkButtons();
  };

  function selectedTokens() {
    return Array.from(invitesTBody.querySelectorAll('.chkRow:checked')).map(function (x) {
      return x.getAttribute('data-token');
    });
  }

  btnDisableSel.onclick = async function () {
    var toks = selectedTokens();
    if (!toks.length) return;
    try {
      var r = await fetch('/api/invites/bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ tokens: toks, action: 'disable' }),
      });
      if (!r.ok) throw new Error('disable');
      toast('Disabled ' + toks.length + (toks.length === 1 ? ' link.' : ' links.'), 'ok');
      await loadInvites();
    } catch (e) {
      toast('Could not disable selected links.', 'err');
    }
  };

  btnEnableSel.onclick = async function () {
    var toks = selectedTokens();
    if (!toks.length) return;
    try {
      var r = await fetch('/api/invites/bulk', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ tokens: toks, action: 'enable' }),
      });
      if (!r.ok) throw new Error('enable');
      toast('Enabled ' + toks.length + (toks.length === 1 ? ' link.' : ' links.'), 'ok');
      await loadInvites();
    } catch (e) {
      toast('Could not enable selected links.', 'err');
    }
  };

  btnDeleteSel.onclick = async function () {
    var toks = selectedTokens();
    if (!toks.length) return;
    var label = toks.length === 1 ? '1 selected link' : toks.length + ' selected links';
    if (!confirm('Delete ' + label + '? This cannot be undone.')) return;
    try {
      var r = await fetch('/api/invites/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ tokens: toks }),
      });
      if (!r.ok) throw new Error('delete');
      toast('Deleted ' + label + '.', 'ok');
      await loadInvites();
    } catch (e) {
      toast('Could not delete selected links.', 'err');
    }
  };

  loadInvites();

  // --- Platform Cookies ---
  var cookiePlatform = document.getElementById('cookiePlatform');
  var cookieString = document.getElementById('cookieString');
  var btnSaveCookie = document.getElementById('btnSaveCookie');
  var btnRefreshCookies = document.getElementById('btnRefreshCookies');
  var cookiesTBody = document.getElementById('cookiesTBody');
  var COOKIES = [];
  var PLATFORMS = [];

  async function loadCookies() {
    try {
      var r = await fetch('/api/cookies');
      var j = await r.json();
      COOKIES = j && j.items ? j.items : [];
      PLATFORMS = j && j.platforms ? j.platforms : [];
      cookiePlatform.innerHTML =
        '<option value="">Select...</option>' +
        PLATFORMS.map(function (p) {
          return '<option value="' + escAttr(p) + '">' + escAttr(platformLabel(p)) + '</option>';
        }).join('');
    } catch (e) {
      COOKIES = [];
      PLATFORMS = [];
    }
    renderCookies();
  }

  function fmtDate(iso) {
    try {
      var d = new Date(iso);
      return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: '2-digit' });
    } catch (e) {
      return '-';
    }
  }

  function renderCookies() {
    if (COOKIES.length === 0) {
      cookiesTBody.innerHTML = '<tr><td colspan="4" class="table-empty">No cookies configured.</td></tr>';
      return;
    }
    var rows = '';
    for (var i = 0; i < COOKIES.length; i++) {
      var c = COOKIES[i];
      var preview = c.cookie_preview || (c.cookie_string ? c.cookie_string.slice(0, 40) + '...' : '');
      var staleBadge = c.is_stale
        ? ' <span class="badge badge--amber" title="Older than 7 days">Stale</span>'
        : '';
      var label = platformLabel(c.platform);
      rows +=
        '<tr data-platform="' + escAttr(c.platform) + '">'
        + '<td data-label="Platform" style="font-weight:500;">' + escAttr(label) + '</td>'
        + '<td data-label="Preview" class="text-mono text-xs text-secondary" style="overflow-wrap:anywhere;">' + escAttr(preview) + '</td>'
        + '<td data-label="Updated" style="white-space:nowrap;">' + escAttr(fmtDate(c.updated_at)) + staleBadge + '</td>'
        + '<td class="td-actions">'
        + '<div class="row-actions">'
        + '<button type="button" class="btnEditCookie btn btn--sm btn--icon has-tooltip" data-platform="' + escAttr(c.platform) + '" data-cookie="' + escAttr(c.cookie_string) + '" aria-label="Edit ' + escAttr(label) + '"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04c.39-.39.39-1.02 0-1.41l-2.34-2.34c-.39-.39-1.02-.39-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/></svg><span class="btn-label">Edit</span><span class="tooltip">Edit</span></button>'
        + '<button type="button" class="btnDeleteCookie btn btn--sm btn--icon btn--danger has-tooltip" data-platform="' + escAttr(c.platform) + '" aria-label="Delete ' + escAttr(label) + '"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" width="16" height="16" aria-hidden="true"><path d="M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z"/></svg><span class="btn-label">Delete</span><span class="tooltip">Delete</span></button>'
        + '</div></td></tr>';
    }
    cookiesTBody.innerHTML = rows;

    cookiesTBody.querySelectorAll('.btnEditCookie').forEach(function (btn) {
      btn.onclick = function () {
        cookiePlatform.value = btn.getAttribute('data-platform');
        cookieString.value = btn.getAttribute('data-cookie');
        cookieString.focus();
      };
    });

    cookiesTBody.querySelectorAll('.btnDeleteCookie').forEach(function (btn) {
      btn.onclick = async function () {
        var platform = btn.getAttribute('data-platform');
        var label = platformLabel(platform);
        if (!confirm('Delete ' + label + ' cookies?')) return;
        try {
          var r = await fetch('/api/cookies/' + platform, { method: 'DELETE' });
          if (!r.ok) throw new Error('Delete failed');
          toast('Deleted ' + label + ' cookies.', 'ok');
          await loadCookies();
        } catch (e) {
          toast('Could not delete cookies.', 'err');
        }
      };
    });
  }

  btnSaveCookie.onclick = async function () {
    var platform = cookiePlatform.value.trim();
    var cookie = cookieString.value.trim();
    if (!platform) { toast('Select a platform.', 'warn'); return; }
    if (!cookie) { toast('Paste a cookie header.', 'warn'); return; }
    btnSaveCookie.disabled = true;
    btnSaveCookie.textContent = 'Saving...';
    try {
      var r = await fetch('/api/cookies', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ platform: platform, cookie_string: cookie }),
      });
      var j = await r.json().catch(function () { return {}; });
      if (!r.ok) {
        toast(j.error || 'Could not save cookies.', 'err');
        return;
      }
      toast('Saved ' + platformLabel(platform) + ' cookies.', 'ok');
      cookiePlatform.value = '';
      cookieString.value = '';
      await loadCookies();
    } catch (e) {
      toast('Could not save cookies.', 'err');
    } finally {
      btnSaveCookie.disabled = false;
      btnSaveCookie.textContent = 'Save cookie';
    }
  };

  btnRefreshCookies.onclick = loadCookies;
  loadCookies();

  // --- Reddit API credentials ---
  var redditClientId = document.getElementById('redditClientId');
  var redditRefreshToken = document.getElementById('redditRefreshToken');
  var redditUserAgent = document.getElementById('redditUserAgent');
  var btnSaveReddit = document.getElementById('btnSaveReddit');
  var btnClearReddit = document.getElementById('btnClearReddit');
  var redditStatus = document.getElementById('redditStatus');

  function renderRedditSettings(j) {
    if (redditClientId) redditClientId.value = j.client_id || '';
    if (redditUserAgent) redditUserAgent.value = j.user_agent || '';
    if (redditRefreshToken) redditRefreshToken.value = '';
    if (!redditStatus) return;
    var label = { menu: 'Saved in menu', env: 'From environment' }[j.source] || 'Not configured';
    if (j.source !== 'none') {
      label += j.has_refresh_token ? ' (refresh token set)' : ' (no refresh token)';
    }
    redditStatus.textContent = label;
  }

  async function loadRedditSettings() {
    if (!redditStatus) return;
    try {
      var r = await fetch('/api/settings/reddit');
      if (!r.ok) throw new Error('load');
      renderRedditSettings(await r.json());
    } catch (e) {
      redditStatus.textContent = 'Could not load Reddit settings.';
    }
  }

  if (btnSaveReddit) {
    btnSaveReddit.onclick = async function () {
      var clientId = redditClientId.value.trim();
      if (!clientId) { toast('Enter a client ID.', 'warn'); return; }
      btnSaveReddit.disabled = true;
      btnSaveReddit.textContent = 'Saving...';
      try {
        var r = await fetch('/api/settings/reddit', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({
            client_id: clientId,
            refresh_token: redditRefreshToken.value.trim(),
            user_agent: redditUserAgent.value.trim(),
          }),
        });
        var j = await r.json().catch(function () { return {}; });
        if (!r.ok) {
          toast(j.error || 'Could not save Reddit credentials.', 'err');
          return;
        }
        toast('Saved Reddit credentials.', 'ok');
        renderRedditSettings(j);
      } catch (e) {
        toast('Could not save Reddit credentials.', 'err');
      } finally {
        btnSaveReddit.disabled = false;
        btnSaveReddit.textContent = 'Save';
      }
    };
  }

  if (btnClearReddit) {
    btnClearReddit.onclick = async function () {
      if (!confirm('Clear saved Reddit credentials?')) return;
      btnClearReddit.disabled = true;
      try {
        var r = await fetch('/api/settings/reddit', { method: 'DELETE' });
        if (!r.ok) throw new Error('clear');
        toast('Cleared Reddit credentials.', 'ok');
        renderRedditSettings(await r.json());
      } catch (e) {
        toast('Could not clear Reddit credentials.', 'err');
      } finally {
        btnClearReddit.disabled = false;
      }
    };
  }

  loadRedditSettings();
})();
