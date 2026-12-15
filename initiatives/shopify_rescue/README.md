# Shopify rescue

Same play as initiatives/connect_rescue, in the Shopify App Store. Danny said Go on 2026-12-14 ("really good
find, keep it rolling").

Why now (Shopify developer changelog, checked 2026-12-15 by the daily changelog watch):
- **IP allowlist (most urgent):** public apps that call the Admin API without an enforced IP allowlist were delisted
  and blocked from new installs on 2026-11-20. On **2027-01-15** Shopify revokes their API access, uninstalls them
  from every merchant store and removes them permanently. Merchants have been warned since Dec 15. Turning the
  allowlist on relists an app automatically, and it takes minutes, so apps still delisted now are mostly abandoned.
- **Network access declarations:** apps that run code on the online store (app embeds, theme blocks, script tags,
  write_themes, web pixels) must declare `network_access`; deploys rejected since 2026-12-08, delisted and
  blocked from new installs on **2027-01-01** (existing installs keep working).
- **Expiring offline tokens** (shopify.dev changelog, Oct 27 update): public apps still on non-expiring offline
  tokens are delisted and blocked from new installs on **2027-01-01**, merchants see admin warnings from
  **2027-01-15**, and their Admin API calls return HTTP 403 from **2027-04-01**. The Jan 2 diff catches this wave:
  every paid app that vanishes on Jan 1 still has working installs and a three-month clock.
- **Script tags** stop running on storefronts on **2027-03-01**.
- **Gadget** (hosting for many small Shopify apps) announced its wind-down on 2026-11-09: no new apps, support until
  the end of 2026, platform off **2027-03-31**, no export path published yet. Measured 2026-12-15 (`scout-miners
  only=gadget`, `initiatives/scout/data/gadget_census.yaml`): 64 Gadget app hosts in the last three Common Crawl
  crawls, 9 matching listings, none with more than 3 reviews. Too small for its own batch; the Jan 2 diff catches
  any that vanish.
- Shopify has flagged "inactive app pauses" as the next change.
An owner who will not do the work loses the app's merchants. Agents can do these migrations cheaply, so a revenue
share with nothing upfront beats the owner's alternative of zero. The IP-allowlist wave sets the clock: an app's
merchants are gone on Jan 15, so its offer has to land before then.

## Pipeline

| Stage | Who | How |
|---|---|---|
| Baseline | GitHub Actions | `scout-miners` shopify-a/shopify-b crawled every listing once (Dec 14): name, developer, pricing, reviews, support emails, privacy-policy host. |
| At risk | GitHub Actions | `shopify-scripttags` scans storefront homepages from the Tranco top 1M. Shopify lists every installed app's script tags in each page's `asyncLoad`; apps still there stop working on storefronts on 2027-03-01. `data/scripttags_summary.yaml` ranks script domains by store count and matches them to listings. |
| Pointers | GitHub Actions | `shopify-rescue` with job=pointers (run once before Jan 1): each paid app's privacy-policy URL and App Store partner page, kept in `data/pointers.json.gz` because delisted listings disappear. Listing pages show no support email, and the repo stores none; an offer batch reads the published contact from the privacy page of the vendors it needs. |
| Activity | GitHub Actions | `scout-miners only=shopify-atrisk` re-reads the at-risk list for owner pointers and the newest review shown; `data/at_risk_activity.yaml`. Quiet vendors (no review since before 2026) with live script tags go first. |
| Catch | GitHub Actions | `shopify-rescue` workflow (Jan 2, then Mondays) diffs the sitemap against the baseline; paid apps that vanish land in `data/removed.yaml`, ranked by reviews. |
| Offer | agents draft, Danny sends | One batch in early January: paid apps delisted on Jan 1 plus paid apps still on script tags. Same send page as the Connect rescue. The email never claims why an app left or that it is broken; it offers a hand-over or co-migration for the Q1 changes. |
| Deal | Danny or a parent signs | Shopify Partner Support moves a public app between Partner organizations on request (proof of sale). |
| Migrate | agents | Expiring offline tokens and token refresh; script tags to theme app extensions; Gadget backends to a plain React Router app on Render (account and API key are part of Danny's one Your Move). |
| Run | agents | Support, fixes, billing watch. |

Terms: same defaults as the Connect rescue (25% of net for 24 months on hand-over; 25% of revenue for 36 months on
co-migration). Shopify charges a partner 0% on its first $1M lifetime revenue, then 15%.

Fee lever for the pitch: an owner whose Partner organization is past $1M lifetime pays Shopify 15%; the same app
under Waveletic's new organization pays 0% until our own first $1M, so a hand-over grows what both sides split.
Shopify counts affiliated accounts together, so this only holds for a real change of owner.
