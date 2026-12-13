from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import audit
from catalog import barcode_list, codes, services
from catalog.models import Product, ProductCode


class Command(BaseCommand):
    help = ("Preview or import inactive products from one Barcode List search. "
            "The command does not set prices or stock.")

    def add_arguments(self, parser):
        parser.add_argument("--query", required=True, help="Product name or barcode search, e.g. 'EVER WINES'.")
        parser.add_argument("--name-contains", default="WINES",
                            help="Only keep result names containing this text (default: WINES).")
        parser.add_argument("--apply", action="store_true", dest="apply_changes",
                            help="Create products; without this option the command only previews.")
        parser.add_argument("--username", help="Active manager username required with --apply.")

    def handle(self, *args, **options):
        query = options["query"]
        actor = None
        if options["apply_changes"]:
            if not options["username"]:
                raise CommandError("--username is required with --apply.")
            actor = get_user_model().objects.filter(username=options["username"], is_active=True).first()
            if actor is None or not actor.can("products.manage"):
                raise CommandError("The username must belong to an active user allowed to manage products.")
        elif options["username"]:
            raise CommandError("--username is only used with --apply.")

        try:
            rows = barcode_list.fetch_search_results(query)
        except barcode_list.BarcodeListError as exc:
            raise CommandError(str(exc)) from exc

        name_filter = options["name_contains"].strip().casefold()
        if not name_filter:
            raise CommandError("--name-contains cannot be blank.")
        matching_rows = [row for row in rows if name_filter in row["name"].casefold()]
        by_barcode = {}
        for row in matching_rows:
            previous = by_barcode.get(row["barcode"])
            if previous is None or row["rating"] > previous["rating"]:
                by_barcode[row["barcode"]] = row

        candidates = []
        skipped_invalid = 0
        for row in by_barcode.values():
            name = row["name"].strip()
            if not name or len(name) > 160 or not barcode_list.is_valid_barcode(row["barcode"]):
                skipped_invalid += 1
                continue
            candidates.append({**row, "name": name})

        aliases_by_code = {row["barcode"]: set(codes.lookup_candidates(row["barcode"])) for row in candidates}
        all_aliases = set().union(*aliases_by_code.values()) if aliases_by_code else set()
        existing_codes = set(ProductCode.objects.filter(code__in=all_aliases).values_list("code", flat=True))
        known_codes = set(existing_codes)
        new_rows = []
        already_present = 0
        for row in candidates:
            aliases = aliases_by_code[row["barcode"]]
            if aliases & known_codes:
                already_present += 1
                continue
            new_rows.append(row)
            known_codes.update(aliases)

        self.stdout.write(f"Search: {query}")
        self.stdout.write(f"Source rows: {len(rows)}; names containing '{options['name_contains']}': "
                          f"{len(matching_rows)}; valid new products: {len(new_rows)}; "
                          f"already in POS or duplicate barcode: {already_present}; invalid/unnamed: {skipped_invalid}")
        for row in new_rows:
            suffix = f" ({row['measure']})" if row["measure"] else ""
            self.stdout.write(f"  {row['barcode']}  {row['name']}{suffix}")

        if not options["apply_changes"]:
            self.stdout.write("Preview only; rerun with --apply --username MANAGER to save.")
            return

        created = 0
        with transaction.atomic():
            # Recheck codes under the transaction so a repeated import never overwrites a shop product.
            for row in new_rows:
                if ProductCode.objects.filter(code__in=aliases_by_code[row["barcode"]]).exists():
                    continue
                product = Product.objects.create(
                    name=row["name"],
                    description=(
                        "Imported from Barcode List. Verify details and set buying/selling prices "
                        "and stock before activation."
                        + (f" Source measure: {row['measure']}." if row["measure"] else "")
                    ),
                    sku=services.next_sku(),
                    active=False,
                )
                ProductCode.objects.create(
                    product=product,
                    code=codes.validate_text(row["barcode"]),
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
                    "product.imported_external",
                    actor=actor,
                    object_type="product",
                    object_ref=product.pk,
                    new={"name": product.name, "code": row["barcode"], "source": "Barcode List",
                         "query": query, "active": False, "measure": row["measure"],
                         "rating": row["rating"]},
                )
                created += 1

        self.stdout.write(self.style.SUCCESS(
            f"Created {created} inactive product(s). Prices and stock were not set."
        ))
