# Copyright (c) 2026, Muhammad Yusuf Tri Daryanto
# License: MIT

import frappe
import frappe.defaults
from erpnext.selling.doctype.quotation.quotation import _make_sales_order
from frappe import _
from frappe.utils import cint, flt

from webshop.webshop.doctype.webshop_settings.webshop_settings import (
	get_shopping_cart_settings,
)
from webshop.webshop.shopping_cart.cart import _get_cart_quotation, system_permissions
from webshop.webshop.utils.product import get_web_item_qty_in_stock

FRC_GROUP = "Outlet Franchise"
FRC_SUFFIX = "(FRC)"


def validate_shopping_cart_quotation(doc, method=None):
	if doc.order_type != "Shopping Cart":
		return
	if not doc.items:
		frappe.throw("Keranjang kosong.")
	_require_frc_customer(doc)

	settings = get_shopping_cart_settings()
	for item in doc.items:
		if flt(item.rate) <= 0:
			frappe.throw(f"Item {item.item_code} belum punya harga. Hubungi sales.")
		_ensure_stock(item, settings)


def _require_frc_customer(doc):
	if doc.quotation_to != "Customer":
		frappe.throw("Checkout hanya untuk customer FRC.")
	customer = frappe.db.get_value(
		"Customer", doc.party_name, ["customer_group", "customer_name"], as_dict=True
	)
	if (
		not customer
		or customer.customer_group != FRC_GROUP
		or not (customer.customer_name or "").endswith(FRC_SUFFIX)
	):
		frappe.throw("Checkout hanya untuk customer FRC.")


def _ensure_stock(item, settings):
	if cint(settings.allow_items_not_in_stock):
		return
	if not frappe.db.get_value("Item", item.item_code, "is_stock_item"):
		return
	stock = get_web_item_qty_in_stock(item.item_code, "website_warehouse")
	if not cint(stock.in_stock) or flt(item.qty) > flt(stock.stock_qty):
		frappe.throw(f"Stok {item.item_code} tidak cukup.")


# Mirrors webshop's place_order, but FRC orders may be placed without an address.
# Recheck when the webshop app is upgraded.
@frappe.whitelist()
def place_order():
	quotation = _get_cart_quotation()
	cart_settings = frappe.get_cached_doc("Webshop Settings")
	quotation.company = cart_settings.company

	quotation.flags.ignore_permissions = True
	with system_permissions():
		quotation.submit()

	if quotation.quotation_to == "Lead" and quotation.party_name:
		frappe.defaults.set_user_default("company", quotation.company)

	with system_permissions():
		sales_order = frappe.get_doc(
			_make_sales_order(quotation.name, ignore_permissions=True)
		)
	sales_order.payment_schedule = []

	if not cint(cart_settings.allow_items_not_in_stock):
		for item in sales_order.get("items"):
			item.warehouse = frappe.db.get_value(
				"Website Item", {"item_code": item.item_code}, "website_warehouse"
			)
			is_stock_item = frappe.db.get_value("Item", item.item_code, "is_stock_item")
			if is_stock_item:
				item_stock = get_web_item_qty_in_stock(item.item_code, "website_warehouse")
				if not cint(item_stock.in_stock):
					frappe.throw(_("{0} Not in Stock").format(item.item_code))
				if item.qty > item_stock.stock_qty:
					frappe.throw(
						_("Only {0} in Stock for item {1}").format(
							item_stock.stock_qty, item.item_code
						)
					)

	sales_order.flags.ignore_permissions = True
	with system_permissions():
		sales_order.insert()
		sales_order.submit()

	if hasattr(frappe.local, "cookie_manager"):
		frappe.local.cookie_manager.delete_cookie("cart_count")

	return sales_order.name
