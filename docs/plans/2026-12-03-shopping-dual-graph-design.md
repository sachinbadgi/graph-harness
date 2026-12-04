# Shopping App Dual-Graph Design (`shopping_app`)

## Goal
Build an HTML-based online shopping website (`shopping_app`), its reusable **How** graph (`examples/shopping/how.yaml`), and two independent **What** graphs (`what_base.yaml` and `what_thorough.yaml`) so that SVTS generates and executes tests against the live app without any changes to the **How** graph.

## Architecture

### 1. HTML Shopping Website (`shopping_app/app.py`)
A stateful Python `ThreadingHTTPServer` (`create_shopping_server(port=0)`) serving semantic HTML5 pages and JSON/form APIs:
- **HTML Routes (`ScreenState`s):**
  - `GET /` — Catalog page (Mechanical Keyboard \$120, USB-C Hub \$45, Desk Mat \$30) with `Add to Cart` forms and nav links.
  - `GET/POST /login` — Role sign-in (`CUSTOMER`, `GOLD`, `ADMIN`) via session cookie.
  - `GET /cart` — Shopping Cart with items, quantities, subtotal, and `Proceed to Checkout`.
  - `GET/POST /checkout` — Checkout applying Free Shipping (`GOLD` or subtotal >= \$100) and 10% Gold Discount, rendering confirmation in `role="status"`.
  - `GET /admin` — Protected Admin page returning `403` + Access Denied alert for non-`ADMIN` roles.
- **API Endpoints (`ApiEndpointState`s):**
  - `GET /api/products` — Product catalog JSON.
  - `GET /api/cart`, `POST /api/cart/add`, `POST /api/cart/clear` — Cart mutations.
  - `POST /api/checkout` — Evaluates shipping/discount rules and returns order JSON.
  - `POST /api/admin/products` — `ADMIN`-only endpoint (`403` for non-`ADMIN`).
  - `POST /reset` — Resets in-memory state for deterministic test isolation.

### 2. Frozen Reusable `How` Graph (`examples/shopping/how.yaml`)
Contains strictly `HOW_TYPES` (`Role`, `ScreenState`, `ApiEndpointState`) and typed edges (`UiActionEdge`, `ApiCallEdge`, `BLOCKED_BY`). No What requirements or business rules are stored in `how.yaml`.

### 3. Swappable `What` Graphs & Many-to-Many Bindings
- `examples/shopping/what_base.yaml`:
  - **1 What -> Many Hows:** `Req_AddToCart` -> `How_Cart` (`ui`, cost 10) & `How_ApiCartAdd` (`api`, cost 1) with `policy: any_how` (prunes UI, keeps API).
  - **Many Whats -> 1 How:** `Req_PlaceOrder`, `Rule_FreeShippingThreshold`, `Rule_GoldDiscount` -> `How_ApiCheckout` (merged invariants).
  - **RBAC Barrier:** `Gate_AdminOnly` -> `How_ApiAdminProducts` (`PI` barrier).
- `examples/shopping/what_thorough.yaml`:
  - Switches `Req_AddToCart` and `Req_PlaceOrder` to `policy: all_variants` and adds `Rule_PromoMinimum`.
  - Composes with the exact same unmodified `how.yaml` via `merge_specs` to regenerate both UI (browser) and API tests.

### 4. Verification (`tests/test_shopping_dual_graph.py`)
- Unit + integration tests verifying `build_dual_kg`, `minimize_dual_tests`, `propagate_what_meta`, and `generate_tests`.
- Live E2E execution of generated Playwright tests against `create_shopping_server(port=0)` for both `what_base` and `what_thorough`.
