from django.db import models
from django.utils import timezone


class QueryLog(models.Model):
    requested_at = models.DateTimeField(default=timezone.now, db_index=True)
    duration_ms = models.PositiveIntegerField('response time (ms)')
    status_code = models.PositiveSmallIntegerField('HTTP status')

    class Meta:
        ordering = ('-requested_at', '-pk')

    def __str__(self):
        return f'Query #{self.pk}'
