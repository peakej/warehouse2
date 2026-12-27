import type { Page } from "@playwright/test";

const RULES = [
  ["EXW", "Ex Works", "ANY"],
  ["FCA", "Free Carrier", "ANY"],
  ["CPT", "Carriage Paid To", "ANY"],
  ["CIP", "Carriage and Insurance Paid To", "ANY"],
  ["DAP", "Delivered at Place", "ANY"],
  ["DPU", "Delivered at Place Unloaded", "ANY"],
  ["DDP", "Delivered Duty Paid", "ANY"],
  ["FAS", "Free Alongside Ship", "SEA"],
  ["FOB", "Free On Board", "SEA"],
  ["CFR", "Cost and Freight", "SEA"],
  ["CIF", "Cost, Insurance and Freight", "SEA"],
].map(([code, name, transport_mode]) => ({
  code,
  name,
  transport_mode,
  version: "2020",
  seller_unloads: code === "DPU",
  requires_named_place: true,
  is_active: true,
}));

/** Serve the seeded delivery terms list. */
export async function mockIncoterms(page: Page) {
  await page.route("**/api/v1/incoterms", (route) =>
    route.fulfill({ contentType: "application/json", body: JSON.stringify(RULES) }),
  );
}
