import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from monitoring.models import QueryLog

from . import accuracy
from .known_questions import BY_KEY, KNOWN_QUESTIONS, KnownQuestion
from .llm import LLMUnavailable
from .models import AccuracyResult, AccuracyRun
from .prompts import INTENTS
from .services import Answer, InvalidQuestion, Source

PAGE = reverse("admin:rag_accuracyrun_changelist")
START = reverse("admin:rag_accuracy_start")
RUN_CASE = reverse("admin:rag_accuracy_run_case")
FINISH = reverse("admin:rag_accuracy_finish")

CASE = KnownQuestion("cs1332", "How many credit hours is CS 1332?", "3 credit hours.", source="courses")
FOLLOW_UP = KnownQuestion("follow", "and CS 2340?", "3 credit hours.", before=("How many credit hours is CS 1332?",))


def reply(text="CS 1332 is 3 credit hours [1].", sources=("GT Courses CS CX CSE",), intent="Factual lookup"):
    return Answer(text=text, sources=[Source(title=title) for title in sources], intent=intent)


def verdict(correct=True, reason="Gives 3 credit hours."):
    return json.dumps({"correct": correct, "reason": reason})


class KnownQuestionSetTests(TestCase):
    def test_keys_are_unique_and_every_question_has_a_correct_answer(self):
        self.assertEqual(len(BY_KEY), len(KNOWN_QUESTIONS))
        for case in KNOWN_QUESTIONS:
            self.assertTrue(case.question.strip() and case.expected.strip(), case.key)

    def test_expected_question_types_are_ones_the_chatbot_can_choose(self):
        labels = {intent.label for intent in INTENTS.values()} | {"Conversation"}
        for case in KNOWN_QUESTIONS:
            if case.question_type:
                self.assertIn(case.question_type, labels, case.key)


@mock.patch("rag.accuracy.complete")
class GradeTests(TestCase):
    def test_reply_the_grader_accepts_passes(self, complete):
        complete.return_value = verdict()
        self.assertEqual(accuracy.grade(CASE, reply()), (True, "Gives 3 credit hours."))

    def test_reply_the_grader_rejects_fails_with_its_reason(self, complete):
        complete.return_value = verdict(False, "Says 4 credit hours, but it is 3.")
        self.assertEqual(accuracy.grade(CASE, reply("4 credit hours [1].")), (False, "Says 4 credit hours, but it is 3."))

    def test_grader_sees_the_question_the_correct_answer_the_reply_and_earlier_messages(self, complete):
        complete.return_value = verdict()
        accuracy.grade(FOLLOW_UP, reply("CS 2340 is 3 credit hours [1]."))
        messages = complete.call_args.args[0]
        self.assertEqual(complete.call_args.kwargs["temperature"], 0)
        for text in ("and CS 2340?", "3 credit hours.", "CS 2340 is 3 credit hours [1].", "How many credit hours is CS 1332?"):
            self.assertIn(text, messages[1]["content"])

    def test_expected_document_must_be_cited_even_if_the_wording_is_right(self, complete):
        complete.return_value = verdict()
        passed, reasons = accuracy.grade(CASE, reply(sources=("GT Mechanical Engineering General",)))
        self.assertFalse(passed)
        self.assertIn('does not cite a document named "courses"', reasons)

    def test_expected_question_type_is_checked(self, complete):
        complete.return_value = verdict()
        case = KnownQuestion("cmp", "ME or IE?", "ME 129, IE 128.", question_type="Comparison")
        passed, reasons = accuracy.grade(case, reply(intent="Factual lookup"))
        self.assertFalse(passed)
        self.assertIn('expected "Comparison"', reasons)

    def test_verdict_in_a_code_fence_is_read(self, complete):
        complete.return_value = "```json\n" + verdict() + "\n```"
        self.assertTrue(accuracy.grade(CASE, reply())[0])

    def test_unreadable_verdict_or_unreachable_grader_is_not_a_verdict(self, complete):
        for problem in ("Looks right to me.", json.dumps({"correct": "yes"}), LLMUnavailable("429")):
            complete.reset_mock(return_value=True, side_effect=True)
            if isinstance(problem, Exception):
                complete.side_effect = problem
            else:
                complete.return_value = problem
            with self.assertRaises(accuracy.GradingFailed):
                accuracy.grade(CASE, reply())


@mock.patch("rag.accuracy.complete", return_value=verdict())
@mock.patch("rag.accuracy.answer")
class RunCaseTests(TestCase):
    def setUp(self):
        self.run = accuracy.start_run([CASE])

    def test_graded_reply_is_saved(self, answer, complete):
        answer.return_value = reply()
        result = accuracy.run_case(self.run, CASE)
        answer.assert_called_once_with(CASE.question, [])
        self.assertEqual(result.outcome, AccuracyResult.PASSED)
        self.assertEqual(result.sources, ["GT Courses CS CX CSE"])
        self.assertEqual((result.question, result.expected), (CASE.question, CASE.expected))
        self.assertEqual(self.run.accuracy, 100.0)

    def test_follow_up_is_asked_after_the_earlier_message_in_one_conversation(self, answer, complete):
        answer.side_effect = [reply("CS 1332 is 3 credit hours [1]."), reply("CS 2340 is 3 credit hours [1].")]
        result = accuracy.run_case(self.run, FOLLOW_UP)
        first, second = answer.call_args_list
        self.assertEqual(first.args[0], "How many credit hours is CS 1332?")
        self.assertEqual(second.args, ("and CS 2340?", [{"q": "How many credit hours is CS 1332?", "a": "CS 1332 is 3 credit hours [1]."}]))
        self.assertEqual(result.answer, "CS 2340 is 3 credit hours [1].")

    def test_model_outage_is_not_graded_and_a_retry_replaces_it(self, answer, complete):
        answer.side_effect = LLMUnavailable("429 Too Many Requests")
        result = accuracy.run_case(self.run, CASE)
        self.assertEqual(result.outcome, AccuracyResult.ERROR)
        complete.assert_not_called()
        self.assertIsNone(self.run.accuracy)

        answer.side_effect, answer.return_value = None, reply()
        accuracy.run_case(self.run, CASE)
        self.assertEqual(list(self.run.results.values_list("outcome", flat=True)), [AccuracyResult.PASSED])

    def test_grader_outage_keeps_the_reply_but_is_not_graded(self, answer, complete):
        answer.return_value = reply()
        complete.side_effect = LLMUnavailable("timeout")
        result = accuracy.run_case(self.run, CASE)
        self.assertEqual(result.outcome, AccuracyResult.ERROR)
        self.assertIn("grader could not be reached", result.reasons)
        self.assertEqual(result.answer, "CS 1332 is 3 credit hours [1].")

    def test_rejected_question_fails(self, answer, complete):
        answer.side_effect = InvalidQuestion("Enter a question.")
        self.assertEqual(accuracy.run_case(self.run, CASE).outcome, AccuracyResult.FAILED)

    def test_test_questions_are_not_counted_in_usage_logs(self, answer, complete):
        answer.return_value = reply()
        accuracy.run_case(self.run, CASE)
        self.assertFalse(QueryLog.objects.exists())

    def test_latest_result_per_question(self, answer, complete):
        answer.return_value = reply()
        case = BY_KEY["cs1332-credits"]
        accuracy.run_case(self.run, case)
        complete.return_value = verdict(False, "Wrong.")
        newer = accuracy.run_case(accuracy.start_run([case]), case)
        self.assertEqual(accuracy.latest_results()["cs1332-credits"], newer)


class AccuracyPageTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("lead", "lead@example.com", "pw")
        self.client.force_login(self.admin)

    def test_page_is_staff_only(self):
        self.client.logout()
        self.assertEqual(self.client.get(PAGE).status_code, 302)
        self.assertEqual(self.client.post(START).status_code, 302)
        self.client.force_login(get_user_model().objects.create_user("student", password="pw"))
        self.assertEqual(self.client.get(PAGE).status_code, 302)

    def test_page_lists_every_known_question_with_its_latest_result(self):
        run = accuracy.start_run([CASE])
        AccuracyResult.objects.create(run=run, key="cs1332-credits", question="q", outcome=AccuracyResult.FAILED,
                                      reasons="Says 4 credit hours.")
        response = self.client.get(PAGE)
        self.assertContains(response, "Run all")
        for case in KNOWN_QUESTIONS:
            self.assertContains(response, f'data-key="{case.key}"')
        self.assertContains(response, "Says 4 credit hours.")
        self.assertContains(response, reverse("admin:rag_accuracyrun_change", args=[run.pk]))

    def test_staff_who_may_only_view_cannot_run(self):
        viewer = get_user_model().objects.create_user("viewer", password="pw", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename="view_accuracyrun"))
        self.client.force_login(viewer)
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Run all")
        self.assertEqual(self.client.post(START).status_code, 403)

    @mock.patch("rag.accuracy.complete", return_value=verdict())
    @mock.patch("rag.accuracy.answer", return_value=reply())
    def test_run_one_question_through_the_page_endpoints(self, answer, complete):
        started = self.client.post(START, {"key": "cs1332-credits"}).json()
        self.assertEqual(started["cases"], [{"key": "cs1332-credits", "calls": 3}])
        result = self.client.post(RUN_CASE, {"run": started["run"], "key": "cs1332-credits"}).json()
        self.assertEqual((result["outcome"], result["label"]), ("passed", "Passed"))
        done = self.client.post(FINISH, {"run": started["run"]}).json()
        self.assertEqual((done["passed"], done["failed"], done["accuracy"]), (1, 0, 100.0))
        self.assertEqual(self.client.get(done["url"]).status_code, 200)
        # A finished run takes no more answers.
        self.assertEqual(self.client.post(RUN_CASE, {"run": started["run"], "key": "cs1332-credits"}).status_code, 404)

    def test_run_all_plans_every_question_and_bad_requests_are_refused(self):
        started = self.client.post(START).json()
        self.assertEqual(len(started["cases"]), len(KNOWN_QUESTIONS))
        self.assertEqual(AccuracyRun.objects.get(pk=started["run"]).planned, len(KNOWN_QUESTIONS))
        self.assertEqual(self.client.post(START, {"key": "nope"}).status_code, 400)
        self.assertEqual(self.client.post(RUN_CASE, {"run": started["run"], "key": "nope"}).status_code, 404)
        self.assertEqual(self.client.get(START).status_code, 405)
