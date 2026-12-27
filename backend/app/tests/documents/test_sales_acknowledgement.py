"""Sales order acknowledgement documents (feature 28: DOC-03, DOC-04, DOC-06).

Tests DOC-26..DOC-38: real order data, stored PDF snapshots, the
acknowledged-only rule, customer templates, permissions and the default layout.
"""

from __future__ import annotations

import hashlib
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.domains.documents.render_pdf import _row_flowables
from app.domains.platform.attachments.models import Attachment
from app.domains.platform.attachments.storage import AttachmentStorage
from app.domains.platform.models import AuditEvent
from app.tests.documents.test_documents import (
    PASSWORD,
    create_template,
    create_template_ok,
    default_template,
    find_blocks,
    seeded_layout,
)
from app.tests.identity.conftest import create_user, sign_in
from app.tests.masterdata_helpers import idempotency_headers
from app.tests.purchasing import test_purchase_orders as purchasing
from app.tests.sales.test_sales_orders import (
    command,
    get_so,
    line_payload,
    make_charge_definition,
    make_customer,
    make_vat,
    patch_ok,
    standard_so,
    world,
)

DOCUMENT_TYPE = "sales_order_acknowledgement"


def pdf_url(order_id: str) -> str:
    return f"/api/v1/documents/sales-orders/{order_id}/acknowledgement.pdf"


def preview(client: TestClient, template_id: str, order_id: str) -> Any:
    return client.get(
        f"/api/v1/documents/templates/{template_id}/preview-data",
        params={"record_id": order_id},
    )


def acknowledged_so(client: TestClient, w: dict[str, Any], **overrides: Any) -> dict[str, Any]:
    order = standard_so(client, w, **overrides)
    response = command(client, order["id"], "acknowledge")
    assert response.status_code == 200, response.text
    return get_so(client, order["id"])


def attachment_count(session: Session) -> int:
    return session.execute(select(func.count()).select_from(Attachment)).scalar_one()


def test_DOC_36_acknowledgement_resolves_real_order_data(admin_client: TestClient) -> None:
    w = world(admin_client)
    definition = make_charge_definition(admin_client, code="ACK-DEL", vat_code_id=w["vat"]["id"])
    order = acknowledged_so(
        admin_client,
        w,
        reference="CUST-PO-778",
        lines=[
            line_payload(w["product"]["id"], quantity="5"),
            line_payload(w["service_product"]["id"], quantity="1"),
        ],
        charges=[{"charge_definition_id": definition["id"]}],
        delivery_address_line1="Unit 4 Dock Road",
        delivery_city="Portville",
        delivery_postcode="PV1 1AA",
    )
    # The order reference is a catalogue field a designer can place.
    layout = seeded_layout(admin_client, DOCUMENT_TYPE)
    layout["sections"]["document_header"].append({"type": "field", "field": "reference"})
    template = create_template_ok(admin_client, DOCUMENT_TYPE, "With reference", layout=layout)

    response = preview(admin_client, template["id"], order["id"])
    assert response.status_code == 200, response.text
    resolved = response.json()
    assert resolved["sample"] is False

    header = {b["field"]: b["value"] for b in find_blocks(resolved, "document_header", "field")}
    assert header["document_number"] == order["document_number"]
    assert header["reference"] == "CUST-PO-778"
    text = str(resolved["sections"]["pre_grid"])
    for expected in (w["customer"]["name"], "Unit 4 Dock Road", "Portville", w["term"]["code"]):
        assert expected in text

    table = find_blocks(resolved, "grid", "table")[0]
    columns = [column["field"] for column in table["columns"]]
    rows = [dict(zip(columns, row, strict=True)) for row in table["rows"]]
    assert [row["product_sku"] for row in rows] == [w["product"]["sku"], "SVC-001"]
    assert rows[0]["quantity"] == "5"
    assert rows[0]["unit_price"] == "£10.00"
    assert rows[0]["net_amount"] == "£50.00"

    charges = find_blocks(resolved, "post_grid", "table")[0]
    charge_columns = [column["field"] for column in charges["columns"]]
    charge = dict(zip(charge_columns, charges["rows"][0], strict=True))
    assert charge["effective_amount"] == "£5.00"
    assert charge["gross_amount"] == "£6.00"

    totals = {
        row["key"]: row["value"] for row in find_blocks(resolved, "post_grid", "totals")[0]["rows"]
    }
    assert totals == {
        "net_total": "£100.00",
        "charge_net_total": "£5.00",
        "total_net": "£105.00",
        "total_vat": "£21.00",
        "grand_total": "£126.00",
    }

    missing = preview(admin_client, template["id"], str(uuid.uuid4()))
    assert missing.status_code == 404, missing.text


def test_DOC_26_acknowledgement_pdf_is_stored_and_later_edits_keep_the_first_copy(
    admin_client: TestClient, doc_session: Session, app: Any
) -> None:
    w = world(admin_client)
    order = acknowledged_so(admin_client, w)
    default = default_template(admin_client, DOCUMENT_TYPE)
    filename = f"{order['document_number']}.pdf"

    first = admin_client.post(pdf_url(order["id"]))
    assert first.status_code == 200, first.text
    assert first.content.startswith(b"%PDF")
    assert first.headers["content-type"] == "application/pdf"
    assert filename in first.headers["content-disposition"]

    patch_ok(admin_client, order["id"], {"required_date": "2031-05-04"})
    # Generated copies bypass the manual per-record attachment cap.
    app.state.settings.attachment_max_per_record = 1
    second = admin_client.post(pdf_url(order["id"]), json={})
    assert second.status_code == 200, second.text
    assert second.content != first.content

    listed = admin_client.get(f"/api/v1/records/sales_order/{order['id']}/attachments")
    assert listed.status_code == 200, listed.text
    rows = listed.json()["data"]
    assert [row["original_filename"] for row in rows] == [filename, filename]
    storage = AttachmentStorage(app.state.settings.attachment_root)
    digests = {hashlib.sha256(pdf.content).hexdigest(): pdf.content for pdf in (first, second)}
    for digest, content in digests.items():
        assert storage.read(digest) == content

    events = (
        doc_session.execute(select(AuditEvent).where(AuditEvent.action == "document.pdf_generated"))
        .scalars()
        .all()
    )
    assert len(events) == 2
    assert {event.entity_id for event in events} == {order["id"]}
    after: Any = events[0].after_values
    assert after["template_id"] == default["id"]
    assert after["template_version"] == default["version"]
    assert after["sha256"] in digests


def test_DOC_27_acknowledgement_pdf_requires_an_acknowledged_order(
    admin_client: TestClient, doc_session: Session
) -> None:
    w = world(admin_client)
    entered = standard_so(admin_client, w)
    refused = admin_client.post(pdf_url(entered["id"]), json={})
    assert refused.status_code == 409, refused.text
    assert "not_acknowledged" in refused.text

    cancelled = acknowledged_so(admin_client, w)
    response = command(admin_client, cancelled["id"], "cancel", {"reason": "Customer withdrew."})
    assert response.status_code == 200, response.text
    refused = admin_client.post(pdf_url(cancelled["id"]), json={})
    assert refused.status_code == 409, refused.text

    missing = admin_client.post(pdf_url(str(uuid.uuid4())), json={})
    assert missing.status_code == 404, missing.text
    assert attachment_count(doc_session) == 0


def test_DOC_28_acknowledgement_uses_the_customer_template(
    admin_client: TestClient, doc_session: Session
) -> None:
    w = world(admin_client)
    order = acknowledged_so(admin_client, w)
    other = make_customer(admin_client, code="ACK-OTHER", name="Other Customer")

    def scoped(name: str, customer_id: str) -> dict[str, Any]:
        response = create_template(
            admin_client, DOCUMENT_TYPE, name, customer_id=customer_id, is_default=True
        )
        assert response.status_code == 201, response.text
        body: dict[str, Any] = response.json()
        return body

    own = scoped("Own layout", w["customer"]["id"])
    foreign = scoped("Other layout", other["id"])

    generated = admin_client.post(pdf_url(order["id"]), json={})
    assert generated.status_code == 200, generated.text
    event = doc_session.execute(
        select(AuditEvent).where(AuditEvent.action == "document.pdf_generated")
    ).scalar_one()
    after: Any = event.after_values
    assert after["template_id"] == own["id"]

    wrong_type = default_template(admin_client, "purchase_order")
    for template_id in (foreign["id"], wrong_type["id"]):
        rejected = admin_client.post(pdf_url(order["id"]), json={"template_id": template_id})
        assert rejected.status_code == 422, rejected.text
    assert attachment_count(doc_session) == 1


def test_DOC_29_acknowledgement_pdf_permissions(
    admin_client: TestClient, doc_session: Session, platform_engine: Engine
) -> None:
    w = world(admin_client)
    order = acknowledged_so(admin_client, w)

    create_user(
        doc_session,
        login="seller29",
        password=PASSWORD,
        permission_codes=["sales:order:view"],
    )
    sign_in(admin_client, platform_engine, "seller29", PASSWORD)
    allowed = admin_client.post(pdf_url(order["id"]), json={})
    assert allowed.status_code == 200, allowed.text

    create_user(
        doc_session,
        login="buyer29",
        password=PASSWORD,
        permission_codes=["purchasing:order:view"],
    )
    sign_in(admin_client, platform_engine, "buyer29", PASSWORD)
    denied = admin_client.post(pdf_url(order["id"]), json={})
    assert denied.status_code == 403, denied.text


def rendered_blocks(resolved: dict[str, Any], section: str) -> int:
    return len(_row_flowables(resolved["sections"][section], 500.0, None))


def test_DOC_30_default_layout_prints_the_address_and_reference(admin_client: TestClient) -> None:
    w = world(admin_client)
    order = acknowledged_so(
        admin_client,
        w,
        reference="CUST-PO-778",
        delivery_address_line1="Unit 4 Dock Road",
        delivery_address_line2="",
        delivery_city="Portville",
        delivery_county="Portshire",
        delivery_postcode="PV1 1AA",
        delivery_country_code="GB",
    )
    template = default_template(admin_client, DOCUMENT_TYPE)

    def address_block(order_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        response = preview(admin_client, template["id"], order_id)
        assert response.status_code == 200, response.text
        columns = find_blocks(response.json(), "pre_grid", "column")
        fields = {
            block["field"]: block
            for column in columns
            for block in column["blocks"]
            if block["kind"] == "field"
        }
        return fields["delivery_address"], fields["reference"]

    address, reference = address_block(order["id"])
    # Empty lines and the domestic country (GB by default) are left out, unlabelled.
    assert address["value"] == "Unit 4 Dock Road\nPortville\nPortshire\nPV1\u00a01AA"
    assert not address["label"]
    assert reference["value"] == "CUST-PO-778"
    assert reference["label"] == "Your reference"

    abroad = acknowledged_so(
        admin_client,
        w,
        delivery_address_line1="Rue 1",
        delivery_address_line2="",
        delivery_city="Lyon",
        delivery_county="",
        delivery_postcode="69001",
        delivery_country_code="FR",
    )
    assert address_block(abroad["id"])[0]["value"] == "Rue 1\nLyon\n69001\nFR"


def test_DOC_31_a_document_without_charges_prints_no_charges_table(
    admin_client: TestClient,
) -> None:
    w = world(admin_client)
    definition = make_charge_definition(admin_client, code="ACK-DEL", vat_code_id=w["vat"]["id"])
    template = default_template(admin_client, DOCUMENT_TYPE)
    plain = acknowledged_so(admin_client, w)
    charged = acknowledged_so(admin_client, w, charges=[{"charge_definition_id": definition["id"]}])

    without = preview(admin_client, template["id"], plain["id"]).json()
    with_charge = preview(admin_client, template["id"], charged["id"]).json()
    assert rendered_blocks(with_charge, "post_grid") == rendered_blocks(without, "post_grid") + 1

    # The rule is about the table, so purchase orders follow it; a lines table stays.
    empty_table = {**find_blocks(with_charge, "post_grid", "table")[0], "rows": []}
    assert _row_flowables([empty_table], 500.0, None) == []
    assert len(_row_flowables([{**empty_table, "source": "lines"}], 500.0, None)) == 1


def set_profile(client: TestClient, **values: str) -> None:
    url = "/api/v1/documents/company-profile"
    etag = client.get(url).headers["etag"]
    response = client.patch(url, json=values, headers=idempotency_headers() | {"If-Match": etag})
    assert response.status_code == 200, response.text


def printed_fields(resolved: dict[str, Any]) -> dict[str, str]:
    """Every field block of a resolved document, inside columns or not."""
    blocks = [block for section in resolved["sections"].values() for block in section]
    blocks += [inner for block in blocks for inner in block.get("blocks", [])]
    return {block["field"]: block["value"] for block in blocks if block["kind"] == "field"}


def test_DOC_33_default_layout_prints_seller_buyer_and_next_steps(
    admin_client: TestClient,
) -> None:
    w = world(admin_client)
    order = acknowledged_so(admin_client, w)
    template = default_template(admin_client, DOCUMENT_TYPE)

    def printed() -> dict[str, str]:
        response = preview(admin_client, template["id"], order["id"])
        assert response.status_code == 200, response.text
        return printed_fields(response.json())

    # Nothing is claimed about a company that has not filled in its profile.
    empty = printed()
    assert empty["company_registration_line"] == ""
    assert empty["company_office_line"] == ""
    assert empty["contact_line"] == ""

    set_profile(
        admin_client,
        company_name="Example Trading Ltd",
        address_line1="2 Trading Road",
        postcode="EX2 2EX",
        vat_registration_number="GB123456789",
        phone="01632 960000",
    )
    partial = printed()
    assert partial["company_registration_line"] == ("Example Trading Ltd. VAT number GB123456789.")
    assert partial["company_office_line"] == "2 Trading Road, EX2 2EX"

    set_profile(
        admin_client,
        company_registration_number="01234567",
        registered_in="England and Wales",
        registered_office="1 Example Way, EX1 1EX",
        email="sales@example.com",
    )
    full = printed()
    assert full["company_registration_line"] == (
        "Example Trading Ltd. Registered in England and Wales, company number 01234567. "
        "VAT number GB123456789."
    )
    assert full["company_office_line"] == "Registered office: 1 Example Way, EX1 1EX"
    assert full["currency_code"] == "GBP"
    assert full["customer_address"] == "\n".join(
        part
        for part in (
            order["customer_address_line1"],
            order["customer_address_line2"],
            order["customer_city"],
            order["customer_county"],
            order["customer_postcode"].replace(" ", "\u00a0"),
        )
        if part
    )
    assert full["next_steps_heading"] == "What happens next"
    assert full["next_steps"].startswith("Please review this acknowledgement")
    assert "01632 960000 or sales@example.com" in full["contact_line"]


def test_DOC_34_charge_totals_print_only_when_there_are_charges(
    admin_client: TestClient,
) -> None:
    w = world(admin_client)
    definition = make_charge_definition(admin_client, code="ACK-DEL", vat_code_id=w["vat"]["id"])
    template = default_template(admin_client, DOCUMENT_TYPE)

    def totals(**overrides: Any) -> tuple[list[str], dict[str, Any]]:
        order = acknowledged_so(admin_client, w, **overrides)
        resolved = preview(admin_client, template["id"], order["id"]).json()
        rows = find_blocks(resolved, "post_grid", "totals")[0]["rows"]
        return [row["label"] for row in rows], resolved

    labels, resolved = totals()
    assert labels == ["Net total", "VAT", "Grand total (GBP)"]
    lines = find_blocks(resolved, "grid", "table")[0]
    rate = [column["field"] for column in lines["columns"]].index("vat_rate_pct")
    assert lines["rows"][0][rate] == "20%"

    labels, _ = totals(charges=[{"charge_definition_id": definition["id"]}])
    assert labels == [
        "Goods net",
        "Carriage and charges net",
        "Total net",
        "Total VAT",
        "Grand total (GBP)",
    ]


def test_DOC_35_company_wording_replaces_the_next_steps_text(admin_client: TestClient) -> None:
    w = world(admin_client)
    order = acknowledged_so(admin_client, w)
    template = default_template(admin_client, DOCUMENT_TYPE)
    set_profile(admin_client, phone="01632 960000")

    def reword(key: str, wording: str) -> Any:
        return admin_client.put(f"/api/v1/labels/{key}/texts/en", json={"text": wording})

    def printed() -> dict[str, str]:
        return printed_fields(preview(admin_client, template["id"], order["id"]).json())

    paragraphs = "Please check this order within 48 hours.\n\n" + "We dispatch by pallet. " * 30
    assert reword("printed.next-steps-heading", "Next steps").status_code == 200
    assert reword("printed.next-steps", paragraphs).status_code == 200
    assert reword("printed.contact", "Call {contact}.").status_code == 200

    now = printed()
    assert now["next_steps_heading"] == "Next steps"
    assert now["next_steps"] == paragraphs.strip()
    assert now["contact_line"] == "Call 01632 960000."

    reset = admin_client.delete(
        "/api/v1/labels/printed.next-steps-heading/texts/en", headers={"If-Match": '"1"'}
    )
    assert reset.status_code == 200, reset.text
    assert printed()["next_steps_heading"] == "What happens next"


def test_DOC_37_mixed_vat_rates_print_a_summary_that_agrees_with_the_totals(
    admin_client: TestClient,
) -> None:
    w = world(admin_client)
    zero = make_vat(admin_client, code="SAL0", rate="0.0000")
    definition = make_charge_definition(admin_client, code="ACK-ZERO", vat_code_id=zero["id"])
    template = default_template(admin_client, DOCUMENT_TYPE)

    def summary(**overrides: Any) -> list[list[str]]:
        order = acknowledged_so(admin_client, w, **overrides)
        resolved = preview(admin_client, template["id"], order["id"]).json()
        table = next(
            block
            for block in find_blocks(resolved, "post_grid", "table")
            if block["source"] == "vat_summary"
        )
        rows: list[list[str]] = table["rows"]
        return rows

    # One rate needs no summary, so nothing prints.
    lines = [line_payload(w["product"]["id"], quantity="5")]
    assert summary(lines=lines) == []
    charges = [{"charge_definition_id": definition["id"]}]
    assert summary(lines=lines, charges=charges) == [
        ["20%", "£50.00", "£10.00"],
        ["0%", "£5.00", "£0.00"],
    ]


def test_DOC_38_purchase_order_shares_the_acknowledgement_design(
    admin_client: TestClient,
) -> None:
    w = purchasing.world(admin_client)
    order = purchasing.standard_po(admin_client, w)
    set_profile(admin_client, company_name="Example Trading Ltd", phone="01632 960000")
    purchase = default_template(admin_client, "purchase_order")
    resolved = preview(admin_client, purchase["id"], order["id"]).json()

    fields = printed_fields(resolved)
    assert fields["supplier_name"] == order["supplier_name"]
    assert fields["currency_code"] == "GBP"
    assert fields["contact_line"].endswith("quoting the order number above.")
    assert fields["closing_note"].startswith("Please quote the purchase order number")

    sales = seeded_layout(admin_client, DOCUMENT_TYPE)["sections"]
    layout = seeded_layout(admin_client, "purchase_order")["sections"]
    assert layout["page_header"] == sales["page_header"]
    assert layout["page_footer"] == sales["page_footer"]
    labels = [row["label"] for row in find_blocks(resolved, "post_grid", "totals")[0]["rows"]]
    assert labels == ["Net total", "VAT", "Grand total (GBP)"]


def test_DOC_43_purchase_order_names_the_buyer_invoice_address_and_terms(
    admin_client: TestClient, platform_engine: Engine
) -> None:
    w = purchasing.world(admin_client)
    order = purchasing.standard_po(admin_client, w)
    template = default_template(admin_client, "purchase_order")
    with platform_engine.begin() as connection:
        connection.execute(
            text("UPDATE warehouse SET address = '1 Example Park, Exampleton, EX1 1EX'")
        )

    def printed() -> dict[str, str]:
        return printed_fields(preview(admin_client, template["id"], order["id"]).json())

    before = printed()
    assert before["buyer_name"]
    # Nothing is authorised, and no terms are cited, until there is something to say.
    assert before["authorised_line"] == before["terms_line"] == ""
    assert before["warehouse_address"].endswith("EX1\u00a01EX")

    set_profile(
        admin_client,
        address_line1="2 Example Road",
        postcode="EX2 2EX",
        accounts_payable_email="accounts@example.com",
        purchase_terms_location="www.example.com/terms",
    )
    confirmed = admin_client.post(
        f"/api/v1/purchase-orders/{order['id']}/confirm", json={}, headers=idempotency_headers()
    )
    assert confirmed.status_code == 200, confirmed.text
    after = printed()
    assert after["company_address"] == "2 Example Road\nEX2\u00a02EX"
    assert after["accounts_payable_email"] == "accounts@example.com"
    assert after["authorised_line"].startswith("Authorised electronically by ")
    assert after["terms_line"].endswith("available at www.example.com/terms.")


def test_DOC_46_purchase_order_prints_the_suppliers_part_number(
    admin_client: TestClient,
) -> None:
    w = purchasing.world(admin_client)
    template = default_template(admin_client, "purchase_order")

    def description() -> str:
        order = purchasing.standard_po(admin_client, w)
        resolved = preview(admin_client, template["id"], order["id"]).json()
        table = find_blocks(resolved, "grid", "table")[0]
        column = [c["field"] for c in table["columns"]].index("description_and_part_number")
        assert table["columns"][column]["label"] == "Description"
        value: str = table["rows"][0][column]
        return value

    plain = description()
    assert plain == w["product"]["description"]
    link = admin_client.post(
        f"/api/v1/products/{w['product']['id']}/suppliers",
        json={"supplier_id": w["supplier"]["id"], "supplier_part_number": "ZB-100"},
        headers=idempotency_headers(),
    )
    assert link.status_code == 201, link.text
    assert description() == f"{plain}\nYour code: ZB-100"


def test_DOC_46_a_table_cell_can_print_on_two_lines() -> None:
    column = {"field": "a", "width_pct": 100}
    table = {"kind": "table", "source": "lines", "columns": [column]}

    def height(cell: str) -> float:
        value: float = _row_flowables([table | {"rows": [[cell]]}], 300, None)[0].wrap(300, 800)[1]
        return value

    assert height("One\nTwo") > height("One Two")


def test_DOC_47_purchase_order_prints_the_warehouses_goods_in_instructions(
    admin_client: TestClient, platform_engine: Engine
) -> None:
    order = purchasing.standard_po(admin_client, purchasing.world(admin_client))
    template = default_template(admin_client, "purchase_order")

    def instructions() -> tuple[str, bool]:
        resolved = preview(admin_client, template["id"], order["id"]).json()
        column = next(
            block
            for block in resolved["sections"]["pre_grid"]
            if any(b.get("field") == "goods_in_instructions" for b in block.get("blocks", []))
        )
        return column["blocks"][1]["value"], column.get("visible", True)

    # The heading does not print without instructions.
    assert instructions() == ("", False)
    with platform_engine.begin() as connection:
        connection.execute(text("UPDATE warehouse SET goods_in_instructions = 'Use bay 2.'"))
    assert instructions() == ("Use bay 2.", True)


def test_DOC_48_purchase_order_prints_its_delivery_terms(admin_client: TestClient) -> None:
    w = purchasing.world(admin_client)
    template = default_template(admin_client, "purchase_order")

    def terms(order: dict[str, Any]) -> tuple[str, bool]:
        resolved = preview(admin_client, template["id"], order["id"]).json()
        block = next(
            block
            for column in resolved["sections"]["pre_grid"]
            for block in column.get("blocks", [])
            if block.get("field") == "delivery_terms"
        )
        return block["value"], block.get("visible", True)

    assert terms(purchasing.standard_po(admin_client, w)) == ("", False)
    order = purchasing.standard_po(
        admin_client,
        w,
        incoterm_code="DAP",
        incoterm_version="2020",
        incoterm_location="Crewe",
    )
    assert terms(order) == ("DAP Crewe (Incoterms 2020)", True)


@pytest.mark.parametrize(
    "typed",
    [
        "1 Demo Park, Crewe, Cheshire, ZZ99 1AA",
        "1 Demo Park,\nCrewe,\n\nCheshire,\nZZ99 1AA",
    ],
)
def test_DOC_49_warehouse_address_prints_one_part_per_line(
    admin_client: TestClient, platform_engine: Engine, typed: str
) -> None:
    order = purchasing.standard_po(admin_client, purchasing.world(admin_client))
    template = default_template(admin_client, "purchase_order")
    with platform_engine.begin() as connection:
        connection.execute(text("UPDATE warehouse SET address = :typed"), {"typed": typed})
    addresses = preview(admin_client, template["id"], order["id"]).json()["sections"]["pre_grid"]
    assert [column["blocks"][0]["text"] for column in addresses[:3]] == [
        "Supplier",
        "Deliver to",
        "Send invoices to",
    ]
    assert addresses[1]["blocks"][2]["value"] == "1 Demo Park\nCrewe\nCheshire\nZZ99\u00a01AA"


def test_DOC_49_columns_narrower_than_the_page_start_at_the_left() -> None:
    block = {"kind": "text", "text": "Supplier", "width_pct": 100}
    column = {"kind": "column", "width_pct": 32, "blocks": [block]}
    for row in ([column], [column, column]):
        assert _row_flowables(row, 300, None)[0].hAlign == "LEFT"
