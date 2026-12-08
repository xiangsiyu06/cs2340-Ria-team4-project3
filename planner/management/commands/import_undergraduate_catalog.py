from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from knowledge.extraction import IngestionError, fetch_html, html_sections
from knowledge.preprocessing import prepare_chunks
from knowledge.models import Chunk, DataSource
from knowledge.services import term_vector
from planner.models import DegreeProgram, RequirementCourse, RequirementGroup

YEAR = '2026-2027'


@transaction.atomic
def load(payload, apply):
    sources = {}
    for source in DataSource.objects.filter(catalog_year=YEAR, source_type=DataSource.SourceType.CATALOG_URL):
        parts = urlsplit(source.url)
        if parts.hostname == 'catalog.gatech.edu':
            sources.setdefault(parts.path.rstrip('/'), []).append(source)

    programs = {
        (program.major.casefold(), program.thread.casefold()): program
        for program in DegreeProgram.objects.filter(catalog_year=YEAR)
    }
    sources_with_chunks = set(Chunk.objects.values_list('source_id', flat=True).distinct())
    programs_with_courses = set(
        RequirementGroup.objects.filter(courses__isnull=False).values_list('program_id', flat=True).distinct()
    )
    stats = dict.fromkeys(('pages_added', 'pages_indexed', 'planner_programs_added', 'requirements_added'), 0)
    for url, title, major, chunks, variants in payload:
        path = urlsplit(url).path.rstrip('/')
        existing = sources.get(path, [])
        if existing and not any(source.is_active for source in existing):
            print('Preserved inactive source:', path)
            continue
        active = [source for source in existing if source.is_active]
        if active:
            source = max(active, key=lambda source: (source.pk in sources_with_chunks, -source.pk))
        else:
            source = DataSource.objects.create(
                name=title[:200], source_type=DataSource.SourceType.CATALOG_URL, url=url,
                major=major, catalog_year=YEAR, is_active=True,
            )
            stats['pages_added'] += 1
        if chunks and source.pk not in sources_with_chunks:
            Chunk.objects.bulk_create([
                Chunk(source=source, position=i, section=section, anchor=anchor,
                      text=text, vector=term_vector(text))
                for i, (section, anchor, text) in enumerate(chunks)
            ], batch_size=200)
            source.mark_ready()
            stats['pages_indexed'] += 1

        for thread, rules in variants:
            key = (major.casefold(), thread.casefold())
            program = programs.get(key)
            if not program and thread.casefold() == 'general':
                program = programs.get((major.casefold(), ''))
            if program and program.pk in programs_with_courses:
                continue
            if not program:
                program = DegreeProgram.objects.create(major=major, catalog_year=YEAR, thread=thread)
                programs[key] = program
                stats['planner_programs_added'] += 1
            groups = RequirementGroup.objects.bulk_create([
                RequirementGroup(program=program, source=source, source_url=url, position=i,
                                 name=name, rule=rule, required_count=count, credit_hours=credits)
                for i, (name, rule, count, credits, _) in enumerate(rules)
            ])
            RequirementCourse.objects.bulk_create([
                RequirementCourse(group=group, code=code, credits=credits)
                for group, rule in zip(groups, rules)
                for code, credits in rule[4]
            ], batch_size=400)
            programs_with_courses.add(program.pk)
            stats['requirements_added'] += len(groups)

    expected = {item[2].casefold() for item in payload if item[4]}
    actual = {major.casefold() for major in DegreeProgram.objects.available().filter(catalog_year=YEAR).values_list('major', flat=True)}
    if missing := sorted(expected - actual):
        raise ValueError(f'Missing programs after import: {missing}')
    result = stats, len(actual)
    if not apply:
        transaction.set_rollback(True)
    return result




SNAPSHOT = Path(__file__).resolve().parents[2] / 'catalog_data' / f'{YEAR}.json.gz'


def fetch_chunks(url):
    _, sections = html_sections(fetch_html(url))
    chunks = prepare_chunks(sections)
    if not chunks:
        raise IngestionError(f'No catalog content found at {url}')
    return [(chunk.heading[:255], chunk.anchor[:255], chunk.text) for chunk in chunks]


class Command(BaseCommand):
    help = 'Load the 2026–2027 Georgia Tech undergraduate catalog. Dry run unless --apply is passed.'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Save the staged import to the database.')

    def handle(self, *args, apply, **options):
        with gzip.open(SNAPSHOT, 'rt', encoding='utf-8') as file:
            records = json.load(file)
        existing = DataSource.objects.filter(
            catalog_year=YEAR, source_type=DataSource.SourceType.CATALOG_URL,
        )
        active = set(existing.filter(is_active=True).values_list('url', flat=True))
        inactive = set(existing.filter(is_active=False).values_list('url', flat=True))
        indexed = set(existing.filter(is_active=True, chunks__isnull=False).values_list('url', flat=True))
        normalize = lambda urls: {url.rstrip('/') for url in urls}
        skip = normalize(indexed) | (normalize(inactive) - normalize(active))
        pending = [url for url, *_ in records if url.rstrip('/') not in skip]
        self.stdout.write(f'{len(records)} catalog pages, {len(pending)} to fetch.')
        try:
            with ThreadPoolExecutor(max_workers=6) as pool:
                downloaded = dict(zip(pending, pool.map(fetch_chunks, pending)))
            stats, majors = load(
                ((url, title, major, downloaded.get(url, ()), programs)
                 for url, title, major, programs in records),
                apply,
            )
        except (IngestionError, ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(str(stats))
        self.stdout.write(f'{majors} undergraduate majors available for the {YEAR} catalog.')
        self.stdout.write('Catalog import applied.' if apply else 'Dry run passed. Database changes rolled back.')
