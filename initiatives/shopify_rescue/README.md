# Shopify rescue

Same play as initiatives/connect_rescue, in the Shopify App Store. Danny said Go on 2026-12-14 ("really good
find, keep it rolling").

Why now: public apps still on non-expiring offline tokens are delisted on 2027-01-01 and their Admin API calls
fail with 403 from 2027-04-01; script tags stop running on storefronts on 2027-03-01; Gadget.dev, which hosts many
small apps, goes offline on 2027-03-31. An owner who will not do the rewrite loses the app's merchants. Agents can
do these migrations cheaply, so a revenue share with nothing upfront beats the owner's alternative of zero.

## Pipeline

| Stage | Who | How |
|---|---|---|
| Baseline | GitHub Actions | `scout-miners` shopify-a/shopify-b crawled every listing once (Dec 14): name, developer, pricing, reviews, support emails, privacy-policy host. |
| Catch | GitHub Actions | `shopify-rescue` workflow (Jan 2, then Mondays) diffs the sitemap against the baseline; paid apps that vanish land in `data/removed.yaml`, ranked by reviews. |
| Offer | agents draft, Danny sends | Same send page as the Connect rescue. The email never claims why an app left; it offers a hand-over or co-migration if the January changes were the reason. |
| Deal | Danny or a parent signs | Shopify Partner Support moves a public app between Partner organizations on request (proof of sale). |
| Migrate | agents | Expiring offline tokens and token refresh; script tags to theme app extensions; Gadget backends to a plain Remix app on our hosting. |
| Run | agents | Support, fixes, billing watch. |

Terms: same defaults as the Connect rescue (25% of net for 24 months on hand-over; 25% of revenue for 36 months on
co-migration). Shopify charges a partner 0% on its first $1M lifetime revenue, then 15%.
