from datetime import datetime, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError
from django.test import TestCase
from django.urls import reverse

from rag.llm import LLMUnavailable
from rag.services import Answer, InvalidQuestion

from .models import QueryLog


class QueryRecordingTests(TestCase):
    def ask(self):
        return self.client.post(
            reverse('rag:ask'), {'question': 'What do I need to graduate?'},
            content_type='application/json',
        )

    @patch('monitoring.recording.perf_counter', side_effect=[12.0, 12.125])
    @patch('rag.views.answer', return_value=Answer('I could not find that in the catalog.'))
    def test_chat_reply_records_elapsed_time(self, answer, timer):
        response = self.ask()
        self.assertEqual(response.status_code, 200)
        entry = QueryLog.objects.get()
        self.assertEqual(entry.duration_ms, 125)
        self.assertEqual(entry.status_code, 200)

    @patch('rag.views.answer', side_effect=LLMUnavailable('test timeout'))
    def test_model_failure_records_service_status(self, answer):
        with self.assertLogs('rag.views', level='ERROR'):
            self.assertEqual(self.ask().status_code, 503)
        self.assertEqual(QueryLog.objects.get().status_code, 503)

    @patch('rag.views.answer', side_effect=InvalidQuestion('test invalid question'))
    def test_rejected_requests_do_not_inflate_query_counts(self, answer):
        self.assertEqual(self.ask().status_code, 400)
        self.assertEqual(self.client.get(reverse('rag:ask')).status_code, 405)
        self.assertFalse(QueryLog.objects.exists())

    @patch('monitoring.recording.QueryLog.objects.create', side_effect=DatabaseError)
    @patch('rag.views.answer', return_value=Answer('A normal reply.'))
    def test_logging_failure_does_not_interrupt_chat(self, answer, create):
        with self.assertLogs('monitoring.recording', level='ERROR'):
            response = self.ask()
        self.assertEqual(response.json()['answer'], 'A normal reply.')


class MonitoringAdminTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.admin = users.create_superuser(username='monitoring-admin')
        cls.staff_without_permission = users.create_user(username='staff', is_staff=True)

    def setUp(self):
        self.logs_url = reverse('admin:monitoring_querylog_changelist')

    def test_log_access_requires_admin_permissions(self):
        response = self.client.get(self.logs_url)
        self.assertRedirects(response, f"{reverse('admin:login')}?next={self.logs_url}")
        self.client.force_login(self.staff_without_permission)
        self.assertEqual(self.client.get(self.logs_url).status_code, 403)

    def test_dashboard_shows_latency_and_failures(self):
        QueryLog.objects.create(duration_ms=100, status_code=200)
        QueryLog.objects.create(duration_ms=300, status_code=503)
        self.client.force_login(self.admin)
        self.assertRedirects(self.client.get(reverse('monitoring:dashboard')), self.logs_url)
        response = self.client.get(self.logs_url)
        self.assertContains(response, 'Chat performance')
        self.assertContains(response, '200.0 ms')
        self.assertEqual(response.context['performance']['failures'], 1)

    def test_usage_log_filters_rows_and_summary_together(self):
        QueryLog.objects.create(
            requested_at=datetime(2026, 12, 1, 20, 15, 10, tzinfo=timezone.utc),
            duration_ms=100, status_code=200,
        )
        QueryLog.objects.create(
            requested_at=datetime(2026, 12, 1, 20, 15, 20, tzinfo=timezone.utc),
            duration_ms=300, status_code=503,
        )
        self.client.force_login(self.admin)
        response = self.client.get(self.logs_url, {'status_code__exact': 503})
        self.assertEqual(response.context['cl'].result_count, 1)
        self.assertContains(response, '2026-12-01 20:15:20')
        self.assertNotContains(response, '2026-12-01 20:15:10')
        self.assertContains(response, '300.0 ms')
        self.assertEqual(response.context['performance']['failures'], 1)

    def test_administrators_cannot_edit_or_delete_log_entries(self):
        entry = QueryLog.objects.create(duration_ms=100, status_code=200)
        self.client.force_login(self.admin)
        change_url = reverse('admin:monitoring_querylog_change', args=[entry.pk])
        delete_url = reverse('admin:monitoring_querylog_delete', args=[entry.pk])
        self.assertEqual(self.client.post(change_url, {'status_code': 503}).status_code, 403)
        self.assertEqual(self.client.post(delete_url, {'post': 'yes'}).status_code, 403)
        self.assertEqual(QueryLog.objects.get(pk=entry.pk).status_code, 200)
