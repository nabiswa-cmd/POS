import csv
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog import codes, external_lookup, services
from catalog.models import Product, ProductCode
from core import audit


class Command(BaseCommand):
    help = "Preview or import inactive products from a CSV with name and barcode columns."

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True, help="CSV file with name and barcode columns.")
        parser.add_argument("--apply", action="store_true", dest="apply_changes",
                            help="Create products; without this option the command only previews.")
        parser.add_argument("--username", help="Active manager username required with --apply.")

    def handle(self, *args, **options):
        actor = None
        if options["apply_changes"]:
            if not options["username"]:
                raise CommandError("--username is required with --apply.")
            actor = get_user_model().objects.filter(username=options["username"], is_active=True).first()
            if actor is None or not actor.can("products.manage"):
                raise CommandError("The username must belong to an active user allowed to manage products.")
        elif options["username"]:
            raise CommandError("--username is only used with --apply.")

        rows = self._read_rows(options["file"])
        aliases_by_barcode = {row["barcode"]: set(codes.lookup_candidates(row["barcode"])) for row in rows}
        all_aliases = set().union(*aliases_by_barcode.values())
        existing_aliases = set(
            ProductCode.objects.filter(code__in=all_aliases).values_list("code", flat=True)
        )

        new_rows = []
        already_present = 0
        for row in rows:
            if aliases_by_barcode[row["barcode"]] & existing_aliases:
                already_present += 1
            else:
                new_rows.append(row)

        self.stdout.write(f"CSV rows: {len(rows)}; valid new products: {len(new_rows)}; "
                          f"already in POS: {already_present}")
        for row in new_rows:
            self.stdout.write(f"  {row['barcode']}  {row['name']}")

        if not options["apply_changes"]:
            self.stdout.write("Preview only; rerun with --apply --username MANAGER to save.")
            return

        created = 0
        skipped_during_apply = 0
        with transaction.atomic():
            for row in new_rows:
                aliases = aliases_by_barcode[row["barcode"]]
                if ProductCode.objects.filter(code__in=aliases).exists():
                    skipped_during_apply += 1
                    continue
                product = Product.objects.create(
                    name=row["name"],
                    description=(
                        f"Imported from {Path(options['file']).name}. Verify product and pack size, "
                        "then set prices and receive stock before activation."
                    ),
                    sku=services.next_sku(),
                    active=False,
                )
                ProductCode.objects.create(
                    product=product,
                    code=row["barcode"],
                    kind=ProductCode.KIND_BARCODE,
                    created_by=actor,
                )
                ProductCode.objects.create(
                    product=product,
                    code=product.sku,
                    kind=ProductCode.KIND_SKU,
                    created_by=actor,
                )
                audit.record(
                    "product.imported_csv",
                    actor=actor,
                    object_type="product",
                    object_ref=product.pk,
                    new={"name": product.name, "code": row["barcode"],
                         "source": Path(options["file"]).name, "active": False},
                )
                created += 1

        self.stdout.write(self.style.SUCCESS(
            f"Created {created} inactive product(s); skipped {skipped_during_apply} barcode(s) "
            "added concurrently. Prices, stock, and images were not set."
        ))

    @staticmethod
    def _read_rows(file_path):
        rows = []
        seen_aliases = set()
        try:
            with open(file_path, encoding="utf-8-sig", newline="") as source:
                reader = csv.DictReader(source)
                original_headers = reader.fieldnames or []
                if any(header is None for header in original_headers):
                    raise CommandError("CSV contains an empty header.")
                headers = [header.strip().casefold() for header in original_headers]
                if len(headers) != len(set(headers)) or not {"name", "barcode"}.issubset(headers):
                    raise CommandError("CSV must have unique headers including 'name' and 'barcode'.")
                header_map = dict(zip(headers, original_headers))

                for line_number, raw in enumerate(reader, start=2):
                    if None in raw:
                        raise CommandError(f"CSV row {line_number} has more columns than its header.")
                    if not any(str(value or "").strip() for value in raw.values()):
                        continue
                    name = " ".join(str(raw.get(header_map["name"]) or "").split())
                    barcode = codes.from_scanner(raw.get(header_map["barcode"]) or "")
                    if not name or len(name) > 160:
                        raise CommandError(f"CSV row {line_number} must have a product name of 1 to 160 characters.")
                    if not external_lookup.is_supported_gtin(barcode):
                        raise CommandError(f"CSV row {line_number} has an invalid GTIN barcode.")
                    aliases = set(codes.lookup_candidates(barcode))
                    if aliases & seen_aliases:
                        raise CommandError(f"CSV row {line_number} duplicates a barcode in the file.")
                    seen_aliases.update(aliases)
                    rows.append({"name": name, "barcode": codes.validate_text(barcode)})
        except (OSError, UnicodeError, csv.Error) as exc:
            raise CommandError(f"Could not read CSV file: {exc}") from exc

        if not rows:
            raise CommandError("CSV contains no product rows.")
        return rows
