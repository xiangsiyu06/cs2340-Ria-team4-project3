from django.contrib import admin
from django.db.models import Avg, Count, Q

from .models import QueryLog


@admin.register(QueryLog)
class QueryLogAdmin(admin.ModelAdmin):
    change_list_template = 'monitoring/admin/query_logs.html'
    list_display = ('duration_ms', 'status_code')
    actions = None

    def changelist_view(self, request, extra_context=None):
        response = super().changelist_view(request, extra_context)
        context = getattr(response, 'context_data', None)
        if context and 'cl' in context:
            context['performance'] = context['cl'].queryset.aggregate(
                average_duration=Avg('duration_ms'),
                failures=Count('pk', filter=Q(status_code__gte=500)),
            )
        return response

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
