// Uploader queue, drag-and-drop, and WebSocket progress
function randomId() {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
  const buf = new Uint8Array(16);
  crypto.getRandomValues(buf);
  return Array.from(buf, (b) => b.toString(16).padStart(2, '0')).join('');
}

const sessionId = randomId();

function getDeviceId() {
  try {
    let id = localStorage.getItem('immich_drop_device_id');
    if (!id) {
      id = randomId();
      localStorage.setItem('immich_drop_device_id', id);
    }
    return id;
  } catch {
    return 'anon';
  }
}

function computeFingerprint() {
  try {
    const id = getDeviceId();
    const ua = navigator.userAgent || '';
    const lang = navigator.language || '';
    const plat = navigator.platform || '';
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || '';
    const scr = (screen && (screen.width + 'x' + screen.height + 'x' + screen.colorDepth)) || '';
    const raw = [id, ua, lang, plat, tz, scr].join('|');
    let h = 0;
    for (let i = 0; i < raw.length; i++) {
      h = (h << 5) - h + raw.charCodeAt(i);
      h |= 0;
    }
    return id + ':' + Math.abs(h);
  } catch {
    return getDeviceId();
  }
}

const FINGERPRINT = computeFingerprint();
const CFG = { chunked_uploads_enabled: false, chunk_size_mb: 95 };

let INVITE_TOKEN = null;
try {
  const parts = (window.location.pathname || '').split('/').filter(Boolean);
  if (parts[0] === 'invite' && parts[1]) {
    INVITE_TOKEN = parts[1];
  }
} catch {}

let items = [];
let socket;

const STATUS_ORDER = { queued: 0, sending: 1, checking: 2, uploading: 3, duplicate: 4, done: 4, error: 5 };
const FINAL_STATES = new Set(['done', 'duplicate', 'error']);

const BADGE_META = {
  queued: { label: 'Queued', cls: '' },
  sending: { label: 'Sending', cls: 'badge--blue' },
  checking: { label: 'Checking', cls: 'badge--blue' },
  uploading: { label: 'Uploading', cls: 'badge--blue' },
  processing: { label: 'Processing', cls: 'badge--blue' },
  done: { label: 'Done', cls: 'badge--green' },
  duplicate: { label: 'Duplicate', cls: 'badge--amber' },
  error: { label: 'Error', cls: 'badge--red' },
};

if (window.__header && window.__header.getConfig) {
  window.__header.getConfig().then((j) => {
    if (!j || typeof j !== 'object') return;
    CFG.chunked_uploads_enabled = !!j.chunked_uploads_enabled;
    const n = parseFloat(j.chunk_size_mb);
    if (!Number.isNaN(n) && n > 0) CFG.chunk_size_mb = n;
  });
}

function human(bytes) {
  if (!bytes) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return (bytes / Math.pow(k, i)).toFixed(i === 0 ? 0 : 1) + ' ' + sizes[i];
}

function showToast(text, kind) {
  if (window.__header && window.__header.showToast) {
    window.__header.showToast(text, kind);
  }
}

function formatErr(code, fallback) {
  if (window.__header && window.__header.formatApiError) {
    return window.__header.formatApiError(code, fallback);
  }
  return code || fallback || 'Upload failed.';
}

function addItem(file) {
  const id = randomId();
  items.unshift({ id, file, name: file.name, size: file.size, status: 'queued', progress: 0, message: '' });
  render();
}

function retryItem(id) {
  const it = items.find((x) => x.id === id);
  if (!it || !it.file) return;
  it.status = 'queued';
  it.progress = 0;
  it.message = '';
  render();
  runQueue();
}

function createItemCard(it) {
  const card = document.createElement('div');
  card.className = 'upload-item';
  card.dataset.id = it.id;

  const header = document.createElement('div');
  header.className = 'upload-item__header';

  const left = document.createElement('div');
  left.className = 'upload-item__meta';

  const nameEl = document.createElement('span');
  nameEl.className = 'upload-item__name';
  nameEl.title = it.name;
  nameEl.textContent = it.name;

  const sizeEl = document.createElement('span');
  sizeEl.className = 'upload-item__size';
  sizeEl.textContent = human(it.size);

  left.appendChild(nameEl);
  left.appendChild(sizeEl);

  const right = document.createElement('div');
  right.className = 'upload-item__right';

  const retryBtn = document.createElement('button');
  retryBtn.type = 'button';
  retryBtn.className = 'btn btn--sm hidden';
  retryBtn.textContent = 'Retry';
  retryBtn.onclick = () => retryItem(it.id);

  const badge = document.createElement('span');
  badge.className = 'badge';

  right.appendChild(retryBtn);
  right.appendChild(badge);
  header.appendChild(left);
  header.appendChild(right);
  card.appendChild(header);

  const bar = document.createElement('div');
  bar.className = 'upload-item__bar';
  const fill = document.createElement('div');
  fill.className = 'upload-item__fill';
  bar.appendChild(fill);
  card.appendChild(bar);

  const msg = document.createElement('div');
  msg.className = 'upload-item__msg';
  card.appendChild(msg);

  card._refs = { badge, retryBtn, fill, msg };
  return card;
}

function patchItemCard(card, it) {
  const { badge, retryBtn, fill, msg } = card._refs;
  const isProcessing = it.status === 'uploading' && it.progress >= 100;
  const badgeKey = isProcessing ? 'processing' : it.status;
  const meta = BADGE_META[badgeKey] || { label: it.status, cls: '' };

  badge.textContent = meta.label;
  badge.className = meta.cls ? 'badge ' + meta.cls : 'badge';

  retryBtn.classList.toggle('hidden', it.status !== 'error' || !it.file);

  const pct = Math.max(it.progress, FINAL_STATES.has(it.status) ? 100 : it.progress);
  const fillMod =
    it.status === 'done'
      ? ' upload-item__fill--done'
      : it.status === 'duplicate'
        ? ' upload-item__fill--dup'
        : it.status === 'error'
          ? ' upload-item__fill--err'
          : '';
  fill.className = 'upload-item__fill' + fillMod;
  fill.style.width = pct + '%';

  let defaultMsg;
  if (it.status === 'uploading') {
    defaultMsg = it.progress >= 100 ? 'Processing...' : 'Uploading ' + it.progress + '%';
  } else if (it.status === 'sending') {
    defaultMsg = it.progress >= 100 ? 'Waiting for server...' : 'Sending ' + it.progress + '%';
  } else if (it.status === 'checking') {
    defaultMsg = 'Checking duplicates...';
  } else if (it.status === 'queued') {
    defaultMsg = 'Waiting in queue';
  } else {
    defaultMsg = meta.label;
  }

  msg.textContent = it.message || defaultMsg;
  msg.className = it.status === 'error' ? 'upload-item__msg upload-item__msg--err' : 'upload-item__msg';
}

// Reconcile item cards in place so progress bars animate smoothly
function render() {
  const itemsEl = document.getElementById('items');
  const queueSummary = document.getElementById('queueSummary');
  if (!itemsEl) return;

  const existing = new Map();
  Array.from(itemsEl.children).forEach((el) => {
    if (el.dataset && el.dataset.id) existing.set(el.dataset.id, el);
  });

  const keepIds = new Set(items.map((it) => it.id));
  existing.forEach((el, id) => {
    if (!keepIds.has(id)) el.remove();
  });

  items.forEach((it, idx) => {
    let card = existing.get(it.id);
    if (!card) {
      card = createItemCard(it);
    }
    patchItemCard(card, it);
    const currentAtIdx = itemsEl.children[idx];
    if (currentAtIdx !== card) {
      itemsEl.insertBefore(card, currentAtIdx || null);
    }
  });

  const c = { queued: 0, uploading: 0, done: 0, dup: 0, err: 0 };
  for (const it of items) {
    if (it.status === 'queued' || it.status === 'checking') c.queued++;
    if (it.status === 'uploading' || it.status === 'sending') c.uploading++;
    if (it.status === 'done') c.done++;
    if (it.status === 'duplicate') c.dup++;
    if (it.status === 'error') c.err++;
  }

  if (queueSummary) queueSummary.classList.toggle('hidden', items.length === 0);
  const elQ = document.getElementById('countQueued');
  const elU = document.getElementById('countUploading');
  const elD = document.getElementById('countDone');
  const elDup = document.getElementById('countDup');
  const elE = document.getElementById('countErr');
  if (elQ) elQ.textContent = c.queued;
  if (elU) elU.textContent = c.uploading;
  if (elD) elD.textContent = c.done;
  if (elDup) elDup.textContent = c.dup;
  if (elE) elE.textContent = c.err;

  if (btnClearFinished) btnClearFinished.disabled = c.done + c.dup === 0;
  if (btnClearAll) btnClearAll.disabled = items.length === 0;
}

// --- WebSocket progress ---
function openSocket() {
  socket = new WebSocket((location.protocol === 'https:' ? 'wss' : 'ws') + '://' + location.host + '/ws');
  socket.onopen = () => {
    socket.send(JSON.stringify({ session_id: sessionId }));
  };
  socket.onmessage = (evt) => {
    let msg;
    try {
      msg = JSON.parse(evt.data);
    } catch {
      return;
    }
    const { item_id, status, progress, message } = msg;
    const it = items.find((x) => x.id === item_id);
    if (!it || FINAL_STATES.has(it.status)) return;

    const cur = STATUS_ORDER[it.status] ?? 0;
    const inc = STATUS_ORDER[status] ?? 0;
    if (inc >= cur) {
      const phaseChanged = inc > cur;
      it.status = status;
      if (typeof progress === 'number') {
        it.progress = phaseChanged ? progress : Math.max(it.progress || 0, progress);
      }
    }
    if (message) {
      it.message = formatServerMessage(message);
    }
    if (FINAL_STATES.has(it.status)) {
      it.progress = 100;
    }
    render();
  };
  socket.onclose = () => setTimeout(openSocket, 2000);
}
openSocket();

function formatServerMessage(raw) {
  if (!raw) return '';
  const s = String(raw).replace(/\u2026/g, '...');
  const albumMatch = s.match(/added to album '([^']+)'/i);
  if (/^created\b/i.test(s)) {
    return albumMatch ? 'Uploaded to ' + albumMatch[1] : 'Uploaded';
  }
  if (/^duplicate/i.test(s) || /already uploaded/i.test(s)) {
    return 'Already in library';
  }
  return formatErr(s, s);
}

// --- Upload queue ---
let inflight = 0;

async function runNext() {
  if (inflight >= 3) return;
  const next = items.find((i) => i.status === 'queued');
  if (!next) return;
  next.status = 'sending';
  next.progress = 0;
  render();
  inflight++;
  try {
    if (CFG.chunked_uploads_enabled && next.file.size > CFG.chunk_size_mb * 1024 * 1024) {
      await uploadChunked(next);
    } else {
      await uploadWhole(next);
    }
  } catch (err) {
    next.status = 'error';
    next.message = formatErr(err && err.message ? err.message : String(err), 'Upload failed.');
    render();
  } finally {
    inflight--;
    setTimeout(runNext, 50);
  }
}

function runQueue() {
  for (let i = 0; i < 3; i++) runNext();
}

function postForm(url, form, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.responseType = 'json';
    if (xhr.upload && onProgress) {
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(Math.round((e.loaded * 100) / e.total));
      };
    }
    xhr.onload = () => resolve({ ok: xhr.status >= 200 && xhr.status < 300, body: xhr.response || {} });
    xhr.onerror = () => reject(new Error('Network error.'));
    xhr.send(form);
  });
}

function finishUpload(next, ok, body) {
  if (!ok && next.status !== 'error') {
    next.status = 'error';
    next.message = formatErr(body.error, 'Upload failed.');
    render();
    return;
  }
  if (ok) {
    const statusText = body && body.status ? String(body.status) : '';
    const isDuplicate = /duplicate/i.test(statusText);
    next.status = isDuplicate ? 'duplicate' : 'done';
    next.message = formatServerMessage(statusText) || (isDuplicate ? 'Already in library' : 'Uploaded');
    next.progress = 100;
    render();
    showToast(isDuplicate ? 'Duplicate: ' + next.name : 'Uploaded: ' + next.name, isDuplicate ? 'warn' : 'ok');
  }
}

async function uploadWhole(next) {
  const form = new FormData();
  form.append('file', next.file);
  form.append('item_id', next.id);
  form.append('session_id', sessionId);
  form.append('last_modified', next.file.lastModified || '');
  if (INVITE_TOKEN) form.append('invite_token', INVITE_TOKEN);
  form.append('fingerprint', FINGERPRINT);

  let lastPct = -1;
  const res = await postForm('/api/upload', form, (pct) => {
    if (pct === lastPct) return;
    lastPct = pct;
    if ((STATUS_ORDER[next.status] ?? 0) <= STATUS_ORDER.sending) {
      next.status = 'sending';
      next.progress = pct;
      render();
    }
  });
  finishUpload(next, res.ok, res.body || {});
}

async function uploadChunked(next) {
  const chunkBytes = Math.max(1, Math.round(CFG.chunk_size_mb * 1024 * 1024));
  const total = Math.ceil(next.file.size / chunkBytes) || 1;

  try {
    const ri = await fetch('/api/upload/chunk/init', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({
        item_id: next.id,
        session_id: sessionId,
        name: next.file.name,
        size: next.file.size,
        last_modified: next.file.lastModified || '',
        invite_token: INVITE_TOKEN || '',
        content_type: next.file.type || 'application/octet-stream',
        fingerprint: FINGERPRINT,
      }),
    });
    if (!ri.ok) {
      const ji = await ri.json().catch(() => ({}));
      throw new Error(formatErr(ji.error, 'Chunk init failed.'));
    }
  } catch (e) {
    throw e;
  }

  let uploaded = 0;
  for (let i = 0; i < total; i++) {
    const start = i * chunkBytes;
    const end = Math.min(next.file.size, start + chunkBytes);
    const blob = next.file.slice(start, end);
    const fd = new FormData();
    fd.append('item_id', next.id);
    fd.append('session_id', sessionId);
    fd.append('chunk_index', String(i));
    fd.append('total_chunks', String(total));
    if (INVITE_TOKEN) fd.append('invite_token', INVITE_TOKEN);
    fd.append('fingerprint', FINGERPRINT);
    fd.append('chunk', blob, next.file.name + '.part' + i);
    const r = await fetch('/api/upload/chunk', { method: 'POST', body: fd });
    if (!r.ok) {
      const j = await r.json().catch(() => ({}));
      throw new Error(formatErr(j.error, 'Chunk ' + (i + 1) + ' failed.'));
    }
    uploaded++;
    next.status = 'sending';
    next.progress = Math.round((uploaded / total) * 100);
    render();
  }

  const rc = await fetch('/api/upload/chunk/complete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({
      item_id: next.id,
      session_id: sessionId,
      name: next.file.name,
      last_modified: next.file.lastModified || '',
      invite_token: INVITE_TOKEN || '',
      content_type: next.file.type || 'application/octet-stream',
      fingerprint: FINGERPRINT,
      total_chunks: total,
    }),
  });
  const body = await rc.json().catch(() => ({}));
  finishUpload(next, rc.ok, body);
}

// --- DOM wiring ---
const dz = document.getElementById('dropzone');
const fi = document.getElementById('fileInput');
const btnClearFinished = document.getElementById('btnClearFinished');
const btnClearAll = document.getElementById('btnClearAll');

const ACCEPTED_EXT = /\.(jpe?g|png|heic|heif|webp|gif|tiff|bmp|mp4|mov|m4v|avi|mkv)$/i;

function isDropzoneDisabled() {
  return !dz || dz.classList.contains('dropzone--disabled') || (fi && fi.disabled);
}

function enqueueFiles(fileList) {
  const files = Array.from(fileList || []);
  if (!files.length) return;
  const accepted = files.filter((f) => /^(image|video)\//.test(f.type) || ACCEPTED_EXT.test(f.name));
  const skipped = files.length - accepted.length;
  if (skipped > 0) {
    showToast('Skipped ' + skipped + ' unsupported ' + (skipped === 1 ? 'file.' : 'files.'), 'warn');
  }
  if (!accepted.length) return;
  accepted.forEach(addItem);
  runQueue();
}

if (dz) {
  ['dragenter', 'dragover'].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      if (isDropzoneDisabled()) return;
      dz.classList.add('drag-over');
    })
  );
  ['dragleave', 'drop'].forEach((ev) =>
    dz.addEventListener(ev, (e) => {
      e.preventDefault();
      dz.classList.remove('drag-over');
    })
  );
  dz.addEventListener('drop', (e) => {
    e.preventDefault();
    if (isDropzoneDisabled()) return;
    enqueueFiles(e.dataTransfer && e.dataTransfer.files);
  });
}

const isTouch = 'ontouchstart' in window || navigator.maxTouchPoints > 0;
let suppressClicksUntil = 0;

if (fi) {
  fi.removeAttribute('capture');
  fi.addEventListener('click', (e) => e.stopPropagation());
  fi.onchange = () => {
    suppressClicksUntil = Date.now() + 800;
    enqueueFiles(fi.files);
    setTimeout(() => {
      try { fi.value = ''; } catch {}
    }, 500);
  };
}

if (dz && !isTouch) {
  dz.addEventListener('click', (e) => {
    if (isDropzoneDisabled()) return;
    if (e.target && e.target.closest('label, button, input, a')) return;
    if (Date.now() < suppressClicksUntil) return;
    try { fi.value = ''; } catch {}
    fi.click();
  });
}

if (btnClearFinished) {
  btnClearFinished.onclick = () => {
    items = items.filter((i) => !['done', 'duplicate'].includes(i.status));
    render();
    fetch('/api/album/reset', { method: 'POST' }).catch(() => {});
  };
}

if (btnClearAll) {
  btnClearAll.onclick = () => {
    items = [];
    render();
    fetch('/api/album/reset', { method: 'POST' }).catch(() => {});
  };
}

render();
