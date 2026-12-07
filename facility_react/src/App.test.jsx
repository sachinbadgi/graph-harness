import "@testing-library/jest-dom/vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import App from "./App.jsx";

const MOCK_STATE = {
  facilities: {
    "FAC-001": {
      facility_id: "FAC-001",
      customer_id: "CUST-ACME",
      global_limit: 15000000,
      facility_limit: 5000000,
      drawn_amount: 0,
      available_limit: 5000000,
      currency: "USD",
      max_ltv_covenant: 0.75,
      pledged_collateral_value: 0,
      current_ltv: 0,
      covenant_status: "OK",
      status: "PENDING_ACTIVATION",
    },
    "FAC-ACT-01": {
      facility_id: "FAC-ACT-01",
      customer_id: "CUST-ACME",
      global_limit: 15000000,
      facility_limit: 5000000,
      drawn_amount: 1000000,
      available_limit: 4000000,
      currency: "USD",
      max_ltv_covenant: 0.75,
      pledged_collateral_value: 6730500,
      current_ltv: 0.1486,
      covenant_status: "OK",
      status: "ACTIVE",
    },
  },
  global_limits: { "CUST-ACME": 15000000 },
  sublimits: {
    "SUB-REV-01": {
      sublimit_id: "SUB-REV-01",
      facility_id: "FAC-ACT-01",
      sublimit_type: "REVOLVING",
      amount: 3000000,
      drawn_amount: 1000000,
    },
  },
  collateral_assets: {
    "UST-10Y-01": {
      asset_id: "UST-10Y-01",
      asset_class: "SovereignBond",
      market_value: 7000000,
      haircut_value: 6730500,
      rating: "AA",
      status: "PLEDGED",
    },
  },
  pledges: {},
  release_requests: {},
};

describe("OMG IFML ListAndDetails Facility Management Suite", () => {
  beforeEach(() => {
    window.history.pushState({}, "", "/");
    document.cookie = "svts_role=MAKER; path=/";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url) => {
        if (url === "/api/state") {
          return { ok: true, json: async () => MOCK_STATE };
        }
        if (url === "/collateral/register") {
          return { ok: false, status: 422, json: async () => ({ error: "Ineligible asset class: CRYPTO" }) };
        }
        return { ok: true, json: async () => ({ status: "ACTIVE" }) };
      })
    );
  });

  it("1. renders Worklist (/) with KPIs and clickable facility rows", async () => {
    render(<App />);
    const facTable = await screen.findByRole("table", { name: "Facilities" });
    expect(within(facTable).getByRole("link", { name: "FAC-001" })).toBeInTheDocument();
    expect(within(facTable).getByRole("link", { name: "FAC-ACT-01" })).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Facility Utilization" })).toBeInTheDocument();
  });

  it("2. navigates to New Facility Intake (/intake) with Currency dropdown, Create Facility, & badges", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "New Facility Intake" }));
    expect(screen.getByRole("heading", { name: "New Facility Intake" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Currency" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create Facility" })).toBeInTheDocument();
    expect(screen.getByLabelText("Facility ID")).toBeRequired();
    expect(screen.getByLabelText("Credit Application ID")).not.toBeRequired();
    fireEvent.change(screen.getByLabelText("Facility ID"), { target: { value: "bad id!" } });
    expect(screen.getByText(/Must match BIAN pattern/i)).toBeInTheDocument();
  });

  it("3. drills down from Worklist row to Facility Detail (/facility/FAC-ACT-01) with read-only metrics & limit amendments", async () => {
    render(<App />);
    const link = await screen.findByRole("link", { name: "FAC-ACT-01" });
    fireEvent.click(link);
    expect(window.location.pathname).toBe("/facility/FAC-ACT-01");
    expect(screen.getByLabelText("Facility Status")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Available Limit")).toHaveAttribute("readonly");
    expect(screen.getByLabelText("Amendment ID")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Request Limit Amendment" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve Limit Amendment" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Sub-Limits" })).toBeInTheDocument();
  });

  it("4. switches scoped sub-tabs inside Facility Detail to Collateral & LTV with CDM dropdowns", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "FAC-ACT-01" }));
    fireEvent.click(screen.getByRole("button", { name: "Collateral & LTV" }));
    const clsSelect = screen.getByRole("combobox", { name: "Asset Class" });
    fireEvent.change(clsSelect, { target: { value: "CRYPTO" } });
    expect(screen.getByText(/Ineligible under FINOS CDM: CRYPTO/i)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Collateral Portfolio" })).toBeInTheDocument();
  });

  it("5. surfaces server error alert when Collateral API rejects", async () => {
    render(<App />);
    fireEvent.click(await screen.findByRole("link", { name: "FAC-ACT-01" }));
    fireEvent.click(screen.getByRole("button", { name: "Collateral & LTV" }));
    fireEvent.click(screen.getByRole("button", { name: "Register Collateral" }));
    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Ineligible asset class: CRYPTO");
    });
  });
});
