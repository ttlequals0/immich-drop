/**
 * URL Upload component for immich-drop
 */

const PLATFORM_LABELS = {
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
  direct_image: 'Direct image',
};

function formatPlatformName(key) {
  if (!key) return '';
  const low = String(key).toLowerCase();
  return PLATFORM_LABELS[low] || low.charAt(0).toUpperCase() + low.slice(1).replace(/_/g, ' ');
}

function plural(n, singular, pluralWord) {
  return n + ' ' + (n === 1 ? singular : pluralWord);
}

class UrlUploader {
  constructor(containerSelector, options = {}) {
    this.container = document.querySelector(containerSelector);
    this.onUploadComplete = options.onUploadComplete || (() => {});
    this.onError = options.onError || console.error;
    this.apiBase = options.apiBase || '';
    this.inviteToken = options.inviteToken || null;
    this.sessionId = options.sessionId || null;
    this.batchMode = false;

    if (this.container) this.init();
  }

  // Invite pages scope the upload to the invite and its claiming session.
  body(fields) {
    if (this.inviteToken) {
      fields.invite_token = this.inviteToken;
      if (this.sessionId) fields.session_id = this.sessionId;
    }
    return JSON.stringify(fields);
  }

  init() {
    this.render();
    this.attachEventListeners();
    this.loadSupportedPlatforms();
  }

  // Static shell template only; dynamic user/API values use DOM methods below.
  render() {
    this.container.innerHTML =
      '<div class="url-uploader">'
      + '<div class="card-header">'
      + '<h3>Upload from URL</h3>'
      + '<button id="url-mode-toggle" type="button" class="btn btn--sm btn--ghost">Multiple URLs</button>'
      + '</div>'
      + '<p class="text-sm text-secondary mb-3">Paste a social media post or direct image URL.</p>'
      + '<div id="single-section">'
      + '<div class="url-input-row">'
      + '<label for="url-input" class="sr-only">Media URL</label>'
      + '<input type="url" inputmode="url" id="url-input" placeholder="https://..." class="input" />'
      + '<button id="url-upload-btn" type="button" class="btn btn--primary">'
      + '<span id="url-btn-text">Upload</span>'
      + '<svg id="url-spinner" class="hidden animate-spin" width="16" height="16" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" aria-hidden="true">'
      + '<circle style="opacity:0.25;" cx="12" cy="12" r="10" stroke="currentColor" stroke-width="4"></circle>'
      + '<path style="opacity:0.75;" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>'
      + '</svg></button></div></div>'
      + '<div class="hidden" id="batch-section">'
      + '<label for="batch-urls" class="form-label">Batch upload</label>'
      + '<textarea id="batch-urls" rows="4" placeholder="One URL per line (max 10)" class="input"></textarea>'
      + '<div class="form-actions mt-2">'
      + '<button id="batch-upload-btn" type="button" class="btn btn--primary">Upload all</button>'
      + '</div></div>'
      + '<div id="url-status" class="url-status hidden" role="status" aria-live="polite"></div>'
      + '<details id="supported-sites" class="url-sites hidden">'
      + '<summary id="supported-sites-summary">Supported sites</summary>'
      + '<div id="supported-platforms" class="platform-tags"></div>'
      + '</details>'
      + '<div id="url-results-wrap" class="hidden">'
      + '<div class="url-results-bar">'
      + '<span class="text-xs text-tertiary">Recent URL uploads</span>'
      + '<button id="url-clear-results" type="button" class="btn btn--sm">Clear</button>'
      + '</div>'
      + '<div id="url-results" class="space-y-sm"></div>'
      + '</div></div>';
  }

  setMode(batch) {
    this.batchMode = !!batch;
    const single = this.container.querySelector('#single-section');
    const batchEl = this.container.querySelector('#batch-section');
    const toggle = this.container.querySelector('#url-mode-toggle');
    single.classList.toggle('hidden', this.batchMode);
    batchEl.classList.toggle('hidden', !this.batchMode);
    toggle.textContent = this.batchMode ? 'Single URL' : 'Multiple URLs';
  }

  attachEventListeners() {
    const input = this.container.querySelector('#url-input');
    const uploadBtn = this.container.querySelector('#url-upload-btn');
    const batchTextarea = this.container.querySelector('#batch-urls');
    const batchBtn = this.container.querySelector('#batch-upload-btn');
    const toggleBtn = this.container.querySelector('#url-mode-toggle');
    const clearBtn = this.container.querySelector('#url-clear-results');

    toggleBtn.addEventListener('click', () => {
      this.setMode(!this.batchMode);
      (this.batchMode ? batchTextarea : input).focus();
    });

    uploadBtn.addEventListener('click', () => this.uploadUrl());
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.uploadUrl();
      }
    });

    const switchOnMultiple = () => {
      const urls = input.value.split(/[\n\s]+/).map((u) => u.trim()).filter(Boolean);
      if (urls.length > 1) {
        input.value = '';
        batchTextarea.value = urls.join('\n');
        this.setMode(true);
        batchTextarea.focus();
      }
    };

    input.addEventListener('input', switchOnMultiple);
    input.addEventListener('paste', () => setTimeout(switchOnMultiple, 0));

    batchBtn.addEventListener('click', () => this.uploadBatch());

    clearBtn.addEventListener('click', () => {
      const resultsDiv = this.container.querySelector('#url-results');
      const wrap = this.container.querySelector('#url-results-wrap');
      resultsDiv.textContent = '';
      wrap.classList.add('hidden');
    });
  }

  async loadSupportedPlatforms() {
    try {
      const resp = await fetch(`${this.apiBase}/api/supported-platforms`);
      if (!resp.ok) return;
      const data = await resp.json();
      const list = Array.isArray(data.platforms) ? data.platforms : [];
      if (!list.length) return;

      const details = this.container.querySelector('#supported-sites');
      const summary = this.container.querySelector('#supported-sites-summary');
      const platformsDiv = this.container.querySelector('#supported-platforms');

      summary.textContent = 'Supported sites (' + list.length + ')';
      platformsDiv.textContent = '';
      list.forEach((p) => {
        const tag = document.createElement('span');
        tag.className = 'platform-tag';
        tag.textContent = formatPlatformName(p);
        platformsDiv.appendChild(tag);
      });
      details.classList.remove('hidden');
    } catch {}
  }

  setStatus(message, type = 'info') {
    const statusDiv = this.container.querySelector('#url-status');
    const map = {
      error: 'url-status--err',
      success: 'url-status--ok',
      info: 'url-status--info',
      warning: 'url-status--warn',
    };
    statusDiv.className = 'url-status ' + (map[type] || map.info);
    statusDiv.textContent = message;
  }

  setLoading(loading) {
    const btn = this.container.querySelector('#url-upload-btn');
    const btnText = this.container.querySelector('#url-btn-text');
    const spinner = this.container.querySelector('#url-spinner');
    const input = this.container.querySelector('#url-input');
    const batchBtn = this.container.querySelector('#batch-upload-btn');
    const batchArea = this.container.querySelector('#batch-urls');
    const toggleBtn = this.container.querySelector('#url-mode-toggle');

    btn.disabled = loading;
    input.disabled = loading;
    batchBtn.disabled = loading;
    batchArea.disabled = loading;
    toggleBtn.disabled = loading;

    if (loading) {
      btnText.textContent = 'Uploading...';
      spinner.classList.remove('hidden');
      batchBtn.textContent = 'Uploading...';
    } else {
      btnText.textContent = 'Upload';
      spinner.classList.add('hidden');
      batchBtn.textContent = 'Upload all';
    }
  }

  async uploadUrl() {
    const input = this.container.querySelector('#url-input');
    const url = input.value.trim();

    if (!url) {
      this.setStatus('Enter a URL.', 'warning');
      return;
    }

    this.setLoading(true);
    this.setStatus('Starting...', 'info');

    try {
      const resp = await fetch(`${this.apiBase}/api/upload/url`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: this.body({ url }),
      });

      const data = await resp.json().catch(() => ({}));

      if (!data.job_id) {
        const msg = data.detail || (window.__header ? window.__header.formatApiError(data.error, 'Upload failed.') : data.error || 'Upload failed.');
        this.setStatus(msg, 'error');
        return;
      }

      this.setStatus('Downloading...', 'info');
      const result = await this.pollJobStatus(data.job_id);

      if (result.status === 'completed' && result.result) {
        const uploadData = result.result;
        let statusMsg;
        if (uploadData.total_uploaded > 1) {
          statusMsg = 'Uploaded ' + uploadData.total_uploaded + ' items.';
        } else if (uploadData.result && uploadData.result.duplicate) {
          statusMsg = 'Already in library.';
        } else {
          statusMsg = 'Uploaded.';
        }
        this.setStatus(statusMsg, uploadData.result && uploadData.result.duplicate ? 'warning' : 'success');
        if (uploadData.result) this.addResult(uploadData.result);
        if (uploadData.additional_results) {
          uploadData.additional_results.forEach((r) => this.addResult(r));
        }
        input.value = '';
        if (uploadData.result) this.onUploadComplete(uploadData.result);
      } else if (result.status === 'failed') {
        this.setStatus(result.error || 'Download failed.', 'error');
        this.onError(result.error);
      } else {
        this.setStatus('Download timed out. Check server logs.', 'error');
      }
    } catch (error) {
      this.setStatus('Error: ' + error.message, 'error');
      this.onError(error);
    } finally {
      this.setLoading(false);
    }
  }

  async pollJobStatus(jobId, intervalMs = 3000, maxAttempts = 100) {
    for (let i = 0; i < maxAttempts; i++) {
      await new Promise((resolve) => setTimeout(resolve, intervalMs));
      try {
        const resp = await fetch(`${this.apiBase}/api/upload/url/status/${jobId}`);
        if (!resp.ok) {
          if (resp.status === 404) {
            return { status: 'failed', error: 'Job expired.' };
          }
          continue;
        }
        const job = await resp.json();
        if (job.status === 'downloading') {
          this.setStatus('Downloading...', 'info');
        } else if (job.status === 'uploading') {
          this.setStatus('Uploading...', 'info');
        }
        if (job.status === 'completed' || job.status === 'failed') {
          return job;
        }
      } catch {}
    }
    return { status: 'failed', error: 'Polling timed out.' };
  }

  async uploadBatch() {
    const textarea = this.container.querySelector('#batch-urls');
    const urls = textarea.value.split('\n').map((u) => u.trim()).filter(Boolean);

    if (urls.length === 0) {
      this.setStatus('Enter at least one URL.', 'warning');
      return;
    }

    if (urls.length > 10) {
      this.setStatus('Limit: 10 URLs at a time.', 'warning');
      return;
    }

    this.setLoading(true);
    this.setStatus('Downloading ' + plural(urls.length, 'URL', 'URLs') + '...', 'info');

    try {
      const resp = await fetch(`${this.apiBase}/api/upload/urls`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: this.body({ urls }),
      });

      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        this.setStatus(data.detail || (window.__header ? window.__header.formatApiError(data.error, 'Batch upload failed.') : data.error || 'Batch upload failed.'), 'error');
        return;
      }

      const summary =
        data.successful + ' uploaded, '
        + plural(data.duplicates, 'duplicate', 'duplicates') + ', '
        + data.failed + ' failed.';
      this.setStatus(summary, data.failed > 0 ? 'warning' : 'success');

      (data.results || []).forEach((result) => this.addResult(result));
      textarea.value = '';
      this.setMode(false);
    } catch (error) {
      this.setStatus('Error: ' + error.message, 'error');
      this.onError(error);
    } finally {
      this.setLoading(false);
    }
  }

  addResult(result) {
    const wrap = this.container.querySelector('#url-results-wrap');
    const resultsDiv = this.container.querySelector('#url-results');
    const isDup = !!result.duplicate;
    const isOk = !isDup && result.status === 'success';
    const badgeClass = isDup ? 'badge--amber' : isOk ? 'badge--green' : 'badge--red';
    const badgeLabel = isDup ? 'Duplicate' : isOk ? 'Uploaded' : 'Failed';

    const resultEl = document.createElement('div');
    resultEl.className = 'upload-item';

    const header = document.createElement('div');
    header.className = 'upload-item__header';

    const left = document.createElement('div');
    left.className = 'upload-item__meta';
    const nameSpan = document.createElement('span');
    nameSpan.className = 'upload-item__name';
    nameSpan.title = result.filename || '';
    nameSpan.textContent = result.filename || 'Unknown file';
    left.appendChild(nameSpan);
    if (result.platform) {
      const platSpan = document.createElement('span');
      platSpan.className = 'upload-item__size';
      platSpan.textContent = formatPlatformName(result.platform);
      left.appendChild(platSpan);
    }

    const badge = document.createElement('span');
    badge.className = 'badge ' + badgeClass;
    badge.textContent = badgeLabel;

    header.appendChild(left);
    header.appendChild(badge);
    resultEl.appendChild(header);

    if (!isOk && !isDup && result.error) {
      const errMsg = document.createElement('div');
      errMsg.className = 'upload-item__msg upload-item__msg--err';
      errMsg.textContent = result.error;
      resultEl.appendChild(errMsg);
    }

    resultsDiv.prepend(resultEl);
    wrap.classList.remove('hidden');

    while (resultsDiv.children.length > 10) {
      resultsDiv.removeChild(resultsDiv.lastChild);
    }
  }
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = UrlUploader;
}
