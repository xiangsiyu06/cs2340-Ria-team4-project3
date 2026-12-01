from collections import Counter

from django.db import transaction
from django.utils import timezone

from .models import Chunk, DataSource
from .services import build_source_chunks, ingestion_error_message, replace_source_chunks


class ImportInProgress(Exception):
    pass


@transaction.atomic
def clear_knowledge_base():
    # Start with the write so the status check and deletion share the same
    # write transaction on SQLite. Roll back the reset if an import owns a source.
    importing = DataSource.objects.filter(status=DataSource.Status.INGESTING)
    DataSource.objects.exclude(status=DataSource.Status.INGESTING).update(
        status=DataSource.Status.PENDING, last_ingested_at=None, last_error='',
        updated_at=timezone.now(),
    )
    if importing.exists():
        raise ImportInProgress
    _, deleted = Chunk.objects.all().delete()
    return deleted.get(Chunk._meta.label, 0)


def reload_knowledge_base():
    # A later source edit or clear changes updated_at and invalidates the snapshot.
    sources = list(DataSource.objects.filter(is_active=True).order_by('pk'))
    return Counter(_reload_source(source) for source in sources)


def _reload_source(source):
    current = DataSource.objects.filter(
        pk=source.pk, updated_at=source.updated_at, is_active=True,
    ).exclude(status=DataSource.Status.INGESTING)
    if not current.exists():
        return 'skipped'

    try:
        chunks = build_source_chunks(source)
        with transaction.atomic():
            if not current.update(updated_at=timezone.now()):
                return 'skipped'
            replace_source_chunks(source, chunks)
    except Exception as exc:
        error = ingestion_error_message(source, exc)
        # A failed refresh of a published source leaves its last good import searchable.
        status = source.status if source.status == DataSource.Status.READY else DataSource.Status.FAILED
        if current.update(status=status, last_error=error, updated_at=timezone.now()):
            return 'failed'
        return 'skipped'
    return 'reloaded'
