# Copyright (c) 2026, Muhammad Yusuf Tri Daryanto
# License: MIT

from frappe.utils import add_days, today

WEB_ORDER_TYPE = "Shopping Cart"


def default_delivery_date(doc, method=None):
	if getattr(doc, "order_type", None) != WEB_ORDER_TYPE:
		return
	if not doc.delivery_date:
		doc.delivery_date = add_days(today(), 1)
	for item in doc.items:
		if not item.delivery_date:
			item.delivery_date = doc.delivery_date
