import frappe

APP = "frc_webshop"


def execute():
	"""Land Customer portal users on the storefront, not /apps or /desk.

	The redirect is keyed to an FRC portal user, not the raw Customer role:
	staff accounts may carry the Customer role too. Website Settings.home_page
	stays a site-wide fallback so staff keep their normal desk/portal landing.
	"""
	users = frappe.get_all(
		"Has Role",
		filters={"role": "Customer", "parenttype": "User"},
		pluck="parent",
		distinct=True,
	)
	for user in users:
		if frappe.db.get_value("User", user, "user_type") != "Website User":
			continue
		if frappe.db.get_value("User", user, "default_app") != APP:
			frappe.db.set_value("User", user, "default_app", APP, update_modified=False)
			frappe.clear_cache(user=user)

	frappe.clear_cache()
