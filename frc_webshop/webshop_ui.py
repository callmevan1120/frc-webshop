import json
from contextlib import contextmanager

import frappe
from frappe import _

ALLOWED_DOCTYPES = {"Quotation", "Sales Invoice", "Sales Order"}
LIST_DOCTYPES = {"Quotation", "Sales Invoice"}


@contextmanager
def _memoize_cart_lookups():
    """Resolve the party and price list once per listing request.

    webshop calls get_party() and _set_price_list() for every product, and both
    reload the Customer (plus its debtors account) from the database. That is
    ~40 redundant round-trips per 48-item page.
    """
    from webshop.webshop.shopping_cart import cart, product_info

    original_party = cart.get_party
    original_price_list = cart._set_price_list
    parties, price_lists = {}, {}

    def get_party(user=None):
        key = user or frappe.session.user
        if key not in parties:
            parties[key] = original_party(user)
        return parties[key]

    def set_price_list(cart_settings, quotation=None):
        key = quotation.name if quotation else None
        if key not in price_lists:
            price_lists[key] = original_price_list(cart_settings, quotation)
        return price_lists[key]

    cart.get_party = product_info.get_party = get_party
    cart._set_price_list = product_info._set_price_list = set_price_list
    try:
        yield
    finally:
        cart.get_party = product_info.get_party = original_party
        cart._set_price_list = product_info._set_price_list = original_price_list


@frappe.whitelist(allow_guest=True)
def get_product_filter_data(query_args=None):
    """Keep All Products prices on the same UOM as the shopping cart."""
    with _memoize_cart_lookups():
        return _get_product_filter_data(query_args)


def _get_product_filter_data(query_args=None):
    from erpnext.stock.get_item_details import get_item_details
    from frappe.utils import escape_html, fmt_money
    from webshop.webshop.api import get_product_filter_data as original
    from webshop.webshop.doctype.webshop_settings.webshop_settings import (
        get_shopping_cart_settings,
    )
    from webshop.webshop.shopping_cart.cart import (
        _set_price_list,
        get_party,
        system_permissions,
    )

    result = original(query_args=query_args)
    items = (result or {}).get("items") or []
    cart_settings = get_shopping_cart_settings()
    if not items or not cart_settings.enabled or not cart_settings.show_price:
        return result

    price_list = cart_settings.price_list
    customer = None
    if frappe.session.user != "Guest":
        price_list = _set_price_list(cart_settings, None) or price_list
        party = get_party()
        customer = party.get("name") if party else None
    if not price_list:
        return result

    codes = list({item["item_code"] for item in items if item.get("item_code")})
    item_meta = {
        row.name: row
        for row in frappe.get_all(
            "Item",
            filters={"name": ["in", codes]},
            fields=["name", "sales_uom", "stock_uom"],
            limit=0,
        )
    }

    currency = frappe.get_cached_value("Price List", price_list, "currency")

    for item in items:
        meta = item_meta.get(item.get("item_code"))
        if not meta:
            continue
        uom = meta.sales_uom or meta.stock_uom
        args = {
            "item_code": item["item_code"],
            "uom": uom,
            "price_list": price_list,
            "company": cart_settings.company,
            "doctype": "Quotation",
            "conversion_rate": 1,
            "qty": 1,
        }
        if customer:
            args["customer"] = customer
        try:
            with system_permissions():
                detail = get_item_details(args)
        except Exception:
            item["formatted_price"] = ""
            continue
        price = detail.get("price_list_rate") or detail.get("rate")
        if not price:
            # The cart will price this line at zero, so showing the listing price would lie.
            item["formatted_price"] = ""
            continue
        unit = '<span class="frc-unit"> / {0}</span>'.format(escape_html(uom)) if uom else ""
        item["formatted_price"] = (
            fmt_money(price, currency=detail.get("currency") or currency) + unit
        )
        item["price_list_rate"] = price

    return result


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
