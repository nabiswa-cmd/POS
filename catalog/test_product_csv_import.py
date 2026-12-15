from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError

from accounts.tests import BaseCase
from catalog.models import Product, ProductCode
from core.models import AuditLog


class ProductCsvImportTests(BaseCase):
    def run_import(self, csv_text, *args):
        temporary_directory = TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        file_path = Path(temporary_directory.name) / "products.csv"
        file_path.write_text(csv_text, encoding="utf-8")
        call_command("import_product_csv", "--file", str(file_path), *args)

    def test_preview_does_not_create_products(self):
        self.run_import("name,barcode\nTest Beer,8712000061159\n")

        self.assertEqual(Product.objects.count(), 0)

    def test_apply_creates_inactive_product_with_barcode_sku_and_audit(self):
        self.run_import("name,barcode\nTest Beer,8712000061159\n", "--apply", "--username", self.manager.username)

        product = Product.objects.get(name="Test Beer")
        self.assertFalse(product.active)
        self.assertEqual(product.selling_price, 0)
        self.assertEqual(product.buying_cost, 0)
        self.assertEqual(product.stock_qty, 0)
        self.assertEqual(product.codes.filter(kind=ProductCode.KIND_BARCODE).count(), 1)
        self.assertEqual(product.codes.filter(kind=ProductCode.KIND_SKU).count(), 1)
        self.assertEqual(AuditLog.objects.filter(action="product.imported_csv").count(), 1)

    def test_duplicate_barcode_in_file_fails_before_creating_any_product(self):
        with self.assertRaisesMessage(CommandError, "duplicates a barcode"):
            self.run_import(
                "name,barcode\nFirst Beer,8712000061159\nSecond Beer,8712000061159\n",
                "--apply", "--username", self.manager.username,
            )

        self.assertEqual(Product.objects.count(), 0)

    def test_invalid_barcode_fails_before_creating_any_product(self):
        with self.assertRaisesMessage(CommandError, "invalid GTIN"):
            self.run_import("name,barcode\nBad Beer,12345679\n", "--apply", "--username", self.manager.username)

        self.assertEqual(Product.objects.count(), 0)

    def test_apply_requires_product_manager_permission(self):
        with self.assertRaisesMessage(CommandError, "allowed to manage products"):
            self.run_import("name,barcode\nTest Beer,8712000061159\n", "--apply", "--username", self.cashier.username)

        self.assertEqual(Product.objects.count(), 0)


class BeerSheetDataTests(BaseCase):
    def test_sheet_has_52_distinct_valid_gtins(self):
        from catalog.management.commands.import_product_csv import Command

        rows = Command._read_rows(Path(__file__).parent / "data" / "beer_barcode_test_sheet.csv")

        self.assertEqual(len(rows), 52)
        self.assertEqual(len({row["barcode"] for row in rows}), 52)

    def test_bundled_sheet_previews_all_52_without_writing_products(self):
        output = StringIO()
        call_command(
            "import_product_csv",
            "--file",
            str(Path(__file__).parent / "data" / "beer_barcode_test_sheet.csv"),
            stdout=output,
        )

        self.assertIn("CSV rows: 52; valid new products: 52; already in POS: 0", output.getvalue())
        self.assertEqual(Product.objects.count(), 0)
