# Shopify rescue migration playbooks

For builder agents after Danny takes over (or co-migrates) an app. Facts were read 2026-12-21 from Shopify's
published packages (npm, RubyGems), Shopify's GitHub template repos and cached shopify.dev changelog text, because
shopify.dev, docs.gadget.dev and render.com were blocked by the session proxy. Items marked UNVERIFIED must be
checked on the official page before an agent relies on them.

| Playbook | Deadline it answers | Detect an affected app | Rough agent effort |
|---|---|---|---|
| [expiring-offline-tokens.md](expiring-offline-tokens.md) | Delisted + no new installs 2027-01-01; admin warnings 2027-01-15 and Admin API 403 2027-04-01 (latter two UNVERIFIED here) | Offline session rows with no refresh token (`refreshToken IS NULL` / `Shop.where(refresh_token: nil)`); no `expiringOfflineAccessTokens` / `expiring_offline_access_tokens` in code; app vanished from the sitemap diff on Jan 2 (`data/removed.yaml`) | 0.5-1 day on a library stack (flag + schema + one migration script); 1-2 days hand-rolled OAuth |
| [theme-app-extensions.md](theme-app-extensions.md) | Script tags stop running 2027-03-01; `network_access` required, deploys rejected since 2026-12-08 | App's script domain listed in `data/scripttags_summary.yaml` (storefront `asyncLoad`); `GET /admin/api/2026-07/script_tags.json` non-empty; code creates script tags | 1-3 days per app (one embed); plus merchant activation lag |
| [gadget-replatform.md](gadget-replatform.md) | Gadget off 2027-03-31 (UNVERIFIED here, from initiatives/shopify_rescue/README.md) | App host on Gadget (`initiatives/scout/data/gadget_census.yaml`) | 3-7 days (data port + every action/route rewritten); includes the token playbook |

Order when an app needs several: tokens first (soonest hard stop), then network_access + theme extension, then
re-platform. A Gadget app does the token work inside the re-platform.
