from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from .extraction import IngestionError
from .maintenance import clear_knowledge_base
from .models import Chunk, DataSource
from .services import ingest_source, published_chunks
from .tests import KnowledgeTestCase, make_pdf, sample_pdf


class KnowledgeMaintenanceTests(KnowledgeTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = get_user_model().objects.create_superuser('admin')

    def setUp(self):
        super().setUp()
        self.url = reverse('admin:knowledge_datasource_maintenance')
        self.client.force_login(self.admin)

    def test_change_list_links_to_maintenance(self):
        page = self.client.get(reverse('admin:knowledge_datasource_changelist'))
        self.assertContains(page, self.url)

    def test_clear_requires_confirmation_and_preserves_source_records_and_files(self):
        pdf = self.create_pdf_source(file=make_pdf(content=sample_pdf()))
        ingest_source(pdf)
        inactive = self.create_catalog_source(is_active=False)
        Chunk.objects.create(source=inactive, position=0, text='Inactive index entry')
        inactive.mark_failed('Previous import failure')

        self.assertContains(self.client.get(self.url), 'Clear knowledge base')
        self.assertContains(
            self.client.post(self.url, {'operation': 'clear'}, follow=True),
            'Confirm that you want to clear the knowledge base.',
        )
        self.assertEqual(Chunk.objects.count(), 2)

        response = self.client.post(
            self.url, {'operation': 'clear', 'confirm_clear': 'yes'}, follow=True,
        )
        self.assertContains(response, 'Removed 2 indexed passages.')
        self.assertFalse(Chunk.objects.exists())
        self.assertEqual(DataSource.objects.count(), 2)
        for source in (pdf, inactive):
            source.refresh_from_db()
            self.assertEqual(source.status, DataSource.Status.PENDING)
            self.assertIsNone(source.last_ingested_at)
            self.assertEqual(source.last_error, '')
        self.assertFalse(inactive.is_active)
        self.assertTrue(pdf.file.storage.exists(pdf.file.name))

    def test_clear_leaves_index_unchanged_while_an_import_is_running(self):
        source = self.create_pdf_source(file=make_pdf(content=sample_pdf()))
        ingest_source(source)
        busy = self.create_catalog_source()
        busy.mark_ingesting()
        response = self.client.post(
            self.url, {'operation': 'clear', 'confirm_clear': 'yes'}, follow=True,
        )
        self.assertContains(response, 'An import is in progress.')
        self.assertEqual(published_chunks().count(), 1)

    def test_reload_uses_both_ingestion_methods_and_reports_partial_failure(self):
        catalog = self.create_catalog_source(name='Catalog')
        pdf = self.create_pdf_source(name='Requirements', file=make_pdf(content=sample_pdf()))
        failed = self.create_catalog_source(name='Broken catalog', url=catalog.url + 'broken/')
        inactive = self.create_catalog_source(name='Disabled catalog', is_active=False)
        ingest_source(pdf)
        self.client.post(self.url, {'operation': 'clear', 'confirm_clear': 'yes'})
        self.assertFalse(published_chunks().exists())

        def fetch(url):
            if url == failed.url:
                raise IngestionError('Catalog unavailable')
            return '<main><p>CS 1332 Data Structures</p></main>'

        with patch('knowledge.services.fetch_html', side_effect=fetch) as fetch_html:
            response = self.client.post(self.url, {'operation': 'reload'}, follow=True)

        self.assertContains(response, 'Reloaded 2 sources.')
        self.assertContains(response, 'Broken catalog: Catalog unavailable')
        self.assertEqual(fetch_html.call_count, 2)
        self.assertEqual(set(published_chunks().values_list('source_id', flat=True)), {
            catalog.pk, pdf.pk,
        })
        self.assertEqual(pdf.chunks.get().page_number, 1)
        inactive.refresh_from_db()
        self.assertEqual(inactive.status, DataSource.Status.PENDING)

    def test_report_when_there_are_no_active_sources(self):
        self.create_catalog_source(is_active=False)
        response = self.client.post(self.url, {'operation': 'reload'}, follow=True)
        self.assertContains(response, 'There are no active sources to reload.')

    def test_failed_reload_keeps_previous_passages_searchable(self):
        source = self.create_catalog_source()
        with patch('knowledge.services.fetch_html', return_value='<main><p>CS 1332</p></main>'):
            ingest_source(source)
        original = published_chunks().get()
        with patch('knowledge.services.fetch_html', side_effect=IngestionError('Catalog unavailable')):
            response = self.client.post(self.url, {'operation': 'reload'}, follow=True)
        self.assertContains(response, 'Failed: 1.')
        self.assertContains(response, 'Catalog unavailable')
        self.assertEqual(published_chunks().get(), original)

    def test_reload_skips_remaining_sources_if_a_clear_runs_between_imports(self):
        first = self.create_catalog_source(name='First')
        self.create_catalog_source(name='Second')

        from .maintenance import _reload_source

        def ingest_then_clear(source):
            result = _reload_source(source)
            if source.pk == first.pk:
                clear_knowledge_base()
            return result

        with (
            patch('knowledge.maintenance._reload_source', side_effect=ingest_then_clear),
            patch('knowledge.services.fetch_html', return_value='<main><p>CS 1332</p></main>') as fetch,
        ):
            response = self.client.post(self.url, {'operation': 'reload'}, follow=True)

        fetch.assert_called_once()
        self.assertContains(response, 'Skipped because they changed or were busy: 1.')
        self.assertFalse(Chunk.objects.exists())

    def test_staff_without_change_permission_and_students_cannot_run_actions(self):
        self.client.force_login(self.staff)
        self.assertEqual(self.client.post(self.url, {'operation': 'reload'}).status_code, 403)
        self.client.force_login(self.regular)
        response = self.client.post(self.url, {'operation': 'reload'})
        self.assertRedirects(response, f"{reverse('admin:login')}?next={self.url}")

    def test_actions_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(self.url, {'operation': 'reload'}).status_code, 403)
