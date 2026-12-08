from django.test import TestCase
from django.utils import timezone
from datetime import datetime
from etl.transformers import TaskHistoryParser, ComplianceEngine

class TestTaskHistoryParser(TestCase):
    def test_jira_extraction(self):
        # Mock Jira changelog
        history = [
            {
                'created': '2023-10-27T10:00:00.000+0000',
                'items': [
                    {'field': 'status', 'toString': 'To Do'}
                ]
            },
            {
                'created': '2023-10-27T12:00:00.000+0000',
                'items': [
                    {'field': 'status', 'toString': 'In Progress'}
                ]
            }
        ]
        
        started_at = TaskHistoryParser.extract_started_at(history, 'jira')
        self.assertIsNotNone(started_at)
        self.assertEqual(started_at.hour, 12)
        
    def test_clickup_extraction(self):
        # Mock ClickUp history (if relevant, though connector uses field mostly)
        history = [
            {
                'type': 'status_change',
                'date': '1698408000000', # 2023-10-27 12:00:00 UTC
                'after': {'status': 'in progress'}
            }
        ]
        
        started_at = TaskHistoryParser.extract_started_at(history, 'clickup')
        self.assertIsNotNone(started_at)
        self.assertEqual(started_at.year, 2023)


class TestLastEnteredStatus(TestCase):
    """Jira done date = the last move into the current Done status, not the first resolution."""

    def test_reopened_issue_uses_final_done(self):
        history = [
            {'created': '2026-07-06T10:00:00.000+0000', 'items': [{'field': 'status', 'toString': 'Done'}]},
            {'created': '2026-07-08T10:00:00.000+0000', 'items': [{'field': 'status', 'toString': 'In Progress'}]},
            {'created': '2026-07-15T10:00:00.000+0000', 'items': [{'field': 'status', 'toString': 'Done'}]},
        ]
        done = TaskHistoryParser.extract_last_entered(history, 'Done')
        self.assertEqual(done.date(), datetime(2026, 7, 15).date())

    def test_no_matching_transition(self):
        history = [{'created': '2026-07-06T10:00:00.000+0000', 'items': [{'field': 'assignee', 'toString': 'x'}]}]
        self.assertIsNone(TaskHistoryParser.extract_last_entered(history, 'Done'))
        self.assertIsNone(TaskHistoryParser.extract_last_entered([], 'Done'))


class TestComplianceStage(TestCase):
    def test_jira_reopened_gets_full_checks(self):
        # Jira puts Reopened in the To Do category; it must not stop at the AC check.
        item = {'status': 'Reopened', 'status_category': 'todo', 'item_type': 'story', 'ac_quality': 'final'}
        ok, failures = ComplianceEngine.check_compliance(item)
        self.assertFalse(ok)
        self.assertIn('unit_testing_not_done', failures)

    def test_todo_checks_ac_only(self):
        item = {'status': 'To Do', 'status_category': 'todo', 'item_type': 'story', 'ac_quality': 'final'}
        self.assertEqual(ComplianceEngine.check_compliance(item), (True, []))

    def test_ado_issue_and_user_story_need_pr_and_signoff(self):
        # ADO story-level items are "Issue" / "User Story"; they ship code like a Jira story.
        for item_type in ('issue', 'user story', 'story'):
            item = {'status': 'Done', 'status_category': 'done', 'item_type': item_type,
                    'ac_quality': 'final', 'unit_testing_status': 'done', 'pr_links': [], 'reviewer_dmt_signoff': False}
            ok, failures = ComplianceEngine.check_compliance(item)
            self.assertFalse(ok)
            self.assertEqual(failures, ['missing_pr_link', 'missing_dmt_signoff'], item_type)

    def test_task_still_skips_pr_and_signoff(self):
        item = {'status': 'Done', 'status_category': 'done', 'item_type': 'task',
                'ac_quality': 'final', 'unit_testing_status': 'done', 'pr_links': [], 'reviewer_dmt_signoff': False}
        self.assertEqual(ComplianceEngine.check_compliance(item), (True, []))

    def test_in_testing_gets_full_checks(self):
        # ADO "In Testing" sits in the In Progress category but is past development.
        item = {'status': 'In Testing', 'status_category': 'in_progress', 'item_type': 'issue',
                'ac_quality': 'final', 'unit_testing_status': 'not_started', 'pr_links': [], 'reviewer_dmt_signoff': False}
        ok, failures = ComplianceEngine.check_compliance(item)
        self.assertEqual(failures, ['missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff'])

    def test_plain_in_progress_still_checks_ac_only(self):
        item = {'status': 'In Progress', 'status_category': 'in_progress', 'item_type': 'issue',
                'ac_quality': 'final', 'unit_testing_status': 'not_started', 'pr_links': [], 'reviewer_dmt_signoff': False}
        self.assertEqual(ComplianceEngine.check_compliance(item), (True, []))

# BY AI
class TestExceptionApprovedIsNotExempt(TestCase):
    """'Exception Approved' no longer exempts an item: every normal check still runs."""

    def test_done_item_with_exception_fails_every_check(self):
        item = {'status': 'Done', 'status_category': 'done', 'item_type': 'issue',
                'ac_quality': '', 'unit_testing_status': 'exception_approved', 'pr_links': [], 'reviewer_dmt_signoff': False}
        ok, failures = ComplianceEngine.check_compliance(item)
        self.assertFalse(ok)
        self.assertEqual(failures, ['missing_ac_quality', 'missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff'])

    def test_exception_counts_as_unit_testing_not_done(self):
        item = {'status': 'Done', 'status_category': 'done', 'item_type': 'story',
                'ac_quality': 'final', 'unit_testing_status': 'exception_approved',
                'pr_links': ['https://example.com/pr/1'], 'reviewer_dmt_signoff': True}
        self.assertEqual(ComplianceEngine.check_compliance(item), (False, ['unit_testing_not_done']))

    def test_in_progress_item_with_exception_still_needs_ac(self):
        item = {'status': 'In Progress', 'status_category': 'in_progress', 'item_type': 'issue',
                'ac_quality': '', 'unit_testing_status': 'exception_approved', 'pr_links': [], 'reviewer_dmt_signoff': False}
        self.assertEqual(ComplianceEngine.check_compliance(item), (False, ['missing_ac_quality']))

    def test_backlog_and_subtasks_stay_exempt(self):
        base = {'item_type': 'issue', 'ac_quality': '', 'unit_testing_status': 'exception_approved',
                'pr_links': [], 'reviewer_dmt_signoff': False}
        self.assertEqual(ComplianceEngine.check_compliance({**base, 'status': 'Backlog', 'status_category': 'todo'}), (True, []))
        self.assertEqual(ComplianceEngine.check_compliance({**base, 'status': 'Done', 'status_category': 'done', 'parent': 'X'}), (True, []))
