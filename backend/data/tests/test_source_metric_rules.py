from datetime import datetime

from django.db.models.signals import post_save
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


def at(day):
    return timezone.make_aware(datetime(2026, 9, day, 12))


class SourceMetricRulesTest(TenantTestCase):
    """VEDA PM board: velocity and cycle time over Issues in Done, cycle time from creation; Dev Approved is not done."""

    def setUp(self):
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()

    def _sprint(self, config_json):
        from configuration.models import Project, SourceConfiguration
        from data.models import Sprint, WorkItem

        project = Project.objects.create(tenant=self.tenant, name='VEDA', key='VEDA')
        src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='V',
                                                 base_url='https://v.test', config_json=config_json)
        sprint = Sprint.objects.create(external_id='s3', source_config_id=src.id, name='Sprint 3',
                                       start_date=at(1), end_date=at(14), status='completed')

        def item(ext, item_type, status, category, points, created, closed):
            fields = {'Microsoft.VSTS.Common.ClosedDate': closed.isoformat()} if closed else \
                {'Microsoft.VSTS.Common.StateChangeDate': at(10).isoformat()}
            WorkItem.objects.create(source_config_id=src.id, external_id=ext, title=ext, item_type=item_type,
                                    status=status, status_category=category, story_points=points, sprint=sprint,
                                    created_at=created, updated_at=at(14), resolved_at=closed, started_at=None,
                                    raw_source_data={'fields': fields})

        item('1', 'issue', 'Done', 'done', 5, at(1), at(3))                  # Tue -> Thu: 2 working days
        item('2', 'issue', 'Dev Approved', 'in_progress', 8, at(7), None)    # Mon -> Thu (state change): 3
        item('3', 'issue', 'Completed', 'done', 13, at(1), at(2))            # not counted by the PM
        item('4', 'task', 'Done', 'done', 3, at(1), at(2))                   # tasks not counted
        return project, sprint

    def test_veda_rules(self):
        from data.analytics.metrics import MetricService
        from data.models import SprintMetrics

        project, sprint = self._sprint({'metric_done_statuses': ['done', 'Dev Approved'],
                                        'metric_item_types': ['Issue'], 'cycle_time_start': 'created'})
        MetricService.populate_sprint_metrics(sprint.id)

        m = SprintMetrics.objects.get(sprint_name='Sprint 3', project=project)
        # AI GENERATED CODE START
        self.assertEqual(m.velocity, 5)
        self.assertEqual(m.items_completed, 1)
        self.assertEqual(m.avg_cycle_time_days, 2)

    def test_developer_velocity_uses_the_dashboard_rule(self):
        from data.analytics.metrics import MetricService
        from data.models import DeveloperMetrics, SprintMetrics, WorkItem

        for name, rules, points in (('own rule', {'metric_done_statuses': ['Done', 'dev approved '], 'metric_item_types': ['Issue']}, 5),
                                    ('default', {}, 21), ('only Dev Approved listed', {'metric_done_statuses': ['Dev Approved']}, 21)):
            with self.subTest(name):
                project, sprint = self._sprint(rules)
                WorkItem.objects.filter(sprint=sprint).update(assignee_email='dev@x.test')
                MetricService.populate_sprint_metrics(sprint.id)
                MetricService.populate_developer_metrics(sprint.id)
                self.assertEqual(SprintMetrics.objects.get(project=project).velocity, points)
                self.assertEqual(DeveloperMetrics.objects.get(project=project).story_points_completed, points)
                WorkItem.objects.all().delete()
                sprint.delete()
                project.delete()

    def test_developers_get_only_their_share_of_main_items(self):
        from configuration.models import SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import DeveloperMetrics, SprintMetrics, WorkItem

        for source_type, under_epic in (('azure_devops', 8), ('clickup', 0)):  # ClickUp: under an epic = sub-task
            with self.subTest(source_type):
                project, sprint = self._sprint({})
                SourceConfiguration.objects.filter(project=project).update(source_type=source_type)
                WorkItem.objects.all().delete()

                def item(ext, points, email=None, parent=None, item_type='issue', shares=(), compliant=False):
                    return WorkItem.objects.create(
                        source_config_id=sprint.source_config_id, external_id=ext, title=ext, item_type=item_type,
                        status='Done', status_category='done', story_points=points, sprint=sprint, parent=parent,
                        assignee_email=email, created_at=at(1), updated_at=at(5), resolved_at=at(5), dmt_compliant=compliant,
                        assignee_contributions=[{'email': e, 'story_points': p} for e, p in shares])

                main = item('m', 10, 'lead@x.test', shares=[('a@x.test', 6), ('b@x.test', 4)])
                item('m1', 6, 'a@x.test', main, 'task', compliant=True)   # sub-tasks: already in the shares
                item('m2', 4, 'b@x.test', main, 'task', compliant=True)
                item('n', 5, 'lead@x.test', shares=[('a@x.test', 0)])     # no points on the shares: the assignee's
                item('o', None, 'lead@x.test', shares=[('a@x.test', 13), ('b@x.test', 13)])  # not estimated: 0 on both pages
                item('p', 4, 'lead@x.test', shares=[('a@x.test', 6), ('b@x.test', 2)])       # shares of 8 on a 4-point item
                item('e1', 8, 'b@x.test', item('e', 50, 'b@x.test', item_type='epic'))
                MetricService.populate_sprint_metrics(sprint.id)
                MetricService.populate_developer_metrics(sprint.id)

                got = dict(DeveloperMetrics.objects.filter(project=project).values_list('developer_email', 'story_points_completed'))
                self.assertEqual(got, {'lead@x.test': 5, 'a@x.test': 6 + 3, 'b@x.test': 4 + 1 + under_epic})
                self.assertEqual(SprintMetrics.objects.get(project=project).velocity, sum(got.values()))
                self.assertEqual(DeveloperMetrics.objects.get(project=project, developer_email='a@x.test').dmt_compliance_rate, 0)
                WorkItem.objects.all().delete()
                sprint.delete()
                project.delete()

    def test_rows_of_a_removed_source_leave_the_dashboard(self):
        from datetime import date

        from configuration.models import Project
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics

        project, sprint = self._sprint({})
        other = Project.objects.create(tenant=self.tenant, name='Other', key='O')

        def row(project, name='Sprint 3', end=date(2026, 9, 14)):
            return SprintMetrics.objects.create(sprint_name=name, sprint_start_date=end, sprint_end_date=end, project=project, velocity=99)
        row(other)
        kept = row(other, 'Unrelated')
        undated = Sprint.objects.create(external_id='b', source_config_id=sprint.source_config_id, name='Backlog', status='active')
        row(project, 'Backlog', date(2020, 1, 1))
        for s in (sprint, undated):
            MetricService.populate_sprint_metrics(s.id)
        self.assertEqual(list(SprintMetrics.objects.filter(project=other)), [kept])
        self.assertEqual(SprintMetrics.objects.get(project=project, sprint_name='Sprint 3').velocity, 21)
        self.assertEqual(SprintMetrics.objects.get(project=project, sprint_name='Backlog').sprint_end_date,
                         date(timezone.now().year, 1, 1))

    def test_ado_dev_approved_is_never_done(self):
        from etl.connectors.ado import AzureDevOpsConnector

        connector = AzureDevOpsConnector.__new__(AzureDevOpsConnector)
        for category in ('Resolved', 'Completed', 'InProgress', None):
            connector._state_categories = lambda *a: {'dev approved': category, 'done': 'Completed'}
            self.assertEqual(connector._status_category('P', 'Issue', 'Dev Approved'), 'in_progress')
            self.assertEqual(connector._status_category('P', 'Issue', 'Done'), 'done')
        # AI GENERATED CODE END

    def test_default_rules_unchanged(self):
        from data.analytics.metrics import MetricService
        from data.models import SprintMetrics

        project, sprint = self._sprint({})
        MetricService.populate_sprint_metrics(sprint.id)

        m = SprintMetrics.objects.get(sprint_name='Sprint 3', project=project)
        self.assertEqual(m.velocity, 21)  # issues + tasks in ADO's done category
        self.assertEqual(m.avg_cycle_time_days, 0)  # no started_at -> skipped
