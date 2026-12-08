import json
import os

from django.conf import settings
from django.db import connection
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from sales import printing
from sales.models import ReceiptPrintJob

from . import receipt_agent
from .http import login_required_json
from .models import ReceiptSettings, ShopSettings

AREAS = {
    "pos": "OPEN POS / CASHIER",
    "manager": "MANAGER LOGIN",
    "receiving": "STOCK RECEIVING",
}


def home(request):
    return redirect("app", mode="manager")


@ensure_csrf_cookie
@require_GET
def app(request, mode):
    if mode not in AREAS:
        raise Http404
    shop = ShopSettings.load()
    return render(request, "core/app.html", {
        "mode": mode,
        "area_title": AREAS[mode],
        "shop_name": shop.shop_name,
        "biometric": settings.BIOMETRIC_ENABLED,
    })


@require_GET
def health(request):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"ok": True})


@require_GET
@login_required_json
def receipt_printer(request):
    configured = ReceiptSettings.load().printer_name.strip()
    return JsonResponse({
        "ok": True,
        "printer_name": configured or os.environ.get("WINESPOS_RECEIPT_PRINTER", "").strip(),
    })


def _receipt_agent_authorized(request):
    if not request.is_secure():
        return JsonResponse({"ok": False, "error": "Receipt-agent requests require HTTPS."}, status=400)
    if not receipt_agent.request_is_authorized(request):
        return JsonResponse({"ok": False, "error": "Printer agent authentication failed."}, status=401)
    return True


@csrf_exempt
@require_POST
def receipt_agent_claim(request):
    auth = _receipt_agent_authorized(request)
    if auth is not True:
        return auth

    job_id = printing.claim_receipt_print_job(target=ReceiptPrintJob.LOCAL_AGENT)
    if job_id is None:
        return JsonResponse({"ok": True, "job": None})
    job = ReceiptPrintJob.objects.only("id", "payload").get(pk=job_id)
    return JsonResponse({"ok": True, "job": {"id": job.pk, "payload": job.payload}})


@csrf_exempt
@require_POST
def receipt_agent_finish(request, job_id):
    auth = _receipt_agent_authorized(request)
    if auth is not True:
        return auth
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "Invalid JSON."}, status=400)
    if not isinstance(data, dict) or not isinstance(data.get("error", ""), str):
        return JsonResponse({"ok": False, "error": "Invalid print result."}, status=400)

    if len(data.get("error", "")) > 1000:
        return JsonResponse({"ok": False, "error": "Print error is too long."}, status=400)
    updated = printing.finish_receipt_print_job(
        job_id, error=data.get("error", ""), target=ReceiptPrintJob.LOCAL_AGENT)
    if not updated:
        return JsonResponse({"ok": False, "error": "This print job is no longer in progress."}, status=409)
    return JsonResponse({"ok": True})


@require_GET
def offline(request):
    return render(request, "core/offline.html")


@require_GET
def manifest(request):
    return render(request, "core/manifest.webmanifest", content_type="application/manifest+json")


@require_GET
def service_worker(request):
    response = render(request, "core/service-worker.js", content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response
