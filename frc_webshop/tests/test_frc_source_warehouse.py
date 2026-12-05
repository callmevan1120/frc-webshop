from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

JURI = "Gudang Barang Jadi - JURI"
JAKARTA = "Gudang Jakarta - JURI"
COMPANY = "PT. JUARA ROTI INDONESIA"
WAREHOUSE_TYPE = "FRC Test"


class TestFrcSourceWarehouse(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        if not frappe.db.exists("Warehouse Type", WAREHOUSE_TYPE):
            frappe.get_doc(
                {
                    "doctype": "Warehouse Type",
                    "name": WAREHOUSE_TYPE,
                    "description": "Test-only FRC source type",
                }
            ).insert(ignore_permissions=True)

        for warehouse in (JURI, JAKARTA):
            frappe.db.set_value(
                "Warehouse",
                warehouse,
                "warehouse_type",
                WAREHOUSE_TYPE,
                update_modified=False,
            )
        frappe.db.set_single_value(
            "Webshop Settings", "frc_source_warehouse_type", WAREHOUSE_TYPE
        )
        frappe.clear_cache()

    def tearDown(self):
        frappe.clear_cache()
        super().tearDown()

    def test_settings_field_is_registered(self):
        self.assertTrue(
            frappe.get_meta("Webshop Settings").has_field(
                "frc_source_warehouse_type"
            )
        )

    def test_source_warehouses_are_scoped_to_the_configured_type(self):
        from frc_webshop.checkout import get_frc_source_warehouses

        self.assertEqual(
            set(get_frc_source_warehouses(COMPANY)), {JURI, JAKARTA}
        )

    def test_source_warehouses_fall_back_to_published_website_items(self):
        from frc_webshop.checkout import get_frc_source_warehouses

        frappe.db.set_single_value("Webshop Settings", "frc_source_warehouse_type", "")
        frappe.clear_cache()
        try:
            self.assertEqual(
                set(get_frc_source_warehouses(COMPANY)), {JURI, JAKARTA}
            )
        finally:
            frappe.db.set_single_value(
                "Webshop Settings", "frc_source_warehouse_type", WAREHOUSE_TYPE
            )
            frappe.clear_cache()

    def test_auto_prefers_website_warehouse_when_it_has_stock(self):
        from frc_webshop.checkout import pick_source_warehouse

        selected = pick_source_warehouse(
            "PJ260010", 100, [JURI, JAKARTA], preferred=JURI
        )
        self.assertEqual(selected, JURI)

    def test_auto_falls_back_to_another_frc_warehouse(self):
        from frc_webshop.checkout import pick_source_warehouse

        selected = pick_source_warehouse(
            "PJ260010", 500, [JURI, JAKARTA], preferred=JAKARTA
        )
        self.assertEqual(selected, JURI)

    def test_auto_rejects_when_no_single_warehouse_can_fill(self):
        from frc_webshop.checkout import pick_source_warehouse

        selected = pick_source_warehouse(
            "PJ260010", 999999, [JURI, JAKARTA], preferred=JURI
        )
        self.assertIsNone(selected)

    def test_validation_accepts_stock_from_another_frc_warehouse(self):
        from frc_webshop.checkout import _ensure_stock

        item = SimpleNamespace(item_code="PJ260010", qty=500)
        settings = SimpleNamespace(allow_items_not_in_stock=0)
        with patch(
            "frc_webshop.checkout._website_warehouse", return_value=JAKARTA
        ):
            _ensure_stock(item, settings, COMPANY)

    def test_manual_selection_rejects_a_short_warehouse(self):
        from frc_webshop.checkout import require_source_warehouse

        with self.assertRaises(frappe.ValidationError):
            require_source_warehouse(
                "PJ260010", 500, JAKARTA, [JURI, JAKARTA]
            )

    def test_manual_selection_rejects_a_warehouse_outside_the_type(self):
        from frc_webshop.checkout import require_source_warehouse

        with self.assertRaises(frappe.ValidationError):
            require_source_warehouse(
                "PJ260010", 1, "Stores - JURI", [JURI, JAKARTA]
            )

    def test_uniform_source_sets_the_sales_order_header(self):
        from frc_webshop.checkout import apply_source_warehouses

        doc = SimpleNamespace(
            items=[
                SimpleNamespace(
                    item_code="PJ260010", qty=1, warehouse=None
                )
            ],
            set_warehouse=None,
        )
        apply_source_warehouses(doc, JURI, [JURI, JAKARTA])

        self.assertEqual(doc.items[0].warehouse, JURI)
        self.assertEqual(doc.set_warehouse, JURI)

    def test_mixed_sources_leave_the_sales_order_header_empty(self):
        from frc_webshop.checkout import apply_source_warehouses

        doc = SimpleNamespace(
            items=[
                SimpleNamespace(item_code="PJ260010", qty=1, warehouse=None),
                SimpleNamespace(item_code="PJ260014", qty=1, warehouse=None),
            ],
            set_warehouse=None,
        )
        with patch(
            "frc_webshop.checkout.pick_source_warehouse",
            side_effect=[JURI, JAKARTA],
        ):
            apply_source_warehouses(doc, "auto", [JURI, JAKARTA])

        self.assertIsNone(doc.set_warehouse)

    def test_back_office_guard_rejects_a_picked_order(self):
        from frc_webshop.checkout import _assert_source_change_allowed

        doc = SimpleNamespace(
            name="SO-TEST",
            docstatus=1,
            order_type="Shopping Cart",
            per_picked=1,
            per_delivered=0,
        )
        with self.assertRaises(frappe.ValidationError):
            _assert_source_change_allowed(doc)

    def test_back_office_guard_rejects_an_open_pick_list(self):
        from frc_webshop.checkout import _assert_source_change_allowed

        doc = SimpleNamespace(
            name="SO-TEST",
            docstatus=1,
            order_type="Shopping Cart",
            per_picked=0,
            per_delivered=0,
        )
        with patch(
            "frc_webshop.checkout._has_open_fulfillment", return_value=True
        ):
            with self.assertRaises(frappe.ValidationError):
                _assert_source_change_allowed(doc)

    def test_back_office_override_updates_submitted_order_items(self):
        from frc_webshop.checkout import change_source_warehouse

        change_source_warehouse("SORD-JURI-261130001", JAKARTA)

        order = frappe.get_doc("Sales Order", "SORD-JURI-261130001")
        self.assertEqual({row.warehouse for row in order.items}, {JAKARTA})
        self.assertEqual(order.set_warehouse, JAKARTA)

    def test_frc_portal_user_cannot_override_the_warehouse(self):
        from frc_webshop.checkout import change_source_warehouse

        frappe.set_user("frc260170@erp.local")
        try:
            with self.assertRaises(frappe.PermissionError):
                change_source_warehouse("SORD-JURI-261130001", JAKARTA)
        finally:
            frappe.set_user("Administrator")

    def test_checkout_js_reloads_source_warehouse_options(self):
        path = frappe.get_app_path(
            "frc_webshop", "public", "js", "frc-webshop.js"
        )
        with open(path, encoding="utf-8") as js_file:
            js = js_file.read()

        self.assertIn("get_frc_source_warehouses", js)
        self.assertIn("source_warehouse", js)
        self.assertIn("frc-source-warehouse-options", js)
        self.assertIn('input.type = "radio"', js)
        self.assertNotIn('createElement("select")', js)

    def test_checkout_js_hides_the_automatic_option(self):
        path = frappe.get_app_path(
            "frc_webshop", "public", "js", "frc-webshop.js"
        )
        with open(path, encoding="utf-8") as js_file:
            js = js_file.read()

        self.assertNotIn('"Otomatis"', js)
        self.assertNotIn('addOption("auto"', js)

    def test_place_order_rejects_a_missing_source_warehouse(self):
        from frc_webshop.checkout import place_order

        quotation = SimpleNamespace(
            company=COMPANY,
            items=[SimpleNamespace(item_code="PJ260010", qty=1)],
        )
        with patch(
            "frc_webshop.checkout._get_cart_quotation", return_value=quotation
        ):
            with self.assertRaises(frappe.ValidationError):
                place_order()

    def test_sales_order_doctype_js_is_registered(self):
        hooks = frappe.get_hooks("doctype_js")
        self.assertIn("Sales Order", hooks)
        path = frappe.get_app_path(
            "frc_webshop", "public", "js", "sales_order.js"
        )
        with open(path, encoding="utf-8") as js_file:
            js = js_file.read()

        self.assertIn("change_source_warehouse", js)

