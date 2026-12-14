# Year-one earnings simulation

Generated 2026-12-14T22:46:00+00:00 from 20,000 simulated worlds (`python -m initiatives.scout.earnings_sim`).
Dollars are Danny's cash in the first 12 months, after platform fees and partner shares.

| Initiative | P10 | Median | P90 | Mean | Chance of $0 | Chance of $100K+ |
|---|---|---|---|---|---|---|
| Atlassian Connect rescue | $21,053 | $114,986 | $367,725 | $163,625 | 1% | 55% |
| Shopify rescue | $8,498 | $30,866 | $87,483 | $42,789 | 0% | 7% |
| Both (no capital needed) | $52,640 | $158,308 | $418,491 | $206,413 | 0% | 72% |
| Sanctions/AML tips (5-year total; year one is $0) | $0 | $0 | $1,700,518 | $1,246,310 | 82% | 18% |
| Duty drawback leads (not Go yet) | $0 | $0 | $7,884 | $2,186 | 70% | 0% |
| Alt data for funds (not Go yet) | $0 | $0 | $14,235 | $3,241 | 80% | 0% |
| Both, if owners accept half as often | $15,177 | $65,404 | $231,704 | $103,266 | 0% | 34% |

Assumptions and measured inputs: initiatives/scout/data/earnings_sim.yaml.
