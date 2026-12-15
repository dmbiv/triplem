# Connect rescue

Take over, or migrate for a revenue share, paid Atlassian Marketplace apps whose owners stopped shipping before
Connect support ends (2027-01-31). Danny said Go on 2026-12-14.

Why it works: a Connect app has been unable to ship updates since 2026-03-31 and pays Atlassian 25% of its
revenue. A Forge version published as the latest version of the same listing keeps its customers and reviews,
and Forge partners keep 100% of revenue up to $1M lifetime. Atlassian moves an app between partners on a support
ticket with proof of the deal. Owners who will not migrate get paid for an app that is otherwise dying; we get
paying customers on day one.

## Pipeline (how it runs at scale)

| Stage | Who | How |
|---|---|---|
| 1. Find | GitHub Actions, LLM-free | `scout-miners` (weekly, or `only=atlassian`) refreshes `initiatives/scout/data/connect_rescue_targets.yaml`: paid, still Connect, no release since the freeze, vendor activity, prices. |
| 2. Enrich | GitHub Actions, LLM-free | `scout-miners only=rescue` runs `enrich.py`: vendor's public contact, recent reviews, Connect descriptor (modules and scopes). Output `data/targets.yaml`. |
| 3. Offer | agents draft, Danny sends | One short email per vendor from `outputs/connect_rescue/<date>/`. Walked-away vendors get the hand-over offer first; vendors still shipping other apps get the co-migration offer first. Danny sends the batch from his mail (one click each) until he approves a mailbox the system may send from. |
| 4. Replies | agents draft, Danny sends | Danny forwards or pastes replies; agents answer, then draft the term sheet (`python -m initiatives.connect_rescue.term_sheet --initiative connect_rescue --to <address> --option handover|comigration`, same for `shopify_rescue`) and agreement in `outputs/<initiative>/deals/<vendor>/`. |
| 5. Sign and transfer | Danny or a parent for the LLC | Sign; open Atlassian's partner-to-partner transfer ticket (steps in the deal's README). |
| 6. Migrate | agents | Port each Connect module to Forge (Forge Remote where the app keeps a backend), test on a dev site, deploy from GitHub Actions with the Forge token, publish the Forge version as the listing's latest version (manifest `app.connect.key`). |
| 7. Run | agents | Support inbox, fixes, Marketplace sales watch. Any app whose revenue does not cover its upkeep is retired. |

## Terms (settings.yaml; Danny approves before the first send)

- **Hand-over:** the owner transfers the listing, code and any customer-data export and answers questions for 30
  days; they receive 25% of the app's net Marketplace revenue for 24 months. Nothing upfront.
- **Co-migration:** the owner keeps the app; Waveletic ports it to Forge and keeps it running; Waveletic receives
  25% of the app's revenue for 36 months. Under Forge's 0% fee on a partner's first $1M, the owner keeps the
  same 75% they keep on Connect today.

## Rules

- Offers go only to the vendor's published business contact. No scraping of people, no follow-up more than
  once, no claims about the vendor's business beyond public Marketplace facts.
- Never misstate who Waveletic is. Danny signs as Waveletic LLC; a parent signs where an adult is required.
- Customer data moves only with a signed agreement and a data-processing addendum.
