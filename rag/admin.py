"""US9: the answer accuracy page in the Django admin (Rag > Answer accuracy)."""

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import path, reverse
from django.views.decorators.http import require_POST

from . import accuracy
from .known_questions import BY_KEY, KNOWN_QUESTIONS
from .models import AccuracyResult, AccuracyRun


def result_data(result):
    return {
        "outcome": result.outcome,
        "label": result.get_outcome_display(),
        "reasons": result.reasons,
        "answer": result.answer,
        "sources": result.sources,
        "question_type": result.question_type,
        "seconds": round(result.duration_ms / 1000, 1),
        "run": result.run_id,
        "when": result.created_at.strftime("%Y-%m-%d %H:%M UTC"),
    }


class AccuracyResultInline(admin.TabularInline):
    model = AccuracyResult
    extra = 0
    can_delete = False
    fields = ("question", "expected", "outcome", "reasons", "answer", "cited", "question_type", "duration_ms")
    readonly_fields = fields

    @admin.display(description="Sources")
    def cited(self, result):
        return "; ".join(result.sources) or "None"

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(AccuracyRun)
class AccuracyRunAdmin(admin.ModelAdmin):
    """The list page is replaced by the accuracy page; each saved run keeps a read-only detail page."""

    readonly_fields = ("started_at", "finished_at", "started_by", "model_name", "planned", "result", "accuracy_percent")
    fields = readonly_fields
    inlines = [AccuracyResultInline]

    @admin.display(description="Result")
    def result(self, run):
        text = f"{run.passed} passed, {run.failed} failed"
        return f"{text}, {run.errors} not graded" if run.errors else text

    @admin.display(description="Accuracy")
    def accuracy_percent(self, run):
        return "—" if run.accuracy is None else f"{run.accuracy}%"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path("start/", view(require_POST(self.start)), name="rag_accuracy_start"),
            path("run-case/", view(require_POST(self.run_case)), name="rag_accuracy_run_case"),
            path("finish/", view(require_POST(self.finish)), name="rag_accuracy_finish"),
        ] + super().get_urls()

    def can_run(self, request):
        if not request.user.has_perm("rag.add_accuracyrun"):
            raise PermissionDenied

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        latest = accuracy.latest_results()
        return render(request, "rag/admin/accuracy.html", {
            **self.admin_site.each_context(request),
            "title": "Answer accuracy",
            "opts": self.model._meta,
            "cases": KNOWN_QUESTIONS,
            "latest": {key: result_data(result) for key, result in latest.items()},
            "can_run": request.user.has_perm("rag.add_accuracyrun"),
            "recent_runs": AccuracyRun.objects.all()[:15],
            "seconds_per_call": accuracy.SECONDS_PER_CALL,
        })

    def start(self, request):
        """Start a run of one question (``key``) or of all of them."""
        self.can_run(request)
        key = request.POST.get("key")
        if key and key not in BY_KEY:
            return JsonResponse({"error": "There is no known question with that key."}, status=400)
        cases = [BY_KEY[key]] if key else KNOWN_QUESTIONS
        run = accuracy.start_run(cases, request.user)
        return JsonResponse({
            "run": run.pk,
            "cases": [{"key": case.key, "calls": accuracy.model_calls(case)} for case in cases],
        })

    def run_case(self, request):
        self.can_run(request)
        run = get_object_or_404(AccuracyRun, pk=request.POST.get("run"), finished_at__isnull=True)
        case = BY_KEY.get(request.POST.get("key"))
        if case is None:
            raise Http404
        return JsonResponse(result_data(accuracy.run_case(run, case)))

    def finish(self, request):
        self.can_run(request)
        run = accuracy.finish_run(get_object_or_404(AccuracyRun, pk=request.POST.get("run")))
        return JsonResponse({
            "run": run.pk,
            "passed": run.passed,
            "failed": run.failed,
            "errors": run.errors,
            "accuracy": run.accuracy,
            "url": reverse("admin:rag_accuracyrun_change", args=[run.pk]),
        })
