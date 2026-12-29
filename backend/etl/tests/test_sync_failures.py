# AI GENERATED CODE START
from datetime import timedelta
from unittest.mock import MagicMock, patch

import requests
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from configuration.models import Project, SourceConfiguration
from configuration.tasks import perform_sync_task
from notifications.models import Notification
from users.models import RoleTable, User

# Smallest answers that let each connector run to the end. Keys: part of the URL, first match wins.
ANSWERS = {
    'jira': {'/sprint': {'values': [], 'total': 0}, '/board': {'values': [{'id': 1}]}, '/search': {'issues': [], 'isLast': True}},
    'clickup': {'/task': {'tasks': []}, '/folder': {'folders': [{'name': 'F', 'lists': [{'id': 'L', 'name': 'L'}]}]},
                '/list': {'lists': []}, '/team/T/space': {'spaces': [{'id': 'S', 'name': 'S'}]}, '/team': {'teams': [{'id': 'T', 'name': 'T'}]}},
    'github': {'/commits': [], '/pulls': []},
    'azure_devops': {'/pullrequests': {'value': []}, '/commits': {'value': []}, '/git/repositories': {'value': [{'id': 'R', 'name': 'R'}]},
                     '/wiql': {'workItems': [{'id': 1}]}, '/workitems': {'value': []}, '/iterations': {'value': []}, '/teams': {'value': []}},
}
ANSWERS['azure_devops_git'] = ANSWERS['azure_devops']


class SyncFailureTest(TenantTestCase):
    """A sync is "success" only if every required call worked; a failure is reported once, with a fixed text."""

    def setUp(self):
        self.project = Project.objects.create(tenant=self.tenant, name='Apollo', key='P')
        patch('configuration.tasks.get_channel_layer').start()
        patch('configuration.tasks.update_all_sprint_metrics').start()
        patch('data.tasks.update_all_sprint_metrics').start()
        patch('time.sleep').start()
        self.addCleanup(patch.stopall)

    def source(self, source_type='jira', **kw):
        with patch('configuration.tasks.perform_sync_task.delay'):
            return SourceConfiguration.objects.create(
                project=self.project, source_type=source_type, name='Board', api_key='SECRET',
                base_url='https://dev.azure.com/org/p', config_json={'repos': ['o/r']}, **kw)

    def sync(self, source, bad=None, status=401, error=None, task=perform_sync_task):
        """Run the real task; calls whose URL contains `bad` get `status` or raise `error`."""
        def call(url, **kw):
            if bad is not None and bad in url:
                if error:
                    raise error
                return MagicMock(status_code=status, text='raw SECRET body', headers={}, json=lambda: {})
            found = next((v for k, v in ANSWERS[source.source_type].items() if k in url), {})
            return MagicMock(status_code=200, json=lambda: found)
        with patch('requests.get', side_effect=call), patch('requests.post', side_effect=call):
            task.apply(args=[source.id], kwargs={} if task is perform_sync_task else {'schema_name': self.tenant.schema_name})
        source.refresh_from_db()
        return source.last_sync_status

    def test_every_required_call_fails_the_sync(self):
        calls = {
            'jira': ['/myself', '/board', '/sprint', '/search'],
            'clickup': ['/team', '/space', '/folder', '/space/S/list', '/task'],
            'github': ['/pulls', '/commits'],
            'azure_devops': ['', '/wiql', '/workitems', '/iterations', '/pullrequests', '/commits'],
            'azure_devops_git': ['', '/git/repositories', '/pullrequests', '/commits'],
        }
        for source_type, urls in calls.items():
            source = self.source(source_type)
            self.assertEqual(self.sync(source), 'success', source_type)
            for bad in urls:
                with self.subTest(source_type, bad=bad):
                    self.assertEqual(self.sync(source, bad), 'failed')
                    self.assertIn('(401)', source.last_error_message)
            self.assertEqual(self.sync(source), 'success', source_type)  # retry

    def test_no_access_to_the_part_the_source_is_not_for(self):
        self.assertEqual(self.sync(self.source('azure_devops'), '/git/repositories'), 'success')
        self.assertEqual(self.sync(self.source('azure_devops_git'), '/wiql'), 'success')

    def test_clickup_rate_limit_fails_after_the_retries(self):
        source = self.source('clickup')
        self.assertEqual(self.sync(source, '/task', status=429), 'failed')
        self.assertIn('(429)', source.last_error_message)

    def test_clickup_server_error_is_tried_again(self):
        source = self.source('clickup')
        self.assertEqual(self.sync(source, '/task', status=500), 'failed')  # never recovers
        self.assertIn('(500)', source.last_error_message)

        failed = []

        def once(url, **kw):  # the task list answers 500 the first time only
            if '/task' in url and not failed:
                failed.append(url)
                return MagicMock(status_code=500, headers={}, json=lambda: {})
            found = next((v for k, v in ANSWERS['clickup'].items() if k in url), {})
            return MagicMock(status_code=200, json=lambda: found)
        with patch('requests.get', side_effect=once):
            perform_sync_task.apply(args=[source.id])
        source.refresh_from_db()
        self.assertEqual((len(failed), source.last_sync_status), (1, 'success'))

    def test_a_partly_failed_sync_still_refreshes_the_metrics(self):
        import configuration.tasks as tasks
        source = self.source('clickup')
        tasks.update_all_sprint_metrics.delay.reset_mock()
        self.assertEqual(self.sync(source, '/list/L/task', status=403), 'failed')
        tasks.update_all_sprint_metrics.delay.assert_called_once_with(schema_name=self.tenant.schema_name, project_id=self.project.id)

    def run_with(self, source, call):
        with patch('requests.get', side_effect=call) as get:
            perform_sync_task.apply(args=[source.id])
        source.refresh_from_db()
        return get.call_count

    def test_github_rate_limit_is_not_called_a_permission_problem(self):
        source = self.source('github')
        calls = self.run_with(source, lambda url, **kw: MagicMock(status_code=403, headers={'X-RateLimit-Remaining': '0'}))
        self.assertIn('(429)', source.last_error_message)
        self.assertEqual(calls, 1)  # does not go on asking

    def test_github_without_a_repository_fails(self):
        source = self.source('github')
        SourceConfiguration.objects.filter(id=source.id).update(config_json={'repos': []})
        self.assertEqual(self.sync(source), 'failed')
        self.assertIn('No repository', source.last_error_message)

    def test_diff_without_an_answer_fails_and_is_tried_again(self):
        from data.models import PullRequest
        when = timezone.now().strftime('%Y-%m-%dT%H:%M:%SZ')
        prs = {
            'github': ('/pulls?', [{'number': 1, 'title': 't', 'state': 'open', 'created_at': when, 'updated_at': when,
                                    'user': {'login': 'a'}, 'url': 'https://x.test/diff/1'}], '/diff/1'),
            'azure_devops_git': ('/pullrequests?', {'value': [{'pullRequestId': 1, 'title': 't', 'status': 'active', 'creationDate': when,
                                                              'createdBy': {'uniqueName': 'a@x.test'}}]}, '/iterations?api-version=6.0'),
        }
        for source_type, (list_url, body, diff_url) in prs.items():
            with self.subTest(source_type):
                def call(url, **kw):
                    self.assertTrue(kw.get('timeout'), url)
                    if diff_url in url and 'teamsettings' not in url:
                        raise requests.ReadTimeout()
                    found = body if list_url in url else next((v for k, v in ANSWERS[source_type].items() if k in url), {})
                    return MagicMock(status_code=200, json=lambda: found)
                source = self.source(source_type)
                with patch('requests.post', return_value=MagicMock(status_code=200, json=lambda: {})):
                    self.run_with(source, call)
                self.assertIn('(timeout)', source.last_error_message)
                self.assertIsNone(PullRequest.objects.get(source_config_id=source.id).ai_code_percent)

    def test_jira_reads_every_page_once(self):
        source = self.source('jira')
        pages = {None: ('1', 'A'), 'A': ('2', 'B'), 'B': ('3', None)}

        def call(url, **kw):
            body = {}
            if '/search/jql' in url:
                key, token = pages[kw['params'].get('nextPageToken')]
                body = {'issues': [{'key': key}], 'isLast': token is None, **({'nextPageToken': token} if token else {})}
            return MagicMock(status_code=200, json=lambda: body)
        with patch('etl.connectors.jira.JiraConnector._sync_issue') as saved:
            self.run_with(source, call)
        self.assertEqual([c.args[0]['key'] for c in saved.call_args_list], ['1', '2', '3'])
        self.assertEqual(source.last_sync_status, 'success')

    def test_reason_is_a_fixed_text(self):
        source = self.source('github')
        cases = [(dict(status=401), '(401)'), (dict(status=403), '(403)'), (dict(status=404), '(404)'), (dict(status=500), '(500)'),
                 (dict(error=requests.ReadTimeout('SECRET')), '(timeout)'), (dict(error=requests.ConnectionError('SECRET')), 'connect'),
                 (dict(error=KeyError('SECRET')), 'unexpected')]
        for kw, text in cases:
            with self.subTest(text):
                self.assertEqual(self.sync(source, '/pulls', **kw), 'failed')
                self.assertIn(text, source.last_error_message)
                self.assertNotIn('SECRET', source.last_error_message)

    def test_first_failure_alerts_once_and_success_resolves_it(self):
        from data.models import WorkItem
        from tenants.models import Tenant
        def user(name, **kw):
            return User.objects.create_user(username=name, email=f'{name}@x.test', password='p', **{'tenant': self.tenant, **kw})
        other = Tenant(schema_name='other', name='Other', slug='other')
        other.auto_create_schema = False
        with schema_context('public'):
            other.save()
        role = RoleTable.objects.create(role_name='Manager')
        expected = {user('elevate', tenant=None, is_platform_admin=True), user('boss', is_manager=True), user('boss2', role=role),
                    user('pm'), user('lead', first_name='Tina', last_name='Lead')}
        user('dev'), user('foreign', tenant=other, is_manager=True), user('gone', is_manager=True, is_active=False)
        source = self.source('github')
        WorkItem.objects.create(external_id='1', title='t', source_config_id=source.id, item_type='story', status='s', status_category='todo',
                                pm_name='P', pm_email='PM@x.test', tech_lead_name='tina lead',
                                created_at=timezone.now(), updated_at=timezone.now())
        alerts = Notification.objects.filter(notification_type='etl_failure')

        self.sync(source, '/pulls')
        self.assertEqual({a.user for a in alerts}, expected)
        text = alerts.first().message
        for part in ('Apollo', 'Board', '(401)', timezone.localtime().strftime('%d %b %Y')):
            self.assertIn(part, text)

        alerts.filter(user__username='boss').update(is_read=True)  # reading it does not bring a second one
        self.sync(source, '/pulls')
        self.assertEqual(alerts.all().count(), len(expected))

        self.assertEqual(self.sync(source), 'success')
        self.assertFalse(alerts.filter(is_read=False).exists())
        self.sync(source, '/pulls')  # a new streak
        self.assertEqual(alerts.all().count(), 2 * len(expected))

    def test_failure_keeps_the_last_successful_time_and_an_edited_token(self):
        source = self.source('github', last_sync_at=timezone.now() - timedelta(days=2))
        before = source.last_sync_at
        self.sync(source, '/pulls')
        self.assertEqual(source.last_sync_at, before)

        def edit(*a, **kw):  # the admin saves a new token while the sync runs
            SourceConfiguration.objects.filter(id=source.id).update(api_key='NEW')
            return {'item_count': 0}
        with patch('etl.connectors.github_pr.GitHubPRConnector.sync', side_effect=edit):
            perform_sync_task.apply(args=[source.id])
        source.refresh_from_db()
        self.assertEqual((source.api_key, source.last_sync_status), ('NEW', 'success'))
        self.assertGreater(source.last_sync_at, before)

    def test_the_other_sync_task_follows_the_same_rules(self):
        from data.tasks import sync_tenant_data
        source = self.source('github')
        self.assertEqual(self.sync(source, '/pulls', task=sync_tenant_data), 'failed')
        self.assertIn('(401)', source.last_error_message)
        with patch('data.tasks.analyze_pr_ai_usage'):
            self.assertEqual(self.sync(source, task=sync_tenant_data), 'success')

    def test_banner_api(self):
        from configuration.views import ProjectViewSet
        me = User.objects.create_user(username='dev', email='d@x.test', password='p', tenant=self.tenant)

        def banner(**query):
            request = APIRequestFactory().get('/', query)
            force_authenticate(request, user=me)
            return ProjectViewSet.as_view({'get': 'sync_status'})(request).data
        old = timezone.now() - timedelta(days=2)
        source = self.source('github', last_sync_at=old)
        self.assertEqual(banner(), {'outdated': False, 'last_successful_sync': None, 'sources': []})
        self.sync(source, '/pulls')
        SourceConfiguration.objects.filter(id=source.id).update(last_sync_status='in_progress')  # a retry is running
        self.assertEqual((banner()['outdated'], banner()['last_successful_sync']), (True, old))
        self.assertEqual(banner(project_id=self.project.id)['sources'][0]['project_name'], 'Apollo')
        self.assertFalse(banner(project_id=self.project.id + 1)['outdated'])
        self.assertNotIn('SECRET', str(banner()))
        self.sync(source)
        self.assertFalse(banner()['outdated'])
# AI GENERATED CODE END
