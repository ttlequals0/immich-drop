# UI contract

Frontend architecture, design tokens, layout behavior, component rules, and copy standards for Immich Drop.

## Architecture and scope

- Stack: static HTML, one shared stylesheet (`frontend/styles.css`), and vanilla JS (`frontend/header.js`, `frontend/app.js`, `frontend/url-uploader.js`, `frontend/menu.js`). No build step, no CSS framework CDN, no JS framework dependencies.
- Pages:
  - `/` (`frontend/index.html`): public file and URL uploader (optional, gated by `PUBLIC_UPLOAD_PAGE_ENABLED`).
  - `/invite/{token}` (`frontend/invite.html`): invite and Immich Shared Link uploader.
  - `/login` (`frontend/login.html`): admin sign-in (email/password or Immich API key).
  - `/menu` (`frontend/menu.html`): admin dashboard (invite creation, invite management, platform cookies, Reddit OAuth fallback).
- Single shared shell script: `header.js` loads on all four pages. It owns theme switching, a single cached `/api/config` request per page load, version footer population, public uploader nav visibility, connection testing, and floating toast notifications. Page scripts read config from `window.__appConfig` instead of fetching `/api/config` again.
- Safe DOM rendering:
  - Public and invite pages (`app.js`, `url-uploader.js`, `invite.html`) build dynamic nodes with `createElement` and `textContent`. Never pass filenames, URLs, album names, or API errors into `innerHTML`.
  - Admin templates in `menu.js` escape all interpolated values with `escAttr()`.
- Styling discipline: no utility classes from removed frameworks (such as Tailwind `ml-2`, `text-green-600`) and no inline styles for layout grids or interactive states. All visual states live in `styles.css`.

## Design tokens and theming

Immich Drop keeps a neutral surface palette paired with Immich brand blue.

### Color tokens

| Token | Light (`:root`) | Dark (`html.dark`) | Minimum contrast |
|---|---|---|---|
| `--bg` | `#f8f8f8` | `#111111` | Base canvas |
| `--bg-card` | `#ffffff` | `#1a1a1a` | Surface |
| `--bg-input` | `#ffffff` | `#222222` | Form control surface |
| `--bg-hover` | `#f0f0f0` | `#2a2a2a` | Interactive hover |
| `--border` | `#e0e0e0` | `#333333` | Structural divider |
| `--border-focus` | `#4250af` | `#accbfa` | Focus ring border |
| `--text` | `#1a1a1a` | `#e8e8e8` | Primary text (>= 12:1) |
| `--text-secondary` | `#525252` | `#a3a3a3` | Secondary text (>= 6.5:1) |
| `--text-tertiary` | `#6b6b6b` | `#8a8a8a` | Hints and metadata (>= 5.0:1) |
| `--accent` | `#4250af` | `#accbfa` | Primary action and links |
| `--accent-hover` | `#3644a0` | `#8db8f8` | Accent hover |
| `--accent-subtle` | `#eef1fb` | `#1a2040` | Soft accent surface |
| `--accent-text` | `#ffffff` | `#0a0a0a` | Text on `--accent` (>= 7:1) |

Semantic status palettes (green, red, amber, blue) keep existing light and dark surface/border/text pairs, all exceeding 6:1 text contrast on their matching surface.

### Typography and spacing

- Body font: `DM Sans`, falling back to `system-ui, -apple-system, sans-serif`.
- Monospace font: `JetBrains Mono`, falling back to `ui-monospace, monospace`.
- Load Google Fonts via `<link rel="preconnect">` and `<link rel="stylesheet">` in HTML `<head>` instead of CSS `@import` so stylesheets do not block on a serial font fetch.
- Border radii: `--radius: 10px` (controls, items, banners), `--radius-lg: 14px` (cards, modals, dropzone).
- Elevation: subtle single card shadow (`--shadow-card`) and ring shadow on focus (`--shadow-focus`).

### Theme switching and zero flash

- Theme cycles in three states: `system` -> `light` -> `dark`, persisted in `localStorage` under `immich_drop_theme`.
- Set `color-scheme: light` on `:root` and `color-scheme: dark` on `html.dark` so native date pickers, checkboxes, and scrollbars match the active theme.
- Every HTML page runs a small synchronous inline script in `<head>` before `styles.css` to apply `html.dark` immediately. Dark mode visits must not flash a light canvas on load.
- The theme button updates both `title` and `aria-label` on init and toggle (`Theme: System`, `Theme: Light`, `Theme: Dark`).

## Layout and responsive behavior

### Container widths

- Narrow (`.page-wrap--narrow`): `480px` max width (`/login`, fits the brand title and header actions on one desktop row).
- Standard (`.page-wrap`): `720px` max width.
- Wide (`.page-wrap--wide`): `920px` max width (`/`, `/invite/{token}`, `/menu`). Allows the 8-column Manage links table to render on desktop without horizontal scrollbars.

### Breakpoints

- Desktop (`> 700px`):
  - Multi-column form rows (`form-row--2`, `form-row--3`, cookie form row) align labels along the top edge (`align-items: start`).
  - URL uploader displays the input and primary upload button on one row.
  - Admin tables render standard columns with compact icon actions.
  - Login page centers vertically within the viewport.
- Mobile (`<= 700px`):
  - Multi-column form grids collapse to a single column.
  - URL input and upload button stack vertically with a full-width button.
  - Primary form submit actions expand to full width via a shared `.form-actions` container class (no hardcoded element ID lists in CSS).
  - Form controls (`input`, `select`, `textarea`) use `font-size: 1rem` (16px) so iOS Safari does not auto-zoom on focus.
  - Interactive buttons enforce a minimum height of `44px` (`40px` minimum for dense secondary actions).
  - Data tables (`.data-table--responsive`) stack into labeled rows with visible text labels on action buttons instead of icon-only buttons.
- Compact mobile (`<= 600px`):
  - Dropzone hides the desktop drag-and-drop prompt and reduces vertical padding.

### Zero layout shift for notifications

- Transient status notifications (connection test result, upload notices, copy feedback, admin save errors) render in a fixed floating toast container (`#toastRegion`) anchored to the viewport bottom-center (respecting `env(safe-area-inset-bottom)`).
- Toasts never push page content down or cause layout shift.
- Each toast cancels any active dismiss timer before starting a new timer.

## Component contracts

### Site header

- Left: concise page title (`<h1>`).
- Right (`.header-actions`): contextual nav link (`Login`, `Uploader`, `Logout`), theme toggle button, optional `Test connection` button (hidden until `/api/config` confirms `test_connection_enabled`), and inline connection status indicator (`.status-text--ok` / `.status-text--err`).
- Never duplicate navigation targets on the same page (for example, login shows one link back to the public uploader, not two).

### Dropzone

- Upload icon must render both arrow and tray visibly in light and dark mode (proper SVG stroke/fill geometry).
- On pointer devices (`@media (hover: hover)`), the dropzone shows `cursor: pointer`.
- Clicking the dropzone opens the file picker only when the click target is not already a `<label>`, `<button>`, `<input>`, or `<a>` (prevents double-opening the picker).
- Dragging unsupported files triggers a warning toast stating how many files were skipped instead of failing silently.
- When disabled (locked or inactive invite), apply `.dropzone--disabled` (`opacity: 0.5`, `pointer-events: none`), set `aria-disabled="true"`, disable `#fileInput`, and ignore `drop` events in JS.

### Upload queue and progress items

- File uploads (`app.js`) and URL uploads (`url-uploader.js`) share the same `.upload-item` markup and status `.badge` styles:
  - `Queued` (neutral badge)
  - `Sending`, `Checking`, `Uploading`, `Processing` (blue badge)
  - `Done` / `Uploaded` (green badge)
  - `Duplicate` (amber badge)
  - `Error` / `Failed` (red badge)
- Progress updates patch existing `.upload-item` DOM nodes in place by `data-id`. Never wipe and rebuild the whole list on progress ticks, so progress bar CSS width transitions animate smoothly.
- Never show `Done` before the server confirms completion; `uploading` at 100% displays `Processing`.
- Clear buttons disable when no matching items exist (`Clear finished` disables when `done + duplicate === 0`; `Clear all` disables when `items.length === 0`).
- Failed URL results always display their error reason in `.upload-item__msg`.

### URL uploader

- Single-URL input uses `type="url"` and `inputmode="url"` with an accessible label.
- Provide an explicit toggle in the card header (`Multiple URLs` / `Single URL`) so batch mode is discoverable without relying on multi-line paste tricks. Pasting multiple URLs into the single input still switches to batch mode cleanly and clears the single input.
- Display the advisory site list inside a collapsed `<details>` disclosure (`Supported sites (N)`) with properly capitalized platform names (`TikTok`, `Instagram`, `X / Twitter`, etc.) so 15 tags do not flood mobile screens.
- Format backend source tags for display (`direct_image` becomes `Direct image`).

### Admin dashboard (`/menu`)

- Every section owns its own inline feedback or routes transient notices through the shared toast. Never reuse `#result` (the created invite URL/QR box) for album creation or Manage links errors.
- Creating an album reloads the album list, clears the new-album input, selects the newly created album, and shows a confirmation toast.
- Manage links table:
  - Shows a clear empty state row when there are no links or no search matches.
  - Bulk action buttons (`Disable`, `Enable`, `Delete`) remain disabled until at least one row is checked and show the selected count.
  - Row Save button uses a check icon (not a bookmark icon) and highlights with `--accent` styling when unsaved edits exist.
  - Row Uploads button uses an outline info icon (valid stroke geometry, not a solid filled circle).
  - Clipboard Copy uses `navigator.clipboard.writeText` with a `textarea` + `document.execCommand('copy')` fallback so copy works on non-HTTPS LAN hosts.
  - QR images sit inside a solid white rounded frame (`padding: 8px; background: #ffffff; border-radius: var(--radius)`) so cameras scan reliably in dark mode.
- Platform cookies table:
  - Displays a `Stale` amber badge next to the Updated date when `is_stale` is true (older than 7 days).
- Modals (Uploads log, QR code):
  - Set `role="dialog"`, `aria-modal="true"`, and `aria-labelledby`.
  - Close on Close button click, backdrop click, or `Escape` key, and restore focus to the triggering button.
  - Wrap QR modal content vertically on screens `<= 500px` and make the Uploads table responsive on mobile.

### Forms and async actions

- Disable submit buttons while a request is in flight and show a concise pending label (`Signing in...`, `Unlocking...`, `Creating...`, `Saving...`, `Uploading...`).
- Pressing `Enter` inside single-line form inputs submits the form using `keydown` (not deprecated `keypress`).
- Focus rings use `:focus-visible` across buttons, links, checkboxes, and file-picker labels (`.btn:focus-within` / `:has(input:focus-visible)`).

## Copy and writing rules

All UI strings and checked-in UI docs follow the humanizer style rules:

- Impersonal voice: no "I", "we", "our", or "us" in UI copy.
- Sentence case for headings, form labels, buttons, badges, and table headers. Preserve brand names and acronyms (`Immich`, `URL`, `QR`, `API`, `ID`, `OAuth`, `DevTools`).
- Concise phrasing: remove filler ("Please", "Successfully", "In order to") and exclamation marks.
- Punctuation:
  - Zero em dashes, zero en dashes, and zero double-hyphen dashes in UI text and docs.
  - Straight quotes (`"`, `'`) only.
  - Plain ASCII `...` for ellipses (no Unicode ellipsis character).
  - Zero emojis in code, UI, or docs.
- Human-readable errors: map API error keys (`unauthorized`, `invalid_password`, `invite_expired`, `invite_disabled`, `invite_claimed`, `invite_exhausted`, `no_upload`) to plain sentences. Never display raw snake_case keys to users.
- Pluralize dynamic counts accurately (`1 duplicate`, `2 duplicates`; `1 link`, `2 links`).

## Pre-PR verification checklist

Before opening a pull request that changes frontend code:

1. Start the app locally (`python main.py`) and confirm zero console errors and zero broken static requests across `/`, `/login`, `/menu`, and `/invite/{token}`.
2. Check layout at three widths: desktop (`1280px`), narrow desktop (`820px`), and mobile (`375px`). Confirm no unintended horizontal scrollbars and no iOS zoom triggers (`input` font size `>= 16px` on mobile).
3. Test all three theme states (`system`, `light`, `dark`) and reload in dark mode to verify zero white flash.
4. Test keyboard navigation (`Tab`, `Enter`, `Escape` on modals) and verify visible focus rings on every interactive control.
5. Verify copy-to-clipboard over both `localhost` and a non-HTTPS LAN address (or fallback path).
6. Run a text check over changed frontend files and docs to confirm zero em dashes, zero en dashes, zero double-hyphen dashes, zero curly quotes, and zero emojis.
