# Playbook: non-expiring → expiring offline access tokens

Deadline: public apps on non-expiring offline tokens are delisted and blocked from new installs on 2027-01-01 [CL1].
Merchant admin warnings from 2027-01-15 and Admin API HTTP 403 from 2027-04-01: UNVERIFIED in this session (dates
come from initiatives/shopify_rescue/README.md; the changelog text read here was truncated before them).

## Sources (read 2026-12-21)

shopify.dev, docs.gadget.dev and render.com are blocked by this session's network proxy, so facts come from
Shopify's own published packages and repos, read in full. Re-check against shopify.dev before the first real run.

| Tag | Source |
|---|---|
| CL1 | https://shopify.dev/changelog/migrate-to-expiring-offline-access-tokens-before-january-2027 (2026-10-27; RSS summary cached in `initiatives/scout/data/changelog_watch.yaml`) |
| CL2 | https://shopify.dev/changelog/more-resilient-token-exchanges-when-migrating-tokens-without-a-user-session (2026-09-29; same cache) |
| API | https://registry.npmjs.org/@shopify/shopify-api/-/shopify-api-15.1.5.tgz (`lib/auth/oauth/*.ts`, `lib/session/*.ts`) |
| ARR | https://registry.npmjs.org/@shopify/shopify-app-react-router/-/shopify-app-react-router-4.0.7.tgz (`src/server/...`) |
| REMIX | https://registry.npmjs.org/@shopify/shopify-app-remix/-/shopify-app-remix-6.0.9.tgz (`dist/ts/server/future/flags.d.ts`) |
| PRISMA | https://registry.npmjs.org/@shopify/shopify-app-session-storage-prisma/-/shopify-app-session-storage-prisma-11.0.7.tgz |
| TPL | https://raw.githubusercontent.com/Shopify/shopify-app-template-react-router/main/ (`prisma/schema.prisma`, `app/shopify.server.ts`) |
| RB | https://rubygems.org/downloads/shopify_app-23.0.6.gem (`docs/shopify_app/sessions.md`) and https://rubygems.org/downloads/shopify_api-16.4.2.gem (`lib/shopify_api/auth/*.rb`) |

## 1. Is the app affected?

Affected = any stored offline token without an expiry or refresh token.
- React Router / Remix + Prisma: `SELECT id, shop FROM "Session" WHERE "isOnline" = false AND "refreshToken" IS NULL;`
  (columns `isOnline`, `expires`, `refreshToken`, `refreshTokenExpires` [TPL prisma/schema.prisma]). Rows > 0 = affected.
  If the schema has no `refreshToken` column at all, every install is affected.
- Ruby shopify_app: `Shop.where(expires_at: nil, refresh_token: nil, refresh_token_expires_at: nil).count` [RB sessions.md].
- Any stack: grep the code for `expiringOfflineAccessTokens`, `expiring_offline_access_tokens`, or `expiring` in the
  token request body. None present = new installs still get non-expiring tokens.

## 2. The HTTP flows (all POST `https://{shop}/admin/oauth/access_token`, JSON body)

Endpoint, method and headers `Content-Type`/`Accept: application/json` [API refresh-token.ts, migrate-to-expiring-token.ts].

Migrate an existing non-expiring token (no user session needed) [API migrate-to-expiring-token.ts; RB token_exchange.rb:99]:
```json
{"client_id": "<api key>", "client_secret": "<api secret>",
 "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
 "subject_token": "<old non-expiring offline token>",
 "subject_token_type": "urn:shopify:params:oauth:token-type:offline-access-token",
 "requested_token_type": "urn:shopify:params:oauth:token-type:offline-access-token",
 "expiring": "1"}
```
Token exchange from a session token (embedded app load) [API token-exchange.ts:13-48]:
`grant_type` as above, `subject_token` = session token (id_token), `subject_token_type` =
`urn:ietf:params:oauth:token-type:id_token`, `requested_token_type` = the offline URN above, `expiring` = `"1"`.

Authorization code grant callback: body `client_id`, `client_secret`, `code`, `expiring: "1"|"0"` [API oauth.ts:196-201];
library option is `callback({expiring, ...})` [API oauth.ts:130-133].

Refresh [API refresh-token.ts]:
```json
{"client_id": "<api key>", "client_secret": "<api secret>",
 "refresh_token": "<stored refresh token>", "grant_type": "refresh_token"}
```
Response fields used by the library: `access_token`, `scope`, `expires_in`, `refresh_token`,
`refresh_token_expires_in` (seconds; library stores `expires = now + expires_in` and
`refreshTokenExpires = now + refresh_token_expires_in`) [API types.ts:55-83, create-session.ts:30-57].
Token lifetimes: UNVERIFIED. Whether the old refresh token is invalidated on use: UNVERIFIED; always persist the
new `refresh_token` from every refresh response (the React Router package stores the whole new session) [ARR
helpers/ensure-offline-token-is-not-expired.ts].

Lost migration response: retrying the exchange with the original non-expiring token recovers it for up to seven days [CL2].
Backend recovery without the merchant: client credentials grant, signed with the app's private key [CL1];
library sends `grant_type: "client_credentials"`, `client_assertion_type:
"urn:ietf:params:oauth:client-assertion-type:jwt-bearer"`, `client_assertion` [API client-credentials.ts:12-40].
Key setup and assertion format: UNVERIFIED.

Migration is one-time and irreversible per shop; the shop must have the app installed and a valid token [RB sessions.md].

## 3. Changes by stack

### A. Shopify React Router template (`@shopify/shopify-app-react-router`) or Remix (`@shopify/shopify-app-remix`)

1. Upgrade the package. Flag `future.expiringOfflineAccessTokens` exists in react-router 4.0.7 [ARR future/flags.ts:19]
   and remix 6.0.9 [REMIX flags.d.ts:24].
2. `app/shopify.server.ts`: inside `shopifyApp({...})` set `future: { expiringOfflineAccessTokens: true }`
   (current template already does) [TPL app/shopify.server.ts:19-20].
3. Prisma: add to `model Session`: `refreshToken String?` and `refreshTokenExpires DateTime?` [TPL schema.prisma];
   `npx prisma migrate dev --name expiring_tokens`, commit the migration. PrismaSessionStorage reads/writes both
   fields [PRISMA dist: `refreshToken`, `refreshTokenExpires`]. Other session storage adapters: check they persist
   both fields before shipping.
4. What the flag does: token exchange sends `expiring` [ARR strategies/token-exchange.ts:50-54]; before use, an offline
   session expiring within 5 minutes is refreshed and re-stored, only when `session.refreshToken` is set and
   distribution is not `ShopifyAdmin` [ARR ensure-offline-token-is-not-expired.ts].
5. The flag does NOT migrate existing installs. A non-expiring session has no `expires`, so `isExpired()` is false
   [API session.ts:235-240] and `isActive` stays true, so no new exchange happens [ARR token-exchange.ts]. Write a
   one-off script (step 6).
6. `scripts/migrate-expiring.ts` (run once, then on a schedule until zero rows):
   - Build a `shopifyApi({...})` client from `@shopify/shopify-api` with the app's `apiKey`/`apiSecretKey`.
   - For each row from section 1: `const {session} = await api.auth.migrateToExpiringToken({shop,
     nonExpiringOfflineAccessToken: row.accessToken})` [API auth/index.ts:34]; `await sessionStorage.storeSession(session)`.
   - On error log shop + status, continue. Rate-limit to a few shops/second.
7. Background jobs and webhook handlers that load offline sessions outside `authenticate.admin` must refresh too: call
   `api.auth.refreshToken({shop, refreshToken})` [API refresh-token.ts] when `session.isExpired(300000)` and store
   the result. Check `authenticate.webhook` / `unauthenticated.admin` paths: whether they refresh: UNVERIFIED.

### B. Plain Node/Express on `@shopify/shopify-api`

1. OAuth callback: `shopify.auth.callback({rawRequest, rawResponse, expiring: true})` [API oauth.ts:130-133].
   Token exchange (embedded): `shopify.auth.tokenExchange({sessionToken, shop, requestedTokenType:
   RequestedTokenType.OfflineAccessToken, expiring: true})` [API token-exchange.ts:25-48].
2. Session store: add `expires`, `refreshToken`, `refreshTokenExpires` [API session/types.ts:28-40].
3. Wrap every Admin API client creation: if `session.isExpired(300000)` → `shopify.auth.refreshToken({shop,
   refreshToken: session.refreshToken})` → store → use new session. Serialize refreshes per shop (DB row lock or
   a per-shop mutex) so two workers do not race.
4. Migrate existing rows with `shopify.auth.migrateToExpiringToken` as in A.6.
5. No library: implement the three POST bodies in section 2 by hand.

### C. Ruby `shopify_app` (23.x) / `shopify_api` (16.x) [RB sessions.md]

1. `rails generate shopify_app:shop_model --skip` (adds `expires_at`, `refresh_token`, `refresh_token_expires_at`) or
   add those three columns to `shops` by hand; `rails db:migrate`.
2. `config/initializers/shopify_app.rb`: `config.check_session_expiry_date = true`; in `ShopifyAPI::Context.setup(...)`
   add `expiring_offline_access_tokens: true`.
3. `with_shopify_session` auto-refreshes expired shop tokens (pass `auto_refresh: false` to disable); manual:
   `shop.refresh_token_if_expired!`, rescue `ShopifyApp::RefreshTokenExpiredError` → merchant must re-auth.
   Refresh uses row-level locking.
4. Existing shops: background job calling `ShopifyAPI::Auth::TokenExchange.migrate_to_expiring_token(shop:
   shop.shopify_domain, non_expiring_offline_token: shop.shopify_token)` then `Shop.store(new_session)`; rescue
   `ShopifyAPI::Errors::HttpResponseError` per shop.
5. Low-level refresh: `ShopifyAPI::Auth::RefreshToken.refresh_access_token(shop:, refresh_token:)` [RB refresh_token.rb:18].

## 4. Storing refresh tokens

- Same table as the access token; encrypt `accessToken` and `refreshToken` at rest (app-level key in env, not in DB).
- Never log either token (the library sets `logRequestBody: false` on these calls [API refresh-token.ts]).
- Keep the old non-expiring token for 7 days after migration only to retry a lost migration response [CL2], then delete.
- Alert when `refreshTokenExpires` is near and the shop has not been touched: a lapsed refresh token means the
  merchant must reopen the app (or use client credentials, CL1).

## 5. Test plan (development store, Partner org dev store; no real merchants)

1. Install the current production build on the dev store; confirm its row has `refreshToken` NULL (section 1 query).
2. Deploy the new build to staging with the same client ID and DB copy.
3. Run the migration script for the dev store only. Expect: row now has `expires`, `refreshToken`, `refreshTokenExpires`.
4. Admin API smoke call (e.g. `{ shop { name } }`) with the new token → 200.
5. Force expiry: set `expires` to now - 1 min in DB; trigger an admin page load and one background job. Expect one
   refresh, new `refreshToken` stored, call succeeds. Run two jobs at once: exactly one refresh.
6. Fresh install on a second dev store: row born with `refreshToken` set.
7. Uninstall → `app/uninstalled` webhook deletes rows; reinstall works.
8. Set `refreshToken` to garbage: confirm the app logs, does not loop, and the merchant re-auth path works.
9. Production: migrate 1 shop, wait one full `expires_in` cycle, then batch the rest; re-run section 1 query until 0.

## 6. Rollback

- Per-shop token migration is irreversible [RB sessions.md]. Rollback is code only.
- Never roll back to a build without refresh logic once any shop is migrated: its token expires and calls fail.
- Rollback = redeploy previous release that still has the flag + refresh helper; stop the migration script.
- Lost/failed migration response: retry the exchange with the original token within 7 days [CL2]; after that the
  merchant must open the app (token exchange) or use client credentials [CL1].
- Keep a DB snapshot taken immediately before the batch migration.
