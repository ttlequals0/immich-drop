// Shared header utilities: theme, config cache, ping, toast, clipboard, error copy
(function () {
  const doc = document;
  const root = doc.documentElement;
  let themeMode = 'system';
  let toastTimer = null;
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');

  const THEME_LABELS = {
    system: 'Theme: System',
    light: 'Theme: Light',
    dark: 'Theme: Dark',
  };

  const ERROR_MESSAGES = {
    unauthorized: 'Invalid credentials.',
    missing_credentials: 'Enter a password or API key.',
    login_failed: 'Could not reach Immich.',
    invalid_response: 'Unexpected response from Immich.',
    invalid_password: 'Wrong password.',
    invite_password_required: 'Password required.',
    invite_expired: 'This invite has expired.',
    invite_disabled: 'This invite has been disabled.',
    invite_claimed: 'This invite has already been used.',
    invite_exhausted: 'This invite has no uses left.',
    invalid_invite: 'This invite link is not valid.',
    invite_url_uploads_disabled: 'This invite does not allow URL uploads.',
    chunked_uploads_disabled: 'Chunked uploads are disabled on this server.',
  };

  function formatApiError(code, fallback) {
    if (!code) return fallback || 'Request failed.';
    const key = String(code).trim();
    if (ERROR_MESSAGES[key]) return ERROR_MESSAGES[key];
    return key;
  }

  function applyTheme(mode) {
    const useDark = mode === 'dark' || (mode === 'system' && prefersDark && prefersDark.matches);
    root.classList.toggle('dark', useDark);
    root.dataset.theme = mode;
  }

  function updateThemeButton() {
    const btn = doc.getElementById('btnTheme');
    const light = doc.getElementById('iconLight');
    const dark = doc.getElementById('iconDark');
    const system = doc.getElementById('iconSystem');
    if (light) light.classList.toggle('hidden', themeMode !== 'light');
    if (dark) dark.classList.toggle('hidden', themeMode !== 'dark');
    if (system) system.classList.toggle('hidden', themeMode !== 'system');
    if (btn) {
      const label = THEME_LABELS[themeMode] || 'Toggle theme';
      btn.title = label;
      btn.setAttribute('aria-label', label);
    }
  }

  function initDarkMode() {
    try {
      const saved = localStorage.getItem('immich_drop_theme');
      themeMode = (saved === 'light' || saved === 'dark') ? saved : 'system';
    } catch {
      themeMode = 'system';
    }
    applyTheme(themeMode);
    updateThemeButton();
    if (prefersDark && prefersDark.addEventListener) {
      prefersDark.addEventListener('change', () => {
        if (themeMode === 'system') applyTheme('system');
      });
    }
  }

  function toggleDarkMode() {
    themeMode = (themeMode === 'dark') ? 'system' : (themeMode === 'system') ? 'light' : 'dark';
    try { localStorage.setItem('immich_drop_theme', themeMode); } catch {}
    applyTheme(themeMode);
    updateThemeButton();
  }

  function ensureToastRegion() {
    let region = doc.getElementById('toastRegion');
    if (!region) {
      region = doc.createElement('div');
      region.id = 'toastRegion';
      region.className = 'toast-region';
      region.setAttribute('role', 'status');
      region.setAttribute('aria-live', 'polite');
      doc.body.appendChild(region);
    }
    return region;
  }

  function showToast(text, kind = 'ok', durationMs = 3200) {
    const region = ensureToastRegion();
    if (toastTimer) {
      clearTimeout(toastTimer);
      toastTimer = null;
    }
    region.textContent = '';
    const el = doc.createElement('div');
    const variant = kind === 'ok' ? 'toast--ok' : kind === 'warn' ? 'toast--warn' : 'toast--err';
    el.className = 'toast ' + variant;
    el.textContent = text;
    region.appendChild(el);
    toastTimer = setTimeout(() => {
      region.textContent = '';
      toastTimer = null;
    }, durationMs);
  }

  async function copyText(text) {
    if (!text) return false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {}
    }
    // Fallback for non-HTTPS LAN hosts
    try {
      const ta = doc.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      doc.body.appendChild(ta);
      ta.select();
      const ok = doc.execCommand('copy');
      ta.remove();
      return !!ok;
    } catch {
      return false;
    }
  }

  // Single cached /api/config fetch shared across all scripts on the page
  const configPromise = fetch('/api/config')
    .then((r) => (r.ok ? r.json() : {}))
    .catch(() => ({}));

  function getConfig() {
    return configPromise;
  }

  function wire() {
    const btnTheme = doc.getElementById('btnTheme');
    const btnPing = doc.getElementById('btnPing');
    const pingStatus = doc.getElementById('pingStatus');
    const linkPublic = doc.getElementById('linkPublicUploader');
    const linkHome = doc.getElementById('linkHome');
    const versionEl = doc.getElementById('version-link');

    if (btnTheme) btnTheme.onclick = toggleDarkMode;

    if (btnPing) {
      btnPing.onclick = async () => {
        btnPing.disabled = true;
        if (pingStatus) {
          pingStatus.textContent = 'Checking...';
          pingStatus.className = 'status-text';
        }
        try {
          const r = await fetch('/api/ping', { method: 'POST' });
          const j = await r.json();
          if (pingStatus) {
            pingStatus.textContent = j.ok ? 'Connected' : 'Unreachable';
            pingStatus.className = 'status-text ' + (j.ok ? 'status-text--ok' : 'status-text--err');
          }
          if (j.ok) {
            let text = j.base_url ? 'Connected to ' + j.base_url : 'Connected to Immich';
            if (j.album_name) text += ' (album: ' + j.album_name + ')';
            showToast(text, 'ok');
          } else {
            showToast('Could not reach Immich.', 'err');
          }
        } catch {
          if (pingStatus) {
            pingStatus.textContent = 'Unreachable';
            pingStatus.className = 'status-text status-text--err';
          }
          showToast('Could not reach Immich.', 'err');
        } finally {
          btnPing.disabled = false;
        }
      };
    }

    configPromise.then((cfg) => {
      if (!cfg || typeof cfg !== 'object') return;
      if (versionEl && cfg.version) {
        versionEl.textContent = 'immich-drop v' + cfg.version;
      }
      const pub = !!cfg.public_upload_page_enabled;
      if (linkPublic) linkPublic.classList.toggle('hidden', !pub);
      if (linkHome) linkHome.classList.toggle('hidden', !pub);
      if (btnPing && cfg.test_connection_enabled) {
        btnPing.classList.remove('hidden');
      }
    });
  }

  initDarkMode();
  wire();

  window.__header = {
    toggleDarkMode,
    showToast,
    showBanner: showToast,
    getConfig,
    copyText,
    formatApiError,
  };
})();
