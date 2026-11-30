import frappe

SETTINGS = "Webshop Settings"


def execute():
	"""Enable checkout only when the site already has a Payment Gateway Account.

	Native Webshop needs the account currency to resolve the debtor account.
	Creating or guessing one here would change accounting configuration, so the
	site owner configures it explicitly first.
	"""
	settings = frappe.get_doc(SETTINGS)
	if settings.enable_checkout:
		return

	account = settings.payment_gateway_account
	if not account or not frappe.db.exists("Payment Gateway Account", account):
		frappe.log_error(
			title="Webshop checkout not enabled",
			message=(
				"Set Webshop Settings.payment_gateway_account to an existing "
				"Payment Gateway Account, then run bench migrate again."
			),
		)
		return

	frappe.db.set_single_value(SETTINGS, "enable_checkout", 1)
