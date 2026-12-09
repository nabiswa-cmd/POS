import hashlib
import hmac

from .models import ReceiptAgentDevice, ReceiptSettings


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def pairing_code_hash(code):
    return hashlib.sha256(code.strip().upper().encode("utf-8")).hexdigest()


def device_for_token(token):
    if not token:
        return None
    digest = token_hash(token)
    device = ReceiptAgentDevice.objects.filter(token_hash=digest, active=True).first()
    if device and hmac.compare_digest(device.token_hash, digest):
        return device
    return None


def device_for_request(request):
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    return device_for_token(header[7:].strip())


def request_is_authorized(request):
    if device_for_request(request):
        return True
    header = request.headers.get("Authorization", "")
    if not header.lower().startswith("bearer "):
        return False
    token = header[7:].strip()
    if not token:
        return False
    stored_hash = (ReceiptSettings.objects.filter(pk=1)
                   .values_list("printer_agent_token_hash", flat=True).first() or "")
    return bool(stored_hash) and hmac.compare_digest(token_hash(token), stored_hash)


def enabled():
    return bool(
        ReceiptSettings.objects.filter(pk=1).values_list("printer_agent_token_hash", flat=True).first()
        or ReceiptAgentDevice.objects.filter(
            active=True, printer_type=ReceiptAgentDevice.PRINTER_RECEIPT,
        ).exclude(printer_name="").exists()
    )


def enabled_for_till(till_id):
    if ReceiptSettings.objects.filter(pk=1).values_list("printer_agent_token_hash", flat=True).first():
        return True
    return ReceiptAgentDevice.objects.filter(
        till_id=till_id,
        active=True,
        printer_type=ReceiptAgentDevice.PRINTER_RECEIPT,
    ).exclude(printer_name="").exists()
