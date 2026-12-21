"""Build the one-click send page for a batch of offers (outputs/<initiative>/<date>/send.html).

  python -m initiatives.connect_rescue.send_page --date 2026-12-14
  python -m initiatives.connect_rescue.send_page --date 2026-12-15 --initiative shopify_rescue
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LABELS = {  # initiative -> (page title, [(batch heading, offer listed first in that batch's emails), ...])
    "connect_rescue": ("Connect rescue offers", [("Batch 1: owners who walked away", "hand-over"),
                                                 ("Batch 2: owners still shipping", "co-migration")]),
    "shopify_rescue": ("Shopify rescue offers", [
        ("Batch 1: apps that left the App Store (uninstalled Jan 15)", "hand-over"),
        ("Batch 2: quiet vendors with live script tags (delisted Jan 1, broken Mar 1)", "hand-over"),
        ("Batch 3: quiet vendors of apps with 20+ reviews (token delisting Jan 1)", "hand-over")]),
}

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<meta name="claude:search" content="A send list of prepared business emails in batches. Each card shows the recipient, subject and full text, with a button that opens a pre-filled Gmail draft, a copy button and a sent checkbox that counts progress. White page with emerald and pink blocks; also called an outreach checklist or mail-merge sheet.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400;600;800&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fff,#04140d);--ink:light-dark(#0b0b0b,#eef6f1);--em:#00a86b;--pk:light-dark(#ffd6e0,#4a2430);--mute:light-dark(#5b5b5b,#9db3a8);--line:light-dark(#e6e6e6,#163226);--card:light-dark(#fff,#071d13)}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "Schibsted Grotesk",system-ui,sans-serif;overflow-x:clip}
h1,h2{font-weight:800;line-height:1.05;margin:0}
a{color:inherit}
button,.btn{font:600 15px/1 "Schibsted Grotesk",system-ui,sans-serif;min-height:44px;padding:0 16px;border-radius:10px;border:2px solid var(--ink);background:transparent;color:var(--ink);cursor:pointer;display:inline-flex;align-items:center;text-decoration:none}
button:focus-visible,.btn:focus-visible,input:focus-visible{outline:3px solid var(--em);outline-offset:2px}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
</style>
</head>
<body>
<style>
.top{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);border-bottom:2px solid var(--ink)}
.top>div{padding:28px clamp(16px,4vw,40px)}
.hero{background:var(--em);color:#04140d}
.hero h1{font-size:clamp(32px,5vw,48px)}
.hero p{margin:10px 0 0;max-width:60ch}
.count{font-size:clamp(40px,7vw,64px);font-weight:800;line-height:1}
.terms{background:var(--pk)}
.terms h2{font-size:20px;margin-bottom:8px}
.terms ul{margin:0;padding-left:18px}
@media(max-width:760px){.top{grid-template-columns:1fr}}
</style>
<section class="top">
  <div class="hero">
    <h1>Connect rescue offers</h1>
    <p>One short email per app owner. Open each in Gmail, read it, press send, tick it off. Batch 1 first: owners who stopped shipping entirely.</p>
    <p class="count"><span id="sent">0</span> / <span id="total">0</span> sent</p>
  </div>
  <div class="terms">
    <h2>Terms in every email</h2>
    <ul>
      <li><b>Hand-over:</b> owner gets 25% of the app's net Marketplace revenue for 24 months, nothing upfront.</li>
      <li><b>Co-migration:</b> owner keeps the app; Waveletic ports it to Forge for 25% of its revenue for 36 months.</li>
    </ul>
    <p>Want different numbers? Tell Claude before sending; the emails are regenerated in a minute.</p>
  </div>
</section>
<style>
main{max-width:1240px;margin:0 auto;padding:24px clamp(16px,4vw,40px) 48px}
.batch{margin:28px 0 12px;display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}
.batch h2{font-size:clamp(24px,3vw,32px)}
.batch span{color:var(--mute)}
.card{border:2px solid var(--line);border-radius:14px;padding:16px;margin:12px 0;background:var(--card)}
.card.done{opacity:.55}
.head{display:flex;gap:12px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.who{font-weight:800;font-size:18px}
.meta{color:var(--mute);font-size:14px}
.to{font-size:15px;overflow-wrap:anywhere}
.acts{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;align-items:center}
.gm{background:var(--em);border-color:var(--em);color:#04140d}
label.chk{display:inline-flex;gap:8px;align-items:center;min-height:44px;font-weight:600}
label.chk input{width:22px;height:22px;accent-color:var(--em)}
details{margin-top:10px}
summary{cursor:pointer;font-weight:600;min-height:32px}
pre{white-space:pre-wrap;font:15px/1.5 "Schibsted Grotesk",system-ui,sans-serif;background:light-dark(#f6f7f6,#0b2a1c);padding:12px;border-radius:10px;margin:8px 0 0}
.note{color:var(--mute);font-size:14px;margin-top:32px}
</style>
<main id="list"></main>
<script>
{
const DATA = __DATA__;
const KEY = "connect-rescue-sent-" + DATA.date;
let sent = {};
try { sent = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { sent = {}; }
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
const gmail = o => "https://mail.google.com/mail/?view=cm&fs=1&to=" + encodeURIComponent(o.to) +
  "&su=" + encodeURIComponent(o.subject) + "&body=" + encodeURIComponent(o.body);
const card = (o, i) => `
  <article class="card${sent[o.to] ? " done" : ""}" id="c${i}">
    <div class="head">
      <div><div class="who">${esc(o.vendor)}</div>
      <div class="meta">${o.apps.map(a => esc(a.name) + " · " + (a.note ? esc(a.note) : a.installs + " installs")).join("<br>")}</div></div>
      <label class="chk"><input type="checkbox" data-to="${esc(o.to)}" ${sent[o.to] ? "checked" : ""}> Sent</label>
    </div>
    <p class="to">To <b>${esc(o.to)}</b><br>Subject: ${esc(o.subject)}</p>
    <div class="acts">
      <a class="btn gm" href="${esc(gmail(o))}" target="_blank" rel="noopener">Open in Gmail</a>
      <button type="button" data-copy="${i}">Copy text</button>
      <span class="meta" id="m${i}"></span>
    </div>
    <details><summary>Read the email</summary><pre>${esc(o.body)}</pre></details>
  </article>`;
const offers = DATA.offers;
const BATCHES = __BATCHES__;
document.getElementById("list").innerHTML = BATCHES.map(b => {
    const os = offers.filter(o => o.batch === b.n);
    return os.length ? `<div class="batch"><h2>${esc(b.label)}</h2><span>${os.length} emails, ${esc(b.lead)} offer first</span></div>` +
      os.map(o => card(o, offers.indexOf(o))).join("") : "";
  }).join("") +
  `<p class="note">Replies come to your inbox. Paste each one to Claude; the answer and a one-page term sheet come back drafted. If a Gmail button opens the wrong account, use Copy text and paste into any mail app.</p>`;
const total = document.getElementById("total"), count = document.getElementById("sent");
const tally = () => { count.textContent = offers.filter(o => sent[o.to]).length; total.textContent = offers.length; };
tally();
document.getElementById("list").addEventListener("change", e => {
  const t = e.target; if (!t.dataset.to) return;
  sent[t.dataset.to] = t.checked; t.closest(".card").classList.toggle("done", t.checked);
  try { localStorage.setItem(KEY, JSON.stringify(sent)); } catch (err) {}
  tally();
});
document.getElementById("list").addEventListener("click", async e => {
  const i = e.target.dataset && e.target.dataset.copy; if (i === undefined) return;
  const o = offers[+i], m = document.getElementById("m" + i);
  try { await navigator.clipboard.writeText("To: " + o.to + "\nSubject: " + o.subject + "\n\n" + o.body); m.textContent = "Copied"; }
  catch (err) { m.textContent = "Copy blocked here: open the email above and select the text"; }
});
}
</script>
</body>
</html>
"""


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--date", required=True)
    p.add_argument("--initiative", default="connect_rescue", choices=sorted(LABELS))
    p.add_argument("--all", action="store_true", help="one page with every dated batch of this initiative")
    a = p.parse_args(argv)
    out = ROOT / "outputs" / a.initiative / a.date
    data = json.loads((out / "offers.json").read_text(encoding="utf-8"))
    if a.all:  # earlier batches first; keep the first date so the page's saved Sent ticks still apply
        files = sorted((ROOT / "outputs" / a.initiative).glob("20*/offers.json"))
        seen: set[str] = set()
        merged = []
        for f in files:
            for o in json.loads(f.read_text(encoding="utf-8")).get("offers", []):
                if o.get("to", "").lower() not in seen:
                    seen.add(o.get("to", "").lower())
                    merged.append(o)
        merged.sort(key=lambda o: o.get("batch", 9))
        data = {**data, "date": files[0].parent.name, "offers": merged}
    # An offer marked "withdrawn" (reason text) stays in offers.json for the record but leaves the page.
    data = {**data, "offers": [o for o in data.get("offers", []) if not o.get("withdrawn")]}
    blob = json.dumps(data).replace("</", "<\\/")
    title, batches = LABELS[a.initiative]
    spec = json.dumps([{"n": i, "label": lab, "lead": lead} for i, (lab, lead) in enumerate(batches, 1)])
    page = PAGE.replace("__TITLE__", title).replace("__BATCHES__", spec.replace("</", "<\\/"))
    (out / "send.html").write_text(page.replace("__DATA__", blob), encoding="utf-8")
    print(out / "send.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
