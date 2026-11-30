import frappe

HOME_PAGE = "/all-products"


def execute():
	"""Clear the old site-wide home page and role redirect.

	The FRC landing is resolved per user by the get_website_user_home_page
	hook (Portal User -> FRC Customer). Staff with the Customer role must not
	be sent to the storefront.
	"""
	if frappe.db.get_value("Role", "Customer", "home_page") == HOME_PAGE:
		frappe.db.set_value("Role", "Customer", "home_page", "")

	if frappe.db.get_single_value("Website Settings", "home_page") == HOME_PAGE:
		frappe.db.set_single_value("Website Settings", "home_page", "")

	frappe.clear_cache()
