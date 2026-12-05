from django.test import TestCase
from django.urls import reverse

from .models import DegreeProgram, RequirementGroup
from .tests import make_group, make_source


class MajorSwitchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.me = DegreeProgram.objects.create(major='Mechanical Engineering', catalog_year='2026-2027')
        cls.ie = DegreeProgram.objects.create(major='Industrial Engineering', catalog_year='2026-2027', thread='General')
        me_source = make_source(major=cls.me.major, name='ME catalog')
        ie_source = make_source(major=cls.ie.major, name='IE catalog')
        all_courses = RequirementGroup.Rule.ALL
        make_group(cls.me, me_source, 'Mechanical core', all_courses, [('MATH 1551', 2), ('ME 3058', 3)], credit_hours=5)
        cls.target_group = make_group(
            cls.ie, ie_source, 'Industrial core', all_courses,
            [('MATH 1551', 2), ('CS 1301', 3), ('ISYE 2027', 3)], credit_hours=8,
        )

    def compare(self, **inputs):
        values = {'compare': '1', 'current': self.me.pk, 'target': self.ie.pk, 'courses': 'math1551, ME-3058'}
        return self.client.get(reverse('planner:compare'), values | inputs)

    def test_same_courses_are_compared_using_each_programs_requirements(self):
        page = self.compare()
        self.assertEqual(page.context['before']['remaining'], 0)
        self.assertEqual(page.context['after']['remaining'], 6)
        self.assertEqual(page.context['semester_delta'], 1)
        self.assertContains(page, '+6 credit hours')
        self.assertContains(page, 'Counted:</span> MATH 1551')
        self.assertContains(page, 'CS 1301, ISYE 2027')
        self.assertEqual(page.context['after']['progress'].unused_courses, ('ME 3058',))
        self.assertContains(page, 'IE catalog')
        self.assertContains(page, 'Print or save PDF')

    def test_unknown_credit_data_is_not_reported_as_zero(self):
        self.target_group.credit_hours = None
        self.target_group.save(update_fields=['credit_hours'])
        self.target_group.courses.filter(code='ISYE 2027').update(credits=None)
        self.assertIsNone(self.compare().context['credit_delta'])

    def test_invalid_inputs_keep_the_form_and_explain_the_issue(self):
        self.assertContains(self.compare(target=self.me.pk), 'Choose a different major')
        self.assertContains(self.compare(courses='chemistry'), 'like CS 1331')
        self.assertContains(self.compare(courses=''), 'courses you&#x27;ve completed')
        self.target_group.source.is_active = False
        self.target_group.source.save(update_fields=['is_active'])
        self.assertContains(self.compare(), 'Select a valid choice')

    def test_edit_and_follow_up_retain_the_comparison(self):
        result = self.compare()
        edit = self.client.get(result.context['edit_url'])
        self.assertEqual(edit.context['form'].initial['courses'], 'MATH 1551, ME 3058')
        chat = self.client.get(result.context['follow_up_url'])
        self.assertContains(chat, 'Back to comparison')
        self.assertContains(chat, 'id="comparison-context"')
        self.assertIn('Mechanical Engineering', chat.context['comparison_context'])
        self.assertIn('ME 3058', chat.context['comparison_context'])
        self.assertContains(chat, 'data-api-url="/rag/ask/"')

    def test_switching_in_reverse_can_reduce_remaining_credits(self):
        page = self.compare(current=self.ie.pk, target=self.me.pk)
        self.assertEqual(page.context['credit_delta'], -6)
