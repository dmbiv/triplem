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
