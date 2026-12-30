# AI GENERATED CODE START
from datetime import date, datetime, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase
from django.urls import resolve
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from data.analytics.effort import shared_day_hours, variance_percent


class VarianceTests(SimpleTestCase):
    def test_variance(self):
        self.assertEqual(variance_percent(48, 54), 12.5)
        self.assertEqual(variance_percent(10, 9), -10)
        self.assertEqual(variance_percent(8, 8), 0)
        self.assertEqual(str(variance_percent(10000, 9999)), '0.0')   # not -0.0

    def test_nothing_to_compare(self):
        for planned, actual in ((None, 5), (0, 5), (5, None), (5, 0), (None, None)):
            self.assertIsNone(variance_percent(planned, actual))


class SharedDayTests(SimpleTestCase):
    def test_a_day_is_split_over_the_tasks_planned_on_it(self):
        mon, tue, fri, next_mon = date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 9), date(2026, 1, 12)
        self.assertEqual(shared_day_hours({'a': (mon, tue)}, [(mon, tue)], 8), {'a': 16})
        self.assertEqual(shared_day_hours({'a': (mon, tue), 'b': (mon, mon)}, [(mon, tue), (mon, mon)], 8),
                         {'a': 12, 'b': 4})
        self.assertEqual(shared_day_hours({'a': (mon, mon)}, [(mon, mon), (mon, fri)], 8), {'a': 4})   # b not done yet
        self.assertEqual(shared_day_hours({'a': (fri, next_mon)}, [(fri, next_mon)], 8), {'a': 16})    # no weekend
        self.assertEqual(shared_day_hours({}, [], 8), {})


def at(day, hour=12, minute=0, month=1):
    return timezone.make_aware(datetime(2026, month, day, hour, minute))   # IST


class EffortCardTest(TenantTestCase):
    DEV = 'dev@a.test'

    def setUp(self):
        for target in ('data.signals.get_channel_layer', 'data.signals.async_to_sync'):
            p = patch(target, side_effect=(lambda x: x) if target.endswith('async_to_sync') else None)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        from data.models import Sprint
        from users.models import User

        self.user = User.objects.create_user(username='pm', email='pm@a.test', password='p')
        self.ado = self.source('CORA', 'azure_devops')
        self.other = self.source('TATVA', 'azure_devops')
        # ADO sends both days as 00:00 UTC = 05:30 IST; they mean whole days.
        self.sprint = Sprint.objects.create(external_id='s1', source_config_id=self.ado.id, name='Sprint 1',
                                            start_date=at(5, 5, 30), end_date=at(16, 5, 30), status='completed')
        self.count = 0

    def source(self, key, source_type, active=True):
        from configuration.models import Project, SourceConfiguration
        project = Project.objects.create(tenant=self.tenant, name=key, key=key, is_active=active)
        return SourceConfiguration.objects.create(project=project, source_type=source_type, name=key)

    def task(self, planned, actual, source=None, assignee=DEV, done=at(8), category='done', **extra):
        from data.models import WorkItem
        self.count += 1
        fields = {'item_type': 'task', 'status': 'Done', 'title': f't{self.count}', **extra}
        return WorkItem.objects.create(external_id=str(self.count), source_config_id=(source or self.ado).id,
                                       status_category=category, assignee_email=assignee, created_at=at(2),
                                       updated_at=at(12), resolved_at=done, original_estimate_hours=planned,
                                       time_spent_hours=actual, **fields)

    def call(self, dev=DEV, **params):
        match = resolve(f'/api/developers/{dev}/effort/')
        request = APIRequestFactory().get('/', params)
        force_authenticate(request, user=self.user)
        return match.func(request, **match.kwargs)

    def effort(self, dev=DEV):
        response = self.call(dev, project_id=self.ado.project_id, sprint_id=self.sprint.id)
        self.assertEqual(response.status_code, 200)
        return response.data

    def recent(self, source, name, weeks_ago, row=True):
        """A finished two-week sprint and the developer's rollup row in it."""
        from data.models import DeveloperMetrics, Sprint
        end = timezone.now() - timedelta(weeks=weeks_ago)
        sprint = Sprint.objects.create(external_id=name, source_config_id=source.id, name=name, status='completed',
                                       start_date=end - timedelta(days=13), end_date=end)
        if row:
            DeveloperMetrics.objects.create(developer_source_id=self.DEV, developer_email=self.DEV, developer_name='Dev',
                                            project=source.project, sprint_name=name,
                                            sprint_end_date=timezone.localtime(end).date())
        return end - timedelta(days=3)   # a day inside it

    def test_picked_sprint_shows_that_project_only(self):
        self.task(20, 25)
        self.task(28, 29)
        self.task(99, 99, source=self.other)
        self.task(8, 8, assignee='someone@a.test')
        self.task(8, 8, category='in_progress', status='Active')
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']), (48, 54, 12.5))
        self.assertEqual(data['tasks_missing_hours'], 0)
        self.assertEqual([(t['project_name'], t['sprint_name'], t['planned_hours'], t['actual_hours'],
                           t['variance_percent']) for t in data['tasks']],
                         [('CORA', 'Sprint 1', 20, 25, 25.0), ('CORA', 'Sprint 1', 28, 29, 3.6)])
        self.assertEqual(set(data['tasks'][0]), {'id', 'title', 'project_name', 'sprint_name', 'planned_hours',
                                                 'actual_hours', 'variance_percent'})

    def test_all_projects_is_the_average_per_sprint_added_over_projects(self):
        self.task(10, 12, done=self.recent(self.ado, 'A1', 3))
        self.task(30, 40, done=self.recent(self.ado, 'A2', 1))
        self.task(5, None, done=self.recent(self.ado, 'A3', 5))   # hours unknown: not a 0 in the average
        self.task(20, 14, source=self.other, done=self.recent(self.other, 'B1', 2))
        for params in ({}, {'project_id': 'all'}, {'project_id': 'null', 'sprint_id': 'null'},
                       {'sprint_id': self.sprint.id}):            # a sprint without a project is ignored
            data = self.call(**params).data
            self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']),
                             (40, 40, 0), params)                 # (10 + 30) / 2 + 20, (12 + 40) / 2 + 14
            self.assertEqual((data['tasks_missing_hours'], len(data['tasks'])), (1, 4))

    def test_project_without_a_picked_sprint_is_its_average(self):
        self.task(10, 12, done=self.recent(self.ado, 'A1', 3))
        self.task(30, 40, done=self.recent(self.ado, 'A2', 1))
        self.task(20, 14, source=self.other, done=self.recent(self.other, 'B1', 2))
        for params in ({}, {'sprint_ids': 'all'}):
            data = self.call(project_id=self.ado.project_id, **params).data
            self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']), (20, 26, 30))

    def test_only_the_last_five_sprints(self):
        for n in range(6):
            self.task(600 if n == 5 else 10, 10, done=self.recent(self.ado, f'A{n}', 1 + 2 * n))
        data = self.call().data
        self.assertEqual((data['planned_hours'], len(data['tasks'])), (10, 5))

    def test_several_picked_sprints(self):
        from data.models import Sprint
        self.task(10, 12, done=self.recent(self.ado, 'A1', 3))
        self.task(30, 40, done=self.recent(self.ado, 'A2', 1))
        ids = ','.join(str(i) for i in Sprint.objects.filter(name__in=['A1', 'A2']).values_list('id', flat=True))
        self.assertEqual(self.call(project_id=self.ado.project_id, sprint_ids=ids).data['planned_hours'], 20)

    def test_less_than_planned_is_negative(self):
        self.task(10, 9)
        self.assertEqual(self.effort()['variance_percent'], -10)

    def test_missing_hours_are_left_out_of_both_totals(self):
        self.task(10, 12)
        self.task(8, None)
        self.task(None, 6)
        self.task(0, 4)
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']), (10, 12, 20))
        self.assertEqual(data['tasks_missing_hours'], 3)
        self.assertEqual(len(data['tasks']), 4)
        self.assertEqual([t['variance_percent'] for t in data['tasks']], [20, None, None, None])   # missing last

    def test_no_tasks(self):
        self.assertEqual(self.effort(), {'planned_hours': 0, 'actual_hours': 0, 'variance_percent': None,
                                         'tasks_missing_hours': 0, 'tasks': []})

    def test_sprint_days_are_whole_days(self):
        self.task(1, 1, done=at(5, 0, 5), title='first day')
        self.task(1, 1, done=at(16, 23, 50), title='last day')
        self.task(1, 1, done=at(4, 23, 50), title='day before')
        self.task(1, 1, done=at(17, 0, 5), title='day after')
        self.assertEqual({t['title'] for t in self.effort()['tasks']}, {'first day', 'last day'})

    def test_jira_sprint_uses_its_exact_times(self):
        jira = self.source('SA', 'jira')
        self.sprint.source_config_id = jira.id
        self.sprint.save()
        self.ado = jira
        self.task(1, 1, source=jira, done=at(16, 5), title='before close')
        self.task(1, 1, source=jira, done=at(16, 15), title='next sprint')
        self.assertEqual([t['title'] for t in self.effort()['tasks']], ['before close'])

    def test_parent_and_epic_and_deleted_are_not_counted(self):
        story = self.task(40, 50, item_type='issue')
        self.task(8, 10, parent=story)
        self.task(99, 99, item_type='epic')
        self.task(99, 99, deleted_at=at(9))
        only_deleted_child = self.task(4, 4)
        self.task(99, 99, parent=only_deleted_child, deleted_at=at(9))
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], len(data['tasks'])), (12, 14, 2))

    def clickup(self, percent=50):
        self.dated_source('clickup', percent)

    def dated_source(self, source_type, percent):
        from users.models import ResourceAllocation, User
        self.ado = self.source('OCS', source_type)
        self.sprint.source_config_id = self.ado.id
        self.sprint.save()
        if percent is not None:
            dev = User.objects.create_user(username='dev', email=self.DEV, password='p')
            ResourceAllocation.objects.create(developer=dev, project=self.ado.project, month=1, year=2026,
                                              percentage_allocated=percent, status='PUBLISHED')

    def dated(self, first, last, actual=None, **extra):
        return self.task(None, actual, planned_start_date=date(2026, 1, first), planned_end_date=date(2026, 1, last),
                         **extra)

    def test_clickup_planned_from_dates_is_shown_without_actual(self):
        self.clickup(percent=50)
        self.dated(5, 6)                                                    # 4 h a day: Mon 2 (shared) + Tue 4
        self.dated(5, 5, category='todo', status='to do', done=None)        # not done, but planned that Monday
        self.task(7, None)                                                  # no dates; an estimate is not used
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']), (6, None, None))
        self.assertEqual(data['tasks_missing_hours'], 2)
        self.assertEqual([t['planned_hours'] for t in data['tasks']], [6, None])

    def test_clickup_with_tracked_time_has_a_variance(self):
        self.clickup(percent=100)
        self.dated(5, 5, actual=10)
        self.dated(6, 7)                                                    # not tracked: out of both totals
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']), (8, 10, 25))
        self.assertEqual(data['tasks_missing_hours'], 1)

    def test_clickup_without_allocation_has_no_planned_hours(self):
        self.clickup(percent=None)
        self.dated(5, 5, actual=10)
        data = self.effort()
        self.assertEqual((data['planned_hours'], data['actual_hours'], data['tasks_missing_hours']), (0, 0, 1))

    def test_clickup_closed_is_dropped_work(self):
        self.clickup()
        self.dated(5, 5, actual=5, status='Closed')
        self.assertEqual(len(self.effort()['tasks']), 1)        # no separate Done status in use
        self.dated(5, 5, actual=3, status='done', assignee='someone@a.test')
        self.assertEqual(self.effort()['tasks'], [])

    def test_ado_and_jira_estimate_first_then_dates(self):
        for source_type in ('azure_devops', 'jira'):
            with self.subTest(source_type):
                self.dated_source(source_type, 100)
                first = self.dated(5, 5)
                first.original_estimate_hours = 3
                first.save()
                self.dated(5, 6)                                            # Mon 4 (shared with the first) + Tue 8
                data = self.effort()
                self.assertEqual((data['planned_hours'], data['actual_hours'], data['variance_percent']),
                                 (15, None, None))
                self.assertEqual({t['planned_hours'] for t in data['tasks']}, {3, 12})
                from users.models import User
                User.objects.filter(email=self.DEV).delete()

    def test_inactive_project_is_not_in_all_projects(self):
        old = self.source('OLD', 'azure_devops', active=False)
        self.task(5, 5, source=old, done=self.recent(old, 'O1', 1))
        self.assertEqual(self.call().data['tasks'], [])

    def test_alias_emails_are_one_person(self):
        from data.models import UserIdentityMapping
        UserIdentityMapping.objects.create(canonical_email=self.DEV, canonical_name='Dev',
                                           source_identities=[{'email': 'dev.git@a.test'}])
        self.task(4, 4)
        self.task(6, 6, assignee='Dev.Git@a.test')
        self.assertEqual(self.effort()['planned_hours'], 10)
        self.assertEqual(self.effort('dev.git@a.test')['planned_hours'], 10)

    def test_bad_requests(self):
        from data.models import Sprint
        from users.models import User
        mine = self.ado.project_id
        foreign = Sprint.objects.create(external_id='f', source_config_id=self.other.id, name='F')
        for params in ({'project_id': 'abc'}, {'project_id': mine, 'sprint_id': 'abc'},
                       {'project_id': mine, 'sprint_id': 999999}, {'project_id': mine, 'sprint_id': foreign.id}):
            response = self.call(**params)
            self.assertEqual(response.status_code, 400, params)
            self.assertIn('error', response.data)
        backlog = Sprint.objects.create(external_id='b', source_config_id=self.ado.id, name='Backlog')   # no dates
        self.assertEqual(self.call(project_id=mine, sprint_id=backlog.id).data['tasks'], [])
        User.objects.create_user(username='gone', email='gone@a.test', password='p', is_active=False)
        self.assertEqual(self.call('gone@a.test').status_code, 403)

    def test_login_required(self):
        match = resolve(f'/api/developers/{self.DEV}/effort/')
        response = match.func(APIRequestFactory().get('/', {'sprint_id': self.sprint.id}), **match.kwargs)
        self.assertIn(response.status_code, (401, 403))

    def test_actual_hours_do_not_change_velocity(self):
        from data.analytics.identity_resolver import IdentityResolver
        from data.analytics.velocity import effort_velocity
        self.ado.config_json = {'velocity_approved_statuses': ['Dev Approved']}
        self.ado.save()
        story = self.task(None, None, item_type='issue', story_points=6, sprint=self.sprint)
        mine = self.task(8, 8, parent=story)
        self.task(4, 4, parent=story, assignee='someone@a.test')
        before = effort_velocity(self.sprint, self.ado, IdentityResolver())
        self.assertEqual(before, {self.DEV: 4, 'someone@a.test': 2})
        mine.time_spent_hours = 80
        mine.save()
        self.assertEqual(effort_velocity(self.sprint, self.ado, IdentityResolver()), before)
# AI GENERATED CODE END
