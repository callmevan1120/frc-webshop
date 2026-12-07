import frappe

from frc_webshop.setup.publish_storefront_items import _frc_warehouse

# A Website Item created by hand has no warehouse, so the listing treats the
# item as out of stock and hides its card. Fill the warehouse once.
def execute():
	for row in frappe.get_all(
		"Website Item",
		filters={"published": 1, "website_warehouse": ["is", "not set"]},
		fields=["name", "item_code"],
		limit_page_length=0,
	):
		warehouse = _frc_warehouse(row.item_code)
		if warehouse:
			frappe.db.set_value(
				"Website Item", row.name, "website_warehouse", warehouse
			)
