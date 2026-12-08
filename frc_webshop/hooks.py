app_name = "frc_webshop"
app_title = "FRC Webshop"
app_publisher = "Muhammad Yusuf Tri Daryanto"
app_description = "Custom FRC storefront UI on ERPNext Webshop"
app_email = "ropierpnext@gmail.com"
app_license = "mit"

required_apps = ["erpnext"]

# User.default_app = frc_webshop resolves here, so portal login lands on the catalog.
add_to_apps_screen = [
	{
		"name": "frc_webshop",
		"title": "FRC Webshop",
		"route": "/all-products",
	},
]

before_request = [
	"frc_webshop.webshop_shell.allow_admin_invoice_detail",
	"frc_webshop.webshop_shell.redirect_frc_from_desk",
]

doc_events = {
	"Item": {
		"on_update": "frc_webshop.setup.publish_storefront_items.sync_item_to_storefront"
	},
	"Quotation": {
		"before_submit": "frc_webshop.checkout.validate_shopping_cart_quotation"
	},
	"Sales Order": {
		"before_insert": "frc_webshop.sales_order.default_delivery_date"
	},
}

override_whitelisted_methods = {
	"webshop.webshop.api.get_product_filter_data": "frc_webshop.webshop_ui.get_product_filter_data",
	"webshop.webshop.shopping_cart.cart.place_order": "frc_webshop.checkout.place_order",
}

doctype_js = {
	"Sales Order": "public/js/sales_order.js",
}

web_include_css = "/assets/frc_webshop/css/frc-webshop.css?v=60"
web_include_js = "/assets/frc_webshop/js/frc-webshop.js?v=60"

get_website_user_home_page = [
	"frc_webshop.webshop_shell.get_website_user_home_page"
]

after_migrate = [
	"frc_webshop.setup.publish_storefront_items.publish_storefront_items"
]

update_website_context = [
	"frc_webshop.webshop_shell.enable_portal_sidebar",
	"frc_webshop.webshop_shell.close_orders_route",
	"frc_webshop.webshop_shell.hide_order_pay_button",
]

page_renderer = [
	"frc_webshop.webshop_shell.OrdersAccessRedirect",
	"frc_webshop.webshop_shell.StorefrontLoginRedirect",
	"frc_webshop.webshop_shell.InvoiceAccessRedirect",
]
