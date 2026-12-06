"""US9: saved runs of the known questions (rag/known_questions.py) and their results."""

from django.conf import settings
from django.db import models


class AccuracyRun(models.Model):
    """One run of some or all of the known questions."""

    started_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    started_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    model_name = models.CharField(max_length=80, blank=True)
    planned = models.PositiveIntegerField("questions", default=0)

    class Meta:
        ordering = ["-started_at", "-id"]
        verbose_name = "accuracy run"
        verbose_name_plural = "answer accuracy"

    def __str__(self):
        return f"Accuracy run #{self.pk}"

    def count(self, outcome):
        return self.results.filter(outcome=outcome).count()

    @property
    def passed(self):
        return self.count(AccuracyResult.PASSED)

    @property
    def failed(self):
        return self.count(AccuracyResult.FAILED)

    @property
    def errors(self):
        return self.count(AccuracyResult.ERROR)

    @property
    def accuracy(self):
        """Share of graded questions answered correctly. Questions that could not be asked don't count."""
        graded = self.passed + self.failed
        return round(100 * self.passed / graded, 1) if graded else None


class AccuracyResult(models.Model):
    PASSED, FAILED, ERROR = "passed", "failed", "error"
    OUTCOMES = [(PASSED, "Passed"), (FAILED, "Failed"), (ERROR, "Not graded")]

    run = models.ForeignKey(AccuracyRun, on_delete=models.CASCADE, related_name="results")
    key = models.CharField(max_length=80)
    # The question and correct answer as they were when this run asked them.
    question = models.CharField(max_length=500)
    expected = models.TextField(blank=True)
    outcome = models.CharField(max_length=10, choices=OUTCOMES)
    reasons = models.TextField(blank=True)
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list)
    question_type = models.CharField(max_length=40, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["run", "key"], name="rag_one_result_per_question_per_run")]

    def __str__(self):
        return f"{self.get_outcome_display()}: {self.question}"
