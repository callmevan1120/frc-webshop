from unittest.mock import Mock, patch

import frappe
from frappe.tests import IntegrationTestCase

MODULE = "frc_webshop.setup.publish_storefront_items"


class TestStorefrontItemSync(IntegrationTestCase):
    def _item(self, published, disabled=0):
        return frappe._dict(
            name="PEL260076",
            item_name="Paper Bag Ropi",
            published_in_website=published,
            disabled=disabled,
            db_set=Mock(),
        )

    def test_ticking_the_box_creates_the_website_item(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value=None),
            patch(f"{MODULE}._has_selling_price", return_value=True),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(1))

        upsert.assert_called_once_with(
            "PEL260076", "Paper Bag Ropi", True, clear_tick=False
        )

    def test_unticking_hides_an_existing_website_item(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(0))

        upsert.assert_called_once_with(
            "PEL260076", "Paper Bag Ropi", False, clear_tick=True
        )

    def test_unticked_item_without_website_item_is_ignored(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value=None),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(0))

        upsert.assert_not_called()

    def test_item_without_frc_stock_is_not_published(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        item = self._item(1)
        with (
            patch(f"{MODULE}._website_item_name", return_value=None),
            patch(f"{MODULE}._has_selling_price", return_value=True),
            patch(f"{MODULE}._frc_warehouse", return_value=None),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(item)

        upsert.assert_not_called()
        item.db_set.assert_called_once_with(
            "published_in_website", 0, update_modified=False, notify=True
        )

    def test_item_without_a_selling_price_is_not_published(self):
        from frc_webshop.setup.publish_storefront_items import _publish_blocker

        with patch(f"{MODULE}._has_selling_price", return_value=False):
            blocker = _publish_blocker("PEL260076")

        self.assertIn("harga jual", blocker)

    def test_existing_website_item_still_toggles_without_frc_stock(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}._frc_warehouse", return_value=None),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(0))

        upsert.assert_called_once_with(
            "PEL260076", "Paper Bag Ropi", False, clear_tick=True
        )

    def test_pos_item_group_does_not_block_listing(self):
        """A packaging item on a POS menu must still publish when ticked."""
        from frc_webshop.setup.publish_storefront_items import _publish_blocker

        with (
            patch(f"{MODULE}._has_selling_price", return_value=True),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
        ):
            self.assertIsNone(_publish_blocker("PG003"))

    def test_catalogue_is_exactly_the_ticked_items(self):
        from frc_webshop.setup.publish_storefront_items import get_storefront_items

        ticked = set(
            frappe.get_all(
                "Item",
                filters={"published_in_website": 1, "disabled": 0},
                pluck="name",
                limit_page_length=0,
            )
        )
        self.assertEqual({item["name"] for item in get_storefront_items()}, ticked)

    def test_frc_warehouse_comes_from_the_configured_type(self):
        from frc_webshop.checkout import get_frc_source_warehouses
        from frc_webshop.setup.publish_storefront_items import _frc_warehouse

        self.assertIn(_frc_warehouse("PJ260010"), get_frc_source_warehouses())

    def test_missing_frc_warehouse_type_blocks_listing(self):
        from frc_webshop.setup.publish_storefront_items import _publish_blocker

        with (
            patch(f"{MODULE}._has_selling_price", return_value=True),
            patch(f"{MODULE}._frc_warehouses", return_value=[]),
        ):
            blocker = _publish_blocker("PEL260076")
        self.assertIn("Tipe gudang sumber FRC", blocker)

    def test_the_publish_checkbox_is_editable_and_visible(self):
        field = frappe.get_meta("Item").get_field("published_in_website")
        self.assertEqual(field.read_only, 0)
        self.assertFalse(field.depends_on)

    def test_the_item_hook_is_registered(self):
        self.assertIn(
            f"{MODULE}.sync_item_to_storefront",
            frappe.get_hooks("doc_events", app_name="frc_webshop")["Item"]["on_update"],
        )

    def test_the_catalogue_is_reconciled_on_every_migrate(self):
        """A page-size change after the one-time patch must heal on the next deploy."""
        self.assertIn(
            f"{MODULE}.publish_storefront_items",
            frappe.get_hooks("after_migrate", app_name="frc_webshop"),
        )

    def test_disabled_item_is_hidden_but_stays_ticked(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(1, disabled=1))

        upsert.assert_called_once_with(
            "PEL260076", "Paper Bag Ropi", False, clear_tick=False
        )

    def test_enabling_a_ticked_item_publishes_it_again(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(1, disabled=0))

        upsert.assert_called_once_with(
            "PEL260076", "Paper Bag Ropi", True, clear_tick=False
        )

    def test_ticking_a_disabled_item_does_not_create_a_website_item(self):
        from frc_webshop.setup.publish_storefront_items import sync_item_to_storefront

        with (
            patch(f"{MODULE}._website_item_name", return_value=None),
            patch(f"{MODULE}._upsert_website_item") as upsert,
        ):
            sync_item_to_storefront(self._item(1, disabled=1))

        upsert.assert_not_called()

    def test_unset_warehouse_type_blocks_listing_even_with_a_fallback(self):
        from frc_webshop.setup.publish_storefront_items import _frc_warehouses

        with (
            patch("frappe.get_cached_doc") as get_cached_doc,
            patch(
                "frc_webshop.checkout.get_frc_source_warehouses",
                return_value=["Gudang Barang Jadi - JURI"],
            ) as fallback,
        ):
            get_cached_doc.return_value.get.return_value = ""
            self.assertEqual(_frc_warehouses(), [])
        fallback.assert_not_called()

    def test_non_stock_item_has_no_warehouse_blocker(self):
        from frc_webshop.setup.publish_storefront_items import _publish_blocker

        with (
            patch(f"{MODULE}._has_selling_price", return_value=True),
            patch("frappe.db.get_value", return_value=0),
        ):
            self.assertIsNone(_publish_blocker("PEL260076"))

    def test_existing_website_item_picks_up_a_missing_photo(self):
        from frc_webshop.setup.publish_storefront_items import _upsert_website_item

        web_item = frappe._dict(
            published=1,
            website_warehouse="Gudang Jakarta - JURI",
            website_image=None,
            flags=frappe._dict(),
        )
        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}.frappe.get_doc", return_value=web_item),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
            patch(f"{MODULE}._image_url", return_value="/assets/foto.png"),
            patch(f"{MODULE}._save_website_item") as save,
        ):
            _upsert_website_item("PEL260076", "Paper Bag Ropi", True)

        self.assertEqual(web_item.website_image, "/assets/foto.png")
        save.assert_called_once_with(web_item)

    def test_existing_website_item_picks_up_a_missing_warehouse(self):
        from frc_webshop.setup.publish_storefront_items import _upsert_website_item

        web_item = frappe._dict(
            published=1,
            website_warehouse=None,
            website_image="/assets/foto.png",
            flags=frappe._dict(),
        )
        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}.frappe.get_doc", return_value=web_item),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
            patch(f"{MODULE}._image_url", return_value="/assets/foto.png"),
            patch(f"{MODULE}._save_website_item") as save,
        ):
            _upsert_website_item("PEL260076", "Paper Bag Ropi", True)

        self.assertEqual(web_item.website_warehouse, "Gudang Jakarta - JURI")
        save.assert_called_once_with(web_item)

    def test_unchanged_website_item_is_not_saved_again(self):
        from frc_webshop.setup.publish_storefront_items import _upsert_website_item

        web_item = frappe._dict(
            published=1,
            website_warehouse="Gudang Jakarta - JURI",
            website_image="/assets/foto.png",
        )
        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}.frappe.get_doc", return_value=web_item),
            patch(f"{MODULE}._frc_warehouse", return_value="Gudang Jakarta - JURI"),
            patch(f"{MODULE}._image_url", return_value="/assets/foto.png"),
            patch(f"{MODULE}._save_website_item") as save,
        ):
            _upsert_website_item("PEL260076", "Paper Bag Ropi", True)

        save.assert_not_called()

    def test_existing_website_item_repoints_a_warehouse_that_cannot_ship_it(self):
        """A warehouse with no stock keeps the card hidden, so repoint it."""
        from frc_webshop.setup.publish_storefront_items import _upsert_website_item

        web_item = frappe._dict(
            published=1,
            website_warehouse="Gudang Barang Jadi - JURI",
            website_image="/assets/foto.png",
            flags=frappe._dict(),
        )

        def stock(warehouse, warehouses=None):
            return None if warehouses else "Gudang Jakarta - JURI"

        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}.frappe.get_doc", return_value=web_item),
            patch(f"{MODULE}._frc_warehouse", side_effect=stock),
            patch(f"{MODULE}._image_url", return_value="/assets/foto.png"),
            patch(f"{MODULE}._save_website_item") as save,
        ):
            _upsert_website_item("PEL260076", "Paper Bag Ropi", True)

        self.assertEqual(web_item.website_warehouse, "Gudang Jakarta - JURI")
        save.assert_called_once_with(web_item)

    def test_unticking_an_already_hidden_item_still_clears_the_tick(self):
        from frc_webshop.setup.publish_storefront_items import _upsert_website_item

        web_item = frappe._dict(
            published=0,
            website_warehouse="Gudang Jakarta - JURI",
            website_image="/assets/foto.png",
        )
        with (
            patch(f"{MODULE}._website_item_name", return_value="WEB-ITM-0099"),
            patch(f"{MODULE}.frappe.get_doc", return_value=web_item),
            patch(f"{MODULE}._image_url", return_value="/assets/foto.png"),
            patch(f"{MODULE}._save_website_item") as save,
            patch(f"{MODULE}.frappe.db.set_value") as set_value,
        ):
            _upsert_website_item("PEL260076", "Paper Bag Ropi", False)

        save.assert_not_called()
        set_value.assert_called_once_with(
            "Item", "PEL260076", "published_in_website", 0, update_modified=False
        )



