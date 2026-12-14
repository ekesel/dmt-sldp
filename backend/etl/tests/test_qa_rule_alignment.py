# AI GENERATED CODE START
"""Connector behaviour pinned to the QA rule set ("DMT Compliance Rules for QA")."""
from datetime import datetime, timezone as dt_timezone
from types import SimpleNamespace

from django.db.models.signals import post_save
from django.test import SimpleTestCase
from django_tenants.test.cases import TenantTestCase


def _dt(month, day):
    return datetime(2026, month, day, tzinfo=dt_timezone.utc)


class RoleNodeTitleTest(SimpleTestCase):
    """Step 3: for compliance a sub-task is a role node only when its title names a role as a whole word.
    Attribution (contributions) keeps its substring match."""

    def connector(self):
        from etl.connectors.clickup import ClickupConnector
        return ClickupConnector.__new__(ClickupConnector)  # no API / identity setup needed

    def is_role(self, title):
        return self.connector()._is_role_node(SimpleNamespace(title=title), whole_word=True)

    def test_role_words_are_role_nodes(self):
        for title in ['Frontend UI development + API integration', 'Backend', 'BE - model changes',
                      'UI/UX polish', 'QA: regression pass', 'Mobile app', 'back-end work', 'Front end']:
            self.assertTrue(self.is_role(title), title)

    def test_words_that_only_contain_a_role_keyword_are_not(self):
        # 'fe', 'be', 'web', 'ui' used to match inside these words.
        for title in ['HR Team feedback 21/10/2026', 'Implement Session Termination Feature',
                      'Embeddings & Vector Store Setup', 'benchmarking of nemo model', 'Add websearch button',
                      'Define relationship between focal and related', 'Build pipeline', 'Automation of all features']:
            self.assertFalse(self.is_role(title), title)

    def test_attribution_match_is_unchanged(self):
        c = self.connector()
        self.assertTrue(c._is_role_node(SimpleNamespace(title='HR Team feedback 21/10/2026')))
        self.assertEqual(c._extract_role(SimpleNamespace(title='API integration')), 'backend')
        self.assertEqual(c._extract_role(SimpleNamespace(title='QA feedback round')), 'frontend')  # 'fe', as before


class AdoSprintReresolveTest(TenantTestCase):
    """Step 1 (5): an item counts in the sprint it is currently in, even if it was not re-fetched."""

    def setUp(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import AIInsight, Sprint, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()
        project = Project.objects.create(tenant=self.tenant, name='Licensing', key='LIC')
        self.src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='A',
                                                      base_url='https://dev.azure.com/org/Licensing')
        self.s01 = Sprint.objects.create(external_id='guid-01', source_config_id=self.src.id, name='Sprint 0.1',
                                         start_date=_dt(9, 1), end_date=_dt(9, 14))
        self.s2 = Sprint.objects.create(external_id='guid-2', source_config_id=self.src.id, name='Sprint 2',
                                        start_date=_dt(9, 29), end_date=_dt(10, 12))

    def item(self, ext_id, sprint, fields):
        from data.models import WorkItem
        return WorkItem.objects.create(source_config_id=self.src.id, external_id=ext_id, title='t',
                                       item_type='issue', status='To Do', status_category='todo',
                                       sprint=sprint, raw_source_data={'fields': fields},
                                       created_at=_dt(9, 1), updated_at=_dt(9, 1))

    def test_stale_sprint_is_corrected_from_stored_iteration_path(self):
        from data.models import WorkItem
        from etl.connectors.ado import AzureDevOpsConnector

        # #9455: stored under Sprint 0.1 by older logic, but its Iteration Path is Sprint 2.
        stale = self.item('9455', self.s01, {'System.IterationPath': 'Licensing\\Sprint 2'})
        by_id = self.item('9456', self.s01, {'System.IterationId': 'guid-2', 'System.IterationPath': 'Licensing\\x'})
        right = self.item('9457', self.s01, {'System.IterationPath': 'Licensing\\Sprint 0.1'})
        backlog = self.item('9458', self.s2, {'System.IterationPath': 'Licensing'})
        no_raw = WorkItem.objects.create(source_config_id=self.src.id, external_id='9459', title='t', item_type='issue',
                                         status='To Do', status_category='todo', sprint=self.s01, raw_source_data={},
                                         created_at=_dt(9, 1), updated_at=_dt(9, 1))

        AzureDevOpsConnector({'base_url': 'https://dev.azure.com/org/Licensing', 'api_key': 'x'})._reresolve_sprints(self.src.id)

        for obj in (stale, by_id, right, backlog, no_raw):
            obj.refresh_from_db()
        self.assertEqual(stale.sprint_id, self.s2.id)
        self.assertEqual(by_id.sprint_id, self.s2.id)
        self.assertEqual(right.sprint_id, self.s01.id)
        self.assertIsNone(backlog.sprint_id)            # project root = backlog
        self.assertEqual(no_raw.sprint_id, self.s01.id)  # nothing stored to go on: left alone

    def test_ambiguous_sprint_name_is_not_linked(self):
        from data.models import Sprint
        from etl.connectors.ado import AzureDevOpsConnector

        Sprint.objects.create(external_id='guid-2b', source_config_id=self.src.id, name='Sprint 2')
        item = self.item('1', self.s01, {'System.IterationPath': 'Licensing\\Team B\\Sprint 2'})
        AzureDevOpsConnector({'base_url': 'https://dev.azure.com/org/Licensing', 'api_key': 'x'})._reresolve_sprints(self.src.id)
        item.refresh_from_db()
        self.assertIsNone(item.sprint_id)


class ClickupCurrentSprintTest(TenantTestCase):
    """Step 1 (5): a ClickUp task is in the latest dated sprint list it sits in."""

    def setUp(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import AIInsight, Sprint, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal
        from etl.connectors.clickup import ClickupConnector

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()
        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        self.src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C',
                                                      base_url='https://api.clickup.com/api/v2')
        mk = lambda lid, name, start=None, end=None: Sprint.objects.create(
            external_id=f'clickup_sprint_{lid}', source_config_id=self.src.id, name=name, start_date=start, end_date=end)
        self.backlog = mk('b', 'Sprint Backlog')
        self.s33 = mk('33', 'Sprint 33 (6/10 - 6/23)', _dt(6, 10), _dt(6, 23))
        self.s35 = mk('35', 'Sprint 35 (7/8 - 7/21)', _dt(7, 8), _dt(7, 21))
        self.conn = ClickupConnector.__new__(ClickupConnector)
        self.conn.sprint_lists = {'b': self.backlog, '33': self.s33, '35': self.s35}

    def pick(self, home, *others):
        from etl.connectors.clickup import ClickupConnector
        return ClickupConnector._current_sprint(self.conn.sprint_lists, {'list': {'id': home},
                                                'locations': [{'id': o} for o in others]})

    def test_backlog_list_task_added_to_a_sprint_counts_in_that_sprint(self):
        self.assertEqual(self.pick('b', '33'), self.s33)

    def test_carried_over_task_counts_only_in_the_later_sprint(self):
        self.assertEqual(self.pick('33', '35'), self.s35)
        self.assertEqual(self.pick('35', '33'), self.s35)

    def test_single_list_and_backlog_only(self):
        self.assertEqual(self.pick('33'), self.s33)
        self.assertEqual(self.pick('b'), self.backlog)
        self.assertIsNone(self.pick('not-a-sprint'))


class AdoParentRelinkTest(TenantTestCase):
    """Step 1 (1): the parent is the item's current ADO parent; a changed or removed parent is followed."""

    def setUp(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()
        project = Project.objects.create(tenant=self.tenant, name='VEDA', key='VED')
        self.src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='A',
                                                      base_url='https://dev.azure.com/org/VEDA')

    def item(self, ext_id, parent=None, raw=None):
        from data.models import WorkItem
        return WorkItem.objects.create(source_config_id=self.src.id, external_id=ext_id, title='t', item_type='task',
                                       status='Done', status_category='done', parent=parent,
                                       raw_source_data=raw if raw is not None else {},
                                       created_at=_dt(9, 1), updated_at=_dt(9, 1))

    @staticmethod
    def rel(ext_id):
        return {'relations': [{'rel': 'System.LinkTypes.Hierarchy-Reverse', 'url': f'https://x/_apis/wit/workItems/{ext_id}'}]}

    def test_parent_is_set_changed_cleared_or_left(self):
        from etl.connectors.ado import AzureDevOpsConnector
        old, new = self.item('100'), self.item('200')
        unlinked = self.item('1', raw=self.rel('100'))
        moved = self.item('2', parent=old, raw=self.rel('200'))
        removed = self.item('9077', parent=old, raw={'relations': [{'rel': 'System.LinkTypes.Related', 'url': 'https://x/9078'}]})
        no_relations_fetched = self.item('3', parent=old, raw={'fields': {}})

        AzureDevOpsConnector({'base_url': 'https://dev.azure.com/org/VEDA', 'api_key': 'x'})._post_sync_linking(self.src.id)

        for obj in (unlinked, moved, removed, no_relations_fetched):
            obj.refresh_from_db()
        self.assertEqual(unlinked.parent_id, old.id)
        self.assertEqual(moved.parent_id, new.id)
        self.assertIsNone(removed.parent_id)                      # parent link removed in ADO
        self.assertEqual(no_relations_fetched.parent_id, old.id)  # nothing to go on: left alone

    def test_ado_needs_review_ac_is_stored_as_before_and_rolls_up_as_set(self):
        from data.models import WorkItem
        from etl.connectors.ado import AzureDevOpsConnector
        conn = AzureDevOpsConnector({'base_url': 'https://dev.azure.com/org/VEDA', 'api_key': 'x'})
        conn._state_categories = lambda project, wtype: {}  # no ADO call
        for id_, ac in ((9277, 'Needs Review'), (9278, 'Final'), (9279, None)):
            conn._process_work_item({'id': id_, 'fields': {'System.Title': 't', 'System.WorkItemType': 'Task',
                                     'System.State': 'Active', 'System.IterationPath': 'VEDA', 'Custom.ACQuality': ac}},
                                    self.src.id)
        got = dict(WorkItem.objects.filter(source_config_id=self.src.id).values_list('external_id', 'ac_quality'))
        self.assertEqual(got, {'9277': '', '9278': 'final', '9279': ''})  # stored value unchanged
        rollup = {i.external_id: conn._ac_quality_for_rollup(i) for i in WorkItem.objects.filter(source_config_id=self.src.id)}
        self.assertEqual(rollup, {'9277': 'incomplete', '9278': 'final', '9279': None})


class AcQualityOtherValueTest(SimpleTestCase):
    """Steps 3/5: an AC Quality value other than Final/Testable/Incomplete (e.g. "Needs Review") is set,
    fails like Incomplete, and on a sub-task still counts as the AC Quality bubbled to the story."""

    def test_rollup_takes_the_sub_tasks_needs_review_value(self):
        from etl.connectors.ado import AzureDevOpsConnector
        leaf = lambda pk, ac, raw_ac: SimpleNamespace(
            pk=pk, assignee_email=None, pr_links=[], ac_quality=ac, reviewer_dmt_signoff=False,
            unit_testing_status='', raw_source_data={'fields': {'Custom.ACQuality': raw_ac}})
        c = AzureDevOpsConnector.__new__(AzureDevOpsConnector)
        leaves = [leaf(1, '', 'Needs Review'), leaf(2, 'final', 'Final')]
        self.assertEqual(c._collect_from_leaves(leaves, from_raw=True)[1]['ac_quality'], 'incomplete')
        self.assertEqual(c._collect_from_leaves(leaves)[1]['ac_quality'], 'final')  # stored-field rollup


class AcRollupOrderTest(SimpleTestCase):
    """Step 3: with sub-tasks that disagree, the AC Quality comes from the earliest-created one, every sync."""

    def test_earliest_sub_task_wins_regardless_of_query_order(self):
        from etl.connectors.clickup import ClickupConnector
        leaf = lambda pk, ac: SimpleNamespace(pk=pk, assignee_email=None, pr_links=[], ac_quality=ac,
                                              reviewer_dmt_signoff=False, unit_testing_status='')
        c = ClickupConnector.__new__(ClickupConnector)
        for order in ([leaf(5, 'incomplete'), leaf(2, 'testable')], [leaf(2, 'testable'), leaf(5, 'incomplete')]):
            self.assertEqual(c._collect_from_leaves(order)[1]['ac_quality'], 'testable')


class RollupComplianceOnlyTest(TenantTestCase):
    """Step 3 applies to compliance only: the stored PR links stay merged (PR matching reads them) and
    contributions keep the substring role match, while compliance uses the sub-task PR links and
    whole-word role nodes."""

    def setUp(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()
        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        self.src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C',
                                                      base_url='https://api.clickup.com/api/v2')

    def item(self, ext_id, parent=None, pr=None, title='t', **kw):
        from data.models import WorkItem
        fields = dict(item_type='story', status='complete', status_category='done', ac_quality='final',
                      unit_testing_status='done', reviewer_dmt_signoff=True)
        fields.update(kw)
        return WorkItem.objects.create(
            source_config_id=self.src.id, external_id=ext_id, title=title, parent=parent,
            pr_links=[pr] if pr else [], created_at=_dt(9, 1), updated_at=_dt(9, 1),
            raw_source_data={'custom_fields': [{'id': 'f1', 'name': 'PR Link', 'type': 'url', 'value': pr}]},
            **fields)

    def run_rollup(self):
        from etl.connectors.clickup import ClickupConnector
        ClickupConnector({'api_key': 'x'})._post_sync_attribution(self.src.id)

    def test_sub_task_pr_links_replace_the_story_link_for_compliance_only(self):
        story = self.item('S', pr='https://git/pr/1')
        self.item('T', parent=story, pr='PR-42', item_type='subtask', assignee_email='a@x')  # not a URL
        self.run_rollup()
        story.refresh_from_db()
        self.assertEqual(story.pr_links, ['https://git/pr/1', 'PR-42'])  # stored: merged, as before
        self.assertFalse(story.dmt_compliant)
        self.assertEqual(story.compliance_failures, ['missing_pr_link'])

    def test_story_link_counts_when_no_sub_task_has_one(self):
        story = self.item('S', pr='https://git/pr/1')
        self.item('T', parent=story, item_type='subtask', assignee_email='a@x')
        self.run_rollup()
        story.refresh_from_db()
        self.assertEqual(story.pr_links, ['https://git/pr/1'])
        self.assertTrue(story.dmt_compliant)

    def test_contributions_keep_substring_role_match_and_compliance_uses_whole_words(self):
        story = self.item('S', pr='https://git/pr/1', story_points=4)
        # "feedback" holds 'fe': a role node for attribution, a plain sub-task for compliance.
        node = self.item('N', parent=story, title='HR feedback', item_type='subtask', assignee_email='a@x',
                         unit_testing_status='in_progress')
        self.item('L', parent=node, item_type='subtask', assignee_email='b@x', story_points=4,
                  unit_testing_status='done')
        self.run_rollup()
        story.refresh_from_db()
        self.assertEqual(story.dmt_fields_source, 'sub_subtask')  # attribution as before
        self.assertEqual({c['email']: c['role'] for c in story.assignee_contributions},
                         {'a@x': 'frontend', 'b@x': 'frontend'})
        # Compliance: the only leaf is the direct assigned sub-task, whose unit testing is in progress.
        self.assertEqual(story.unit_testing_status, 'in_progress')
        self.assertEqual(story.compliance_failures, ['unit_testing_not_done'])
# AI GENERATED CODE END
