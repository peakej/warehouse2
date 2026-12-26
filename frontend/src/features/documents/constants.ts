import type {
  Align,
  BlockType,
  DocumentType,
  FontFamily,
  LayoutSection,
  Position,
} from "./schemas";

import { t } from "@/lib/labels";

export const DESIGN_PERMISSION = "documents:design:edit";
export const PO_VIEW_PERMISSION = "purchasing:order:view";
export const LOCATION_VIEW_PERMISSION = "warehouse:location:view";

export const DOCUMENT_TYPES: readonly DocumentType[] = [
  "purchase_order",
  "sales_order_acknowledgement",
  "sales_invoice",
  "putaway_label",
  "package_label",
];

export const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  purchase_order: t("common.purchase-order", "Purchase order"),
  sales_order_acknowledgement: t("documents.sales-order-acknowledgement", "Sales order acknowledgement"),
  sales_invoice: t("documents.sales-invoice", "Sales invoice"),
  putaway_label: t("documents.putaway-label", "Putaway label"),
  package_label: t("documents.package-label", "Package label"),
};

export const SECTION_ORDER: readonly LayoutSection[] = [
  "page_header",
  "document_header",
  "pre_grid",
  "grid",
  "post_grid",
  "document_footer",
  "page_footer",
];

export const SECTION_LABELS: Record<LayoutSection, string> = {
  page_header: t("documents.page-header-repeats", "Page header — repeats"),
  document_header: t("documents.document-header", "Document header"),
  pre_grid: t("documents.pre-grid", "Pre-grid"),
  grid: t("documents.grid", "Grid"),
  post_grid: t("documents.post-grid", "Post-grid"),
  document_footer: t("documents.document-footer", "Document footer"),
  page_footer: t("documents.page-footer-repeats", "Page footer — repeats"),
};

export const PAGE_SECTIONS: readonly LayoutSection[] = [
  "page_header",
  "page_footer",
];

export const ORDER_DOCUMENT_TYPES: readonly DocumentType[] = [
  "purchase_order",
  "sales_order_acknowledgement",
  "sales_invoice",
];

export const LABEL_DOCUMENT_TYPES: readonly DocumentType[] = [
  "putaway_label",
  "package_label",
];

export interface PagePreset {
  value: string;
  label: string;
  widthMm: string;
  heightMm: string;
}

export const PAGE_PRESETS: readonly PagePreset[] = [
  { value: "a4-portrait", label: t("documents.a4-portrait-210-297", "A4 portrait 210 × 297"), widthMm: "210", heightMm: "297" },
  { value: "a4-landscape", label: t("documents.a4-landscape-297-210", "A4 landscape 297 × 210"), widthMm: "297", heightMm: "210" },
  { value: "shipping", label: t("documents.shipping-102-152", "Shipping 102 × 152"), widthMm: "102", heightMm: "152" },
  { value: "shelf", label: t("documents.shelf-50-30", "Shelf 50 × 30"), widthMm: "50", heightMm: "30" },
];

export const CUSTOM_PAGE_PRESET = "custom";

export const MARGIN_PRESETS: readonly string[] = ["3", "5", "10", "12", "20"];

export const FONT_FAMILIES: readonly FontFamily[] = ["sans", "serif", "mono"];

export const FONT_FAMILY_LABELS: Record<FontFamily, string> = {
  sans: t("documents.sans", "Sans"),
  serif: t("documents.serif", "Serif"),
  mono: t("documents.mono", "Mono"),
};

export const ALIGNS: readonly Align[] = ["left", "center", "right"];

export const POSITIONS: readonly Position[] = ["left", "center", "right"];

export const WIDTH_PRESETS: readonly number[] = [25, 33, 50, 75, 100];

export const BLOCK_TYPE_LABELS: Record<BlockType, string> = {
  logo: t("documents.logo", "Logo"),
  text: t("documents.text", "Text"),
  field: t("documents.field", "Field"),
  table: t("documents.table", "Table"),
  totals: t("documents.totals", "Totals"),
  barcode: t("common.barcode", "Barcode"),
  qr: t("documents.qr", "QR"),
  rule: t("documents.rule", "Rule"),
  spacer: t("documents.spacer", "Spacer"),
  page_break: t("documents.page-break", "Page break"),
  column: t("documents.column", "Column"),
};

/** Slice 4 palette: exactly the build-order element list (IMAGE = logo). */
export const PALETTE_TYPES: readonly BlockType[] = [
  "field",
  "text",
  "logo",
  "table",
  "totals",
  "barcode",
  "qr",
  "rule",
];

export const PALETTE_LABELS: Partial<Record<BlockType, string>> = {
  field: t("documents.field", "Field"),
  text: t("documents.text", "Text"),
  logo: t("documents.image", "Image"),
  table: t("documents.table", "Table"),
  totals: t("documents.totals", "Totals"),
  barcode: t("documents.barcode", "Barcode"),
  qr: t("documents.qr", "QR"),
  rule: t("documents.rule", "Rule"),
};

/** Block types the picker may offer per section (backend layout rules). */
export function allowedBlockTypesFor(
  section: LayoutSection,
  documentType: DocumentType,
): BlockType[] {
  if (PAGE_SECTIONS.includes(section)) {
    return ["logo", "text", "field", "barcode", "qr", "rule", "spacer"];
  }
  const isLabel = LABEL_DOCUMENT_TYPES.includes(documentType);
  const isOrder = ORDER_DOCUMENT_TYPES.includes(documentType);
  if (section === "grid" && isOrder) {
    return ["table"];
  }
  const base: BlockType[] = [
    "logo",
    "text",
    "field",
    "barcode",
    "qr",
    "rule",
    "spacer",
    "page_break",
  ];
  if (isOrder) {
    return [...base, "table", "totals"];
  }
  void isLabel;
  return base;
}

export function isOrderDocumentType(documentType: DocumentType): boolean {
  return ORDER_DOCUMENT_TYPES.includes(documentType);
}

export function isLabelDocumentType(documentType: DocumentType): boolean {
  return LABEL_DOCUMENT_TYPES.includes(documentType);
}
