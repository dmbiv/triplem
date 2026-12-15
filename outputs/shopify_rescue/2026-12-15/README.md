# Shopify rescue offers (prepared 2026-12-15)

How to send: open the send page, https://claude.ai/artifact/9sAJAesgTTLdvBPzMv2k8J (artifact slug
47ca06d1-034b-4f63-881d-3da0b1b694eb; republish `send.html` there when batch 1 lands), or open `send.html`. Each card has the recipient, subject and full text, an "Open in Gmail" button with the
draft filled in, a copy button, and a sent checkbox. Send from your own mail; nothing is sent automatically.

- Batch 1 (paid apps delisted since Nov 20; uninstalled from every store on 2027-01-15): pending. The first finder
  run flagged 742 apps, but its "not available" check matched hidden text on live pages, and the Dec 14 crawl had
  read only ~17,300 of ~27,900 app pages (sitemap files over 3 MB were cut off). Delisted pages carry an exact
  notice ("This app is not currently available on the Shopify App Store"); a full v2 crawl that records it is
  running (`shopify-crawl` workflow) and batch 1 is built from it.
- Batch 2 (17): listed paid apps from quiet vendors (no merchant review in about 18 months) whose script tags still
  load on stores we sampled. Shopify delists storefront apps without a network access declaration on 2027-01-01 and
  stops running script tags on 2027-03-01.
- Batch 3 (22): listed paid apps with 20+ reviews whose listing shows no merchant review and no developer reply since
  mid-2025; apps still on non-expiring offline tokens are delisted on 2027-01-01 and lose API access on 2027-04-01.

Contacts are each vendor's own published address from its privacy policy. Terms are the Connect rescue terms
(hand-over: 25% of net revenue to the seller for 24 months; co-migration: 25% of gross to Waveletic for 36 months).
Before any transfer you need a Shopify Partner account under Waveletic LLC (adult account holder).
Replies come to your inbox: paste each one to Claude and a reply plus a one-page term sheet come back drafted.
