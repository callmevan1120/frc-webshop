import frappe

APP = "frc_webshop"


def execute():
	"""Point FRC portal users at the storefront app, not warehouse_app."""
	portal_users = frappe.get_all(
		"Portal User",
		filters={"parenttype": "Customer"},
		fields=["user", "parent"],
	)
	for row in portal_users:
		customer_name = frappe.db.get_value("Customer", row.parent, "customer_name") or ""
		if not customer_name.endswith("(FRC)"):
			continue
		if frappe.db.get_value("User", row.user, "default_app") != APP:
			frappe.db.set_value(
				"User", row.user, "default_app", APP, update_modified=False
			)
			frappe.clear_cache(user=row.user)

	frappe.clear_cache()
