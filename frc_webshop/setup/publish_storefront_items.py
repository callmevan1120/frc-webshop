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
	also picks up a missing photo, so items published before their photo was
	added catch up on the next reconcile.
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
		warehouse = _frc_warehouse(item_code)
		if warehouse:
			doc.website_warehouse = warehouse
	save = not name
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


def _pos_item_groups() -> set[str]:
	return {
		row.item_group
		for row in frappe.get_all(
			"POS Item Group", fields=["item_group"], limit_page_length=0
		)
	}


def _is_pos_item(item_code: str, pos_groups: set[str]) -> bool:
	group = frappe.db.get_value("Item", item_code, "item_group")
	while group:
		if group in pos_groups:
			return True
		group = frappe.db.get_value("Item Group", group, "parent_item_group")
	return False


def _publish_blocker(
	item_code: str,
	pos_groups: set[str] | None = None,
	warehouses: list[str] | None = None,
) -> str | None:
	"""Why this item may not be listed; None when it may."""
	pos_groups = _pos_item_groups() if pos_groups is None else pos_groups
	if _is_pos_item(item_code, pos_groups):
		return f"Item {item_code} termasuk menu POS, jadi tidak ditampilkan di webshop."
	if not frappe.db.get_value("Item", item_code, "is_stock_item"):
		# Non-stock items carry no warehouse stock to check.
		return None
	warehouses = _frc_warehouses() if warehouses is None else warehouses
	if not warehouses:
		return (
			"Tipe gudang sumber FRC belum diatur di Webshop Settings, "
			"jadi item belum bisa tampil di webshop."
		)
	if not _frc_warehouse(item_code, warehouses):
		return (
			f"Item {item_code} belum punya stok di gudang FRC, jadi belum tampil di webshop."
		)
	return None


def sync_item_to_storefront(doc, method=None) -> None:
	"""Item save keeps the storefront in step with the 'Tampilkan di Webshop' checkbox.

	The checkbox alone decides what is listed: ticking creates or publishes the
	Website Item, unticking hides it. POS menu items and items without FRC stock
	cannot be listed, and the checkbox is reset when refused. A disabled Item
	stays ticked but is hidden until it is enabled again.
	"""
	website_item = _website_item_name(doc.name)
	ticked = bool(doc.get("published_in_website"))
	published = ticked and not doc.get("disabled")
	if published and not website_item:
		blocker = _publish_blocker(doc.name)
		if blocker:
			frappe.msgprint(blocker, indicator="orange", alert=True)
			frappe.db.set_value(
				"Item", doc.name, "published_in_website", 0, update_modified=False
			)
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
	"""Reconcile the catalogue with the ticked items; run by the setup patches."""
	ensure_page_size()
	pos_groups = _pos_item_groups()
	warehouses = _frc_warehouses()
	published = 0
	for item in get_storefront_items():
		if _publish_blocker(item["name"], pos_groups, warehouses):
			continue
		_upsert_website_item(item["name"], item["item_name"], True)
		published += 1
	return published
