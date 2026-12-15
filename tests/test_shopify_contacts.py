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
