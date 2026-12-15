from initiatives.shopify_rescue.contacts import parse_pointers

HTML = """
<h2 class="tw-text-heading-xl tw-mb-xl">     Support   </h2>   <div class="tw-flex">
<p class="tw-text-body-sm">       App support provided by Bytequest Softwares - 011BQ.     </p></div>
<a class="x" href="https://apps.shopify.com/partners/bytequest-softwares">Bytequest</a>
<a class="tw-group/link-component " href="https://www.011bq.com/privacy-policy/">             Privacy policy </a>
<a class="footer" href="https://www.shopify.com/legal/privacy">     Privacy policy </a>
"""


def test_parse_pointers_keeps_developer_privacy_page_and_partner_page():
    p = parse_pointers(HTML)
    assert p["privacy_url"] == "https://www.011bq.com/privacy-policy/"
    assert p["partner_url"] == "https://apps.shopify.com/partners/bytequest-softwares"
    assert p["support_by"] == "Bytequest Softwares - 011BQ"
    assert p["website"] is None


def test_parse_pointers_ignores_shopify_footer_link():
    p = parse_pointers('<a href="https://www.shopify.com/legal/privacy">Privacy policy</a>')
    assert p["privacy_url"] is None


def test_latest_review_ignores_launch_date_and_takes_newest():
    from initiatives.shopify_rescue.contacts import latest_review
    html = ("<dt>Launched</dt><dd>Launched March 3, 2021</dd> <h2>Reviews (12)</h2> "
            "<div>June 2, 2025</div><div>November 30, 2024</div><div>March 3, 2021</div>")
    assert latest_review(html) == "2025-06-02"
    assert latest_review("<p>no reviews here</p>") is None


def test_delisted_handle_pattern_keeps_app_pages_only():
    from initiatives.shopify_rescue.delisted import HANDLE, NOT_APPS
    assert HANDLE.match("https://apps.shopify.com/rp-local-delivery").group(1) == "rp-local-delivery"
    assert HANDLE.match("https://apps.shopify.com/judgeme?locale=en").group(1) == "judgeme"
    assert HANDLE.match("https://apps.shopify.com/judgeme/reviews") is None
    assert "partners" in NOT_APPS


def test_offer_contacts_prefer_the_vendor_domain_and_decode_cloudflare():
    from initiatives.shopify_rescue.offers import cf_decode, emails_in
    enc = "0a" + "".join(f"{ord(c) ^ 0x0a:02x}" for c in "help@zooomyapps.com")
    assert cf_decode(enc) == "help@zooomyapps.com"
    html = (f'mail privacy@zooomyapps.com or dpo@gdpr-agency.eu <a data-cfemail="{enc}"></a> logo@2x.png '
            'support@shopify.com')
    got = emails_in(html, "zooomyapps.com")
    assert got[0] == "help@zooomyapps.com" and "dpo@gdpr-agency.eu" in got
    assert "logo@2x.png" not in got and "support@shopify.com" not in got


def test_offer_body_states_rules_without_claiming_why_the_app_left():
    from initiatives.shopify_rescue.offers import body_for
    terms = {"handover": {"seller_share_of_net": 0.25, "months": 24},
             "comigration": {"waveletic_share_of_gross": 0.25, "months": 36}}
    body = body_for([{"name": "Redirect ‑ Fix 404 links"}], terms)
    assert body.startswith("Hi,\n\nRedirect isn't listed on the Shopify App Store right now")
    assert "January 15" in body and "25% of its net revenue for 24 months" in body
    assert "because" not in body.lower()


def test_delisted_partial_save_resumes(tmp_path, monkeypatch):
    from initiatives.shopify_rescue import delisted as d
    monkeypatch.setattr(d, "OUT", tmp_path / "delisted.yaml")
    rows = [{"handle": "a", "pricing": "$9/month", "reviews": 4}, {"handle": "b", "pricing": "Free"}]
    out = d.save(rows, {"a": 1, "b": 1, "c": 1}, {}, ["a", "b", "c"], partial=True)
    assert out["partial"] and out["paid_with_reviews"] == 1
    assert {r["handle"] for r in d.previous_rows()} == {"a", "b"}
    d.save(rows, {"a": 1, "b": 1}, {}, ["a", "b"], partial=False)
    assert d.previous_rows() == []


def test_gadget_hosts_and_matches(monkeypatch):
    from initiatives.scout.miners import gadget_census as g
    assert g.HOST.match("https://customer-cards.gadget.app/privacy.html").group(1) == "customer-cards"
    assert g.slug_env("myapp--development") == ("myapp", "development")
    assert g.slug_env("myapp") == ("myapp", "production")
    monkeypatch.setattr(g, "load_apps", lambda: [
        {"handle": "customercards-membership-co", "name": "CC", "pricing": "$9/month", "reviews": 2},
        {"handle": "easy-canonical-pro", "name": "ECP", "pricing": "$5/month", "reviews": 7},
        {"handle": "unrelated", "name": "U", "pricing": "Free", "reviews": 1}])
    monkeypatch.setattr(g, "POINTERS", g.Path("/nonexistent"))
    m = g.listing_matches({"easycanonicalpro": {"envs": {"production"}}})
    assert [r["handle"] for r in m] == ["easy-canonical-pro"] and m[0]["match"] == "name"


def test_review_activity_splits_reviews_and_replies():
    from initiatives.shopify_rescue.contacts import review_activity
    html = ("<p>Launched March 3, 2021</p><div>Great app</div><span>May 2, 2024</span>"
            "<div>Acme Apps replied May 9, 2024</div><span>January 5, 2023</span>")
    assert review_activity(html) == {"latest_review": "2024-05-02", "latest_reply": "2024-05-09"}
    assert review_activity("<p>No reviews yet</p>") == {"latest_review": None, "latest_reply": None}


def test_quiet_vendor_targets(tmp_path, monkeypatch):
    import gzip as gz
    import json as js

    from initiatives.shopify_rescue import offers as o
    rows = [
        {"handle": "a", "status": 200, "reviews": 120, "developer": "Quiet Co", "name": "Alpha: bundles",
         "privacy_url": "https://quiet.co/privacy", "activity_checked": "2026-12-15", "latest_review": "2024-11-02",
         "latest_reply": None},
        {"handle": "a2", "status": 200, "reviews": 40, "developer": "Quiet Co", "name": "Alpha two",
         "privacy_url": "https://quiet.co/privacy", "activity_checked": "2026-12-15", "latest_review": "2024-01-02"},
        {"handle": "b", "status": 200, "reviews": 300, "developer": "Busy Co", "name": "Beta",
         "privacy_url": "https://busy.co/privacy", "activity_checked": "2026-12-15", "latest_review": "2024-03-01",
         "latest_reply": "2026-11-30"},
        {"handle": "c", "status": 200, "reviews": 15, "developer": "Small Co", "name": "Gamma",
         "privacy_url": "https://small.co/privacy", "activity_checked": "2026-12-15", "latest_review": "2023-03-01"},
        {"handle": "d", "status": 200, "reviews": 90, "developer": "Unread Co", "name": "Delta",
         "privacy_url": "https://unread.co/privacy", "activity_checked": "2026-12-15", "latest_review": None}]
    (tmp_path / "pointers.json.gz").write_bytes(gz.compress(js.dumps({"rows": rows}).encode()))
    monkeypatch.setattr(o, "DATA", tmp_path)
    t = o.quiet_vendor_targets()
    assert [r["handle"] for r in t] == ["a"]
    body = o.body_quiet(t[0], {"handover": {"seller_share_of_net": 0.25, "months": 24},
                               "comigration": {"waveletic_share_of_gross": 0.25, "months": 36}})
    assert "Alpha has 120 merchant reviews" in body and "If Alpha still needs" in body
    assert "broken" not in body.lower()


def test_term_sheet_renders_both_options():
    from initiatives.connect_rescue.term_sheet import render
    offer = {"vendor": "Acme Apps", "apps": [{"name": "Acme Bundles: upsell"}]}
    hand = render("shopify_rescue", offer, "handover", "Acme Apps Ltd", "2026-12-20")
    assert "25% of the app's net revenue" in hand and "24 months" in hand and "Acme Bundles" in hand
    co = render("connect_rescue", offer, "comigration", "Acme Apps Ltd", "2026-12-20")
    assert "36 months" in co and "Forge" in co and "not binding" in co


def test_commoncrawl_pages_are_cached_and_resumed(tmp_path, monkeypatch):
    import json as js

    from initiatives.shopify_rescue import delisted as d
    monkeypatch.setattr(d, "CC_CACHE", tmp_path / "cc.json.gz")
    monkeypatch.setattr(d, "PAGE_CACHE", tmp_path / "pages.json.gz")
    monkeypatch.setattr(d.time, "sleep", lambda s: None)
    d.RECORDS.clear()
    calls = []

    def fake_get(url, tries=6):
        calls.append(url)
        if url.endswith("collinfo.json"):
            return 200, js.dumps([{"id": "CC-MAIN-2026-44", "cdx-api": "https://idx/CC-MAIN-2026-44-index"}])
        if "showNumPages" in url:
            return 200, js.dumps({"pages": 2})
        if "page=0" in url:
            return 200, js.dumps({"url": "https://apps.shopify.com/alpha", "timestamp": "20261020120000",
                                  "status": "200", "filename": "f", "offset": "1", "length": "2"})
        return 503, ""  # page 1 throttled: the pull is incomplete, page 0 stays cached

    monkeypatch.setattr(d, "cc_get", fake_get)
    got, info = d.commoncrawl_handles("20261001", "20261119")
    assert got == {"alpha"} and info["complete"] is False and not d.CC_CACHE.exists()
    calls.clear()
    d.RECORDS.clear()
    got, info = d.commoncrawl_handles("20261001", "20261119")
    assert got == {"alpha"} and not any("page=0" in u for u in calls)   # page 0 came from the cache


def test_diff_records_only_pages_that_are_gone(tmp_path, monkeypatch):
    import yaml as y

    from initiatives.shopify_rescue import diff as df

    class RP:
        def can_fetch(self, ua, url):
            return True

    base = {h: {"handle": h, "name": h.upper(), "pricing": "$9/month", "reviews": n}
            for h, n in (("alpha", 10), ("beta", 50), ("gamma", 30))}
    monkeypatch.setattr(df, "load_baseline", lambda: base)
    monkeypatch.setattr(df, "OUT", tmp_path / "removed.yaml")
    monkeypatch.setattr(df, "EXTRA", tmp_path / "extra.json.gz")
    monkeypatch.setattr(df.sa, "robots", lambda: (RP(), [], ""))
    monkeypatch.setattr(df.sa, "SITEMAP_PROBLEMS", [])
    monkeypatch.setattr(df.sa, "fetch", lambda url, **k: (404, "") if url.endswith("/beta") else (200, "<html>"))
    monkeypatch.setattr(df.time, "sleep", lambda s: None)
    # alpha is listed; two filler handles keep the sitemap from looking truncated (80% guard)
    monkeypatch.setattr(df.sa, "sitemap_urls",
                        lambda maps, rp: [f"{df.sa.BASE}/alpha", f"{df.sa.BASE}/x1", f"{df.sa.BASE}/x2"])
    assert df.main(["--add-new", "0"]) == 0
    removed = y.safe_load((tmp_path / "removed.yaml").read_text())["removed"]
    assert [r["handle"] for r in removed] == ["beta"]   # gamma is live, so it is a sitemap miss, not a removal


def test_parse_app_delisted_notice_is_exact():
    from initiatives.scout.miners.shopify_apps import parse_app
    live = ('<a href="https://acme.io/privacy">Privacy policy</a><script>{"update":"This reply is no longer '
            'available."}</script><button>Install</button>')
    gone = live + "<p>This app is not currently available on the Shopify App Store. If you have it installed</p>"
    a = parse_app("https://apps.shopify.com/acme", live)
    assert a["delisted_notice"] is False and a["privacy_url"] == "https://acme.io/privacy"
    assert parse_app("https://apps.shopify.com/acme", gone)["delisted_notice"] is True


def test_batch1_uses_the_exact_notice(tmp_path, monkeypatch):
    from initiatives.shopify_rescue import offers as o
    from initiatives.shopify_rescue import scripttags as st
    rows = [{"handle": "gone-app", "name": "Gone App", "developer": "Small Co", "pricing": "$9/month", "reviews": 40,
             "privacy_url": "https://small.co/privacy", "delisted_notice": True},
            {"handle": "live-app", "name": "Live App", "developer": "Busy Co", "pricing": "$9/month", "reviews": 900,
             "privacy_url": "https://busy.co/privacy", "delisted_notice": False}]
    monkeypatch.setattr(st, "load_apps", lambda: rows)
    monkeypatch.setattr(o, "DATA", tmp_path)   # no delisted.yaml, no script-tag summary
    assert [r["handle"] for r in o.targets()] == ["gone-app"]
