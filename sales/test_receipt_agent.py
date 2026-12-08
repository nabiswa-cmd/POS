import json
import secrets
import tempfile
from pathlib import Path

from django.core.management.base import CommandError
from django.test import TestCase

from core import receipt_agent
from core.models import ReceiptSettings

from .management.commands.print_receipts import Command
from .models import ReceiptPrintJob, Sale
from .tests_screen import ScreenCase, post


class ReceiptAgentApiTests(ScreenCase):
    def setUp(self):
        super().setUp()
        post(self.c, "/api/sales/cart/add/", {"code": "6001111111111"})
        response = post(self.c, "/api/sales/checkout/cash/", {"tendered": "4000"}).json()
        self.sale = Sale.objects.get(pk=response["sale_id"])
        self.token = secrets.token_urlsafe(32)
        settings = ReceiptSettings.load()
        settings.printer_agent_token_hash = receipt_agent.token_hash(self.token)
        settings.save(update_fields=["printer_agent_token_hash"])

    def create_job(self, target):
        return ReceiptPrintJob.objects.create(
            sale=self.sale,
            requested_by=self.cashier,
            kind=ReceiptPrintJob.ORIGINAL,
            target=target,
            payload={"lines": ["Receipt"], "paper_mm": 80},
        )

    def agent_post(self, url, payload, **extra):
        return self.c.post(
            url,
            data=json.dumps(payload),
            content_type="application/json",
            secure=True,
            HTTP_AUTHORIZATION=f"Bearer {self.token}",
            **extra,
        )

    def test_receipt_requests_route_to_local_agent_when_agent_is_enabled(self):
        response = self.c.get(f"/api/sales/receipt/{self.sale.pk}/").json()
        job = ReceiptPrintJob.objects.get(pk=response["print_job_id"])
        self.assertEqual(job.target, ReceiptPrintJob.LOCAL_AGENT)

    def test_agent_claims_only_its_jobs_and_can_report_success(self):
        self.create_job(ReceiptPrintJob.SERVER)
        agent_job = self.create_job(ReceiptPrintJob.LOCAL_AGENT)

        response = self.agent_post("/api/receipt-agent/claim/", {}).json()

        self.assertEqual(response["job"]["id"], agent_job.pk)
        agent_job.refresh_from_db()
        self.assertEqual((agent_job.status, agent_job.attempts), (ReceiptPrintJob.PRINTING, 1))

        finished = self.agent_post(f"/api/receipt-agent/jobs/{agent_job.pk}/finish/", {})
        self.assertEqual(finished.status_code, 200)
        agent_job.refresh_from_db()
        self.assertEqual(agent_job.status, ReceiptPrintJob.PRINTED)
        self.assertIsNotNone(agent_job.printed_at)

    def test_agent_authentication_requires_https_and_a_valid_token(self):
        url = "/api/receipt-agent/claim/"
        self.assertEqual(self.c.post(url, data="{}", content_type="application/json").status_code, 400)
        self.assertEqual(
            self.c.post(url, data="{}", content_type="application/json", secure=True,
                        HTTP_AUTHORIZATION="Bearer wrong-token").status_code,
            401,
        )


class ReceiptAgentConfigTests(TestCase):
    def test_remote_agent_config_requires_https_and_printer(self):
        with tempfile.TemporaryDirectory() as folder:
            config_path = Path(folder) / "agent.json"
            config_path.write_text(json.dumps({
                "server_url": "http://pos.example.com",
                "token": secrets.token_urlsafe(32),
                "printer_name": "Receipt printer",
            }), encoding="utf-8")
            with self.assertRaisesMessage(CommandError, "https://"):
                Command.read_remote_config(config_path)
