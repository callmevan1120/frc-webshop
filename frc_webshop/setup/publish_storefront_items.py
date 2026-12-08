"""Keep the FRC webshop catalogue in step with the per-item webshop checkbox."""

import os

import frappe

APP_NAME = "frc_webshop"
PAGE_SIZE = 48


def _frc_warehouses() -> list[str]:
	"""Warehouses FRC orders ship from, as tagged in Webshop Settings.

	Read through the cart's own lookup so the warehouse type lives in one place.
	The cart falls back to the warehouses of published Website Items when the
	type is unset; the catalogue must not, or ticking would silently accept a
	warehouse the old catalogue happened to use.
	"""
	from frc_webshop.checkout import FRC_SOURCE_TYPE_FIELD, get_frc_source_warehouses

	if not frappe.get_cached_doc("Webshop Settings").get(FRC_SOURCE_TYPE_FIELD):
		return []
	return get_frc_source_warehouses()


def _frc_warehouse(item_code: str, warehouses: list[str] | None = None) -> str | None:
	"""First FRC warehouse holding stock for this item; None when it has none."""
	warehouses = _frc_warehouses() if warehouses is None else warehouses
	if not warehouses:
		return None
	for row in frappe.get_all(
		"Bin",
		filters={
			"item_code": item_code,
			"actual_qty": [">", 0],
			"warehouse": ["in", warehouses],
		},
		fields=["warehouse"],
		limit=1,
	):
		return row.warehouse
	return None


def _image_url(item_code: str) -> str | None:
	path = frappe.get_app_path(
		APP_NAME, "public", "images", "products", f"{item_code}.png"
	)
	if os.path.exists(path):
		return f"/assets/{APP_NAME}/images/products/{item_code}.png"
	return None


def _website_item_name(item_code: str) -> str | None:
	return frappe.db.get_value("Website Item", {"item_code": item_code}, "name")


def _upsert_website_item(
	item_code: str, item_name: str, published: bool, clear_tick: bool = True
) -> None:
	"""Create the Website Item if missing, otherwise flip its published flag.

	`clear_tick=False` keeps the Item checkbox ticked, for hiding an item that
	stays wanted in the catalogue (a disabled Item). An existing Website Item
	also picks up a missing photo or a warehouse that cannot ship the item, so
	items published before that was set catch up on the next reconcile.
	"""
	name = _website_item_name(item_code)
	doc = (
		frappe.get_doc("Website Item", name)
		if name
		else frappe.new_doc("Website Item")
	)
	if not name:
		doc.item_code = item_code
		doc.web_item_name = item_name
		doc.published = 1
	save = not name
	current = doc.get("website_warehouse")
	if published and current and not _frc_warehouse(item_code, [current]):
		# An empty warehouse is not the only way to hide the card: a warehouse
		# that no longer holds the item is counted as out of stock too, so treat
		# it as missing and point it at a warehouse that can ship. A group
		# warehouse is kept, because the listing expands it to its children.
		if not frappe.get_cached_value("Warehouse", current, "is_group"):
			current = None
	if published and not current:
		warehouse = _frc_warehouse(item_code)
		if warehouse:
			doc.website_warehouse = warehouse
			save = True
	image = _image_url(item_code)
	if image and not doc.website_image:
		doc.website_image = image
		save = True
	if bool(doc.published) != published:
		doc.published = 1 if published else 0
		save = True
	if save:
		doc.flags.ignore_permissions = True
		_save_website_item(doc)
	if not published and clear_tick:
		# Website Item.validate always flags the item as published, so clear it again.
		frappe.db.set_value(
			"Item", item_code, "published_in_website", 0, update_modified=False
		)


def _has_selling_price(item_code: str, price_list: str) -> bool:
	"""True when the active list prices this item itself.

	Standard Selling is only a fallback: an item priced there alone would show
	an empty price and fail at checkout.
	"""
	# shortcut: valid_from/valid_upto diabaikan, upgrade kalau harga mulai bertanggal.
	return bool(
		frappe.db.exists(
			"Item Price",
			{"item_code": item_code, "price_list": price_list, "selling": 1},
		)
	)


def _publish_blocker(
	item_code: str,
	warehouses: list[str] | None = None,
) -> str | None:
	"""Why this item may not be listed; None when it may.

	Only a selling price in the active list and FRC stock can block a ticked
	item. Whether the item is also on a POS menu is irrelevant: POS reads POS
	Item Group, the storefront reads Website Item, so the two catalogues do not
	touch each other.
	"""
	price_list = frappe.get_cached_doc("Webshop Settings").price_list
	if price_list and not _has_selling_price(item_code, price_list):
		return (
			f"Item {item_code} belum punya harga jual di price list '{price_list}', "
			"jadi belum tampil di webshop. Isi Item Price dulu, lalu centang "
			"Tampilkan di Webshop lagi."
		)
	if not frappe.db.get_value("Item", item_code, "is_stock_item"):
		# Non-stock items carry no warehouse stock to check.
		return None
	warehouses = _frc_warehouses() if warehouses is None else warehouses
	if not warehouses:
		return (
			"Tipe gudang sumber FRC belum diatur di Webshop Settings "
			"(FRC Source Warehouse Type), jadi item belum bisa tampil di webshop."
		)
	if not _frc_warehouse(item_code, warehouses):
		return (
			f"Item {item_code} belum punya stok di gudang FRC, jadi belum tampil "
			"di webshop. Input stoknya dulu, lalu centang Tampilkan di Webshop lagi."
		)
	return None


def sync_item_to_storefront(doc, method=None) -> None:
	"""Item save keeps the storefront in step with the 'Tampilkan di Webshop' checkbox.

	The checkbox alone decides what is listed: ticking creates or publishes the
	Website Item, unticking hides it. A stock item cannot be listed before it has
	stock in an FRC warehouse, and the tick is cancelled with a reason the form
	shows too. A disabled Item stays ticked but is hidden until it is enabled
	again.
	"""
	website_item = _website_item_name(doc.name)
	ticked = bool(doc.get("published_in_website"))
	published = ticked and not doc.get("disabled")
	if published and not website_item:
		blocker = _publish_blocker(doc.name)
		if blocker:
			frappe.msgprint(blocker, indicator="orange", alert=True)
			# Notify so the open form shows the cancelled tick, not a stale 1.
			doc.db_set("published_in_website", 0, update_modified=False, notify=True)
			return
	if not published and not website_item:
		return
	_upsert_website_item(
		doc.name, doc.item_name, published, clear_tick=not ticked
	)


def _save_website_item(doc) -> None:
	previous = frappe.flags.in_import
	frappe.flags.in_import = True
	try:
		if doc.is_new():
			doc.insert()
		else:
			doc.save()
	finally:
		frappe.flags.in_import = previous


def get_storefront_items() -> list[dict]:
	"""Every enabled Item an admin ticked to show in the webshop."""
	return [
		{
			"name": row.name,
			"item_name": (row.item_name or row.name).strip(),
		}
		for row in frappe.get_all(
			"Item",
			filters={"published_in_website": 1, "disabled": 0},
			fields=["name", "item_name"],
			order_by="name asc",
			limit_page_length=0,
		)
	]


def ensure_page_size() -> None:
	settings = frappe.get_doc("Webshop Settings")
	if (settings.products_per_page or 0) < PAGE_SIZE:
		settings.products_per_page = PAGE_SIZE
		settings.flags.ignore_permissions = True
		settings.save()


def publish_storefront_items() -> int:
	"""Reconcile the catalogue with the ticked items; the after_migrate hook runs it."""
	ensure_page_size()
	warehouses = _frc_warehouses()
	published = 0
	for item in get_storefront_items():
		if _publish_blocker(item["name"], warehouses):
			continue
		_upsert_website_item(item["name"], item["item_name"], True)
		published += 1
	return published
