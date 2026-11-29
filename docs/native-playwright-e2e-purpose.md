# Purpose of Native Playwright E2E Tests

Now that **SYMPHONY-SVTS** supports `Role` authentication, parallel `browser.new_context()` multi-actor sessions, `click`/`fill` actions, and `expect_status` assertions, **1-to-3-hop journeys** (drawdown proposal/recall/rejection, collateral recall, blocked release, principal repayment cure, and `403` role barriers) can be deterministically generated from YAML into `tests/generated_lending/`.

Native Playwright E2E tests (e.g. `tests/test_live_commercial_lending_ui.py`) are retained strictly for scenarios outside SVTS's 3-hop topology scope:

1. **Multi-Actor Journeys Longer Than 3 Edges (`> 3p`):**
   * `sample_topologies()` in `src/symphony_svts/solver.py` uses `cutoff=3` (`1p`, `2p`, `3p`).
   * End-to-end workflows spanning 4+ edges—such as **Maker pledges $3M surplus → Checker approves allocation → Maker proposes release of `UST-5Y-001` → Checker approves release**—exceed `3p` unless `compute_prime_paths()` or a higher cutoff is used.
2. **Row-Scoped Strict-Mode Disambiguation:**
   * When multiple active assets appear on `/dashboard` (producing multiple `"Propose Release"` buttons), selecting a specific row requires a scoped locator (`.locator('form[action="/collateral/release/propose"]').filter(...)`) rather than `get_by_role("button", name=...)`.
3. **Historical Baseline Regression Coverage:**
   * Baseline tests written prior to SVTS's `Role` / `multi_role` / `click` / `fill` support remain in `tests/test_live_commercial_lending_ui.py` as additional regression coverage.
