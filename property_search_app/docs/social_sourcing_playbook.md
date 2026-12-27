# Social Media Farmland Sourcing Playbook (Instagram & Facebook)

Reusable step-by-step workflow for sourcing, verifying, geolocating, and ingesting regional Maharashtra farmland leads into `property_search_app` (`parcels.db`).

---

## Step 1: Authenticated Browser Session Handoff
Because Instagram reels/posts and Facebook Groups/Marketplace are gated behind login and not deeply indexed by search engines:
1. Open `https://www.facebook.com/` and/or `https://www.instagram.com/` in an interactive browser session.
2. Pause at the login screen so the user signs in directly (never automate credentials or bypass 2FA/CAPTCHA).
3. Resume the same authenticated browser tab to run targeted searches.

---

## Step 2: Instagram Discovery & Extraction
1. **Search Accounts & Keywords** on `/explore/search/keyword/`:
   - English + Marathi queries: `#phaltan`, `<taluka> agricultural land`, `<taluka> farmland`, `शेतजमीन <taluka>`.
   - Identify **local broker/dealer handles** rather than isolated one-off posts.
   - **Known Phaltan / Satara Handles:**
     - `@mangalamproperty_phaltan` (Phaltan / Lonand / Satara)
     - `@baramatireal_estate_official` (Phaltan / Baramati)
     - `@jayshreekothimbire` (JK Real Estate — Phaltan)
     - `@ak_mane_7776` (Phaltan irrigated land)
     - `@91property_official`, `@property_raj01`, `@aapla_vaadaa_712812` (Satara belt)
2. **Extract from Visible Graphic, Caption, and Comments:**
   - Capture village/taluka, acreage/gunthas, per-acre rate, water source (well/canal/bore), road width, and contact phone directly from the embedded poster text and caption.
   - **Check comments** on the post for `Sold` updates from the account owner before shortlisting.
   - **Extract landmarks** (highway distance, village distance, canal distributary) when no clickable `/explore/locations/...` tag is present.

---

## Step 3: Facebook Marketplace & Groups Extraction
1. **Marketplace Search:**
   - Set Marketplace location to the target taluka (e.g., `Phaltan, MH`) with a **65 km radius**.
   - Run bilingual queries: `<taluka> agricultural land`, `<taluka> farmland`, `शेतजमीन <taluka>`.
   - Track repeat local sellers (e.g., `Akash Ranjane`, `Akshay Tandale`, `Akshay R. Pharande`).
2. **Extract Map Circle & Banner Details:**
   - Open the **Listing location** map modal on each candidate to read surrounding village labels around the approximate blue circle (e.g., `Taradgaon`, `Kalaj`, `Nandal`, `Adarki`, `NH-965`).
   - Read listing image banners for key claims (`बागायत`, `रोड टच`, `सरकारी मोजणी`, contact number).
3. **Target Local Facebook Groups:**
   - `PHALTAN PROPERTIES` (`groups/336131561444402`), `Phaltan properties` (`groups/318882911994663`)
   - `SATARA PROPERTY BUY AND SELL` (`groups/630508057927385`), `सातारा जमीन खरेदी विक्री`, `❤️पुणे ग्रामीण जमीन खरेदी विक्री ❤️` (`groups/365462978422706`), `जमीन खरेदी विक्री ग्रुप महाराष्ट्र`

---

## Step 4: Ingest into `parcels.db` as `SAMSAYA` Leads
1. **Via Live App UI / API (`http://127.0.0.1:8765`):**
   - Use the **Ingest Social Lead (IG / FB)** panel or `POST /api/ingest-social` with `platform`, `taluka`, `acres`, `quoted_lakhs`, and `source_url`.
   - Social leads are tagged `SAMSAYA` (`Verify on 7/12`) until corroborated by a 7/12 extract, Ferfar, and Mojani.
2. **Via Repository Seed (`SEED_PARCELS`):**
   - Add verified records with `lat`, `lon`, `source_url`, `land_type`, and `encumbrance` (e.g., `SOLD_ON_IG` if sold) in [parcel_repository.py](file:///Users/sachinbadgi/code/graph-harness/property_search_app/backend/repositories/parcel_repository.py).

---

## Step 5: Shortlist, Risk Audit & Route Generation
1. Run `SearchController.search()`, `DiligenceController.get_diligence()`, and `RiskAuditController.audit()` against buyer criteria (`1–2 acres`, `≤ ₹50L` all-in, `Bagayat`, `Class I`).
2. Flag over-budget quotes via `BADHA_OVER_BUDGET` (accounting for stamp duty & registration).
3. Order shortlisted pins along the driving corridor (`https://www.google.com/maps/dir/Pune,+Maharashtra/...`) and export a visit guide with the 7/12 & *Deśācāra* checklist.
