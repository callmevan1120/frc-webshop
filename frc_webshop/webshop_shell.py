import frappe
from frappe.website.page_renderers.redirect_page import RedirectPage

STOREFRONT_ROUTES = {"cart", "all-products"}
REDIRECT_HOME = "/all-products"


def is_frc_admin(user=None):
	user = user or frappe.session.user
	return user == "Administrator" or "System Manager" in frappe.get_roles(user)


def is_frc_customer(user=None, doctype="Sales Order"):
	user = user or frappe.session.user
	if user == "Guest":
		return False

	from erpnext.controllers.website_list_for_contact import get_customers_suppliers

	customers = get_customers_suppliers(doctype, user)[0] or []
	return bool(
		customers
		and frappe.db.exists(
			"Customer", {"name": ["in", customers], "customer_name": ["like", "%(FRC)%"]}
		)
	)


def allow_admin_invoice_detail():
	"""Webshop's order page only checks customer links; admins use role permission."""
	from erpnext.controllers import website_list_for_contact

	current = website_list_for_contact.has_website_permission
	if getattr(current, "_frc_admin_invoice", False):
		return

	def has_website_permission(doc, ptype, user, verbose=False):
		if (
			doc is not None
			and getattr(doc, "doctype", None) in ("Sales Invoice", "Sales Order")
			and is_frc_admin(user)
		):
			return doc.has_permission(ptype, user=user)
		return current(doc, ptype, user, verbose)

	has_website_permission._frc_admin_invoice = True
	website_list_for_contact.has_website_permission = has_website_permission


def enable_portal_sidebar(context):
	# Frappe calls this for every website page; gate on the exact storefront route.
	if getattr(frappe.local, "path", "") in STOREFRONT_ROUTES:
		return {"show_sidebar": True}


def is_frc_portal_user(user):
	customer = frappe.db.get_value(
		"Portal User", {"user": user, "parenttype": "Customer"}, "parent"
	)
	if not customer:
		return False
	customer_name = frappe.db.get_value("Customer", customer, "customer_name") or ""
	return customer_name.endswith("(FRC)")


def get_website_user_home_page(user):
	return REDIRECT_HOME if is_frc_portal_user(user) else None


def redirect_frc_from_desk():
	"""Keep FRC portal users out of /desk and /app, even when login targets /desk."""
	request = getattr(frappe.local, "request", None)
	path = getattr(request, "path", "") or ""
	if getattr(request, "method", "") != "GET":
		return
	if not (path in ("/desk", "/app") or path.startswith(("/desk/", "/app/"))):
		return

	user = frappe.session.user
	if user == "Guest" or frappe.db.get_value("User", user, "user_type") != "Website User":
		return
	if not is_frc_portal_user(user):
		return

	frappe.local.flags.redirect_location = REDIRECT_HOME
	raise frappe.Redirect


def hide_order_pay_button(context):
	"""Keep FRC Sales Orders read-only; admins keep their portal actions."""
	path = getattr(frappe.local, "path", "") or ""
	if (path == "orders" or path.startswith("orders/")) and not is_frc_admin():
		context["show_pay_button"] = False


def close_orders_route(context):
	"""Hide Orders from non-FRC users; FRC and admins keep their order history."""
	items = context.get("sidebar_items")
	if not items:
		return
	if is_frc_admin() or is_frc_customer():
		return
	context["sidebar_items"] = [
		item for item in items if item.get("route", "").rstrip("/") != "/orders"
	]


class StorefrontLoginRedirect(RedirectPage):
	"""Require login before showing the storefront catalog."""

	def __init__(self, path=None, http_status_code=None):
		path = (getattr(frappe.local, "path", "") or path or "").strip("/")
		super().__init__(path, 302)
		self.blocked = path == "all-products"

	def can_render(self):
		return self.blocked and frappe.session.user == "Guest"

	def render(self):
		frappe.flags.redirect_location = "/login?redirect-to=/all-products"
		return super().render()


class OrdersAccessRedirect(RedirectPage):
	"""Allow read-only Orders for FRC and admins; hide the route for everyone else."""

	def __init__(self, path=None, http_status_code=None):
		path = (getattr(frappe.local, "path", "") or path or "").strip("/")
		super().__init__(path, 302)
		self.blocked = path == "orders" or path.startswith("orders/")

	def can_render(self):
		return self.blocked and not self.has_access()

	def has_access(self):
		return is_frc_admin() or is_frc_customer()

	def render(self):
		frappe.flags.redirect_location = REDIRECT_HOME
		return super().render()


class InvoiceAccessRedirect(RedirectPage):
	"""Send non-FRC visitors away from /invoices before the page renders."""

	def __init__(self, path=None, http_status_code=None):
		path = (getattr(frappe.local, "path", "") or path or "").strip("/")
		super().__init__(path, 302)
		self.blocked = path == "invoices" or path.startswith("invoices/")

	def can_render(self):
		return self.blocked and not self.has_access()

	def has_access(self):
		if is_frc_admin():
			return True
		return is_frc_customer(doctype="Sales Invoice")

	def render(self):
		frappe.flags.redirect_location = REDIRECT_HOME
		return super().render()
