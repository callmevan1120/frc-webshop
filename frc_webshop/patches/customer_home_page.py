import frappe

HOME_PAGE = "/all-products"
APP = "frc_webshop"


def execute():
	"""Land Customer portal users on the storefront, not /apps or /desk."""
	if frappe.db.exists("Role", "Customer"):
		frappe.db.set_value("Role", "Customer", "home_page", HOME_PAGE)

	if frappe.db.get_single_value("Website Settings", "home_page") != HOME_PAGE:
		frappe.db.set_single_value("Website Settings", "home_page", HOME_PAGE)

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
