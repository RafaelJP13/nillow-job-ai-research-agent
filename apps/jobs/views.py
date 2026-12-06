import logging
from threading import Thread

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.scraper.collectors.infojobs import InfoJobsCollector
from apps.scraper.services import SearchService

from .models import Job, JobStatus, SearchHistory

logger = logging.getLogger(__name__)

CITIES = ("Santos", "São Vicente", "Praia Grande", "Cubatão")
DATE_FILTERS = (
    ("", "Sem filtro"),
    ("24h", "Últimas 24 horas"),
    ("3dias", "Últimos 3 dias"),
    ("1semana", "Última semana"),
)


def home(request):
    active_history_id = request.session.pop("current_search_history_id", None)
    if active_history_id:
        SearchHistory.objects.filter(
            pk=active_history_id,
            status=SearchHistory.RUNNING,
        ).update(
            status=SearchHistory.CANCELLED,
            result_job_ids=[],
            finished_at=timezone.now(),
        )
    request.session.pop("last_search_job_ids", None)
    request.session.modified = True

    tab = request.GET.get("tab", "vagas")
    resume_text = request.session.get("last_resume_text", "")
    jobs = Job.objects.all()
    if tab == "enviados":
        if request.user.is_authenticated:
            job_ids = JobStatus.objects.filter(
                user=request.user,
                status=JobStatus.SENT,
            ).values("job_id")
            jobs = jobs.filter(pk__in=job_ids)
        else:
            jobs = jobs.none()
    elif tab == "removidos":
        if request.user.is_authenticated:
            job_ids = JobStatus.objects.filter(
                user=request.user,
                status=JobStatus.REMOVED,
            ).values("job_id")
            jobs = jobs.filter(pk__in=job_ids)
        else:
            jobs = jobs.none()
    else:
        tab = "vagas"
        jobs = jobs.none()
        if request.user.is_authenticated:
            removed_or_sent = JobStatus.objects.filter(
                user=request.user,
                status__in=(JobStatus.SENT, JobStatus.REMOVED),
            ).values("job_id")
            jobs = jobs.exclude(pk__in=removed_or_sent)

    paginator = Paginator(jobs.select_related("company"), 12)
    page = paginator.get_page(request.GET.get("page"))
    return render(request, "jobs/home.html", {
        "job_page": page,
        "tab": tab,
        "cities": CITIES,
        "date_filters": DATE_FILTERS,
        "selected_cities": request.session.get("last_search_cities", []),
        "selected_date_filter": request.session.get("last_search_date_filter", ""),
        "resume_text": resume_text,
        "embedding_model": settings.OLLAMA_EMBEDDING_MODEL,
        "active_search_history_id": None,
    })


@require_POST
def search(request):
    selected_cities = request.POST.getlist("cities")
    if not selected_cities:
        selected_cities = list(CITIES)
    date_filter = request.POST.get("date_filter", "")
    if date_filter not in {"", "24h", "3dias", "1semana"}:
        date_filter = ""
    resume_text = request.POST.get("resume", "").strip()
    if len(resume_text) > 20000:
        resume_text = resume_text[:20000]

    user = request.user if request.user.is_authenticated else None
    previous_history_id = request.session.pop("current_search_history_id", None)
    if previous_history_id:
        SearchHistory.objects.filter(
            pk=previous_history_id,
            status=SearchHistory.RUNNING,
        ).update(
            status=SearchHistory.CANCELLED,
            result_job_ids=[],
            finished_at=timezone.now(),
        )
    history = SearchHistory.objects.create(
        user=user,
        cities_requested=selected_cities,
        date_filter=date_filter,
        resume_text=resume_text,
    )
    user_id = user.pk if user else None
    request.session["current_search_history_id"] = history.pk
    request.session["last_search_cities"] = selected_cities
    request.session["last_search_date_filter"] = date_filter
    request.session["last_resume_text"] = resume_text

    def run_search():
        thread_user = None
        if user_id:
            thread_user = get_user_model().objects.filter(pk=user_id).first()
        try:
            service = SearchService(InfoJobsCollector())
            service.run(
                thread_user,
                selected_cities,
                date_filter=date_filter,
                history=history,
                resume_text=resume_text,
            )
        except Exception as exc:
            logger.exception("Search %s failed", history.pk)
            SearchHistory.objects.filter(
                pk=history.pk,
                status=SearchHistory.RUNNING,
            ).update(
                status=SearchHistory.FAILED,
                error_message=str(exc),
                finished_at=timezone.now(),
            )

    Thread(target=run_search, daemon=True, name=f"nillow-search-{history.pk}").start()
    return JsonResponse(
        {
            "accepted": True,
            "history_id": history.pk,
            "status": "running",
        },
        status=202,
    )


def search_status(request, history_id):
    history = get_object_or_404(SearchHistory, pk=history_id)
    if history.user_id and (
        not request.user.is_authenticated
        or history.user_id != request.user.pk
    ):
        return JsonResponse({"detail": "Não autorizado."}, status=403)
    if (
        history.user_id is None
        and request.session.get("current_search_history_id") != history.pk
    ):
        return JsonResponse({"detail": "Não autorizado."}, status=403)

    jobs_by_id = Job.objects.filter(
        pk__in=history.result_job_ids,
    ).select_related("company").in_bulk()
    hidden_job_ids = set()
    if request.user.is_authenticated:
        hidden_job_ids = set(JobStatus.objects.filter(
            user=request.user,
            status__in=(JobStatus.SENT, JobStatus.REMOVED),
        ).values_list("job_id", flat=True))
    jobs = [
        jobs_by_id[job_id]
        for job_id in history.result_job_ids
        if job_id in jobs_by_id and job_id not in hidden_job_ids
    ]
    for job in jobs:
        match = history.match_data.get(str(job.pk), {})
        job.match_score = match.get("score")
        job.match_summary = match.get("summary", "")
        job.missing_requirements = match.get("missing_requirements", [])
    job_page = Paginator(jobs, 12).get_page(request.GET.get("page"))

    return JsonResponse(
        {
            "status": history.status,
            "jobs_found": history.jobs_found,
            "matches_found": len(history.result_job_ids),
            "ai_processed": history.ai_processed,
            "jobs_created": history.jobs_created,
            "error_message": history.error_message,
            "html": render_to_string(
                "jobs/_job_results.html",
                {"job_page": job_page, "tab": "vagas", "request": request},
                request=request,
            ),
        }
    )


@require_POST
def update_status(request, job_id, status):
    if not request.user.is_authenticated:
        messages.error(request, "Faça login para alterar o status das vagas.")
        return redirect("login")

    job = get_object_or_404(Job, pk=job_id)
    if status not in {JobStatus.SENT, JobStatus.REMOVED, JobStatus.AVAILABLE}:
        messages.error(request, "Status inválido.")
        return redirect("jobs:home")

    if status == JobStatus.AVAILABLE:
        JobStatus.objects.filter(user=request.user, job=job).delete()
    else:
        JobStatus.objects.update_or_create(
            user=request.user,
            job=job,
            defaults={"status": status},
        )
    return redirect(request.POST.get("next", "jobs:home"))
