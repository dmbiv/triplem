# Playbook: Gadget-hosted app → React Router app on Render

Deadline: Gadget platform off 2027-03-31; no new apps; support until end of 2026; no export path published as of
2026-12-15. All four facts: UNVERIFIED in this session (from initiatives/shopify_rescue/README.md; docs.gadget.dev
was blocked by the session proxy). Re-read the Gadget wind-down notice before starting.

Render facts (service setup, Postgres, env vars, blueprint): all UNVERIFIED (render.com blocked). Read
https://render.com/docs/web-services, https://render.com/docs/blueprint-spec, https://render.com/docs/postgresql
before step 4. Render account + API key are Danny's one Your Move (README pipeline table).

## Sources (read 2026-12-21)

| Tag | Source |
|---|---|
| TPL | https://raw.githubusercontent.com/Shopify/shopify-app-template-react-router/main/ (`shopify.app.toml`, `app/shopify.server.ts`, `prisma/schema.prisma`) |
| API | https://registry.npmjs.org/@shopify/shopify-api/-/shopify-api-15.1.5.tgz (`lib/billing/*.ts`, `lib/auth/oauth/*.ts`) |
| PB1 | `expiring-offline-tokens.md` in this folder |

## Key principle

Merchant installs, granted scopes and billing subscriptions belong to the Shopify app (its client ID), not to the host.
Keep the same app and client ID; change only the URLs it points to. (Inference from how Shopify apps work; no source
read in this session says it explicitly. UNVERIFIED.)

## 1. Inventory the Gadget app (before anything else)

1. Get access to the Gadget project from the owner (part of the deal; agents never ask the owner directly).
2. List: data models and fields, actions (model + global), routes (HTTP routes), Shopify webhook topics it handles,
   scopes, frontend pages, billing plans, env vars/secrets, scheduled actions.
3. Gadget-specific APIs used in code (its generated client, `api.*` calls): each becomes Prisma + plain functions.
   Gadget API names: UNVERIFIED, read from the project's own code.

## 2. Data export

Gadget export mechanism: UNVERIFIED (no export path published per README). Options in order:
1. Official Gadget export, if published by the time this runs.
2. Read every record through the app's own Gadget API with an API key, paginated, write NDJSON per model.
3. Shopify-mirrored data (products, orders, customers synced into Gadget models): do not export; re-sync from the
   Shopify Admin API after cut-over.
Store exports in the new Postgres via a one-off import script; checksum row counts per model.

## 3. New app

1. Scaffold from the React Router template [TPL]. Command to scaffold (`shopify app init` + template choice): UNVERIFIED.
2. `shopify.app.toml`: set `client_id` to the existing app's client ID [TPL `client_id = ""`]; copy scopes into
   `[access_scopes] scopes = "..."` [TPL].
3. Session storage: Prisma `Session` model from the template (includes `refreshToken`, `refreshTokenExpires`) [TPL].
4. Auth: `shopifyApp({... distribution: AppDistribution.AppStore, future: { expiringOfflineAccessTokens: true }})` [TPL
   app/shopify.server.ts]. Gadget-held offline tokens cannot be assumed exportable (UNVERIFIED); the new app gets
   tokens by token exchange when each merchant opens the app. Do the expiring-token work in the same move [PB1].
5. Port each Gadget model → Prisma model; each action → a server function; each HTTP route → a React Router route.

## 4. Webhooks

Declare in `shopify.app.toml` (app-specific subscriptions) [TPL]:
```toml
[webhooks]
api_version = "2026-10"

  [[webhooks.subscriptions]]
  uri = "/webhooks/app/uninstalled"
  topics = ["app/uninstalled"]

  [[webhooks.subscriptions]]
  uri = "/webhooks/customers/data_request"
  compliance_topics = ["customers/data_request"]
```
Template marks `customers/data_request`, `customers/redact`, `shop/redact` as "Mandatory compliance topic for public
apps only" [TPL]. One route file per topic (template pattern `app/routes/webhooks.app.uninstalled.tsx`) [TPL].
Webhooks registered by Gadget through the API (not TOML) must be removed or will keep hitting Gadget until it shuts
down: list and delete them with the shop's token after cut-over (query/mutation names: UNVERIFIED).

## 5. Billing

- Library billing uses GraphQL `appSubscriptionCreate`, `appSubscriptionCancel`, `appSubscriptionLineItemUpdate`,
  `appUsageRecordCreate`, and reads `currentAppInstallation { appSubscriptions }` [API lib/billing/*.ts].
- Existing merchant subscriptions stay attached to the app (same client ID): do not re-charge. On first load, read
  `currentAppInstallation.appSubscriptions` and map to plans; only call `appSubscriptionCreate` for shops with none.
- Managed pricing (plans set in Partner Dashboard) needs no billing code; check which one the app uses.

## 6. Hosting on Render (UNVERIFIED details)

- One web service (Node) + one managed Postgres. Build: `npm ci && npx prisma generate && npm run build`;
  start: `npx prisma migrate deploy && npm run start` (template scripts: check `package.json`).
- Env vars the template reads (`SHOPIFY_API_KEY`, `SHOPIFY_API_SECRET`, `SHOPIFY_APP_URL`, `SCOPES`, `DATABASE_URL`):
  confirm names from the scaffolded `app/shopify.server.ts` and `.env.example`, not from this file.
- Bind to the port Render provides; confirm the env var name on render.com/docs.

## 7. Cut-over

1. Staging: second Render service, a separate dev app (own client ID) pointing at it; full test on a dev store.
2. Freeze: pause Gadget scheduled actions; take final data export; import; verify counts.
3. Point the real app at Render: update `application_url` and redirect URLs in `shopify.app.toml`, then
   `shopify app deploy` (releases config + webhooks). TOML key names for URLs: read from the scaffolded file.
4. Smoke: open the app from a real merchant admin (Danny's dev store first, then one merchant who agreed);
   webhooks arrive at Render; billing status shown correctly.
5. Keep Gadget running read-only until 2027-03-31 as rollback; rollback = redeploy previous app config version
   pointing at Gadget.
6. After 14 clean days: remove Gadget-registered API webhooks, archive the Gadget project export in
   `outputs/shopify_rescue/<date>/` (no merchant PII in git).

## Test plan (dev store)

Install → token exchange creates an expiring offline session → each ported action runs → each webhook topic delivered
(trigger via store actions) → billing: existing subscription recognised, new install shown plan picker → uninstall
deletes sessions → compliance webhooks return 200.
