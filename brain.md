# brain.md — GST Return Preparation Engine

## Requirements
GSTR-1 (outward supplies, due 11th) + GSTR-3B (due 20th) summary builder: sales/purchase lines (taxable value, CGST/SGST/IGST rates 0/5/12/18/28, place of supply, reverse-charge flag) -> output tax, ITC available, net payable, late fee (Sec 47) and interest (Sec 50, 18% p.a.). Export summary JSON/CSV.

## Architecture
- `app.py` — stdlib-only HTTP server (calc/save/list/open/export/delete/status) + security headers.
- `<engine>.py` — pure rule engine: `parse_inputs(payload)` + `build(inp)` + `export_text(result, fmt)`. No I/O, no network.
- `index.html` — fully standalone: the same rules re-implemented in client JS, localStorage persistence, CSV/JSON export, no CDN.
- `storage.py` — local JSON store (`data/items.json`, capped at 100).
- `test_sim.py` — engine rule tests. `test_live.py` — real HTTP server tests.

## Current state
Built 13 Nov 2026 (Wave 1, Batch A). Sim + live tests green (see README/test output). Private GitHub repo + Cloudflare Pages deploy — see final build report for URLs.

## Important decisions
- Stdlib only, ₹0, no PHP, no R2, no external deps.
- Rules cited in-app (section numbers); uncertain rules labelled, never invented.
- Design generations: see README "Design generations" (Main Researcher System method).
