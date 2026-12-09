import json
from datetime import timedelta

from django.utils import timezone

from accounts.tests import BaseCase

from . import receipt_agent
from .models import ReceiptAgentDevice, ReceiptAgentPairingCode


class ReceiptAgentPairingTests(BaseCase):
    def setUp(self):
        super().setUp()
        self.payload = {
            "pairing_code": "ABCDEFGH2345",
            "name": "Till computer",
            "printer_name": "Receipt printer",
            "printer_type": ReceiptAgentDevice.PRINTER_RECEIPT,
            "scanner_mode": ReceiptAgentDevice.SCANNER_USB_ONLY,
            "printers": ["Receipt printer"],
        }

    def create_pairing_code(self, *, expires_at=None):
        return ReceiptAgentPairingCode.objects.create(
            code_hash=receipt_agent.pairing_code_hash(self.payload["pairing_code"]),
            created_by=self.manager,
            expires_at=expires_at or timezone.now() + timedelta(minutes=30),
        )

    def pair(self, payload=None, *, secure=True):
        return self.client.post(
            "/api/receipt-agent/pair/",
            data=json.dumps(payload or self.payload),
            content_type="application/json",
            secure=secure,
        )

    def test_pairing_code_creates_device_and_can_only_be_used_once(self):
        pairing = self.create_pairing_code()

        response = self.pair()

        self.assertEqual(response.status_code, 200)
        body = response.json()
        device = ReceiptAgentDevice.objects.get(pk=body["device_id"])
        self.assertEqual(device.name, "Till computer")
        self.assertEqual(device.available_printers, ["Receipt printer"])
        self.assertEqual(device.scanner_mode, ReceiptAgentDevice.SCANNER_USB_ONLY)
        self.assertEqual(device.token_hash, receipt_agent.token_hash(body["token"]))
        self.assertNotEqual(device.token_hash, body["token"])
        pairing.refresh_from_db()
        self.assertIsNotNone(pairing.used_at)
        self.assertEqual(self.pair().status_code, 401)

    def test_pairing_requires_https_and_a_live_valid_code(self):
        self.create_pairing_code(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.pair(secure=False).status_code, 400)
        self.assertEqual(self.pair().status_code, 401)

    def test_pairing_rejects_a_printer_not_reported_by_the_till(self):
        self.create_pairing_code()
        payload = dict(self.payload, printer_name="Missing printer")

        response = self.pair(payload)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReceiptAgentDevice.objects.exists())
