from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseBadRequest, HttpResponseNotAllowed
from django.shortcuts import redirect, render
from django.urls import path

from .maintenance import ImportInProgress, clear_knowledge_base, reload_knowledge_base
from .models import DataSource
from .services import published_chunks


@admin.register(DataSource)
class DataSourceAdmin(admin.ModelAdmin):
    change_list_template = 'knowledge/admin/change_list.html'
    list_display = (
        'name', 'source_type', 'major', 'catalog_year',
        'is_active', 'status', 'last_ingested_at',
    )
    list_filter = ('source_type', 'status', 'is_active', 'major')
    search_fields = ('name', 'major', 'url')
    readonly_fields = ('created_at', 'updated_at')

    def get_urls(self):
        return [
            path(
                'maintenance/', self.admin_site.admin_view(self.maintenance),
                name='knowledge_datasource_maintenance',
            ),
        ] + super().get_urls()

    def maintenance(self, request):
        if not self.has_change_permission(request):
            raise PermissionDenied
        if request.method in ('GET', 'HEAD'):
            active_sources = self.get_queryset(request).filter(is_active=True)
            request.current_app = self.admin_site.name
            return render(request, 'knowledge/admin/maintenance.html', {
                **self.admin_site.each_context(request),
                'title': 'Knowledge base maintenance',
                'active_count': active_sources.count(),
                'passage_count': published_chunks().count(),
                'failed_sources': active_sources.exclude(last_error=''),
            })
        if request.method != 'POST':
            return HttpResponseNotAllowed(['GET', 'HEAD', 'POST'])

        operation = request.POST.get('operation')
        if operation == 'clear':
            self._clear_index(request)
        elif operation == 'reload':
            self._reload_index(request)
        else:
            return HttpResponseBadRequest('Choose a knowledge base operation.')
        return redirect('admin:knowledge_datasource_maintenance')

    def _clear_index(self, request):
        if request.POST.get('confirm_clear') != 'yes':
            self.message_user(request, 'Confirm that you want to clear the knowledge base.', messages.ERROR)
            return
        try:
            count = clear_knowledge_base()
        except ImportInProgress:
            self.message_user(
                request,
                'An import is in progress. Wait for it to finish and try again. '
                'If the import was interrupted, reset its source status to Pending in Data sources.',
                messages.WARNING,
            )
        else:
            self.message_user(request, f'Removed {count} indexed passages.', messages.SUCCESS)

    def _reload_index(self, request):
        outcomes = reload_knowledge_base()
        if not outcomes:
            self.message_user(request, 'There are no active sources to reload.', messages.INFO)
            return
        self.message_user(
            request,
            f"Reloaded {outcomes['reloaded']} sources. Failed: {outcomes['failed']}. "
            f"Skipped because they changed or were busy: {outcomes['skipped']}.",
            messages.WARNING if outcomes['failed'] or outcomes['skipped'] else messages.SUCCESS,
        )
