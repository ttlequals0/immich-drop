# Changelog

All notable changes to this project will be documented in this file.

## [1.11.0] - 2026-12-26

### Added
- Frontend UI contract in `docs/ui-contract.md` covering tokens, WCAG AA contrast floors, responsive layout breakpoints, component behaviors, accessibility rules, and copy standards.
- Explicit `Multiple URLs` / `Single URL` toggle in the URL uploader card header, plus a `Clear` action for recent URL results.
- Client-side `Retry` button on failed file-upload items.
- URL uploads on invite pages (#119). Each invite has an `Allow URL uploads` setting, off by default, set when creating the link or from a new `URLs` column in Manage links. When on, `/invite/{token}` shows the URL upload card and uploads go to the invite's album.
- Stale cookie indicator (`Stale` amber badge) in the admin Platform cookies table, surfacing the existing `is_stale` API flag.

### Changed
- Shared `header.js` now loads across all four pages as the single owner of theme cycling, one cached `/api/config` fetch, version footer, nav visibility, connection test, floating toasts, clipboard copy fallback, and API error copy. Removes duplicate handlers and triple `/api/config` fetches on `/invite/{token}`.
- Replaced the in-flow `#topBanner` with a fixed floating toast (`#toastRegion`) with a single dismiss timer to stop page layout jumps during uploads.
- Patched `.upload-item` cards in place by `data-id` instead of wiping `#items` on every progress tick, so progress bar CSS transitions animate smoothly. Unified file and URL upload cards on semantic `.badge` statuses and hid the empty queue summary card until files are added.
- Desktop polish: single-row URL input + upload button, collapsible `Supported sites (N)` disclosure with capitalized names, `920px` wide container for the admin table, `480px` vertically centered login layout with one uploader link, inline `New album name` + `Create album` row (auto-selecting new albums), aligned Platform cookies labels, white quiet-zone frames around QR codes, and `color-scheme: dark` for native checkboxes and date pickers.
- Mobile polish (`<= 700px`): `16px` form inputs to prevent iOS Safari focus zoom, `44px` button touch targets, labeled action buttons on stacked admin cards, full-width date inputs and form actions (including Reddit buttons), wrapped cookie previews, stacked QR modals, responsive Uploads modal table, and removal of Android `capture="environment"` so Android users can choose from their gallery.
- Tightened all UI text to concise, sentence-case, impersonal copy with plain error messages and accurate pluralization.
- Raised `--text-tertiary` and `--text-secondary` contrast to meet WCAG 2.1 AA (`>= 5.0:1`) in both light and dark themes, added `:focus-visible` rings across interactive controls, and added `role="dialog"`, `Escape` handling, and focus restoration to modals.
- The Reddit embed "no media" log line now records page size and which media markers were present, to diagnose intermittent empty embed pages.
- README screenshots replaced with dark-mode desktop and mobile captures of the 1.11.0 UI.
- README audited against the code: URL download routing order, invite create/list endpoints, `POST /api/login`, and the test connection probe order were wrong or missing.
- BREAKING for API callers that send a local `invite_token` to `/api/upload/url` or `/api/upload/urls`: the invite must now have `Allow URL uploads` on, otherwise the call returns 403 `invite_url_uploads_disabled`. Turn it on in Manage links for invites used this way. File endpoints are unaffected.
- An `invite_token` sent to the upload API is now always validated, consumed and used to pick the album. Before, it was ignored unless `API_UPLOAD_REQUIRE_AUTH=true`.
- Base image moved from `python:3.14-alpine` to `python:3.15-alpine` (supersedes Dependabot #118).

### Fixed
- The container ran uvicorn with auto-reload, which kept a file watcher and a supervisor process running in production. Reload is now off unless `DEV_RELOAD=true`.
- Dropzone upload SVG icon only drew the bottom tray because the arrow sub-path was an open stroke inside a fill-only SVG.
- Connection test status (`Connected` / `Unreachable`) had no color styling due to removed Tailwind utility classes (`text-green-600` / `text-red-600`).
- Dark-mode white flash on page load prevented via a synchronous `<head>` theme script.
- Desktop dropzone click no longer double-opens the file picker when clicking `Choose files`.
- Locked or inactive invite dropzones now block drag-and-drop as well as clicks.
- Creating an album or hitting a Manage links error no longer opens the created-link `#result` box with an empty URL and broken QR image.
- Copy link actions fall back to `execCommand('copy')` when `navigator.clipboard` is unavailable on non-HTTPS LAN hosts.
- Failed URL batch rows now show their `error` message.
- Manage links info button icon rendered as a solid circle (invalid fill winding) and Save button used a bookmark icon; replaced with an outlined info icon and a check icon that highlights on unsaved edits.
- Bulk action buttons in Manage links stay disabled until at least one row is checked and show the selected count.
- Reddit gallery posts with untitled images failed with `Your IP address is unable to access the Reddit API`. The embed parser only accepted `<slug>-v0-<id>.<ext>` preview paths and skipped bare `<id>.<ext>` ones, so the download fell through to gallery-dl and yt-dlp, which Reddit blocks.
- Instagram `/share/` links were not recognized as Instagram, so they ran without the saved Instagram cookies and went through both yt-dlp and gallery-dl. They now route like `/p/` and `/reel/` links.

### Security
- One-time invites claimed through the upload API stored a fixed `extension-api` marker as the claiming session. A browser that sent that value as its `session_id` could keep using the invite. API claims now store a random marker and the reserved prefix is rejected from clients.
- pillow 12.3.0 -> 13.0.0 closes 43 open Dependabot alerts including 5 criticals (GHSA-5x8w-8jj5-q52h, GHSA-v9pv-5gc8-w2m6, GHSA-332p-7hrc-92wf, GHSA-w889-685w-c8fh, GHSA-8g5g-8vmr-9782; supersedes Dependabot #109). Alert #70 (GHSA-rr9w-vmjp-9cg9, medium, `ImageMath`) has no upstream fix yet and `ImageMath` is unused.
- certifi 2026.7.22 -> 2026.11.20 closes critical alert GHSA-6q48-6c7w-9gw2 (supersedes Dependabot #112).

### Dependencies
- Dependency roll-up (supersedes Dependabot #109, #111, #112, #118, #126): anyio 4.15.1 -> 4.16.0, certifi 2026.7.22 -> 2026.11.20, charset-normalizer 3.5.2 -> 3.5.3, click 8.5.0 -> 8.5.1, fastapi 0.143.0 -> 0.168.5, httpx 0.28.1 -> 0.29.0, idna 3.20 -> 3.22, pillow 12.3.0 -> 13.0.0, pydantic 2.14.1 -> 2.14.4, pydantic_core 2.50.1 -> 2.50.5, python-multipart 0.0.32 -> 0.0.36, PyYAML 6.0.3 -> 6.0.5, qrcode 8.2 -> 8.3.1, starlette 1.7.0 -> 1.11.2, typing-inspection 0.4.4 -> 0.4.5, urllib3 2.8.0 -> 2.8.1, uvicorn 0.54.0 -> 0.58.0, websockets 17.2 -> 17.4, yt-dlp 2026.8.19 -> 2026.12.12, gallery-dl 1.32.16 -> 1.32.23.

## [1.10.2] - 2026-10-15

### Fixed
- Reddit downloads work again without any API credentials. Posts are read from
  Reddit's embed pages (embed.reddit.com), which still serve the post markup,
  and media is fetched straight from i.redd.it and packaged-media.redd.it.
  Covers videos (highest available MP4 with audio), single images and
  galleries. gallery-dl and yt-dlp remain as fallbacks when the embed page
  has no media.

## [1.10.1] - 2026-10-15

### Added
- `GALLERY_DL_REDDIT_CLIENT_ID`, `GALLERY_DL_REDDIT_REFRESH_TOKEN`,
  `GALLERY_DL_REDDIT_USER_AGENT` (opt-in). With the client id set, gallery-dl
  reaches Reddit through the OAuth API at oauth.reddit.com using the operator's
  own app credentials. Reddit started blocking the public JSON endpoints for
  non-browser clients around 2026-10-09 (mikf/gallery-dl#9807,
  yt-dlp/yt-dlp#17775). Unset keeps the current REST behavior.
- The same credentials can be saved from the admin menu (new `app_settings`
  table, endpoints `GET/POST/DELETE /api/settings/reddit`). Values saved in the
  menu override the environment variables.
- The credentials are passed to gallery-dl through a 0600 config file in the
  job temp dir instead of the command line, so the refresh token never shows in
  the process list or the log. The file is deleted when gallery-dl exits.

### Changed
- README: new "Reddit API credentials" subsection with setup steps.

## [1.10.0] - 2026-10-13

### Added
- `TRUSTED_PROXY` (opt-in). When set, uvicorn starts with `proxy_headers=True`
  and `forwarded_allow_ips` set to the value, so client IPs behind a reverse
  proxy are logged correctly in upload events. Unset keeps today's behavior.
  Ported from upstream PR Nasogaa/immich-drop#50 and the buildplan fork.
- `API_UPLOAD_REQUIRE_AUTH` (opt-in, default false). The extension API
  (`POST /api/upload/url`, `/urls`, `/batch`, `/file`, `/base64`) has always
  been reachable without a login and uploads with the server `IMMICH_API_KEY`,
  even when `PUBLIC_UPLOAD_PAGE_ENABLED=false`. With this set to true, each call
  must carry an admin session cookie or a valid `invite_token` (local invite or
  Immich Shared Link key). Because these routes have no later claim step, the
  gate does the full invite check (disabled, password, expiry), counts each file
  or URL as one use, consumes a one-time invite on first call, and forces
  uploads into the invite's album by id (or no album, if the invite has none).
  The default stays open so existing iOS Shortcut setups keep working.
- Admin login with an Immich API key. Leave the email field blank and paste an
  API key as the password. immich-drop validates it against `GET /users/me` and
  uses it as `x-api-key` for that session. This covers Immich servers where
  password login is disabled in favor of OIDC (#67). Ported from the buildplan
  fork. The key needs user.read plus the scopes listed in the README.
- Non-root user in the image (opt-in). The image now ships uid/gid 1000
  (`appuser`) with `/data` owned by it, but it still starts as root by default.
  Add `user: "1000:1000"` to the compose service to switch (#64). A bind-mounted
  `/data` must be writable by that uid.
- `CHUNK_SIZE_MB` accepts fractions, for example `0.9` to stay under nginx's
  default 1m body limit. Ported from upstream PR Nasogaa/immich-drop#44.

### Security
- urllib3 2.7.0 -> 2.8.0 closes GHSA-8988-9cw3-xx77 (high: HTTPS proxy TLS
  configuration could be ignored or overridden) and GHSA-gh4c-6fx4-qh6g (medium:
  chunked deflate streaming could loop forever). These were the only open
  Dependabot alerts.

### Changed
- Dockerfile: the pip cleanup step removed
  `/usr/local/lib/python3.11/ensurepip`, a path that does not exist on the 3.14
  image, so ensurepip was still shipped. The path now globs the installed minor
  version.
- README rewritten against the current code: full environment variable table,
  API reference, corrected Immich v3 upload description, platform and cookie
  lists, table of contents, and compose example. The stale "What's New v0.5.0"
  section is replaced by a pointer to this file.

### Dependencies
- Dependency roll-up (dependabot #99 plus current releases): anyio 4.14.2 ->
  4.15.1, charset-normalizer 3.5.1 -> 3.5.2, click 8.4.2 -> 8.5.0, fastapi
  0.141.1 -> 0.143.0, httptools 0.8.0 -> 0.9.0, idna 3.19 -> 3.20, pydantic
  2.13.4 -> 2.14.1, pydantic_core 2.46.4 -> 2.50.1, python-dotenv 1.2.3 ->
  1.2.4, starlette 1.6.0 -> 1.7.0, uvicorn 0.52.4 -> 0.54.0, watchfiles 1.2.0 ->
  1.3.0, websockets 17.0.1 -> 17.2, gallery-dl 1.32.9 -> 1.32.16 (supersedes #92
  and #100). yt-dlp stays at 2026.8.19, which is current.


## [1.9.1] - 2026-08-25

### Fixed
- Long filenames broke out of the upload result cards. A name with no wrap
  opportunity pushed the row past the card edge and shoved the platform label
  outside the right border. Two causes: `url-uploader.js` built its own result
  row with inline styles instead of the `.upload-item__header` classes the
  file-upload rows use, and those shared classes set `overflow: hidden` and
  `text-overflow: ellipsis` on an inline `<span>`, where `overflow` does not
  apply and both declarations did nothing. The name is now a flex item, which
  blockifies it and makes the ellipsis work, and both upload paths share one
  set of classes. The file-upload rows had the same latent bug.
- Upload status sat in two different places within one list, right-aligned
  when it fit beside the filename and left-aligned when it wrapped below.
  It now holds the same right-hand column either way, so a list of rows stays
  scannable.

## [1.9.0] - 2026-08-25

### Added
- Immich native Shared Links can be used for uploads (#87, thanks @knom). A link
  created in Immich itself (Sharing -> Create link with "Allow public user to
  upload") works at `/invite/<key>` with no local invite record; name, password,
  expiry and album are read live from Immich, and the upload and album-add calls
  authenticate with the share key alone. The existing invite page renders it
  with no frontend change.

### Fixed
- TikTok no longer needs the `--referer` workaround added in 1.8.2. yt-dlp
  2026.8.19 replaced the bare webpage fetch with browser impersonation and
  generated headers, which fixes the "Unexpected response from webpage request"
  failure at its source. Verified on one post with a single variable changed:
  2026.7.4 fails without the flag and succeeds with it, 2026.8.19 succeeds
  either way. The flag and its tracking comment are removed.

### Security
- A share password unlocked the link for every visitor, not just the one who
  entered it. `POST /shared-links/login` is answered with a Set-Cookie carrying
  Immich's unlock token, and the call was made on the process-wide
  `app.state.httpx_client`; httpx stores response cookies on the client that
  made the request and replays them on every later request to that host. The
  first correct password therefore authorized everyone until the process
  restarted. The login now runs on a throwaway client and the token is held in
  the visitor's own session, sent explicitly as a Cookie header.
- Chunk upload endpoints accepted any unrecognized token. Tokens that are not
  local invites were passed through `_guard_chunked_upload` and only validated
  at completion, which reopened the pre-validation hole closed in 1.8.2. The
  guard now validates a non-invite token against Immich as a Shared Link key
  before any bytes reach /data.

### Changed
- Base image moved from `python:3.11-alpine` to `python:3.14-alpine` (#83).
  Every pinned dependency resolves to a cp314 musl wheel, so the image still
  gains no compiler. Trivy reports 0 HIGH/CRITICAL, and the image is slightly
  smaller than the 3.11 build made the same way.

### Dependencies
- yt-dlp 2026.7.4 -> 2026.8.19 (#85), websockets 16.1 -> 17.0.1 (#81),
  charset-normalizer 3.5.0 -> 3.5.1, idna 3.18 -> 3.19,
  python-dotenv 1.2.2 -> 1.2.3, uvicorn 0.52.3 -> 0.52.4 (#88).
- pydantic_core held at 2.46.4. Dependabot grouped 2.48.0 into #86, which
  cannot resolve: pydantic 2.13.4 pins pydantic-core==2.46.4 exactly. #86 was
  closed and replaced by #88. Same conflict that closed #75.

## [1.8.2] - 2026-08-17

### Fixed
- TikTok downloads failed with "Unexpected response from webpage request".
  TikTok began rejecting webpage requests that carry no Referer header around
  2026-08-10; yt-dlp's extractor sends none and the upstream fix
  (yt-dlp/yt-dlp#17437) is still unmerged, so the TikTok branch now passes
  `--referer https://www.tiktok.com/`. A yt-dlp bump does not help here.
  2026.7.4 is the current release and its TikTok extractor is unchanged
  since March.
- Chunked upload completion returned 500 instead of 400 when `total_chunks`
  was not an integer.

### Security
- Chunk upload endpoints wrote to disk before any validation.
  `/api/upload/chunk/init` and `/api/upload/chunk` now reject requests when
  chunked uploads are disabled, and validate a supplied invite token
  (existence, disabled, expiry, exhaustion) before accepting bytes. The check
  is read-only, so one-time invites are still claimed at completion.
- Abandoned chunk directories are swept after 6 hours by the existing
  background cleanup loop. Cleanup previously ran only on the completion path,
  so an upload that was started and never finished left its parts on /data
  permanently.
- `_chunk_dir` normalizes the joined path and checks it against the chunk root
  prefix, using the previously unused `_CHUNK_ROOT_RESOLVED`.
- Base image moved from `python:3.11-slim` (Debian 13.6) to
  `python:3.11-alpine`. Trivy found 14 HIGH CVEs on the Debian base, in
  perl-base, ncurses, gzip and libacl1, none of which Debian has patched; all
  are marked `affected` or `fix_deferred`. The Alpine image scans clean at 0
  HIGH/CRITICAL and is 475MB against 563MB. Every pinned dependency installs
  from a musl wheel, so the image gains no compiler.
- pip is removed after dependency installation. Its vendored `msgpack` and
  `pkg_resources` copies were the only findings in the Python layer, and
  nothing at runtime uses pip.

### Changed
- Docker image ships a HEALTHCHECK (#77, thanks @knom). It reads `PORT` and
  targets `/api/config`, which does not redirect. The duplicate healthcheck in
  docker-compose.yml.example and the README is removed; the image supplies it.
- "Test connection" button can be hidden, and the upstream Immich hostname can
  be hidden from the banner (#76, thanks @knom), via `TEST_CONNECTION_ENABLED`
  and `TEST_CONNECTION_SHOW_HOSTNAME`. Both default to true.

### Dependencies
- annotated-types 0.7.0 -> 0.8.0, anyio 4.14.1 -> 4.14.2,
  certifi 2026.6.17 -> 2026.7.22, charset-normalizer 3.4.9 -> 3.5.0,
  fastapi 0.139.0 -> 0.141.1, starlette 1.3.1 -> 1.6.0,
  typing-inspection 0.4.2 -> 0.4.4, uvicorn 0.51.0 -> 0.52.3,
  gallery-dl 1.32.5 -> 1.32.9.
- pydantic_core held at 2.46.4. Dependabot PR #75 proposed 2.48.0, which cannot
  resolve: pydantic 2.13.4 pins pydantic-core==2.46.4 exactly.

## [1.8.1] - 2026-07-11

### Fixed
- Upload progress mislabeling: the browser-to-server transfer displayed as a
  stuck "Checking" phase because fetch() has no upload-progress API. Whole-file
  uploads now use XMLHttpRequest with upload.onprogress and show a real
  "Sending to server... N%" phase; "Checking" now only covers the actual
  sub-second duplicate check. Progress restarts per phase (sending ->
  checking -> uploading) instead of being globally monotonic.

### Changed
- httpx request logging restored to INFO (one line per Immich API call) for
  timing visibility; the WARNING cap from 1.8.0 remains for the noisy
  libraries (PIL, python_multipart, httpcore, urllib3, websockets).

## [1.8.0] - 2026-07-10

### Fixed
- Immich v3 API compatibility: uploads to Immich 3.x failed with 400
  "Validation failed". The v3 AssetMediaCreateDto no longer accepts
  deviceAssetId, deviceId, or originalFileName, and its Zod validation rejects
  unknown fields; those fields are no longer sent. The synthetic
  device-asset-id is still used for the local dedupe cache only.
- Immich v3 requires fileCreatedAt/fileModifiedAt in ISO-8601 with an explicit
  timezone offset; naive EXIF/mtime timestamps are now normalized to UTC.
- URL-download uploads reported duplicates incorrectly: the code read a
  non-existent "duplicate" field from the upload response instead of
  status == "duplicate".
- Invites created with only an album name never resolved the album: the
  get_or_create_album coroutine was not awaited (stored a coroutine object
  instead of an album id).
- Reachability ping no longer probes /server-info (removed in v3); it now uses
  /server/ping and /server/version.
- Immich error responses (now Zod-shaped in v3) are parsed into readable
  messages instead of raw JSON blobs.

### Changed
- Unified three separate upload-to-Immich implementations (whole-file, chunked
  complete, URL/batch/iOS paths) into one async client
  (app/immich_client.py) using the shared httpx client. Removes blocking
  requests calls from async handlers; requests and requests-toolbelt
  dependencies dropped.
- Centralized SQLite access in app/db.py; all tables (uploads, invites,
  platform_cookies, upload_events) are created once at startup instead of per
  request (upload_events was previously CREATE TABLE'd on every upload).
- Chunked upload completion streams parts into a single file and verifies all
  parts before consuming them, instead of buffering the whole file in memory
  twice.
- Expired URL-download jobs are cleaned up by a background task instead of
  only when a client polls job status.
- Third-party debug logging (PIL, python_multipart, httpcore, httpx, urllib3,
  websockets) is capped at WARNING so LOG_LEVEL=DEBUG no longer floods logs
  with EXIF-tag and multipart-parser noise; .env.example default is now INFO.
- CORS middleware no longer combines wildcard origins with credentials.
- Favicon is read from disk once at startup instead of on every request.
- Theme choice (from the new auto light/dark mode, PR #44) now persists in
  localStorage across page loads.
- Invite create form (PR #50) only clears its fields after successful
  creation.
- Docker image: requirements.txt path aligned with WORKDIR, redundant separate
  python-multipart install removed, docs/CHANGELOG excluded from build
  context.

### Removed
- Dead code: unused db_get_cookie (cookie_manager), is_supported_url
  (url_downloader), unused download_from_url import, MAX_CONCURRENT setting
  (never referenced), dead retry handler and unused escapeHtml in the
  frontend, commented-out login gate, duplicate pbkdf2 hasher definitions.

### Merged
- Dependabot #55 (13 python-deps updates incl. starlette 1.3.1 and
  python-multipart 0.0.32, resolving Dependabot alerts 16-21) and #53
  (yt-dlp 2026.7.4, gallery-dl 1.32.5). #36/#37/#38 superseded by #55.
- Community PRs by aidenjbass: #44 auto light/dark theme, #45 mobile
  formatting, #46 social media section toggle, #47 hide back-to-uploader
  button when public uploads disabled, #48 album name fix, #50 clear invite
  form after creation, #51 human readable byte sizes.

## [1.7.2] - 2026-06-14

### Security
- Resolves 5 Dependabot alerts (all in requirements.txt):
  - **python-multipart** 0.0.26 -> 0.0.29: DoS via unbounded multipart part
    headers (high, alert #11).
  - **urllib3** 2.6.3 -> 2.7.0: sensitive headers forwarded across origins in
    proxied low-level redirects, and decompression-bomb safeguards bypassed in
    the streaming API (high, alerts #12, #13).
  - **idna** 3.13 -> 3.16: idna.encode() bypass of the CVE-2024-3651 fix
    (medium, alert #14).
  - **starlette** 1.0.0 -> 1.1.0: missing Host header validation poisoning
    request.url.path and bypassing path-based checks (medium, alert #15).

### Dependencies (auto-bumped via Dependabot)
- Group `python-deps`: certifi 2026.4.22 -> 2026.5.20, click 8.3.3 -> 8.4.1,
  fastapi 0.136.1 -> 0.136.3, httptools 0.7.1 -> 0.8.0, idna 3.13 -> 3.16,
  pydantic 2.13.3 -> 2.13.4, pydantic-core 2.46.3 -> 2.46.4,
  python-multipart 0.0.26 -> 0.0.29, requests 2.33.1 -> 2.34.2,
  starlette 1.0.0 -> 1.1.0, urllib3 2.6.3 -> 2.7.0, uvicorn 0.46.0 -> 0.48.0,
  watchfiles 1.1.1 -> 1.2.0 (consolidates PRs #21, #24, #28, #32, #33).
  pydantic-core pinned to 2.46.4 (not the 2.47.0 Dependabot proposed) to match
  pydantic 2.13.4's exact dependency pin and resolve the install conflict.
- Group `url-extractors`: yt-dlp 2026.3.17 -> 2026.6.9,
  gallery-dl 1.32.0 -> 1.32.3 (consolidates PR #34).

### CI
- Removed the `github-actions` ecosystem from `.github/dependabot.yml`. The
  repo has no workflow files (CodeQL and dependency submission run as
  GitHub-managed dynamic workflows), so the github-actions updater aborted
  every run with "/.github/workflows/<anything>.yml not found".

## [1.7.1] - 2026-04-25

### Dependencies (auto-bumped via Dependabot)
- Group `python-deps`: anyio 4.10.0 -> 4.13.0, charset-normalizer 3.4.3 ->
  3.4.7, click 8.2.1 -> 8.3.3, httptools 0.6.4 -> 0.7.1, idna 3.10 -> 3.13,
  pydantic 2.11.7 -> 2.13.3, pydantic-core 2.33.2 -> 2.46.3, PyYAML 6.0.2 ->
  6.0.3, requests 2.33.0 -> 2.33.1, uvicorn 0.35.0 -> 0.46.0,
  watchfiles 1.1.0 -> 1.1.1 (PR #13).
- starlette 0.49.1 -> 1.0.0 (PR #14).
- certifi 2025.8.3 -> 2026.4.22 (PR #15).
- websockets 15.0.1 -> 16.0 (PR #16).

## [1.7.0] - 2026-04-25

### Security
- **SSRF**: gate the Reddit share-link `HEAD` request through `_validate_url_target`
  before issuing it; on private/reserved IP, skip the Reddit branch and let the
  URL fall through to the normal extraction pipeline (CodeQL alert #7).
- **SSRF (defense in depth)**: explicit ext allowlist on the direct-image
  download filename so URL/Content-Type cannot influence the on-disk path
  beyond a known set of safe extensions (CodeQL alerts #5, #6, #25).
- **Reddit dispatch correctness**: replace `"reddit.com" in hostname` substring
  checks with exact-match against a 7-host allowlist (`reddit.com`,
  `www.reddit.com`, `old.reddit.com`, `np.reddit.com`, `i.redd.it`, `v.redd.it`,
  `redd.it`). Non-matching hosts still flow through to yt-dlp / gallery-dl /
  direct extraction; this is feature dispatch, not access control (CodeQL
  alerts #3, #4).
- **Path injection (chunked uploads)**: `_chunk_dir` now validates `session_id`
  and `item_id` against a UUID/hex pattern, resolves the joined path, and
  rejects anything that escapes `CHUNK_ROOT` (CodeQL alerts #12-#24).
- **Path injection (cookie files)**: `write_cookie_file` and `delete_cookie_file`
  now reject any platform name not in `PLATFORM_DOMAINS` and verify the
  resolved path stays inside the cookie directory (CodeQL alerts #8-#11).
- **Stack-trace exposure**: `/api/upload` and `/api/upload/chunk/complete` no
  longer return raw `str(e)` to clients; full traceback is preserved in
  container logs via `logger.exception` (CodeQL alerts #1, #2).
- **Insecure randomness**: drop `Math.random()` fallback throughout
  `frontend/app.js`; `randomId()` now uses `crypto.randomUUID()` with a
  `crypto.getRandomValues` fallback (CodeQL alert #26).

### Build / image hardening
- Replace `apt-get install ffmpeg` with a static ffmpeg/ffprobe binary copied
  from `mwader/static-ffmpeg:7.1`. Drops the entire mesa / libssh / libcups /
  libgbm / libmbedcrypto / libsystemd cascade pulled in by the debian
  meta-package, every one of which had unpatched HIGH/CRITICAL CVEs in
  trixie. Trivy OS-layer count: 38 -> 6 (0 critical).
- `apt-get upgrade -y` is now run during the image build to pull any debian
  security patches that landed after `python:3.11-slim` was published.
- Pip + setuptools + wheel are upgraded before the requirements install so
  the `wheel` and `jaraco.context` HIGH CVEs introduced by stale build tools
  no longer ship in the image.
- Add `venv/`, `.benchmarks/`, `.playwright-mcp/`, `.claude/`, and `.github/`
  to `.dockerignore`. The local development venv was previously being
  COPYed into the image, baking in stale package versions that bypassed the
  `pip install -r requirements.txt` step and confused trivy.

### Known unfixed
- `curl_cffi 0.14.0` (CVE-2026-33752, redirect-based SSRF). yt-dlp 2026.3.17
  hard-pins `curl-cffi<0.15`. Mitigated in this codebase by the
  `_validate_redirect` event hook on the httpx client in `download_direct_image`
  and the `_ssrf_check_redirect` hook for Reddit share-link resolution; both
  call `_validate_url_target` on every redirect target. Tracked by the new
  daily Dependabot `url-extractors` group; will clear automatically when
  yt-dlp bumps its pin.
- 6 debian HIGH (libncursesw6, libtinfo6, ncurses-base, libsystemd0, libudev1)
  with no upstream fix in trixie. All transitive deps of the `python:3.11-slim`
  base image; not used at runtime by our application.

### Dependencies
- Bump pillow 11.3.0 -> 12.2.0, python-dotenv 1.1.1 -> 1.2.2,
  python-multipart 0.0.20 -> 0.0.26, requests 2.32.5 -> 2.33.0,
  starlette 0.47.3 -> 0.49.1, urllib3 2.5.0 -> 2.6.3. Closes the 10 open
  Dependabot alerts (covers Dependabot PR #10).
- Bump fastapi 0.116.1 -> 0.136.1 to track starlette 0.49.x; the previous
  fastapi pin required starlette < 0.48.0 and would have blocked the
  starlette security bump on its own.
- Pin `yt-dlp[default,curl-cffi]==2026.3.17` (canonical extra name; the
  underscore form `curl_cffi` is no longer published) and
  `gallery-dl==1.32.0` so Dependabot can track them.
- Add `.github/dependabot.yml`: daily `url-extractors` group for yt-dlp and
  gallery-dl, weekly grouped Python minor/patch bumps, plus weekly tracking
  for the Dockerfile base image and any future GitHub Actions.

## [1.6.3] - 2026-04-15

### Fixed
- Reddit `media?url=` fallback in `download_from_url_multi` no longer fails with
  `[Errno 2] No such file or directory` after yt-dlp's own failure path removed
  the caller-owned temp dir. `download_from_url` now only deletes directories
  it created itself.

## [1.6.2] - 2026-04-15

### Changed
- URL upload no longer restricts to a hand-maintained platform allowlist. Any URL
  is accepted; yt-dlp or gallery-dl attempts the download and the job fails
  cleanly if neither tool can handle it.
- `GET /api/supported-platforms` now returns an advisory list only; any URL is
  accepted by the upload endpoint regardless of what this returns.
- Removed `is_supported_url()`.

### Fixed
- Reddit `media?url=` redirect detection now tolerates trailing slashes
  (`/media/` vs `/media`).
- Reddit share links that resolve to an empty URL, the original URL, or another
  `/s/` link now fail fast with a clear error instead of being passed to yt-dlp.
- yt-dlp HTTP 429 responses surface as "Rate limited by source" instead of the
  raw stderr.

### Added
- For unknown/generic URLs, gallery-dl is attempted as a last-resort fallback
  after yt-dlp fails, widening coverage to anything either tool supports.

## [1.6.0] - 2026-04-07

### Added
- Async URL uploads -- `POST /api/upload/url` now returns immediately with a job ID
  - New polling endpoint: `GET /api/upload/url/status/{job_id}`
  - Job statuses: pending, downloading, uploading, completed, failed
  - Jobs stored in memory, auto-expire after 10 minutes
  - Fixes iOS Shortcut timeout errors during slow Instagram downloads with anti-detection delays
- In-memory job manager (`app/job_manager.py`) for tracking download/upload progress

### Changed
- Frontend URL uploader polls for job completion instead of waiting for synchronous response
  - Shows live status updates: Downloading -> Uploading to Immich -> Success/Error
  - Handles gallery/carousel uploads with multiple results

### Fixed
- Reddit share links (`/r/.../s/...`) now resolved via HTTP redirect before routing
  - Share links that redirect to `reddit.com/media?url=` are properly extracted as direct image downloads
  - Previously failed with "Unsupported URL" because yt-dlp cannot handle the media redirect wrapper
- gallery-dl sleep flags now apply to ALL platforms (not just Instagram)
  - Reddit was hitting rate limits ("API rate limit exceeded", HTTP 429) with the same pattern as Instagram

## [1.5.0] - 2026-04-07

### Added
- Anti-detection hardening for Instagram downloads
  - gallery-dl sleep flags (`--sleep-request`, `--sleep`) with randomized delays for Instagram
  - Configurable via `GALLERY_DL_SLEEP_REQUEST` (default "10-25") and `GALLERY_DL_SLEEP` (default "5-15")
  - Batch download concurrency limiter via `DOWNLOAD_CONCURRENCY` env var (default 1 = serial)
  - `INSTAGRAM_YTDLP_FALLBACK` env var to control yt-dlp fallback for Instagram (default false)
  - `GALLERY_DL_TIMEOUT` env var (default 300s, up from hardcoded 120s) to accommodate sleep delays
- Cookie file caching -- no longer rewrites Netscape file on every download call
  - In-memory cache keyed on platform + DB `updated_at` timestamp
  - Cache invalidated on cookie create/update/delete
- Cookie staleness detection (hardcoded 7-day threshold)
  - Logs warning when platform cookies may be expired
  - `is_stale` flag added to `GET /api/cookies` response for each platform

### Changed
- yt-dlp fallback blocked for Instagram by default -- two scrapers hitting the same session doubles detection risk
  - gallery-dl failure on Instagram now returns an error suggesting cookie refresh
  - Set `INSTAGRAM_YTDLP_FALLBACK=true` to restore previous behavior
- Batch URL downloads (`/api/upload/urls`) now use `asyncio.Semaphore` instead of unbounded `asyncio.gather`
  - Default concurrency of 1 serializes downloads to avoid burst traffic patterns

## [1.4.0] - 2026-04-05

### Added
- gallery-dl integration for image extraction from supported sites
  - Runs as a subprocess alongside yt-dlp to keep license isolation (gallery-dl is GPLv2)
  - Supports cookie file passthrough for authenticated downloads
  - New platforms: Flickr, Tumblr, Imgur (full album support), ArtStation, DeviantArt, Pixiv, Danbooru, Bluesky, Pinterest
- Platform routing: image-heavy sites use gallery-dl, video-heavy sites (YouTube, TikTok, Facebook) use yt-dlp
- gallery-dl writes JSON metadata sidecars per file; metadata (category, author, title, date) is extracted and included in upload results

### Removed
- Custom Reddit image extraction (~120 lines) -- replaced by gallery-dl's reddit extractor
- Custom Instagram media extraction (~370 lines) -- replaced by gallery-dl's instagram extractor
  - Removed: REST API extraction, oEmbed fallback, og:image HTML scraping, private API story extraction
- `download_platform_media()` dispatcher -- replaced by `extract_via_gallery_dl()`
- `parse_netscape_cookies()` helper -- no longer needed; gallery-dl and yt-dlp both accept cookie files directly

### Changed
- Download pipeline order: direct image -> gallery-dl -> yt-dlp (previously: direct image -> custom extractors -> yt-dlp)
- Batch downloads (`/api/upload/urls`) now route through gallery-dl, supporting multi-item gallery extraction for all platforms
- Consolidated duplicate `content_type_map` dicts into shared `CONTENT_TYPE_MAP` module-level constant

## [1.3.5] - 2026-02-25

### Fixed
- Critical: Direct image downloads (i.redd.it, imgur, etc.) crashing with TypeError
  - The `_validate_redirect` SSRF event hook was a sync function but httpx AsyncClient requires async hooks
  - Changed to `async def` -- function body needs no await calls, which is valid for async functions
- Instagram story URLs matching the platform pattern but failing extraction
  - Story URLs (`/stories/username/media_id/`) were routed to `extract_instagram_media_urls()` which expects a shortcode
  - Added `_is_instagram_story_url()` helper to detect story URLs before routing
  - Added `extract_instagram_story_urls()` using Instagram private API (web_profile_info + reels_media)
  - Resolves username to user_id, fetches active stories, matches specific story by pk/id
  - Requires cookies (stories are only visible to authenticated users)

### Added
- Multi-item response visibility for single URL endpoint (`POST /api/upload/url`)
  - `UrlUploadResponse` now includes `total_uploaded` count and `additional_results` list
  - Frontend shows count when multiple items uploaded (e.g., "Successfully uploaded 5 items!")
  - All carousel/gallery items rendered individually in the results list
  - Backward compatible: new fields have defaults (`total_uploaded=0`, `additional_results=[]`)

### Changed
- Adopted Immich brand colors throughout the UI
  - Primary accent: `#4250af` (light mode) / `#accbfa` (dark mode) matching Immich's own `--immich-primary`
  - Applied to buttons, input focus rings, dropzone drag state, platform tags, and footer links
  - Added `--accent-hover`, `--accent-subtle`, and `--shadow-focus` design tokens
- Fixed platform tags ("Supported:" line) displaying as unstyled run-together text
  - CSS selector `.url-section .platform-tags` never matched (parent class is `url-uploader`)
  - Changed to `.platform-tags` -- flex layout with gap now applies, tags display as spaced badges
- Platform tags now use accent-subtle background with accent-colored text instead of plain gray

## [1.3.4] - 2026-02-25

### Fixed
- SSRF vulnerability in direct image URL downloads
  - `download_direct_image()` accepted URLs targeting private/internal networks (169.254.x.x, 10.x.x.x, 127.0.0.1, etc.)
  - Added `_validate_url_target()` that resolves hostnames and blocks private, loopback, link-local, and reserved IP ranges
  - Blocks non-HTTP(S) schemes (file://, ftp://, etc.)
  - Redirect targets are validated via httpx event hook to prevent redirect-based SSRF bypasses

### Changed
- Complete frontend UI redesign -- consistent styling across all pages, mobile-friendly
  - Replaced Tailwind CDN with custom `styles.css` using CSS custom properties for theming
  - DM Sans font for body text, JetBrains Mono for code/monospace
  - Unified component library: `.btn`, `.card`, `.input`, `.badge`, `.banner`, `.data-table`
  - Dark mode via CSS variables (no Tailwind dark: prefix classes)
  - Responsive tables: 7-column manage links table converts to stacked card layout on mobile
  - Admin menu page header no longer overflows on small screens
  - Login page centered with proper form card
  - Upload progress items use DOM construction (no innerHTML with filenames)
  - Extracted menu.js from inline script in menu.html
- Merged duplicate `_best_image_url()` and `_best_video_url()` into single `_best_media_url()` helper
- Removed unused `client` parameter from `_instagram_fallback_chain()` and `_instagram_og_image_fallback()`
  - Each fallback function now creates its own `httpx.AsyncClient` (self-contained for failure paths)

## [1.3.3] - 2026-02-25

### Fixed
- Instagram image posts still failing when og:image meta tags are absent (JS-rendered pages)
  - Added oEmbed fallback (`/api/v1/oembed/`) that works without authentication
  - Returns 640x800 CDN thumbnail URL -- sufficient for image post extraction
  - New fallback chain: API -> oEmbed -> og:image scraping
  - oEmbed is tried before og:image since it is more reliable for unauthenticated requests

### Added
- `_instagram_oembed_fallback()` -- Instagram oEmbed API client for thumbnail extraction
- `_instagram_fallback_chain()` -- unified fallback wrapper (oEmbed then og:image)

## [1.3.2] - 2026-02-25

### Fixed
- Instagram image posts still failing with "No video formats found" despite v1.3.1 extraction
  - Cookies were never threaded through to `extract_instagram_media_urls()` -- the `?__a=1&__d=dis` API endpoint returns 404 without auth
  - Added `cookies_file` parameter to `download_platform_media()` and `extract_instagram_media_urls()`
  - `download_from_url_multi()` now passes `cookies_file` to platform-specific extractors
  - Cookies also passed to `_instagram_og_image_fallback()` for login-walled pages
- Instagram CDN image downloads failing when CDN rejects HEAD requests
  - HEAD pre-check is now non-fatal: logs a debug message and proceeds with GET
- Hardened og:image fallback regex to handle both `property/content` and `content/property` attribute orderings

### Added
- `parse_netscape_cookies()` helper to read Netscape cookie files into HTTP Cookie header strings

## [1.3.1] - 2026-02-25

### Fixed
- Reddit image posts failing with HTTP 429 (Too Many Requests)
  - Bypasses yt-dlp entirely for image posts: fetches Reddit JSON directly via httpx
  - Extracts image URLs from gallery posts (multi-image) and single image posts
  - Constructs direct `i.redd.it` URLs from media_metadata for original quality
  - Removed `--impersonate chrome` from Reddit yt-dlp args (did not fix 429)
  - Video posts still fall through to yt-dlp as before
- Instagram image posts failing with "No video formats found"
  - Uses Instagram REST API (`?__a=1&__d=dis`) to extract media URLs directly
  - Handles carousel posts (mixed images + videos), single images, and single videos
  - Selects highest resolution from available candidates
  - Falls back to og:image meta tag scraping if API endpoint fails
  - Reels and video-only posts still fall through to yt-dlp

### Added
- Gallery/carousel support: single URL uploads now handle multi-image posts
  - Reddit galleries download all images from the post
  - Instagram carousels download all images and videos from the post
  - All items uploaded to Immich; primary response returns first item
- `extract_reddit_image_urls()` -- Reddit post JSON parser for image extraction
- `extract_instagram_media_urls()` -- Instagram API client for media extraction
- `download_platform_media()` -- unified platform-specific media downloader
- `download_from_url_multi()` -- multi-result wrapper for gallery support

## [1.3.0] - 2026-02-25

### Added
- Direct image URL download support (bypasses yt-dlp for image files)
  - Downloads images via httpx with browser User-Agent, redirect following, and 100MB size limit
  - File type detection via magic bytes (reuses shared detect_file_type utility)
  - Known image-hosting domains: i.redd.it, i.imgur.com, pbs.twimg.com, preview.redd.it
  - Any URL ending in .jpg, .jpeg, .png, .gif, .webp, .avif, .heic, .bmp, .tiff
  - Works in both single and batch upload endpoints
- Reddit URL patterns for i.redd.it and preview.redd.it image domains

### Fixed
- Reddit downloads failing with HTTP 429 (Too Many Requests)
  - Added browser impersonation (`--impersonate chrome`) for Reddit, matching existing Facebook fix

### Changed
- Extracted detect_file_type into shared app/utils.py module (used by both api_routes and url_downloader)
- Updated frontend description text to mention direct image URL support
- is_supported_url now returns True for direct image URLs (not just platform-matched URLs)

## [1.2.9] - 2026-02-15

### Fixed
- Facebook downloads: Force mp4 output format to prevent corrupt files in Immich
  - Changed format selection to prefer mp4 containers with `--merge-output-format mp4`
  - Previous `bestvideo+bestaudio/best` could produce .webm/.mkv that Immich cannot play
- iOS Shortcut: Updated URL detection from "contains http" text check to "Get URLs from Input"
  - Facebook's share sheet passes URLs in a format the old text check could not detect
  - Shortcut was falling through to base64 path and uploading a thumbnail instead of the video
  - New approach uses "Get URLs from Input" + "Get First Item from List" for reliable extraction

### Added
- Debug logging for yt-dlp downloads (command, stderr, metadata, file size, format)
- Warning log when downloaded file is very small (likely a thumbnail instead of video)
- Upload logging with filename, content type, and file size before sending to Immich
- Facebook added to iOS Shortcuts and README supported platform lists

## [1.2.8] - 2026-02-15

### Added
- Facebook Reels and video support (URL downloads via yt-dlp)
  - Supported URL formats: /reel/, /videos/, /watch, /share/v/, /share/r/, fb.watch short links
  - Cookie support for authenticated Facebook downloads
  - Video-first format selection to prevent thumbnail-only downloads
  - Browser impersonation for Facebook downloads (bypasses bot detection)

### Changed
- Unpinned yt-dlp version (always pulls latest on build, was previously pinned to >=2024.1.0)
- Added curl_cffi dependency for yt-dlp browser impersonation support

## [1.2.7] - 2026-01-30

### Fixed
- Album creation race condition: Multiple concurrent uploads no longer create duplicate albums
  - Added async lock to prevent simultaneous album creation
  - Added proper error handling when Immich returns 5xx errors (skips album assignment instead of creating duplicates)
- Reddit share link URLs now supported (format: `reddit.com/r/<subreddit>/s/<id>`)

## [1.2.6] - 2026-01-02

### Added
- Auto-detect file type from magic bytes in base64 upload endpoint
  - Supports JPEG, PNG, GIF, WebP, HEIC, AVIF, MP4, MOV, BMP, TIFF
  - Filename extension no longer required for iOS Shortcuts uploads
  - Automatically appends correct extension if missing
- Official iOS Shortcut for uploading photos, videos, and URLs
  - Download link in docs/ios-shortcuts.md
  - Handles photos, videos (MOV/MP4), and social media URLs
  - Uses Encode Media passthrough for proper video handling

## [1.2.5] - 2026-01-01

### Fixed
- WebSocket disconnect error handling (RuntimeError when client disconnects)

## [1.2.4] - 2025-12-31

### Added
- Version logging on application startup

### Fixed
- URL upload: Use inline styles for vertical stacking (fixes Tailwind CDN dynamic content issue)

## [1.2.3] - 2025-12-31

### Fixed
- URL upload: Use inline styles for vertical stacking (fixes Tailwind CDN dynamic content issue)

## [1.2.2] - 2025-12-31

### Changed
- Version footer now dynamically fetches from `/api/config` instead of hardcoded value
- Mobile UI: Restored "Choose files" button inside dropzone (removed sticky bottom bar)
- URL upload input and button now always stack vertically for consistency
- Login page: "Back to uploader" link styled as outlined button
- Admin menu: "Create album" button styled as outlined (secondary action)

### Fixed
- Mobile UI: "Choose files" button visible on all screen sizes
- All pages now show consistent version footer with dynamic version

## [1.2.1] - 2025-12-31

### Added
- Version footer with GitHub link on all pages

### Fixed
- Mobile UI: URL upload button now stacks vertically on small screens
- Mobile UI: Removed duplicate "Choose files" button (sticky bar only on mobile)

## [1.2.0] - 2025-12-31

### Added
- Platform cookie management for authenticated social media downloads
  - New "Platform Cookies" section in admin menu
  - Supports Instagram, TikTok, Twitter/X, Reddit, and YouTube
  - Paste raw cookie strings from browser DevTools
  - Automatically converts to Netscape format for yt-dlp
- New API endpoints:
  - `GET /api/cookies` - List configured platform cookies
  - `POST /api/cookies` - Create or update platform cookie
  - `DELETE /api/cookies/{platform}` - Delete platform cookie
- Cookie files stored in `/data/cookies/` with restrictive permissions

### Changed
- yt-dlp now applies cookies to all supported platforms (previously Instagram only)
- Batch URL downloads use cookies when all URLs are from the same platform

## [1.1.3] - 2025-12-28

### Added
- New `/api/upload/base64` endpoint for iOS Shortcuts file uploads
  - Accepts JSON body with base64-encoded file data
  - More reliable than multipart form uploads from iOS Shortcuts
  - Supports data URL format (e.g., `data:image/jpeg;base64,...`)

### Changed
- Updated iOS Shortcuts documentation with base64 upload method
- Improved iOS Shortcuts instructions with correct action syntax

## [1.1.2] - 2025-12-28

### Fixed
- Fixed url-uploader.js not loading due to restrictive file permissions (600 -> 644)
- Extended Dockerfile chmod to include frontend directory

## [1.1.1] - 2025-12-28

### Fixed
- Fixed container startup permission error for api_routes.py
- Added explicit chmod in Dockerfile to ensure Python files are readable

### Changed
- Optimized httpx usage with shared AsyncClient via FastAPI lifespan for connection pooling
- Updated api_routes.py to use shared httpx client from app state

## [1.1.0] - 2025-12-28

### Added
- URL download support for TikTok, Instagram, Reddit, YouTube, and Twitter/X
- iOS Shortcut-compatible endpoints for file uploads
- New API endpoints:
  - `POST /api/upload/url` - Download and upload from single URL
  - `POST /api/upload/urls` - Batch URL downloads (max 10)
  - `POST /api/upload/file` - Single file upload (iOS shortcut)
  - `POST /api/upload/batch` - Multiple file upload (iOS shortcut)
  - `GET /api/supported-platforms` - List supported platforms
- URL uploader UI component on main upload page
- yt-dlp integration for social media downloads
- ffmpeg support in Docker image for video processing

### Changed
- Migrated HTTP client from sync `requests` to async `httpx` for better performance

## [1.0.0] - Initial Release

### Added
- File upload to Immich with duplicate detection
- Chunked upload support for large files
- Invite link system with password protection and expiry
- WebSocket progress tracking
- Album management
- QR code generation for invite links
