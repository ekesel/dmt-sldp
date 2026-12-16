from datetime import datetime

from django.db.models.signals import post_save
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


def at(day):
    return timezone.make_aware(datetime(2026, 9, day, 12))


class SourceMetricRulesTest(TenantTestCase):
    """VEDA PM board: velocity and cycle time over Issues in Done / Dev Approved, cycle time from creation."""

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
        self.assertEqual(m.velocity, 13)
        self.assertEqual(m.items_completed, 2)
        self.assertEqual(m.avg_cycle_time_days, 2.5)

    def test_default_rules_unchanged(self):
        from data.analytics.metrics import MetricService
        from data.models import SprintMetrics

        project, sprint = self._sprint({})
        MetricService.populate_sprint_metrics(sprint.id)

        m = SprintMetrics.objects.get(sprint_name='Sprint 3', project=project)
        self.assertEqual(m.velocity, 21)  # issues + tasks in ADO's done category
        self.assertEqual(m.avg_cycle_time_days, 0)  # no started_at -> skipped
