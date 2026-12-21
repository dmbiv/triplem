# Playbook: ScriptTag storefront code → theme app extension (+ network_access)

Deadlines: script tags stop running on storefronts on 2027-03-01 [CL3]. Apps that run code on the online store must
declare `allowed_sources` in the `network_access` section of `shopify.app.toml`; public apps: deploys rejected from
2026-12-08 [CL4] (the rest of that sentence was truncated in the text read). Delisting/new-install block on 2027-01-01: UNVERIFIED here (from
initiatives/shopify_rescue/README.md; changelog text read was truncated).

## Sources (read 2026-12-21)

shopify.dev is blocked by this session's proxy. Facts below come from Shopify's published CLI packages, Shopify's
template repos and the changelog RSS text. Everything marked UNVERIFIED must be read on shopify.dev before use:
https://shopify.dev/docs/apps/build/online-store/theme-app-extensions/configuration

| Tag | Source |
|---|---|
| CL3 | https://shopify.dev/changelog/online-store-script-tags-deprecation (title: "Script tags are deprecated and will stop running on March 1, 2027"; cached in `initiatives/scout/data/changelog_watch.yaml`) |
| CL4 | https://shopify.dev/changelog/network-access-declarations-are-now-required-for-apps-that-run-on-the-online-store (2026-11-19; same cache) |
| CLI | https://registry.npmjs.org/@shopify/cli/-/cli-5.2.8.tgz (`oclif.manifest.json`) |
| CLI3 | https://registry.npmjs.org/@shopify/app/-/app-3.58.2.tgz (`dist/cli/models/extensions/specifications/theme.js`; older CLI, limits may have changed) |
| EXT | https://raw.githubusercontent.com/Shopify/extensions-templates/main/theme-extension/shopify.extension.toml.liquid |
| RB | https://rubygems.org/downloads/shopify_api-16.4.2.gem (`lib/shopify_api/rest/resources/2026_07/script_tag.rb`) |
| TPL | https://raw.githubusercontent.com/Shopify/shopify-app-template-react-router/main/shopify.app.toml |

## 1. Inventory the old script tags

1. From the app code: grep for `script_tags`, `ScriptTag`, `scriptTag`, `display_scope`, `src:`. Note every `src` URL and
   what creates/updates it (install hook, settings save).
2. From a live store (with that shop's offline token), REST Admin API, version 2026-07 [RB script_tag.rb:35-40]:
   - `GET /admin/api/2026-07/script_tags.json` → list; `GET .../script_tags/count.json` → count.
   - Fields per tag: `id`, `src`, `event`, `display_scope`, `cache`, `created_at`, `updated_at` [RB script_tag.rb:21-27].
   - GraphQL equivalents (`scriptTags` query, `scriptTagDelete` mutation): UNVERIFIED.
3. Without a token: our scanner already lists each store's script tags from the storefront `asyncLoad`
   (`initiatives/shopify_rescue/scripttags.py`, `data/scripttags_summary.yaml`).
4. Fetch each `src` file. Record for it: DOM it touches, pages it runs on (`display_scope`), settings it reads (usually
   a fetch to the app backend keyed by shop), every external host it loads or calls. That host list feeds step 4.

## 2. Map script behavior → extension piece

| Old script does | Use |
|---|---|
| Global widget on every page (chat bubble, popup, tracking loader, floating badge) | App embed block |
| Content at a fixed spot inside a page (reviews under product, badge near price) | App block the merchant places in a section |
| Reads per-shop settings from app backend | Block/embed settings in `{% schema %}` where possible; keep backend fetch only for dynamic data |
| Injects CSS | `assets/*.css` referenced from the block |
| Pixel/analytics only | Web pixel extension (not covered here; also needs network_access [CL4]) |

App embed vs app block schema details (`target` values such as head/body/section, `javascript`/`stylesheet` keys,
how to reference assets): UNVERIFIED. Read the configuration page above before writing `{% schema %}`.

## 3. Generate and fill the extension

1. In the app repo root (must have `shopify.app.toml` linked to the app; `shopify app config link` [CLI app:config:link]):
   `shopify app generate extension --template <theme template> --name <name>` [CLI app:generate:extension; flags
   `--template`, `--name`, `--flavor`]. Exact template value for theme extensions: UNVERIFIED (run without
   `--template` and pick it interactively once, then record it here).
2. Generated `extensions/<name>/shopify.extension.toml` shape [EXT]:
   ```toml
   name = "<name>"
   type = "theme"     # theme extension identifier is "theme" [CLI3 theme.js identifier]
   uid = "<set by CLI>"
   ```
3. Folders: `assets/`, `blocks/`, `locales/`, `snippets/` [CLI3 theme.js SUPPORTED_EXTS]. Assets allowed:
   `.jpg .jpeg .js .css .png .svg`; locales `.json` [CLI3]. Limits in CLI 3.58.2: whole bundle 10 MB, Liquid 500 KB
   [CLI3 BUNDLE_SIZE_LIMIT_MB, LIQUID_SIZE_LIMIT_KB]; current limits: UNVERIFIED.
4. Move the old script into `assets/<app>.js` (strip self-injection code: no `document.createElement('script')` of
   itself). Put per-page markup and settings into `blocks/<embed>.liquid`.
5. Remove reliance on ScriptTag-only globals; read shop/product data from Liquid objects rendered into
   `data-` attributes instead of scraping the DOM.

## 4. network_access declaration (required to deploy)

Per [CL4]: add a `network_access` section with `allowed_sources` to `shopify.app.toml` listing every external
source the storefront code loads or calls (the host list from step 1.4). Exact TOML value format, wildcard rules, and
whether it lives at app level only: UNVERIFIED. Read the network access docs linked from CL4 and paste the
verified shape here on first use. CLI 5.2.8 does not validate `allowed_sources` locally (string absent from the
bundle), so the deploy itself is the check.

## 5. Deploy

- Local preview on a dev store: `shopify app dev --store <dev-store>.myshopify.com` (flags include `--theme`,
  `--theme-app-extension-port`) [CLI app:dev].
- Release: `shopify app deploy --message "theme app extension" ` [CLI app:deploy; flags `--message`, `--version`,
  `--no-release`, `--allow-updates`, `--allow-deletes`]. Use `--no-release` first to create a version without
  releasing it, then release after the test plan passes. Do not pass `--allow-deletes` unless removing an extension.
- A deploy rejected for missing network access declarations [CL4] → fix step 4, redeploy.

## 6. Merchant activation

- App embeds are off until the merchant turns them on in the theme editor (Online Store → Themes → Customize → App
  embeds). Deep link format (`/admin/themes/current/editor?context=apps&activateAppId=...` or similar): UNVERIFIED,
  do not ship a link until verified on the configuration page.
- In the app's admin page, show a one-click "Turn on in theme editor" button using the verified deep link, and a
  status line. Detecting whether the embed is enabled (reading the theme's `config/settings_data.json`): UNVERIFIED.
- Support email draft for existing merchants (agents draft; Danny or the app's support inbox sends).

## 7. Remove the old script tags

Order matters: never leave a store with both running (double widgets) or neither (outage).
1. Ship the extension; keep script tags in place.
2. Per shop, after the embed is confirmed active (or merchant confirms): `DELETE /admin/api/2026-07/script_tags/<id>.json`
   [RB script_tag.rb:35].
3. Remove the code paths that create script tags on install/settings save; drop `write_script_tags` scope if no longer
   needed (scope change triggers re-consent: UNVERIFIED).
4. Hard stop: by 2027-03-01 script tags stop running anyway [CL3]; delete leftovers then.
5. Guard in the JS: if the old script and the embed both load, the second instance exits (set a window flag).

## 8. Test plan (development store)

1. Dev store with a current Online Store 2.0 theme; install the current app build; confirm script tag present (step 1.2).
2. `shopify app dev --store ...`; enable the app embed in the theme editor; confirm widget renders once on each page
   listed in the old `display_scope`.
3. Browser devtools: every network request from the widget goes to a host in `allowed_sources`.
4. Delete the script tag; reload storefront; widget still works via the embed only.
5. Disable the embed; widget gone, no console errors.
6. Change a block setting in the theme editor; storefront reflects it.
7. Theme switch: publish a different theme; confirm embed must be re-enabled and the admin status line says so.
8. Mobile viewport and checkout pages: no regressions.
9. `shopify app deploy --no-release`, release, repeat 2-5 on a second dev store from the released version.

## 9. Rollback

- Extension: release the previous app version (from the Partner Dashboard version list; CLI flag to release an older
  version: UNVERIFIED).
- Do not delete script tags for any shop until its embed is verified; rollback before 2027-03-01 = stop deletions,
  script tags keep serving. After 2027-03-01 there is no script-tag fallback [CL3].
