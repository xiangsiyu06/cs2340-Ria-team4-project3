from math import ceil
from urllib.parse import urlencode

from django.conf import settings
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET

from .forms import MajorSwitchForm
from .services import match_requirements

CREDITS_PER_SEMESTER = 12


def summarize(progress):
    total = progress.credits_required
    remaining = None if total is None else total - progress.credits_earned
    return {
        'progress': progress,
        'remaining': remaining,
        'semesters': None if remaining is None else ceil(remaining / CREDITS_PER_SEMESTER),
        'sources': tuple(dict.fromkeys(requirement.source for requirement in progress.requirements)),
    }


@require_GET
def compare(request):
    inputs = {name: request.GET.get(name, '') for name in MajorSwitchForm.base_fields}
    if 'compare' not in request.GET:
        return render(request, 'planner/comparison.html', {'form': MajorSwitchForm(initial=inputs)})

    form = MajorSwitchForm(inputs)
    if not form.is_valid():
        return render(request, 'planner/comparison.html', {'form': form})

    current, target, courses = (form.cleaned_data[name] for name in ('current', 'target', 'courses'))
    before = summarize(match_requirements(current, courses))
    after = summarize(match_requirements(target, courses))
    credit_delta = semester_delta = None
    if before['remaining'] is not None and after['remaining'] is not None:
        credit_delta = after['remaining'] - before['remaining']
        semester_delta = after['semesters'] - before['semesters']

    route = reverse('planner:compare')
    entered = urlencode({'current': current.pk, 'target': target.pk, 'courses': ', '.join(courses)})
    comparison_url = f'{route}?{entered}&compare=1'
    if request.GET.get('follow_up') == '1':
        unused = ', '.join(after['progress'].unused_courses[:8])
        unmatched = set(after['progress'].unused_courses)
        applied = ', '.join([code for code in courses if code not in unmatched][:8])
        remaining = after['remaining']
        context = (
            f'Major-switch comparison from {current} to {target}. '
            f'Target requirements satisfied: {after["progress"].satisfied_count} of {after["progress"].total_count}. '
            f'Target credits remaining in the checked requirements: {remaining if remaining is not None else "unknown"}. '
            f'Courses applied to the target (up to 8): {applied or "none"}. '
            f'Courses not applied to the checked target requirements (up to 8): {unused or "none"}. '
            'Use official sources for any advice.\n\nStudent question: '
        )
        return render(request, 'frontend/chat.html', {
            'chat_api_url': getattr(settings, 'DEGREEGUIDE_CHAT_API_URL', None) or reverse('rag:ask'),
            'comparison_url': comparison_url,
            'comparison_context': context,
            'comparison_prompt': f'Which requirements should I look at first if I switch to {target.major}?',
        })

    return render(request, 'planner/comparison.html', {
        'form': form,
        'before': before,
        'after': after,
        'credit_delta': credit_delta,
        'semester_delta': semester_delta,
        'credit_load': CREDITS_PER_SEMESTER,
        'edit_url': f'{route}?{entered}',
        'follow_up_url': f'{comparison_url}&follow_up=1',
    })
