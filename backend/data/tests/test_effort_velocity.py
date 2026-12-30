# AI GENERATED CODE START
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from django.db.models.signals import post_save
from django.test import SimpleTestCase
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase

from data.analytics.velocity import (approved_statuses, effort_fields, effort_velocity, planned_working_days,
                                     split_story_points, weighted_allocation, working_days_by_month)

JAN5_IST_MIDNIGHT_MS = '1767551400000'   # 2026-01-04T18:30Z = 2026-01-05 00:00 IST
JAN6_IST_0130_MS = '1767643200000'       # 2026-01-05T20:00Z = 2026-01-06 01:30 IST


class ClickUpEffortTests(SimpleTestCase):
    def test_estimate_and_dates(self):
        values = effort_fields('clickup', {
            'time_estimate': 28_800_000, 'time_spent': '5400000',
            'start_date': JAN5_IST_MIDNIGHT_MS, 'due_date': JAN6_IST_0130_MS,
        })
        self.assertEqual(values, {
            'original_estimate_hours': 8.0, 'time_spent_hours': 1.5,
            'planned_start_date': date(2026, 1, 5), 'planned_end_date': date(2026, 1, 6),
        })

    def test_dates_are_ist_days_not_utc(self):
        # 20:00 UTC on 5 Jan is already 6 Jan in India.
        self.assertEqual(effort_fields('clickup', {'due_date': JAN6_IST_0130_MS})['planned_end_date'], date(2026, 1, 6))

    def test_blank_values_are_none(self):
        values = effort_fields('clickup', {'time_estimate': None, 'time_spent': '', 'start_date': None})
        self.assertEqual(set(values.values()), {None})

    def test_bad_values_are_none(self):
        values = effort_fields('clickup', {'time_estimate': -100, 'time_spent': 'abc', 'due_date': 'soon'})
        self.assertEqual(set(values.values()), {None})


class JiraEffortTests(SimpleTestCase):
    CONFIG = {'field_mapping': {'start_date_id': 'customfield_10015'}}

    def test_estimate_seconds_and_dates(self):
        raw = {'fields': {'timeoriginalestimate': 57600, 'timespent': 3600,
                          'customfield_10015': '2026-01-05', 'duedate': '2026-01-06'}}
        self.assertEqual(effort_fields('jira', raw, self.CONFIG), {
            'original_estimate_hours': 16.0, 'time_spent_hours': 1.0,
            'planned_start_date': date(2026, 1, 5), 'planned_end_date': date(2026, 1, 6),
        })

    def test_start_date_needs_the_mapped_field(self):
        raw = {'fields': {'customfield_10015': '2026-01-05'}}
        self.assertIsNone(effort_fields('jira', raw, {})['planned_start_date'])

    def test_datetime_start_field_uses_its_ist_day(self):
        raw = {'fields': {'customfield_10015': '2026-01-05T20:00:00.000+0000'}}
        self.assertEqual(effort_fields('jira', raw, self.CONFIG)['planned_start_date'], date(2026, 1, 6))

    def test_payload_without_the_fields(self):
        # Issues synced before these fields were fetched.
        self.assertEqual(set(effort_fields('jira', {'fields': {'summary': 'x'}}, self.CONFIG).values()), {None})


class AdoEffortTests(SimpleTestCase):
    def test_estimate_hours_and_dates(self):
        raw = {'fields': {
            'Microsoft.VSTS.Scheduling.OriginalEstimate': 3.5,
            'Microsoft.VSTS.Scheduling.CompletedWork': 4,
            'Microsoft.VSTS.Scheduling.StartDate': '2026-01-04T18:30:00Z',
            'Microsoft.VSTS.Scheduling.TargetDate': '2026-01-05T20:00:00.123Z',
        }}
        self.assertEqual(effort_fields('azure_devops', raw), {
            'original_estimate_hours': 3.5, 'time_spent_hours': 4.0,
            'planned_start_date': date(2026, 1, 5), 'planned_end_date': date(2026, 1, 6),
        })

    def test_due_date_when_no_target_date(self):
        raw = {'fields': {'Microsoft.VSTS.Scheduling.DueDate': '2026-01-04T18:30:00Z'}}
        self.assertEqual(effort_fields('azure_boards', raw)['planned_end_date'], date(2026, 1, 5))

    def test_finish_date_is_the_planned_end(self):
        raw = {'fields': {'Microsoft.VSTS.Scheduling.StartDate': '2026-01-05T00:00:00Z',
                          'Microsoft.VSTS.Scheduling.FinishDate': '2026-01-07T00:00:00Z'}}
        self.assertEqual(effort_fields('azure_devops', raw)['planned_end_date'], date(2026, 1, 7))

    def test_unknown_source_type(self):
        self.assertEqual(set(effort_fields('github', {'fields': {}}).values()), {None})


class PlannedWorkingDaysTests(SimpleTestCase):
    def test_both_days_counted_weekend_skipped(self):
        # Thu 24 Dec -> Tue 29 Dec: Thu, Fri, Mon, Tue. Fri 25 Dec is a holiday but still counted.
        self.assertEqual(planned_working_days(date(2026, 12, 24), date(2026, 12, 29)), 4)

    def test_same_day_is_one(self):
        self.assertEqual(planned_working_days(date(2026, 1, 5), date(2026, 1, 5)), 1)

    def test_full_week(self):
        self.assertEqual(planned_working_days(date(2026, 1, 5), date(2026, 1, 9)), 5)

    def test_weekend_only_is_zero(self):
        self.assertEqual(planned_working_days(date(2027, 1, 2), date(2027, 1, 3)), 0)

    def test_missing_or_reversed_is_none(self):
        self.assertIsNone(planned_working_days(None, date(2026, 1, 5)))
        self.assertIsNone(planned_working_days(date(2026, 1, 5), None))
        self.assertIsNone(planned_working_days(date(2026, 1, 9), date(2026, 1, 5)))



class SplitStoryPointsTests(SimpleTestCase):
    def test_pdf_example_one_story_three_people(self):
        # 5 points, 3 / 5 / 1 days of effort = 24 / 40 / 8 planned hours.
        points, by_effort = split_story_points(5, [('be', 24), ('fe', 40), ('qa', 8)])
        self.assertTrue(by_effort)
        self.assertAlmostEqual(points['be'], 1.6667, places=4)
        self.assertAlmostEqual(points['fe'], 2.7778, places=4)
        self.assertAlmostEqual(points['qa'], 0.5556, places=4)
        self.assertAlmostEqual(sum(points.values()), 5)

    def test_allocation_example(self):
        # 10 points; 2 days at 20% / 2 days at 50% / 3 days at 100% = 3.2 / 8 / 24 hours.
        points, _ = split_story_points(10, [('praduman', 3.2), ('divya', 8), ('qa', 24)])
        self.assertAlmostEqual(points['praduman'], 0.909, places=3)
        self.assertAlmostEqual(points['divya'], 2.273, places=3)
        self.assertAlmostEqual(points['qa'], 6.818, places=3)

    def test_same_person_on_several_tasks_adds_up(self):
        points, _ = split_story_points(6, [('a', 2), ('a', 2), ('b', 2)])
        self.assertEqual(points, {'a': 4, 'b': 2})

    def test_missing_hours_split_equally_per_task(self):
        points, by_effort = split_story_points(9, [('a', 8), ('b', None), ('a', 16)])
        self.assertFalse(by_effort)
        self.assertEqual(points, {'a': 6, 'b': 3})

    def test_all_zero_hours_split_equally(self):
        points, by_effort = split_story_points(4, [('a', 0), ('b', 0)])
        self.assertFalse(by_effort)
        self.assertEqual(points, {'a': 2, 'b': 2})

    def test_nothing_to_split(self):
        self.assertEqual(split_story_points(5, []), ({}, False))
        self.assertEqual(split_story_points(0, [('a', 8)]), ({}, False))


class AllocationTests(SimpleTestCase):
    def test_sprint_across_two_months(self):
        # Thu 24 Dec 2026 -> Wed 6 Jan 2027: Dec 24, 25, 28-31 = 6; Jan 1, 4, 5, 6 = 4.
        days = working_days_by_month(date(2026, 12, 24), date(2027, 1, 6))
        self.assertEqual(days, {(2026, 12): 6, (2027, 1): 4})
        self.assertAlmostEqual(weighted_allocation(days, {(2026, 12): 20, (2027, 1): 40}), 28)

    def test_month_without_allocation(self):
        self.assertIsNone(weighted_allocation({(2026, 12): 6, (2027, 1): 4}, {(2026, 12): 20}))

    def test_no_working_days(self):
        self.assertIsNone(weighted_allocation({}, {}))


class SwitchTests(SimpleTestCase):
    def test_off_without_approved_statuses(self):
        source = SimpleNamespace(config_json={}, project=None)
        self.assertEqual(approved_statuses(source), [])
        self.assertIsNone(effort_velocity(None, source, None))

    def test_statuses_are_case_insensitive(self):
        source = SimpleNamespace(config_json={'velocity_approved_statuses': ['Dev Approved', ' Done ', '']})
        self.assertEqual(approved_statuses(source), ['dev approved', 'done', 'closed'])   # + Done / Closed


def at(month, day, year=2026):
    return timezone.make_aware(datetime(year, month, day, 12))


class EffortVelocityRollupTest(TenantTestCase):
    """populate_developer_metrics with velocity_approved_statuses: points split by planned task hours."""

    def setUp(self):
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()

    def _item(self, src, key, sprint, points, status, category, assignee, parent=None, item_type='issue', **extra):
        from data.models import WorkItem
        w = WorkItem.objects.create(external_id=key, source_config_id=src.id, sprint=sprint, item_type=item_type,
                                    title=key, status=status, status_category=category, story_points=points,
                                    assignee_email=assignee, parent=parent, created_at=at(1, 2), updated_at=at(1, 12),
                                    resolved_at=at(1, 12) if category == 'done' else None, **extra)
        if sprint:
            w.sprints.set([sprint])
        return w

    def _points(self, project, sprint_name):
        from data.models import DeveloperMetrics
        return {m.developer_email: m.story_points_completed
                for m in DeveloperMetrics.objects.filter(project=project, sprint_name=sprint_name)}

    def test_ado_split_by_original_estimate(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint

        project = Project.objects.create(tenant=self.tenant, name='CORA', key='CORA')
        src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='A',
                                                 base_url='https://a.test',
                                                 config_json={'velocity_approved_statuses': ['Dev Approved']})   # Done counts too
        sprint = Sprint.objects.create(external_id='s1', source_config_id=src.id, name='Sprint 1',
                                       start_date=at(1, 5), end_date=at(1, 16), status='completed')

        story = self._item(src, 'story', sprint, 5, 'Dev Approved', 'in_progress', 'lead@a.test')
        self._item(src, 'be', sprint, 3, 'Done', 'done', 'be@a.test', story, 'task', original_estimate_hours=24)
        self._item(src, 'fe', sprint, None, 'Done', 'done', 'fe@a.test', story, 'task', original_estimate_hours=40)
        self._item(src, 'qa', sprint, None, 'Done', 'done', 'qa@a.test', story, 'task', original_estimate_hours=8)
        self._item(src, 'bug', sprint, 2, 'Done', 'done', 'be@a.test', item_type='bug')          # bugs count
        review = self._item(src, 'review', sprint, 8, 'In Review', 'in_progress', 'lead@a.test')  # not approved
        self._item(src, 'review-task', sprint, None, 'Done', 'done', 'be@a.test', review, 'task',
                   original_estimate_hours=8)

        MetricService.populate_developer_metrics(sprint.id)

        points = self._points(project, 'Sprint 1')
        self.assertAlmostEqual(points['be@a.test'], 5 * 24 / 72 + 2, places=4)  # sub-task's own 3 SP ignored
        self.assertAlmostEqual(points['fe@a.test'], 5 * 40 / 72, places=4)
        self.assertAlmostEqual(points['qa@a.test'], 5 * 8 / 72, places=4)
        self.assertEqual(points.get('lead@a.test', 0), 0)

    def test_clickup_split_by_dates_and_allocation(self):
        from django.contrib.auth import get_user_model
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint
        from users.models import ResourceAllocation

        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C',
                                                 base_url='https://c.test',
                                                 config_json={'velocity_approved_statuses': ['completed']})
        sprint = Sprint.objects.create(external_id='clickup_sprint_1', source_config_id=src.id, name='Sprint 1',
                                       start_date=at(1, 5), end_date=at(1, 16), status='completed')
        User = get_user_model()
        for email, percent in (('praduman@c.test', 20), ('divya@c.test', 50), ('qa@c.test', 100)):
            user = User.objects.create_user(username=email, email=email, password='p', tenant=self.tenant)
            ResourceAllocation.objects.create(developer=user, project=project, month=1, year=2026,
                                              percentage_allocated=percent, status='PUBLISHED')

        story = self._item(src, 'story', sprint, 10, 'completed', 'done', 'lead@c.test', item_type='story')
        # ClickUp sub-tasks sit in no sprint. Mon 5 - Tue 6 Jan = 2 days; Wed 7 - Fri 9 Jan = 3 days.
        self._item(src, 'p', None, None, 'done', 'done', 'praduman@c.test', story, 'task',
                   planned_start_date=date(2026, 1, 5), planned_end_date=date(2026, 1, 6))
        self._item(src, 'd', None, None, 'done', 'done', 'divya@c.test', story, 'task',
                   planned_start_date=date(2026, 1, 5), planned_end_date=date(2026, 1, 6))
        self._item(src, 'q', None, None, 'done', 'done', 'qa@c.test', story, 'task',
                   planned_start_date=date(2026, 1, 7), planned_end_date=date(2026, 1, 9))

        MetricService.populate_developer_metrics(sprint.id)

        points = self._points(project, 'Sprint 1')  # 3.2 / 8 / 24 hours of 35.2
        self.assertAlmostEqual(points['praduman@c.test'], 10 * 3.2 / 35.2, places=4)
        self.assertAlmostEqual(points['divya@c.test'], 10 * 8 / 35.2, places=4)
        self.assertAlmostEqual(points['qa@c.test'], 10 * 24 / 35.2, places=4)


class AllProjectsVelocityTest(TenantTestCase):
    """
    All Projects (card and Relative Velocity): each allocated project's average over the developer's last 5
    finished sprints, added up over the projects; the team average on the same basis.
    """

    def setUp(self):
        from unittest.mock import patch
        for target in ('data.signals.get_channel_layer', 'data.signals.async_to_sync'):
            p = patch(target, side_effect=(lambda x: x) if target.endswith('async_to_sync') else None)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.today = timezone.localdate()
        self.users = {}
        self.sources = {}

    def project(self, key):
        from configuration.models import Project, SourceConfiguration
        project = Project.objects.create(tenant=self.tenant, name=key, key=key)
        self.sources[project.id] = SourceConfiguration.objects.create(project=project, source_type='azure_devops',
                                                                      name=key)
        return project

    def allocate(self, email, project, percent):
        from django.contrib.auth import get_user_model
        from users.models import ResourceAllocation
        if email not in self.users:
            self.users[email] = get_user_model().objects.create_user(username=email, email=email, password='p',
                                                                     tenant=self.tenant)
        ResourceAllocation.objects.create(developer=self.users[email], project=project, month=self.today.month,
                                          year=self.today.year, percentage_allocated=percent, status='PUBLISHED')

    def row(self, email, project, name, end, points):
        from data.models import DeveloperMetrics, Sprint
        source_id = self.sources[project.id].id
        if not Sprint.objects.filter(source_config_id=source_id, name=name).exists():
            start = timezone.make_aware(datetime.combine(end - timedelta(days=13), datetime.min.time()))
            Sprint.objects.create(external_id=f'{project.key}-{name}', name=name, source_config_id=source_id,
                                  start_date=start, end_date=start + timedelta(days=13, hours=12))
        DeveloperMetrics.objects.create(developer_source_id=email, developer_email=email, developer_name=email,
                                        project=project, sprint_name=name, sprint_end_date=end,
                                        story_points_completed=points)

    def get(self, view_cls, email):
        from rest_framework.test import APIRequestFactory, force_authenticate
        request = APIRequestFactory().get('/', {'project_id': 'all'})
        force_authenticate(request, user=self.users[email])
        return view_cls.as_view()(request, id=email).data

    def test_average_of_last_five_per_allocated_project_added_up(self):
        from data.views import DeveloperComparisonView, DeveloperMetricsView
        email = 'dev@x.test'
        a, b, c = self.project('A'), self.project('B'), self.project('C')
        self.allocate(email, a, 80)   # six finished sprints
        self.allocate(email, b, 20)   # joined last sprint
        self.allocate(email, c, 0)    # worked before, 0% now
        for n, points in enumerate([7, 6, 8, 5, 9, 6], start=1):   # S1 is the sixth-latest: left out
            self.row(email, a, f'S{n}', self.today - timedelta(days=14 * (7 - n)), points)
        self.row(email, b, 'S6', self.today - timedelta(days=14), 1.67)
        self.row(email, c, 'S6', self.today - timedelta(days=14), 4)
        self.row(email, a, 'Running', self.today + timedelta(days=3), 0)   # running sprint: not counted

        # A: (6 + 8 + 5 + 9 + 6) / 5 = 6.8; B: 1.67 over its one sprint; C: not allocated -> 8.47
        self.assertEqual(self.get(DeveloperMetricsView, email)[0]['story_points_completed'], 8.5)
        self.assertEqual(self.get(DeveloperComparisonView, email)['velocity']['you'], 8.47)

    def test_team_average_on_the_same_basis(self):
        from data.views import DeveloperComparisonView
        a, b, c = self.project('A'), self.project('B'), self.project('C')
        end = self.today - timedelta(days=3)
        for email, project, percent, points in (('alice@x.test', a, 100, 6.5), ('alice@x.test', b, 50, 3),
                                                ('bob@x.test', a, 50, 4), ('bob@x.test', b, 50, 1),
                                                ('bob@x.test', c, 0, 10)):
            self.allocate(email, project, percent)
            self.row(email, project, 'S1', end, points)

        velocity = self.get(DeveloperComparisonView, 'alice@x.test')['velocity']

        # You: 6.5 + 3. Team: A (6.5 + 4) / 2 + B (3 + 1) / 2; Bob's C is not one of Alice's projects. Decimals kept.
        self.assertEqual(velocity, {'you': 9.5, 'team_avg': 7.25})


# AI GENERATED CODE END
