import hashlib
import hmac

from .models import ReceiptSettings


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def request_is_authorized(request):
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
    return bool(ReceiptSettings.objects.filter(pk=1)
                .values_list("printer_agent_token_hash", flat=True).first())
