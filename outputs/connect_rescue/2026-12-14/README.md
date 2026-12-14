# Connect rescue offers, 2026-12-14

- Send page (one click per email): https://claude.ai/artifact/1hv7696H5eXB9CorM8juHP
- `offers.md`: every email, for the record. `offers.json`: data behind the page.
- Danny sends from his own Gmail. Batch 1 (16 owners who shipped nothing since the March 2026 freeze) first,
  then batch 2 (18 owners still shipping other apps). Skipped: SmartBear, miniOrange, Deviniti.
- Terms: initiatives/connect_rescue/settings.yaml. Change them there and rerun
  `python -m initiatives.connect_rescue.offers --date <date>` and `python -m initiatives.connect_rescue.send_page --date <date>`.
- Replies: Danny pastes them to Claude. Agents draft the answer and a term sheet from `templates/term-sheet.md`.
- One follow-up after 7 days to anyone who has not replied (`templates/follow-up.md`), then stop.
