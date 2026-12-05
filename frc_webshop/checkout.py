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
AUTO_SOURCE = "auto"
FRC_SOURCE_TYPE_FIELD = "frc_source_warehouse_type"


@frappe.whitelist(methods=["GET", "POST"])
def get_frc_source_warehouses(company=None):
	"""Return warehouses explicitly marked for FRC webshop orders."""
	settings = frappe.get_cached_doc("Webshop Settings")
	company = company or getattr(settings, "company", None)
	warehouse_type = getattr(settings, FRC_SOURCE_TYPE_FIELD, None)
	if not warehouse_type:
		return _website_source_warehouses(company)

	filters = {
		"warehouse_type": warehouse_type,
		"is_group": 0,
		"disabled": 0,
	}
	if company:
		filters["company"] = company
	return frappe.get_all(
		"Warehouse",
		filters=filters,
		pluck="name",
		order_by="name asc",
		limit=0,
		ignore_permissions=True,
	)


def _website_source_warehouses(company=None):
	"""Fallback: the warehouses already assigned to published Website Items."""
	warehouses = frappe.get_all(
		"Website Item",
		filters={"published": 1},
		pluck="website_warehouse",
		distinct=True,
		limit=0,
		ignore_permissions=True,
	)
	names = sorted({name for name in warehouses if name})
	if not names:
		return []

	filters = {"name": ["in", names], "is_group": 0, "disabled": 0}
	if company:
		filters["company"] = company
	return frappe.get_all(
		"Warehouse",
		filters=filters,
		pluck="name",
		order_by="name asc",
		limit=0,
		ignore_permissions=True,
	)


def pick_source_warehouse(
	item_code,
	qty,
	warehouses,
	preferred=None,
	allow_not_in_stock=False,
):
	"""Pick one FRC warehouse that can fill the line, preferring Website Item."""
	candidates = list(warehouses or [])
	preferred = preferred or _website_warehouse(item_code)
	if not candidates:
		candidates = [preferred] if preferred else []
	if not candidates:
		return None
	if preferred not in candidates:
		preferred = None

	if allow_not_in_stock or not _is_stock_item(item_code):
		return preferred or candidates[0]

	if preferred and _has_enough_stock(item_code, qty, preferred):
		return preferred
	for warehouse in candidates:
		if warehouse != preferred and _has_enough_stock(item_code, qty, warehouse):
			return warehouse
	return None


def require_source_warehouse(
	item_code,
	qty,
	warehouse,
	warehouses,
	allow_not_in_stock=False,
):
	"""Validate a manually selected FRC warehouse; never fall back silently."""
	candidates = list(warehouses or [])
	if not candidates:
		frappe.throw("Tipe gudang sumber FRC belum dikonfigurasi.")
	if warehouse not in candidates:
		frappe.throw(f"Gudang {warehouse or '-'} bukan gudang sumber FRC.")
	if allow_not_in_stock or not _is_stock_item(item_code):
		return warehouse
	if not _has_enough_stock(item_code, qty, warehouse):
		frappe.throw(f"Stok {item_code} tidak cukup di gudang {warehouse}.")
	return warehouse


def apply_source_warehouses(doc, source_warehouse=AUTO_SOURCE, warehouses=None):
	"""Assign item warehouses and set the header only when all lines agree."""
	source = source_warehouse or AUTO_SOURCE
	settings = frappe.get_cached_doc("Webshop Settings")
	changed = set()
	for item in getattr(doc, "items", None) or []:
		preferred = _website_warehouse(item.item_code) or getattr(
			item, "warehouse", None
		)
		if source == AUTO_SOURCE:
			selected = pick_source_warehouse(
				item.item_code,
				item.qty,
				warehouses,
				preferred=preferred,
				allow_not_in_stock=bool(cint(settings.allow_items_not_in_stock)),
			)
		else:
			selected = require_source_warehouse(
				item.item_code,
				item.qty,
				source,
				warehouses,
				allow_not_in_stock=bool(cint(settings.allow_items_not_in_stock)),
			)

		if not selected:
			frappe.throw(f"Stok {item.item_code} tidak cukup di gudang FRC mana pun.")
		item.warehouse = selected
		changed.add(selected)

	doc.set_warehouse = next(iter(changed)) if len(changed) == 1 else None
	return doc


@frappe.whitelist(methods=["GET", "POST"])
def change_source_warehouse(sales_order, source_warehouse=AUTO_SOURCE):
	"""Change source warehouse on a submitted Shopping Cart order before picking."""
	order = frappe.get_doc("Sales Order", sales_order)
	if not frappe.has_permission("Sales Order", "write", doc=sales_order):
		frappe.throw(_("Not Permitted"), frappe.PermissionError)

	_assert_source_change_allowed(order)
	apply_source_warehouses(
		order,
		source_warehouse,
		get_frc_source_warehouses(order.company),
	)

	for item in order.items:
		if item.warehouse:
			frappe.db.set_value(
				"Sales Order Item", item.name, "warehouse", item.warehouse
			)
	frappe.db.set_value("Sales Order", order.name, "set_warehouse", order.set_warehouse)
	order.add_comment(
		"Comment",
		"Source warehouse changed to {0}.".format(
			source_warehouse or AUTO_SOURCE
		),
	)
	frappe.clear_cache(doctype="Sales Order")
	return {
		"sales_order": order.name,
		"source": source_warehouse or AUTO_SOURCE,
		"set_warehouse": order.set_warehouse,
	}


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
		_ensure_stock(item, settings, doc.company)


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


def _ensure_stock(item, settings, company):
	if cint(settings.allow_items_not_in_stock):
		return
	if not _is_stock_item(item.item_code):
		return
	selected = pick_source_warehouse(
		item.item_code,
		item.qty,
		get_frc_source_warehouses(company),
	)
	if not selected:
		frappe.throw(f"Stok {item.item_code} tidak cukup.")


# Mirrors webshop's place_order, but FRC orders may be placed without an address.
# Recheck when the webshop app is upgraded.
@frappe.whitelist()
def place_order(source_warehouse=AUTO_SOURCE):
	quotation = _get_cart_quotation()
	cart_settings = frappe.get_cached_doc("Webshop Settings")
	quotation.company = cart_settings.company
	source = source_warehouse or AUTO_SOURCE

	if source == AUTO_SOURCE:
		frappe.throw("Pilih sumber gudang dulu sebelum checkout.")

	warehouses = get_frc_source_warehouses(quotation.company)
	for item in quotation.items:
		require_source_warehouse(
			item.item_code,
			item.qty,
			source,
			warehouses,
			allow_not_in_stock=bool(cint(cart_settings.allow_items_not_in_stock)),
		)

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
	apply_source_warehouses(
		sales_order,
		source,
		get_frc_source_warehouses(sales_order.company),
	)

	sales_order.flags.ignore_permissions = True
	with system_permissions():
		sales_order.insert()
		sales_order.submit()

	if hasattr(frappe.local, "cookie_manager"):
		frappe.local.cookie_manager.delete_cookie("cart_count")

	return sales_order.name


def _assert_source_change_allowed(doc):
	if cint(doc.docstatus) != 1 or doc.order_type != "Shopping Cart":
		frappe.throw("Hanya Sales Order Shopping Cart yang sudah submitted.")
	if flt(getattr(doc, "per_picked", 0)) or flt(getattr(doc, "per_delivered", 0)):
		frappe.throw("Source warehouse tidak bisa diganti setelah picking atau pengiriman.")
	if _has_open_fulfillment(doc.name):
		frappe.throw("Source warehouse tidak bisa diganti setelah picking atau pengiriman.")


def _has_open_fulfillment(sales_order):
	pick_lists = frappe.get_all(
		"Pick List Item",
		filters={"sales_order": sales_order},
		pluck="parent",
		distinct=True,
		limit=0,
		ignore_permissions=True,
	)
	if pick_lists and frappe.db.exists(
		"Pick List", {"name": ["in", pick_lists], "docstatus": ["<", 2]}
	):
		return True

	delivery_notes = frappe.get_all(
		"Delivery Note Item",
		filters={"against_sales_order": sales_order},
		pluck="parent",
		distinct=True,
		limit=0,
		ignore_permissions=True,
	)
	if delivery_notes and frappe.db.exists(
		"Delivery Note", {"name": ["in", delivery_notes], "docstatus": ["<", 2]}
	):
		return True

	return bool(
		frappe.db.exists(
			"Stock Reservation Entry",
			{
				"voucher_type": "Sales Order",
				"voucher_no": sales_order,
				"docstatus": ["<", 2],
			},
		)
	)


def _website_warehouse(item_code):
	warehouse = frappe.db.get_value(
		"Website Item", {"item_code": item_code}, "website_warehouse"
	)
	if warehouse:
		return warehouse
	template = frappe.db.get_value("Item", item_code, "variant_of")
	if not template:
		return None
	return frappe.db.get_value(
		"Website Item", {"item_code": template}, "website_warehouse"
	)


def _is_stock_item(item_code):
	return bool(cint(frappe.db.get_value("Item", item_code, "is_stock_item")))


def _has_enough_stock(item_code, qty, warehouse):
	stock = get_web_item_qty_in_stock(item_code, "website_warehouse", warehouse)
	return bool(cint(stock.in_stock)) and flt(stock.stock_qty) >= flt(qty)
