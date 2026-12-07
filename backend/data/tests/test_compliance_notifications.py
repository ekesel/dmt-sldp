from datetime import timedelta

from django.db.models.signals import post_save
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


class ComplianceNotificationTest(TenantTestCase):
    """One alert per violation episode + failure set, only for rows the Compliance screen lists."""

    def setUp(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import AIInsight, Sprint, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal
        from users.models import User

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()
        self.user = User.objects.create_user(username='dev', email='dev@x.test', password='p')
        project = Project.objects.create(tenant=self.tenant, name='P', key='P')
        self.src = SourceConfiguration.objects.create(project=project, source_type='jira', name='J', base_url='https://j.test')
        now = timezone.now()
        self.sprint = Sprint.objects.create(external_id='S', source_config_id=self.src.id, name='S', end_date=now)
        self.old_sprint = Sprint.objects.create(external_id='O', source_config_id=self.src.id, name='O',
                                                end_date=now - timedelta(days=60))

    def item(self, ext, failures, sprint=None, **kw):
        from data.models import WorkItem
        now = timezone.now()
        defaults = dict(source_config_id=self.src.id, sprint=sprint or self.sprint, title=ext, item_type='story',
                        status='x', status_category='done', created_at=now, updated_at=now,
                        resolved_assignee=self.user, dmt_compliant=not failures, compliance_failures=failures,
                        violation_history=[{'failures': failures, 'detected_at': now.isoformat(), 'cleared_at': None}])
        defaults.update(kw)
        return WorkItem.objects.create(external_id=ext, **defaults)

    def notify(self):
        from data.compliance_notifications import notify_compliance_failures
        return notify_compliance_failures(self.src.id)

    def test_episode_dedupe_and_scope(self):
        from data.models import WorkItem
        from notifications.models import Notification

        story = self.item('S-1', ['missing_pr_link'])
        self.item('B-1', ['missing_pr_link'], item_type='bug')
        self.item('T-1', ['missing_pr_link'], parent=story)          # sub-task
        self.item('OLD-1', ['missing_pr_link'], sprint=self.old_sprint)

        self.assertEqual(self.notify(), 1)
        n = Notification.objects.get()
        self.assertEqual((n.data['work_item_id'], n.data['severity'], n.data['failures']), (story.id, 'critical', ['missing_pr_link']))
        self.assertIn('Missing PR Link', n.message)
        self.assertEqual(self.notify(), 0)                            # same episode, same flags

        WorkItem.objects.filter(pk=story.pk).update(compliance_failures=['missing_pr_link', 'unit_testing_not_done'])
        self.assertEqual(self.notify(), 1)                            # flags changed

        later = (timezone.now() + timedelta(minutes=1)).isoformat()
        WorkItem.objects.filter(pk=story.pk).update(violation_history=[
            {'failures': ['missing_pr_link'], 'detected_at': '2020-01-01T00:00:00+00:00', 'cleared_at': '2020-01-02T00:00:00+00:00'},
            {'failures': ['missing_pr_link', 'unit_testing_not_done'], 'detected_at': later, 'cleared_at': None}])
        self.assertEqual(self.notify(), 1)                            # regressed after a fix

    def test_legacy_alert_covers_its_episode(self):
        from notifications.models import Notification
        story = self.item('S-2', ['missing_ac_quality'])
        Notification.objects.create(tenant=self.tenant, user=self.user, notification_type='compliance_failure',
                                    message='old', data={'work_item_id': story.id})
        self.assertEqual(self.notify(), 0)

    def test_story_under_epic_alerts_once_across_syncs(self):
        """Post-sync linking must not wipe a story under an epic, or every sync re-opens its episode."""
        from data.models import WorkItem
        from etl.connectors.clickup import ClickupConnector
        from etl.connectors.jira import JiraConnector
        from notifications.models import Notification

        epic = self.item('E-1', [], item_type='epic', dmt_compliant=True)
        story = self.item('S-3', ['missing_pr_link'], parent=epic, status='done',
                          ac_quality='complete', unit_testing_status='done', reviewer_dmt_signoff=True)
        for connector in (JiraConnector({'api_key': 'x'}), ClickupConnector({'api_key': 'x'})):
            for _ in range(2):
                connector._post_sync_linking(self.src.id)
                connector._recompute_root_compliance(self.src.id)
                self.notify()
        story.refresh_from_db()
        self.assertEqual(len(story.violation_history), 1)
        self.assertEqual(Notification.objects.filter(data__work_item_id=story.id).count(), 1)

    def test_all_contributors_notified_qa_without_code_flags(self):
        from notifications.models import Notification
        from users.models import RoleTable, User

        dev = User.objects.create_user(username='d2', email='d2@x.test', password='p', tenant=self.tenant)
        qa = User.objects.create_user(username='q', email='q@x.test', password='p', tenant=self.tenant,
                                      role=RoleTable.objects.create(role_name='QA Engineer'))
        self.item('S-4', ['missing_ac_quality', 'missing_pr_link'], resolved_assignee=None,
                  assignee_contributions=[{'email': 'D2@x.test'}, {'email': 'q@x.test'}])
        self.assertEqual(self.notify(), 2)
        self.assertEqual(Notification.objects.get(user=dev).data['failures'], ['missing_ac_quality', 'missing_pr_link'])
        self.assertEqual(Notification.objects.get(user=qa).data['failures'], ['missing_ac_quality'])

    def test_alerts_reach_canonical_account_not_alias_duplicate(self):
        """A nameless alias account created before the real one must not swallow the real person's alerts."""
        from data.models import UserIdentityMapping
        from notifications.models import Notification
        from users.models import User

        dup = User.objects.create_user(username='dup', email='arun@alias.example.com', password='p', tenant=self.tenant)
        real = User.objects.create_user(username='arun', email='arun@real.example.com', password='p', tenant=self.tenant,
                                        first_name='Arun')
        UserIdentityMapping.objects.create(canonical_email='arun@real.example.com', canonical_name='Arun',
                                           source_identities=[{'email': 'arun@alias.example.com'}])
        self.item('S-8', ['missing_ac_quality'], resolved_assignee=dup,
                  assignee_contributions=[{'email': 'arun@alias.example.com'}, {'email': 'arun@real.example.com'}])
        self.assertEqual(self.notify(), 1)
        self.assertEqual(list(Notification.objects.values_list('user_id', flat=True)), [real.id])

    def test_unassigned_ticket_alerts_pm_until_assigned(self):
        from data.models import WorkItem
        from notifications.models import Notification
        from users.models import RoleTable, User

        pm = User.objects.create_user(username='pm', email='pm@x.test', password='p', tenant=self.tenant,
                                      role=RoleTable.objects.create(role_name='QA Lead'))  # QA filter skipped for PM
        story = self.item('S-9', ['missing_ac_quality', 'missing_pr_link'], resolved_assignee=None,
                          assignee_email='', pm_email='PM@x.test')
        self.assertEqual(self.notify(), 1)
        n = Notification.objects.get(user=pm)
        self.assertEqual((n.data['unassigned'], n.data['failures']), (True, ['missing_ac_quality', 'missing_pr_link']))
        self.assertEqual(self.notify(), 0)

        WorkItem.objects.filter(pk=story.pk).update(resolved_assignee=self.user)
        self.assertEqual(self.notify(), 1)                              # assignee alerted
        n.refresh_from_db()
        self.assertTrue(n.is_read)                                      # PM's alert stale

    def test_stale_alerts_marked_read(self):
        from data.models import WorkItem
        from notifications.models import Notification

        story = self.item('S-5', ['missing_pr_link'])
        self.notify()
        WorkItem.objects.filter(pk=story.pk).update(compliance_failures=['missing_ac_quality', 'missing_pr_link'])
        self.notify()
        old, new = Notification.objects.order_by('id')
        self.assertEqual((old.is_read, new.is_read), (True, False))   # superseded

        WorkItem.objects.filter(pk=story.pk).update(dmt_compliant=True, compliance_failures=[])
        self.notify()
        new.refresh_from_db()
        self.assertTrue(new.is_read)                                    # fixed

    def test_moving_to_done_re_alerts_as_critical(self):
        from data.models import WorkItem
        from notifications.models import Notification
        story = self.item('S-7', ['missing_ac_quality'], status_category='in_progress')
        self.assertEqual(self.notify(), 1)
        WorkItem.objects.filter(pk=story.pk).update(status_category='done')
        self.assertEqual(self.notify(), 1)
        self.assertEqual(Notification.objects.latest('id').data['severity'], 'critical')

    # AI GENERATED CODE START
    def test_old_alert_follows_item_to_its_current_sprint(self):
        from notifications.models import Notification
        story = self.item('S-10', ['missing_pr_link'])
        old = Notification.objects.create(tenant=self.tenant, user=self.user, notification_type='compliance_failure',
                                          message='old', is_read=True,
                                          data={'work_item_id': story.id, 'sprint_id': self.old_sprint.id})
        self.notify()
        old.refresh_from_db()
        self.assertEqual((old.data['sprint_id'], old.data['project_id']), (self.sprint.id, self.src.project_id))

    def test_link_refresh_failure_still_sends_alerts(self):
        from unittest import mock
        self.item('S-11', ['missing_pr_link'])
        with mock.patch('data.compliance_notifications.relink_alerts', side_effect=RuntimeError('boom')), \
                self.assertLogs('data.compliance_notifications', level='ERROR'):
            self.assertEqual(self.notify(), 1)

    def alert(self, work_item_id, title='Compliance Failure: X', **data):
        from notifications.models import Notification
        return Notification.objects.create(tenant=self.tenant, user=self.user, notification_type='compliance_failure',
                                           title=title, message='old', is_read=True,
                                           data={'work_item_id': work_item_id, 'project_id': self.src.project_id, **data})

    def test_relink_reimported_item_subtask_and_skips_bug(self):
        from data.compliance_notifications import relink_alerts
        from notifications.models import Notification
        story = self.item('S-30', ['missing_pr_link'])
        sub = self.item('T-30', ['missing_pr_link'], parent=story)
        bug = self.item('B-30', ['missing_pr_link'], item_type='bug')
        gone = self.alert(999999, title='Compliance Failure: S-30', sprint_id=self.old_sprint.id)
        from_sub = self.alert(sub.id)
        from_bug = self.alert(bug.id)
        lost = self.alert(888888, title='Compliance Failure: NOPE')

        counts = relink_alerts(Notification.objects.all(), dry_run=True)
        self.assertEqual((counts['re-imported item re-linked'], counts['sub-task -> story'], counts['item gone']), (1, 1, 1))
        gone.refresh_from_db()
        self.assertEqual(gone.data['work_item_id'], 999999)              # dry run wrote nothing

        relink_alerts(Notification.objects.all())
        for n in (gone, from_sub, from_bug, lost):
            n.refresh_from_db()
        self.assertEqual((gone.data['work_item_id'], gone.data['old_work_item_id'], gone.data['sprint_id']),
                         (story.id, 999999, self.sprint.id))
        self.assertEqual((from_sub.data['work_item_id'], from_sub.data['source_work_item_id']), (story.id, sub.id))
        self.assertEqual((from_bug.data['work_item_id'], lost.data['work_item_id']), (bug.id, 888888))

    def test_clickup_resync_keeps_epic_child_episode(self):
        from etl.connectors.clickup import ClickupConnector
        epic = self.item('E-40', [], item_type='epic')
        story = self.item('S-40', ['missing_pr_link'], parent=epic, status_category='in_progress', had_violations=True)
        story.refresh_from_db()
        history = story.violation_history
        self.assertEqual(self.notify(), 1)

        ms = str(int(timezone.now().timestamp() * 1000))
        connector = ClickupConnector({'api_key': 'x'})
        connector.identity_resolver = type('R', (), {'resolve': staticmethod(lambda e: e)})()
        connector._sync_task({'id': 'S-40', 'name': 'S-40', 'parent': 'E-40', 'date_created': ms,
                              'date_updated': ms, 'status': {'status': 'in progress'}}, self.src.id, self.sprint)
        story.refresh_from_db()
        self.assertEqual((story.dmt_compliant, story.had_violations, story.violation_history), (False, True, history))
        self.assertEqual(self.notify(), 0)                              # same episode: no fresh alert

    def test_bubbled_fields_dont_exempt_epic_child_story(self):
        from etl.connectors.clickup import ClickupConnector
        epic = self.item('E-41', [], item_type='epic')
        story = self.item('S-41', ['missing_pr_link'], parent=epic, status_category='in_progress', had_violations=True)
        story.refresh_from_db()
        history = story.violation_history
        self.assertEqual(self.notify(), 1)

        ClickupConnector({'api_key': 'x'})._apply_to_item(story, [], {'unit_testing_status': 'in_progress'}, 'subtask')
        story.refresh_from_db()
        self.assertFalse(story.dmt_compliant)                          # still failing, not exempt
        self.assertEqual(len(story.violation_history), 1)              # same episode, still open
        self.assertEqual((story.violation_history[0]['detected_at'], story.violation_history[0]['cleared_at']),
                         (history[0]['detected_at'], None))

    def test_relink_without_old_id_and_source_filter(self):
        from configuration.models import SourceConfiguration
        from data.compliance_notifications import relink_alerts
        from notifications.models import Notification
        story = self.item('S-33', ['missing_pr_link'])
        no_id = self.alert(None, title='Compliance Failure: S-33')
        other = SourceConfiguration.objects.create(project=self.src.project, source_type='jira', name='J2',
                                                   base_url='https://j2.test')
        relink_alerts(Notification.objects.all(), source_id=other.id)   # another source's sync: hands off
        no_id.refresh_from_db()
        self.assertIsNone(no_id.data['work_item_id'])
        relink_alerts(Notification.objects.all(), source_id=self.src.id)
        no_id.refresh_from_db()
        self.assertEqual(no_id.data['work_item_id'], story.id)
        self.assertNotIn('old_work_item_id', no_id.data)

    def test_subtask_alert_moved_to_story_does_not_silence_story_alert(self):
        from notifications.models import Notification
        story = self.item('S-31', ['missing_pr_link'])
        sub = self.item('T-31', ['missing_pr_link'], parent=story)
        self.alert(sub.id)                                                 # legacy, no episode, newer than the episode
        self.assertEqual(self.notify(), 1)
        self.assertTrue(Notification.objects.filter(data__work_item_id=story.id, data__has_key='episode').exists())

    def test_relink_command_dry_run_then_apply(self):
        from io import StringIO
        from django.core.management import call_command
        story = self.item('S-32', ['missing_pr_link'])
        n = self.alert(777777, title='Compliance Failure: S-32')
        out = StringIO()
        call_command('relink_compliance_alerts', '--dry-run', stdout=out)
        self.assertIn('re-imported item re-linked: 1', out.getvalue())
        n.refresh_from_db()
        self.assertEqual(n.data['work_item_id'], 777777)
        call_command('relink_compliance_alerts', stdout=StringIO())
        n.refresh_from_db()
        self.assertEqual(n.data['work_item_id'], story.id)

    def test_flag_list_returns_target_page_for_linked_item(self):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from data.views import ComplianceFlagListView
        items = [self.item(f'S-2{i}', ['missing_pr_link']) for i in range(3)]

        def get(**params):
            request = APIRequestFactory().get('/', {'project_id': self.src.project_id, 'sprint_id': self.sprint.id,
                                                    'page_size': 1, **params})
            force_authenticate(request, user=self.user)
            return ComplianceFlagListView.as_view()(request).data

        for item in items:  # one flag per item, one per page: target_page must be the page that lists it
            page = get(work_item_id=item.id)['target_page']
            self.assertEqual(get(page=page)['data'][0]['work_item_id'], item.id)
        self.assertIsNone(get(work_item_id=999999)['target_page'])      # not in this list
        self.assertNotIn('target_page', get())                          # no link, no key
    # AI GENERATED CODE END

    def test_bubbling_keeps_story_pr_links(self):
        from etl.connectors.clickup import ClickupConnector
        story = self.item('S-6', [], pr_links=['https://git/pr/1'])
        ClickupConnector({'api_key': 'x'})._apply_to_item(story, [], {'pr_links': ['https://git/pr/2']}, 'subtask')
        self.assertEqual(story.pr_links, ['https://git/pr/1', 'https://git/pr/2'])

    def test_ai_rule_only_on_restricted_source(self):
        """OCS forbids AI: a sub-task reporting AI use (field or PR analysis) without an AI Exception flags
        its story; an approved exception clears it; sources without the setting never flag."""
        from data.models import WorkItem
        from etl.connectors.clickup import ClickupConnector

        story = self.item('S-10', [], status='in progress', status_category='in_progress', ac_quality='testable',
                          dmt_compliant=True, violation_history=[])
        sub = self.item('T-10', [], parent=story, ai_usage_percent=30)

        def recompute(**config):
            ClickupConnector({'api_key': 'x', **config})._recompute_root_compliance(self.src.id)
            story.refresh_from_db()
            return story.compliance_failures

        self.assertEqual(recompute(), [])                                          # AI allowed elsewhere
        self.assertEqual(recompute(ai_not_allowed=True), ['ai_used_without_exception'])
        WorkItem.objects.filter(pk=sub.pk).update(ai_exception=True)
        self.assertEqual(recompute(ai_not_allowed=True), [])                       # approved and reported
        WorkItem.objects.filter(pk=sub.pk).update(ai_exception=False, ai_usage_percent=0, code_ai_usage_percent=12.5)
        self.assertEqual(recompute(ai_not_allowed=True), ['ai_used_without_exception'])  # found in PR diff
        WorkItem.objects.filter(pk=sub.pk).update(ai_exception=True, code_ai_usage_percent=0)
        self.assertEqual(recompute(ai_not_allowed=True), ['ai_usage_not_reported'])      # exception, no AI shown
        WorkItem.objects.filter(pk=sub.pk).update(code_ai_usage_percent=8)
        self.assertEqual(recompute(ai_not_allowed=True), [])                       # PR block counts as reported

    def test_ocs_ai_markers_counted_only_inside_block(self):
        from etl.analyzers.pr_diff import PRDiffAnalyzer
        diff = '\n'.join(['+# AI Generated Code Block Start', '+a = 1', '+b = 2', '+# AI Generated Code Block End',
                          '+c = 3', '+d = 4'])
        self.assertEqual(PRDiffAnalyzer.calculate_ai_usage(diff)['ai_lines'], 2)

    def test_git_sync_rolls_pr_ai_onto_work_items(self):
        """The nightly/manual sync of a git source must carry PR AI % onto linked work items."""
        from unittest import mock
        from configuration.models import SourceConfiguration
        from configuration.tasks import perform_sync_task
        from data.models import PullRequest

        git = SourceConfiguration.objects.create(project=self.src.project, source_type='azure_devops_git',
                                                 name='ADO', base_url='https://dev.azure.test')
        PullRequest.objects.create(source_config_id=git.id, external_id='42', title='t', status='merged',
                                   author_email='a@x.test', repository_name='r', source_branch='f', target_branch='main',
                                   pr_url='https://dev.azure.test/p/_git/r/pullrequest/42', created_at=timezone.now(),
                                   updated_at=timezone.now(), ai_generated_lines=5, total_changed_lines=20)
        sub = self.item('T-11', [], pr_links=['https://dev.azure.test/p/_git/r/pullrequest/42'])
        ok = mock.Mock(**{'sync.return_value': {'item_count': 0}})
        with mock.patch('configuration.tasks.get_channel_layer'), \
                mock.patch('configuration.tasks.update_all_sprint_metrics'), \
                mock.patch('configuration.tasks.ConnectorFactory.get_connector', return_value=ok):
            perform_sync_task.apply(args=[git.id])
        sub.refresh_from_db()
        self.assertEqual(sub.code_ai_usage_percent, 25.0)

    def test_engine_story_types_and_subtasks(self):
        from etl.transformers import ComplianceEngine
        base = {'status': 'done', 'status_category': 'done', 'ac_quality': 'complete', 'unit_testing_status': 'done'}
        _, failures = ComplianceEngine.check_compliance({**base, 'item_type': 'User Story'})
        self.assertEqual(set(failures), {'missing_pr_link', 'missing_dmt_signoff'})
        self.assertEqual(ComplianceEngine.check_compliance({**base, 'item_type': 'sub-task', 'parent': True}), (True, []))
