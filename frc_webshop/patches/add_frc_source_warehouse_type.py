import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

SPEC = {
	"dt": "Webshop Settings",
	"fieldname": "frc_source_warehouse_type",
	"label": "FRC Source Warehouse Type",
	"fieldtype": "Link",
	"options": "Warehouse Type",
	"insert_after": "payment_gateway_account",
	"description": "Warehouses with this type may supply FRC Shopping Cart orders. Empty = use the warehouses assigned to published Website Items.",
}


def execute():
	create_custom_fields({"Webshop Settings": [SPEC]}, update=True)
	frappe.clear_cache(doctype="Webshop Settings")
