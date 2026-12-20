"""Admin-only EduNexus TZ CSV export views (pre-export summary + download)."""

from __future__ import annotations

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import render

from ..edunexus_export import (
    MAX_BYTES_PER_FILE,
    MAX_ROWS_PER_FILE,
    STUDENTS_BASE_FILENAME,
    STUDENTS_HEADER,
    TEACHERS_BASE_FILENAME,
    TEACHERS_HEADER,
    build_students_export,
    build_teachers_export,
    build_zip_bundle,
)
from ..models import Darasa
from ..permissions import ruhusa_admin


def _parse_darasa_id(raw_value: str | None) -> int | None:
    if not raw_value:
        return None
    cleaned = str(raw_value).strip()
    if cleaned.isdigit():
        return int(cleaned)
    return None


def _serve_batches(request, batches, *, base_filename: str) -> HttpResponse:
    part_param = (request.GET.get("part") or "").strip()

    if part_param:
        if not part_param.isdigit():
            raise Http404("Sehemu ya faili (part) si sahihi.")
        part_num = int(part_param)
        if part_num < 1 or part_num > len(batches):
            raise Http404("Sehemu ya faili (part) haipo.")
        batch = batches[part_num - 1]
        response = HttpResponse(batch.content, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{batch.filename}"'
        response["X-Export-Rows"] = str(batch.row_count)
        response["X-Export-Part"] = f"{batch.part}/{batch.total_parts}"
        return response

    if len(batches) == 1:
        batch = batches[0]
        response = HttpResponse(batch.content, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{batch.filename}"'
        response["X-Export-Rows"] = str(batch.row_count)
        response["X-Export-Part"] = "1/1"
        return response

    zip_bytes = build_zip_bundle(batches)
    response = HttpResponse(zip_bytes, content_type="application/zip")
    response["Content-Disposition"] = (
        f'attachment; filename="{base_filename}-parts.zip"'
    )
    response["X-Export-Parts"] = str(len(batches))
    return response


@login_required(login_url="ingia")
@ruhusa_admin
def edunexus_export_walimu_preview(request):
    export = build_teachers_export()
    context = {
        "export": export,
        "headers": TEACHERS_HEADER,
        "base_filename": TEACHERS_BASE_FILENAME,
        "max_rows": MAX_ROWS_PER_FILE,
        "max_mb": MAX_BYTES_PER_FILE // (1024 * 1024),
    }
    return render(request, "usimamizi/edunexus_export_walimu.html", context)


@login_required(login_url="ingia")
@ruhusa_admin
def edunexus_export_walimu_csv(request):
    export = build_teachers_export()
    return _serve_batches(
        request,
        export.batches,
        base_filename=TEACHERS_BASE_FILENAME,
    )


@login_required(login_url="ingia")
@ruhusa_admin
def edunexus_export_wanafunzi_preview(request):
    darasa_id = _parse_darasa_id(request.GET.get("darasa"))
    selected_darasa = (
        Darasa.objects.filter(id=darasa_id).first() if darasa_id is not None else None
    )
    export = build_students_export(
        darasa_id=selected_darasa.id if selected_darasa else None
    )
    madarasa = Darasa.objects.all().order_by("jina")
    context = {
        "export": export,
        "headers": STUDENTS_HEADER,
        "base_filename": STUDENTS_BASE_FILENAME,
        "madarasa": madarasa,
        "selected_darasa": selected_darasa,
        "darasa_filter": str(selected_darasa.id) if selected_darasa else "",
        "max_rows": MAX_ROWS_PER_FILE,
        "max_mb": MAX_BYTES_PER_FILE // (1024 * 1024),
    }
    return render(request, "usimamizi/edunexus_export_wanafunzi.html", context)


@login_required(login_url="ingia")
@ruhusa_admin
def edunexus_export_wanafunzi_csv(request):
    darasa_id = _parse_darasa_id(request.GET.get("darasa"))
    export = build_students_export(darasa_id=darasa_id)
    return _serve_batches(
        request,
        export.batches,
        base_filename=STUDENTS_BASE_FILENAME,
    )
