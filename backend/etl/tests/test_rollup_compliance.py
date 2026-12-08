from types import SimpleNamespace

from django.db.models.signals import post_save
from django.test import SimpleTestCase
from django_tenants.test.cases import TenantTestCase


def _leaf(unit_testing_status):
    return SimpleNamespace(assignee_email=None, pr_links=[], ac_quality=None,
                           reviewer_dmt_signoff=False, unit_testing_status=unit_testing_status)


class UnitTestingRollupTest(SimpleTestCase):
    """Story-level Unit Testing Status bubbled up from its sub-tasks."""

    def rollup(self, *statuses):
        from etl.connectors.clickup import ClickupConnector
        connector = ClickupConnector.__new__(ClickupConnector)  # no API / identity setup needed
        _, dmt_updates = connector._collect_from_leaves([_leaf(s) for s in statuses])
        return dmt_updates.get('unit_testing_status')

    def test_exception_only_when_every_subtask_has_one(self):
        self.assertEqual(self.rollup('exception_approved', 'exception_approved'), 'exception_approved')

    def test_one_exempt_subtask_does_not_exempt_the_story(self):
        # VEDA #10289: three tasks exempt, two not started -> the story is not exempt.
        self.assertEqual(self.rollup('not_started', 'not_started', 'exception_approved',
                                     'exception_approved', 'exception_approved'), 'not_started')
        self.assertEqual(self.rollup('in_progress', 'exception_approved'), 'in_progress')

    def test_done_still_wins_as_before(self):
        self.assertEqual(self.rollup('done', 'exception_approved'), 'done')
        self.assertEqual(self.rollup('done', 'not_started'), 'done')
        self.assertEqual(self.rollup('in_progress', 'not_started'), 'in_progress')

    def test_no_status_on_any_subtask_sets_nothing(self):
        self.assertIsNone(self.rollup('', None))


class RolledUpStoryComplianceTest(TenantTestCase):
    """A story whose DMT fields come from its sub-tasks: judged once per sync, after the rollup."""

    def setUp(self):
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()

    def connector(self):
        from etl.connectors.clickup import ClickupConnector
        return ClickupConnector({'api_key': 'x'})

    def make_story(self, statuses, **story_fields):
        from django.utils import timezone
        from data.models import WorkItem
        now = timezone.now()
        fields = dict(external_id='10289', source_config_id=1, title='VEDA architecture inspection', item_type='issue',
                      status='In Testing', status_category='in_progress', ac_quality='', unit_testing_status='not_started',
                      created_at=now, updated_at=now)
        fields.update(story_fields)
        story = WorkItem.objects.create(**fields)
        for i, status in enumerate(statuses):
            WorkItem.objects.create(external_id=f't{i}', source_config_id=1, title=f't{i}', item_type='task', parent=story,
                                    assignee_email=f'dev{i}@example.com', status='In Testing', status_category='in_progress',
                                    unit_testing_status=status, dmt_compliant=True, compliance_failures=[],
                                    created_at=now, updated_at=now)
        return story

    def sync(self, connector, story, own_fields):
        """What one sync does to the story: the connector's per-item save, then the post-sync steps."""
        from data.models import WorkItem
        from etl.transformers import ComplianceEngine
        is_compliant, failures = ComplianceEngine.check_compliance({**own_fields, 'parent': None})
        data = {**own_fields, 'dmt_compliant': is_compliant, 'compliance_failures': failures}
        data.update(connector._track_violation_history(1, story.external_id, is_compliant, failures))
        WorkItem.objects.filter(pk=story.pk).update(**data)
        connector._post_sync_attribution(1)
        story.refresh_from_db()

    def test_partly_exempt_story_with_empty_ac_stays_violated_without_flapping(self):
        statuses = ['not_started', 'not_started', 'exception_approved', 'exception_approved', 'exception_approved']
        # Stored as the old rollup left it: "fixed later" although AC Quality is empty.
        story = self.make_story(statuses, unit_testing_status='exception_approved', dmt_compliant=True,
                                compliance_failures=[], had_violations=True,
                                violation_history=[{'failures': ['missing_ac_quality'], 'detected_at': '2026-12-01T00:00:00+00:00',
                                                    'cleared_at': '2026-12-01T00:00:06+00:00'}])
        own = {'item_type': 'issue', 'status': 'In Testing', 'status_category': 'in_progress',
               'ac_quality': '', 'unit_testing_status': 'not_started', 'pr_links': [], 'reviewer_dmt_signoff': False}
        connector = self.connector()

        self.sync(connector, story, own)
        self.assertFalse(story.dmt_compliant)
        self.assertEqual(story.compliance_failures,
                         ['missing_ac_quality', 'missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff'])
        self.assertEqual(story.unit_testing_status, 'not_started')
        self.assertEqual(len(story.violation_history), 2)
        self.assertIsNone(story.violation_history[-1]['cleared_at'])  # an open violation, not "fixed"

        for _ in range(2):  # later syncs with nothing changed in the tool: no new detect/clear pair
            self.sync(connector, story, own)
            self.assertFalse(story.dmt_compliant)
            self.assertEqual(len(story.violation_history), 2)
            self.assertIsNone(story.violation_history[-1]['cleared_at'])

    def test_story_whose_subtasks_pass_is_not_flagged_every_sync(self):
        # The story's own Unit Testing is "Not Started" but every sub-task is done: the rolled-up
        # result is compliant. The per-item check on the story's own fields used to log a violation
        # each sync that the rollup cleared again.
        pr = ['https://dev.azure.com/org/repo/pullrequest/1']
        story = self.make_story(['done', 'done'], ac_quality='final', unit_testing_status='done', pr_links=pr,
                                reviewer_dmt_signoff=True, status='In Review', dmt_compliant=True, compliance_failures=[])
        own = {'item_type': 'issue', 'status': 'In Review', 'status_category': 'in_progress',
               'ac_quality': 'final', 'unit_testing_status': 'not_started', 'pr_links': pr, 'reviewer_dmt_signoff': True}
        connector = self.connector()

        for _ in range(2):
            self.sync(connector, story, own)
            self.assertTrue(story.dmt_compliant)
            self.assertEqual(story.violation_history, [])
            self.assertFalse(story.had_violations)

    def test_story_without_subtasks_is_judged_by_the_connector_as_before(self):
        from django.utils import timezone
        from data.models import WorkItem
        now = timezone.now()
        WorkItem.objects.create(external_id='S9', source_config_id=1, title='s', item_type='story', status='To Do',
                                status_category='todo', ac_quality='final', dmt_compliant=True, compliance_failures=[],
                                created_at=now, updated_at=now)

        tracked = self.connector()._track_violation_history(1, 'S9', False, ['missing_ac_quality'])

        self.assertNotIn('dmt_compliant', tracked)  # the connector's own result is saved
        self.assertTrue(tracked['had_violations'])
        self.assertEqual(tracked['violation_history'][-1]['failures'], ['missing_ac_quality'])

    def test_new_item_is_judged_by_the_connector_as_before(self):
        tracked = self.connector()._track_violation_history(1, 'NEW-1', False, ['missing_ac_quality'])
        self.assertNotIn('dmt_compliant', tracked)
        self.assertTrue(tracked['had_violations'])
