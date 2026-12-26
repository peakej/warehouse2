"""Sales invoice documents (feature 28: DOC-39 to DOC-45).

Real invoice data in the shared design, the chosen company bank account, who may
choose it, and which invoices can be printed.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.domains.documents.render_pdf import render_pdf
from app.domains.finance.banking.models import BankAccount
from app.domains.platform.models import AuditEvent
from app.tests.documents.test_documents import (
    PASSWORD,
    _pdf_content_stream,
    create_template,
    default_template,
    find_blocks,
    seeded_layout,
)
from app.tests.documents.test_sales_acknowledgement import (
    attachment_count,
    preview,
    printed_fields,
    set_profile,
)
from app.tests.finance.test_banking import _create_bank, _make_gl_account
from app.tests.identity.conftest import create_user, sign_in
from app.tests.masterdata_helpers import idempotency_headers
from app.tests.sales.test_sales_invoices import (
    credit_line,
    inv_line,
    issue_credit_note,
    issue_invoice_ok,
    sales_world,
    shipped_order,
)

DOCUMENT_TYPE = "sales_invoice"
PROFILE_URL = "/api/v1/documents/company-profile"


def pdf_url(invoice_id: str) -> str:
    return f"/api/v1/documents/sales-invoices/{invoice_id}/document.pdf"


@pytest.fixture()
def invoice(admin_client: TestClient, doc_session: Session) -> dict[str, Any]:
    w = sales_world(admin_client, doc_session)
    order, shipment = shipped_order(admin_client, w)
    body = issue_invoice_ok(admin_client, order, [inv_line(order, shipment["lines"][0]["id"], "5")])
    return {**body, "order": order}


@pytest.fixture()
def bank(admin_client: TestClient, doc_session: Session) -> dict[str, Any]:
    gl_account_id = _make_gl_account(doc_session, "1015", "Invoice Bank")
    return _create_bank(admin_client, gl_account_id=gl_account_id, sort_code="010203")


def choose_bank(client: TestClient, bank_account_id: str | None) -> Any:
    etag = client.get(PROFILE_URL).headers["etag"]
    return client.patch(
        PROFILE_URL,
        json={"invoice_bank_account_id": bank_account_id},
        headers=idempotency_headers() | {"If-Match": etag},
    )


def test_DOC_39_invoice_prints_its_own_data_in_the_shared_design(
    admin_client: TestClient, doc_session: Session, invoice: dict[str, Any]
) -> None:
    set_profile(admin_client, company_name="Example Trading Ltd", phone="01632 960000")
    template = default_template(admin_client, DOCUMENT_TYPE)
    resolved = preview(admin_client, template["id"], invoice["id"]).json()

    fields = printed_fields(resolved)
    assert fields["document_number"] == invoice["document_number"]
    assert fields["sales_order_number"] == invoice["order"]["document_number"]
    assert fields["customer_name"] == invoice["customer_name"]
    assert fields["currency_code"] == "GBP"
    assert fields["due_date"] in fields["payment_request"]
    assert invoice["document_number"] in fields["payment_request"]
    assert fields["contact_line"].endswith("quoting the invoice number.")
    totals = find_blocks(resolved, "post_grid", "totals")[0]["rows"]
    assert [row["value"] for row in totals] == ["£50.00", "£10.00", "£60.00"]

    shared = seeded_layout(admin_client, "sales_order_acknowledgement")["sections"]
    layout = seeded_layout(admin_client, DOCUMENT_TYPE)["sections"]
    for section in ("page_header", "grid", "post_grid", "page_footer"):
        assert layout[section] == shared[section]

    generated = admin_client.post(pdf_url(invoice["id"]))
    assert generated.status_code == 200, generated.text
    assert generated.content.startswith(b"%PDF")
    listed = admin_client.get(f"/api/v1/records/sales_invoice/{invoice['id']}/attachments")
    names = [row["original_filename"] for row in listed.json()["data"]]
    assert names == [f"{invoice['document_number']}.pdf"]
    event = doc_session.execute(
        select(AuditEvent).where(AuditEvent.action == "document.pdf_generated")
    ).scalar_one()
    assert (event.entity_type, event.entity_id) == ("SALES_INVOICE", invoice["id"])


def test_DOC_40_chosen_bank_account_prints_on_invoices(
    admin_client: TestClient,
    doc_session: Session,
    invoice: dict[str, Any],
    bank: dict[str, Any],
) -> None:
    set_profile(admin_client, company_name="Example Trading Ltd")
    template = default_template(admin_client, DOCUMENT_TYPE)

    def printed() -> list[tuple[str, bool]]:
        resolved = preview(admin_client, template["id"], invoice["id"]).json()
        return [
            (block.get("value") or block.get("text"), block.get("visible", True))
            for block in resolved["sections"]["document_footer"]
            if block.get("field", "").startswith("bank_") or block.get("text") == "Bank details"
        ]

    # Until an account is chosen neither the heading nor the details print.
    assert [visible for _text, visible in printed()] == [False] * 4
    assert choose_bank(admin_client, bank["id"]).status_code == 200
    # The company name is the account holder, not our internal account name.
    assert printed() == [
        ("Bank details", True),
        ("Example Trading Ltd", True),
        ("01-02-03", True),
        ("12345678", True),
    ]
    sample = admin_client.get(f"/api/v1/documents/templates/{template['id']}/preview-data")
    assert "12345678" not in sample.text
    event = doc_session.execute(
        select(AuditEvent)
        .where(AuditEvent.action == "document.profile_updated")
        .order_by(AuditEvent.id.desc())
        .limit(1)
    ).scalar_one()
    assert event.after_values == {"invoice_bank_account_id": bank["id"]}

    # A closed account must not go out on an invoice.
    account = doc_session.get_one(BankAccount, uuid.UUID(bank["id"]))
    account.is_active = False
    doc_session.commit()
    refused = admin_client.post(pdf_url(invoice["id"]))
    assert refused.status_code == 409, refused.text
    assert "bank_account_inactive" in refused.text
    assert choose_bank(admin_client, None).status_code == 200
    assert admin_client.post(pdf_url(invoice["id"])).status_code == 200
    assert choose_bank(admin_client, bank["id"]).status_code == 422
    assert choose_bank(admin_client, str(uuid.uuid4())).status_code == 422


def test_DOC_41_choosing_the_bank_account_needs_the_reveal_permission(
    admin_client: TestClient,
    doc_session: Session,
    platform_engine: Engine,
    bank: dict[str, Any],
) -> None:
    create_user(
        doc_session,
        login="designer41",
        password=PASSWORD,
        permission_codes=["documents:design:edit", "accounting:bank:view"],
    )
    sign_in(admin_client, platform_engine, "designer41", PASSWORD)
    assert choose_bank(admin_client, bank["id"]).status_code == 403
    # The rest of the profile, sent with the setting unchanged, still saves.
    assert choose_bank(admin_client, None).status_code == 200
    set_profile(admin_client, company_name="Example Trading Ltd")


def test_DOC_42_only_a_live_invoice_prints_and_the_customer_template_applies(
    admin_client: TestClient,
    doc_session: Session,
    platform_engine: Engine,
    invoice: dict[str, Any],
) -> None:
    note = issue_credit_note(admin_client, invoice["id"], [credit_line(invoice, "1")])
    assert note.status_code == 201, note.text
    refused = admin_client.post(pdf_url(note.json()["id"]))
    assert refused.status_code == 409, refused.text
    assert admin_client.post(pdf_url(str(uuid.uuid4()))).status_code == 404

    own = create_template(
        admin_client,
        DOCUMENT_TYPE,
        "Own invoice",
        customer_id=invoice["customer_id"],
        is_default=True,
    )
    assert own.status_code == 201, own.text
    assert admin_client.post(pdf_url(invoice["id"])).status_code == 200
    event = doc_session.execute(
        select(AuditEvent).where(AuditEvent.action == "document.pdf_generated")
    ).scalar_one()
    after: Any = event.after_values
    assert after["template_id"] == own.json()["id"]

    create_user(
        doc_session, login="buyer42", password=PASSWORD, permission_codes=["sales:order:view"]
    )
    sign_in(admin_client, platform_engine, "buyer42", PASSWORD)
    assert admin_client.post(pdf_url(invoice["id"])).status_code == 403
    assert attachment_count(doc_session) == 1


def test_DOC_44_invoice_prints_its_terms_customer_vat_number_and_other_ways_to_pay(
    admin_client: TestClient,
    doc_session: Session,
    platform_engine: Engine,
    invoice: dict[str, Any],
) -> None:
    template = default_template(admin_client, DOCUMENT_TYPE)
    names = ("customer_vat_number", "payment_note", "invoice_terms")

    def printed() -> dict[str, str]:
        sections = preview(admin_client, template["id"], invoice["id"]).json()["sections"]
        blocks = [
            inner
            for section in ("pre_grid", "document_footer")
            for block in sections[section]
            for inner in (block.get("blocks") or [block])
        ]
        return {
            block["field"]: block["value"]
            for block in blocks
            if block.get("field") in names and block.get("visible", True)
        }

    # Nothing is promised or claimed until the company has written it.
    assert printed() == {}
    with platform_engine.begin() as connection:
        connection.execute(
            text("UPDATE customer SET vat_registration_number = 'GB 999 9999 73' WHERE id = :id"),
            {"id": invoice["customer_id"]},
        )
    set_profile(
        admin_client, invoice_terms="Payment within 30 days.", payment_note="Pay at example.com/pay"
    )
    assert printed() == {
        "customer_vat_number": "GB 999 9999 73",
        "payment_note": "Pay at example.com/pay",
        "invoice_terms": "Payment within 30 days.",
    }

    # Changing where customers pay needs the same permission as the bank account.
    create_user(
        doc_session,
        login="designer44",
        password=PASSWORD,
        permission_codes=["documents:design:edit"],
    )
    sign_in(admin_client, platform_engine, "designer44", PASSWORD)
    etag = admin_client.get(PROFILE_URL).headers["etag"]
    refused = admin_client.patch(
        PROFILE_URL,
        json={"payment_note": "Pay at example.com/other"},
        headers=idempotency_headers() | {"If-Match": etag},
    )
    assert refused.status_code == 403, refused.text
    set_profile(
        admin_client, invoice_terms="Payment within 14 days.", payment_note="Pay at example.com/pay"
    )


def _text_heights(pdf: bytes) -> list[tuple[str, float]]:
    """Each printed text with the height of its baseline above the page's foot."""
    found: list[tuple[str, float]] = []
    height, saved = 0.0, []
    pattern = (
        rb"(?m)^(?:(q)|(Q)|1 0 0 1 \S+ (\S+) cm|"
        rb"BT 1 0 0 1 \S+ (\S+) Tm.*?\((.*?)\) Tj.*)$"
    )
    for save, restore, move, line, words in re.findall(pattern, _pdf_content_stream(pdf)):
        if save:
            saved.append(height)
        elif restore:
            height = saved.pop()
        elif move:
            height += float(move)
        else:
            found.append((words.decode(), height + float(line)))
    return found


def test_DOC_45_page_number_is_level_with_the_document_number() -> None:
    def block(field: str, value: str, align: str) -> dict[str, Any]:
        shown = {"kind": "field", "field": field, "value": value, "align": align}
        return shown | {"width_pct": 50, "size_pt": 8}

    footer = [block("document_number", "SI-1", "left"), block("page_number", "", "right")]
    body = [
        block("reference", "A", "left"),
        {"kind": "page_break"},
        block("reference", "B", "left"),
    ]
    printed = _text_heights(render_pdf({"sections": {"grid": body, "page_footer": footer}}, None))
    numbers = [height for words, height in printed if words == "SI-1"]
    pages = [height for words, height in printed if words in ("Page 1 of 2", "Page 2 of 2")]
    assert len(numbers) == 2
    assert pages == pytest.approx(numbers, abs=0.01)
