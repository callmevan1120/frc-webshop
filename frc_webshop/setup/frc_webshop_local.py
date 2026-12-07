# Copyright (c) 2026, Muhammad Yusuf Tri Daryanto
# License: MIT

"""Idempotent local Webshop setup for the 48 FRC Customers on erp.localhost."""

from __future__ import annotations

import os
import re

import frappe
from frappe.utils.user import add_role

SITE = "erp.localhost"
COMPANY = "PT. JUARA ROTI INDONESIA"
FRC_GROUP = "Outlet Franchise"
POLICY_FIELD = "custom_payment_release_policy"
INVOICE_CREATED = "Invoice Created"
LEGACY = "Legacy (No Gate)"
# Harga ikut Customer -> Default Price List; ini hanya default site-wide.
PRICE_LIST_ENV = "FRC_WEBSHOP_PRICE_LIST"
PAYMENT_GATEWAY = "Manual"
HOME_PAGE = "/all-products"
WEB_ITEMS = {
	"PJ260010": "Gudang Barang Jadi - JURI",
}
PASSWORD_ENV = "W55_FRC_PASSWORD"


def setup(password: str | None = None, price_list: str | None = None) -> dict:
	"""Configure Webshop, portal users, policies, and published items."""
	_guard_site()
	password = password or os.environ.get(PASSWORD_ENV)
	if not password:
		raise ValueError(f"Set {PASSWORD_ENV} or pass password= to setup().")
	price_list = price_list or os.environ.get(PRICE_LIST_ENV)
	if not price_list:
		raise ValueError(f"Set {PRICE_LIST_ENV} or pass price_list= to setup().")

	settings = frappe.get_doc("Webshop Settings")
	settings.update(
		{
			"enabled": 1,
			"enable_checkout": 1,
			"save_quotations_as_draft": 0,
			"price_list": price_list,
			"company": COMPANY,
		}
	)
	settings.payment_gateway_account = _ensure_payment_gateway_account(settings)
	settings.flags.ignore_permissions = True
	settings.save()

	frcs = _frc_customers()
	for customer in frcs:
		_ensure_policy(customer["name"])
		email = _email(customer["name"])
		_ensure_user(email, _first_name(customer["customer_name"]), password)
		_ensure_contact(email, _first_name(customer["customer_name"]), customer["name"])
		_ensure_portal_user(customer["name"], email)
	_ensure_customer_home_page()
	_publish_items()
	frappe.db.commit()
	return {"frc_customers": len(frcs), "web_items": len(WEB_ITEMS)}


def teardown() -> dict:
	"""Undo the local FRC Webshop setup. Keeps native documents untouched."""
	_guard_site()
	frcs = _frc_customers()
	for customer in frcs:
		email = _email(customer["name"])
		_ensure_portal_user_removed(customer["name"], email)
		frappe.db.set_value("Customer", customer["name"], POLICY_FIELD, LEGACY)
		for doctype, filters in (
			("Contact", {"email_id": email}),
			("User", {"email": email}),
		):
			for name in frappe.get_all(doctype, filters=filters, pluck="name"):
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
	for item_code in WEB_ITEMS:
		for name in frappe.get_all("Website Item", filters={"item_code": item_code}, pluck="name"):
			frappe.delete_doc("Website Item", name, force=True, ignore_permissions=True)
	settings = frappe.get_doc("Webshop Settings")
	settings.update({"enabled": 0, "price_list": None})
	settings.flags.ignore_permissions = True
	settings.save()
	frappe.db.commit()
	return {"frc_customers": len(frcs)}


def _guard_site() -> None:
	if frappe.local.site != SITE:
		raise RuntimeError(f"Refusing to change Webshop on {frappe.local.site}; expected {SITE}.")


def _frc_customers() -> list[dict]:
	rows = frappe.get_all(
		"Customer",
		filters={"customer_group": FRC_GROUP},
		fields=["name", "customer_name"],
		limit=100,
	)
	return [row for row in rows if row["customer_name"].endswith("(FRC)")]


def _email(customer_name: str) -> str:
	digits = re.sub(r"\D", "", customer_name)
	return f"frc{digits}@erp.local"


def _first_name(customer_name: str) -> str:
	return customer_name.replace("(FRC)", "").strip()[:40] or "FRC"


def _ensure_user(email: str, first_name: str, password: str) -> None:
	if not frappe.db.exists("User", email):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": first_name,
				"user_type": "Website User",
				"send_welcome_email": 0,
				"new_password": password,
			}
		)
		user.insert(ignore_permissions=True)
	else:
		user = frappe.get_doc("User", email)
		user.new_password = password
		user.flags.ignore_permissions = True
		user.save()
	# Website User login memakai get_route(User.default_app) sebagai home_page.
	# frc_webshop -> /all-products, sehingga FRC tidak dilempar ke /apps -> /desk (403).
	if frappe.db.get_value("User", email, "default_app") != "frc_webshop":
		frappe.db.set_value("User", email, "default_app", "frc_webshop")
	add_role(email, "Customer")


def _ensure_contact(email: str, first_name: str, customer_name: str) -> None:
	existing = frappe.get_all(
		"Contact",
		filters={"email_id": email},
		fields=["name"],
		limit=5,
	)
	if existing:
		contact = frappe.get_doc("Contact", existing[0]["name"])
		if not any(link.link_name == customer_name for link in contact.links):
			contact.append("links", {"link_doctype": "Customer", "link_name": customer_name})
			contact.flags.ignore_permissions = True
			contact.save()
		return
	contact = frappe.get_doc(
		{
			"doctype": "Contact",
			"first_name": first_name,
			"email_ids": [{"email_id": email, "is_primary": 1}],
			"links": [{"link_doctype": "Customer", "link_name": customer_name}],
		}
	)
	contact.insert(ignore_permissions=True, ignore_mandatory=True)


def _ensure_portal_user(customer_name: str, email: str) -> None:
	if frappe.db.exists("Portal User", {"parent": customer_name, "user": email}):
		return
	customer = frappe.get_doc("Customer", customer_name)
	customer.append("portal_users", {"user": email})
	customer.flags.ignore_permissions = True
	customer.flags.ignore_mandatory = True
	customer.save()


def _ensure_portal_user_removed(customer_name: str, email: str) -> None:
	for name in frappe.get_all(
		"Portal User", filters={"parent": customer_name, "user": email}, pluck="name"
	):
		frappe.delete_doc("Portal User", name, force=True, ignore_permissions=True)


def _publish_items() -> None:
	for item_code, warehouse in WEB_ITEMS.items():
		item_name = frappe.db.get_value("Item", item_code, "item_name")
		existing = frappe.get_all(
			"Website Item", filters={"item_code": item_code}, fields=["name"], limit=1
		)
		if existing:
			doc = frappe.get_doc("Website Item", existing[0]["name"])
			doc.update({"published": 1, "website_warehouse": warehouse})
			doc.flags.ignore_permissions = True
			doc.save()
			continue
		frappe.get_doc(
			{
				"doctype": "Website Item",
				"web_item_name": item_name,
				"item_code": item_code,
				"website_warehouse": warehouse,
				"published": 1,
			}
		).insert(ignore_permissions=True)


def _ensure_policy(customer_name: str) -> None:
	current = frappe.db.get_value("Customer", customer_name, POLICY_FIELD)
	if current in (None, "", "Full Payment"):
		frappe.db.set_value("Customer", customer_name, POLICY_FIELD, INVOICE_CREATED)


def _ensure_customer_home_page() -> None:
	if frappe.db.get_value("Role", "Customer", "home_page") == HOME_PAGE:
		frappe.db.set_value("Role", "Customer", "home_page", "")
	if frappe.db.get_single_value("Website Settings", "home_page") == HOME_PAGE:
		frappe.db.set_single_value("Website Settings", "home_page", "")


def _ensure_payment_gateway_account(settings) -> str | None:
	if settings.payment_gateway_account and frappe.db.exists(
		"Payment Gateway Account", settings.payment_gateway_account
	):
		return settings.payment_gateway_account
	company = settings.company
	if not company:
		return None

	gateway = frappe.db.get_value("Payment Gateway", {"gateway": PAYMENT_GATEWAY}, "name")
	if not gateway:
		gateway = frappe.get_doc(
			{"doctype": "Payment Gateway", "gateway": PAYMENT_GATEWAY}
		).insert(ignore_permissions=True).name

	account = frappe.db.get_value(
		"Payment Gateway Account",
		{"company": company, "payment_gateway": gateway, "is_default": 1},
		"name",
	)
	if account:
		return account

	bank = frappe.db.get_value(
		"Account",
		{"company": company, "account_type": "Bank", "is_group": 0, "account_currency": "IDR"},
		"name",
	)
	if not bank:
		bank = frappe.db.get_value(
			"Account", {"company": company, "account_type": "Cash", "is_group": 0}, "name"
		)
	if not bank:
		return None

	return (
		frappe.get_doc(
			{
				"doctype": "Payment Gateway Account",
				"payment_gateway": gateway,
				"payment_account": bank,
				"company": company,
				"is_default": 1,
			}
		)
		.insert(ignore_permissions=True)
		.name
	)
