import frappe

# Items hidden by the old name/group rules still carry published_in_website=1,
# so the checkbox-driven catalogue would publish them again. Whatever was already
# hidden keeps its hidden state; the admin can tick it again on purpose.
def execute():
	for row in frappe.get_all(
		"Item",
		filters={"published_in_website": 1},
		fields=["name"],
		limit_page_length=0,
	):
		website_item = frappe.db.get_value(
			"Website Item", {"item_code": row.name}, "published"
		)
		if website_item == 0:
			frappe.db.set_value(
				"Item", row.name, "published_in_website", 0, update_modified=False
			)
