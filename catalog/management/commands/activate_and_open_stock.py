from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalog.models import Product
from catalog.services import CatalogError, bulk_manage_products
from inventory import movement_rules as mr
from inventory.models import StockMovement
from inventory.services import StockError


class Command(BaseCommand):
    help = ("Preview or activate every product and record opening stock for a clean catalogue. "
            "All products must have positive buying and selling prices and no stock history.")

    def add_arguments(self, parser):
        parser.add_argument("--quantity", type=int, default=10, help="Opening stock per product in base units.")
        parser.add_argument("--apply", action="store_true", help="Apply changes; otherwise only preview.")
        parser.add_argument("--username", help="Active manager username required with --apply.")

    def handle(self, *_args, **options):
        if _args:
            raise CommandError("This command does not accept positional arguments.")
        quantity = options["quantity"]
        if quantity < 1 or quantity > 2147483647:
            raise CommandError("--quantity must be a positive whole number within the stock limit.")

        actor = None
        if options["apply"]:
            if not options["username"]:
                raise CommandError("--username is required with --apply.")
            actor = get_user_model().objects.filter(username=options["username"], is_active=True).first()
            if actor is None or not actor.can("products.manage") or not actor.can("stock.adjust"):
                raise CommandError("The username must belong to an active user allowed to manage products and stock.")
        elif options["username"]:
            raise CommandError("--username is only used with --apply.")

        products_query = Product.objects.order_by("pk")
        if options["apply"]:
            products_query = products_query.select_for_update()

        activated = 0
        with transaction.atomic():
            products = list(products_query)
            if not products:
                raise CommandError("There are no products to activate or stock.")

            product_ids = [product.pk for product in products]
            movement_product_ids = set(
                StockMovement.objects.filter(product_id__in=product_ids)
                .values_list("product_id", flat=True).distinct()
            )
            blockers = self._blockers(products, movement_product_ids)
            self.stdout.write(
                f"Products: {len(products)}; opening stock: {quantity} each "
                f"({len(products) * quantity} units total)."
            )
            if blockers:
                for blocker in blockers:
                    self.stdout.write(self.style.WARNING(blocker))
                if options["apply"]:
                    raise CommandError("No changes made; resolve the blockers above and retry.")
            elif not options["apply"]:
                self.stdout.write("Ready to activate all products and record opening stock.")

            if not options["apply"]:
                self.stdout.write("Preview only; rerun with --apply --username MANAGER to save.")
                return

            try:
                result = bulk_manage_products(product_ids, actor, action="activate")
                activated = result["updated"]
                from inventory import services as stock_services

                for product in products:
                    stock_services.adjust_stock(
                        product_id=product.pk,
                        movement_type=mr.OPENING,
                        quantity=quantity,
                        user=actor,
                        reason=f"Opening stock count: {quantity} units per product",
                        reference="Opening stock batch",
                    )
            except (CatalogError, StockError) as exc:
                raise CommandError(str(exc)) from exc

        self.stdout.write(self.style.SUCCESS(
            f"Activated {activated} product(s); recorded opening stock for {len(products)} product(s)."
        ))

    @staticmethod
    def _blockers(products, movement_product_ids):
        blockers = []
        prior_stock = [product.name for product in products
                       if product.stock_qty != 0 or product.pk in movement_product_ids]
        missing_cost = [product.name for product in products if product.buying_cost <= 0]
        missing_price = [product.name for product in products if product.selling_price <= 0]

        if prior_stock:
            blockers.append(
                f"Opening stock is only allowed before any stock movement; already recorded: "
                f"{', '.join(prior_stock[:8])}"
                + (f" and {len(prior_stock) - 8} more" if len(prior_stock) > 8 else "")
            )
        if missing_cost:
            blockers.append(
                f"Set a positive buying cost first: {', '.join(missing_cost[:8])}"
                + (f" and {len(missing_cost) - 8} more" if len(missing_cost) > 8 else "")
            )
        if missing_price:
            blockers.append(
                f"Set a positive selling price before activation: {', '.join(missing_price[:8])}"
                + (f" and {len(missing_price) - 8} more" if len(missing_price) > 8 else "")
            )
        return blockers
