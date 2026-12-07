import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

SPEC = {
	"dt": "Item",
	"fieldname": "published_in_website",
	"label": "Tampilkan di Webshop",
	"fieldtype": "Check",
	"insert_after": "default_manufacturer_part_no",
	"description": "Centang untuk menampilkan item ini di katalog webshop FRC.",
	"read_only": 0,
	# webshop's own install sets depends_on on this same field, which hides it
	# until it is already checked. Clear it so the box can be ticked at all.
	"depends_on": "",
}


def execute():
	create_custom_fields({"Item": [SPEC]}, update=True)
	frappe.db.set_value(
		"Custom Field", "Item-published_in_website", "depends_on", ""
	)
	frappe.clear_cache(doctype="Item")
