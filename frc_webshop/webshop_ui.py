import json

import frappe
from frappe import _

ALLOWED_DOCTYPES = {"Quotation", "Sales Invoice", "Sales Order"}
LIST_DOCTYPES = {"Quotation", "Sales Invoice"}


@frappe.whitelist(methods=["GET", "POST"])
def get_webshop_item_uoms(doctype: str, name: str) -> dict:
    """Return item rows and header meta for a portal transaction."""
    if doctype not in ALLOWED_DOCTYPES:
        frappe.throw(_("Not Permitted"), frappe.PermissionError)

    doc = frappe.get_doc(doctype, name)
    if not frappe.has_website_permission(doc):
        frappe.throw(_("Not Permitted"), frappe.PermissionError)

    meta = {
        "owner": doc.owner,
        "customer_name": doc.customer_name,
        "status": doc.status,
        "docstatus": doc.docstatus,
        "transaction_date": doc.get("transaction_date"),
        "creation": doc.creation,
        "modified": doc.modified,
        "grand_total": doc.grand_total,
    }
    if doctype == "Sales Invoice":
        meta.update({
            "posting_date": doc.posting_date,
            "due_date": doc.due_date,
            "outstanding_amount": doc.outstanding_amount,
        })
    elif doctype == "Sales Order":
        meta.update({
            "delivery_date": doc.delivery_date,
            "per_delivered": doc.per_delivered,
            "per_billed": doc.per_billed,
        })

    return {
        "items": [
            {"item_code": row.item_code, "item_name": row.item_name, "uom": row.uom,
             "qty": row.qty, "rate": row.rate, "amount": row.amount}
            for row in doc.items
            if row.uom
        ],
        "meta": meta,
    }


def _quotation_pipeline(quote_name: str) -> list[bool]:
    """Stages after Quotation, based on submitted linked documents."""
    orders = frappe.get_all(
        "Sales Order Item",
        filters={"prevdoc_docname": quote_name, "docstatus": 1},
        pluck="parent",
        distinct=True,
        ignore_permissions=True,
    )
    if not orders:
        return [True, False, False, False]

    invoiced = frappe.get_all(
        "Sales Invoice Item",
        filters={"sales_order": ["in", orders], "docstatus": 1},
        pluck="parent",
        limit=1,
        ignore_permissions=True,
    )
    delivered = frappe.get_all(
        "Delivery Note Item",
        filters={"against_sales_order": ["in", orders], "docstatus": 1},
        pluck="parent",
        limit=1,
        ignore_permissions=True,
    )
    return [True, True, bool(invoiced), bool(delivered)]


@frappe.whitelist(methods=["GET", "POST"])
def get_webshop_transaction_meta(doctype: str, names=None) -> list[dict]:
    """Return summary rows the portal list may show for this user."""
    if doctype not in LIST_DOCTYPES:
        frappe.throw(_("Not Permitted"), frappe.PermissionError)

    if isinstance(names, str):
        try:
            names = json.loads(names)
        except ValueError:
            names = [names]
    if not isinstance(names, list):
        names = []

    user = frappe.session.user
    is_website_user = frappe.get_cached_value("User", user, "user_type") == "Website User"
    rows = []
    for name in names[:50]:
        if not isinstance(name, str) or not frappe.db.exists(doctype, name):
            continue
        doc = frappe.get_doc(doctype, name)
        allowed = (
            frappe.has_website_permission(doc) if is_website_user else doc.has_permission("read")
        )
        if not allowed:
            continue
        row = {
            "name": doc.name,
            "status": doc.status,
            "docstatus": doc.docstatus,
            "grand_total": doc.grand_total,
            "transaction_date": doc.get("transaction_date"),
        }
        if doctype == "Quotation":
            row["pipeline"] = _quotation_pipeline(doc.name)
        elif doctype == "Sales Invoice":
            row["posting_date"] = doc.posting_date
        rows.append(row)
    return rows
