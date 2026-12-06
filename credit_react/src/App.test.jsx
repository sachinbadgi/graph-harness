import "@testing-library/jest-dom/vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import App from "./App.jsx";

const MOCK_STATE = {
  bian_domain: "CorporateLoan",
  bian_version: "12.0.0",
  bian_operations: [],
  cdm_schedule_id: "cdm_eligible_collateral",
  cdm_allowed_classes: ["CASH", "CORPORATE_BOND", "SOVEREIGN_BOND"],
  cdm_allowed_currencies: ["EUR", "GBP", "USD"],
  cdm_min_credit_rating: "BBB",
  cdm_rating_tiers: ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "CC", "C", "D"],
  bian_field_rules: {
    application_id: { required: true, pattern: "^[A-Z0-9-]+$", minLength: 3 },
    borrower: { required: true, minLength: 2 },
    requested_amount: { required: true, minimum: 0.01, exclusiveMinimum: true },
    max_ltv_covenant: { minimum: 0.01, maximum: 1.0 },
    currency: { pattern: "^[A-Z]{3}$" },
  },
  facility_status: "INACTIVE",
  actus_contract_type: null,
  applications: {
    "APP-001": {
      application_id: "APP-001",
      borrower: "Acme Corp",
      requested_amount: 5000000,
      max_ltv_covenant: 0.75,
      application_status: "APPLIED",
      cdm_eligible: true,
      net_collateral_value: 6720000,
      gross_market_value: 7000000,
      blended_haircut_percentage: 0.04,
      margin_status: "SUFFICIENT",
      portfolio: [],
    },
  },
};

describe("Inline field validation driven by framework rules", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: true, json: async () => MOCK_STATE }))
    );
  });

  it("shows inline error when Application ID is cleared", async () => {
    render(<App />);
    const input = await screen.findByLabelText("Application ID");
    fireEvent.change(input, { target: { value: "" } });
    expect(screen.getByText(/Application ID is required/i)).toBeInTheDocument();
  });

  it("shows inline error when Requested Amount is <= 0", async () => {
    render(<App />);
    const input = await screen.findByLabelText("Requested Amount");
    fireEvent.change(input, { target: { value: "0" } });
    expect(screen.getByText(/Must be > 0/i)).toBeInTheDocument();
  });

  it("shows inline error for ineligible Asset Class", async () => {
    render(<App />);
    await screen.findByText(/cdm_eligible_collateral/i);
    const input = screen.getByLabelText("Asset Class");
    fireEvent.change(input, { target: { value: "CRYPTO" } });
    expect(screen.getByText(/Ineligible asset class/i)).toBeInTheDocument();
  });

  it("shows inline error when Credit Rating is below minimum BBB", async () => {
    render(<App />);
    await screen.findByText(/cdm_eligible_collateral/i);
    const input = screen.getByLabelText("Credit Rating");
    fireEvent.change(input, { target: { value: "B" } });
    expect(screen.getByText(/Rating below minimum BBB/i)).toBeInTheDocument();
  });

  it("shows inline error for unsupported Currency", async () => {
    render(<App />);
    await screen.findByText(/cdm_eligible_collateral/i);
    const input = screen.getByLabelText("Currency");
    fireEvent.change(input, { target: { value: "JPY" } });
    expect(screen.getByText(/Unsupported currency/i)).toBeInTheDocument();
  });

  it("enforces BIAN BOM pattern validation on Application ID", async () => {
    render(<App />);
    const input = await screen.findByLabelText("Application ID");
    fireEvent.change(input, { target: { value: "app invalid!" } });
    expect(screen.getByText(/Invalid format/i)).toBeInTheDocument();
  });
});
