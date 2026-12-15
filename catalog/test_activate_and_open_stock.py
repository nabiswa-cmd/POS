from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.tests import BaseCase
from catalog.models import Product
from inventory import movement_rules as mr
from inventory.models import StockMovement
from inventory.services import adjust_stock


class ActivateAndOpenStockTests(BaseCase):
    def run_command(self, *args):
        output = StringIO()
        call_command("activate_and_open_stock", *args, stdout=output)
        return output.getvalue()

    def create_product(self, name, sku, *, active=False, selling_price="20", buying_cost="10"):
        return Product.objects.create(
            name=name,
            sku=sku,
            active=active,
            selling_price=Decimal(selling_price),
            buying_cost=Decimal(buying_cost),
        )

    def test_preview_does_not_activate_or_add_stock(self):
        product = self.create_product("Test beer", "BEER-1")

        output = self.run_command()

        product.refresh_from_db()
        self.assertIn("opening stock: 10 each (10 units total)", output)
        self.assertIn("Ready to activate all products", output)
        self.assertFalse(product.active)
        self.assertEqual(product.stock_qty, 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_apply_activates_and_records_audited_opening_movements_atomically(self):
        first = self.create_product("First beer", "BEER-1")
        second = self.create_product("Second beer", "BEER-2")

        output = self.run_command("--apply", "--username", self.manager.username)

        first.refresh_from_db()
        second.refresh_from_db()
        self.assertTrue(first.active)
        self.assertTrue(second.active)
        self.assertEqual((first.stock_qty, second.stock_qty), (10, 10))
        self.assertEqual(StockMovement.objects.count(), 2)
        self.assertEqual(
            set(StockMovement.objects.values_list("movement_type", flat=True)),
            {mr.OPENING},
        )
        self.assertEqual(
            set(StockMovement.objects.values_list("unit_cost", flat=True)),
            {Decimal("10.0000")},
        )
        self.assertIn("Activated 2 product(s); recorded opening stock for 2 product(s).", output)

    def test_missing_prices_block_all_changes(self):
        product = self.create_product("Unpriced beer", "BEER-1", buying_cost="0", selling_price="0")

        with self.assertRaisesMessage(CommandError, "No changes made"):
            self.run_command("--apply", "--username", self.manager.username)

        product.refresh_from_db()
        self.assertFalse(product.active)
        self.assertEqual(product.stock_qty, 0)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_existing_stock_history_blocks_opening_and_activation(self):
        product = self.create_product("Stocked beer", "BEER-1")
        adjust_stock(
            product_id=product.pk,
            movement_type=mr.OPENING,
            quantity=1,
            user=self.manager,
            reason="Existing opening stock",
        )
        product.active = False
        product.save(update_fields=["active"])

        with self.assertRaisesMessage(CommandError, "No changes made"):
            self.run_command("--apply", "--username", self.manager.username)

        product.refresh_from_db()
        self.assertFalse(product.active)
        self.assertEqual(product.stock_qty, 1)
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_non_manager_cannot_activate_or_adjust_stock(self):
        self.create_product("Test beer", "BEER-1")

        with self.assertRaisesMessage(CommandError, "allowed to manage products and stock"):
            self.run_command("--apply", "--username", self.cashier.username)

        self.assertEqual(StockMovement.objects.count(), 0)

    def test_zero_quantity_is_rejected(self):
        with self.assertRaisesMessage(CommandError, "--quantity must be a positive whole number"):
            self.run_command("--quantity", "0")
