from datetime import datetime, timedelta

from django.db.models.signals import post_save
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


def at(day):
    return timezone.make_aware(datetime(2026, 9, day, 12))


class EmptySprintRollupTest(TenantTestCase):
    """A project's own sprint with no items still gets a 0-velocity row, so it shows in Velocity History."""

    def setUp(self):
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()

    def test_empty_own_sprint_gets_zero_row_other_project_skipped(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics

        tatva = Project.objects.create(tenant=self.tenant, name='Tatva', key='TAT')
        other = Project.objects.create(tenant=self.tenant, name='Other', key='OTH')
        src = SourceConfiguration.objects.create(project=tatva, source_type='azure_devops', name='A', base_url='https://a.test',
                                                 config_json={'active_folder_id': 'x', 'active_folder_name': 'TATVA / TATVA Team'})
        SourceConfiguration.objects.create(project=other, source_type='azure_devops', name='B', base_url='https://b.test')
        sprint = Sprint.objects.create(external_id='s30', source_config_id=src.id, name='Sprint 30',
                                       start_date=at(1), end_date=at(14), status='completed')

        MetricService.populate_sprint_metrics(sprint.id)

        self.assertEqual(SprintMetrics.objects.get(sprint_name='Sprint 30', project=tatva).velocity, 0)
        self.assertFalse(SprintMetrics.objects.filter(sprint_name='Sprint 30', project=other).exists())

    def test_empty_closed_jira_sprint_gets_zero_row(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics

        project = Project.objects.create(tenant=self.tenant, name='SM', key='SM')
        src = SourceConfiguration.objects.create(project=project, source_type='jira', name='J', base_url='https://j.test')
        sprint = Sprint.objects.create(external_id='jira_sprint_7', source_config_id=src.id, name='SM Sprint 7',
                                       start_date=at(1), end_date=at(14), status='closed')

        MetricService.populate_sprint_metrics(sprint.id)

        self.assertEqual(SprintMetrics.objects.get(sprint_name='SM Sprint 7', project=project).velocity, 0)

    def test_folder_filtered_clickup_empty_sprint_still_skipped(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics

        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C', base_url='https://c.test',
                                                 config_json={'active_folder_id': 'f1'})
        sprint = Sprint.objects.create(external_id='s9', source_config_id=src.id, name='Other Folder Sprint',
                                       start_date=at(1), end_date=at(14), status='completed')

        MetricService.populate_sprint_metrics(sprint.id)

        self.assertFalse(SprintMetrics.objects.filter(sprint_name='Other Folder Sprint', project=project).exists())

    def test_other_teams_empty_iteration_gets_no_row(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics

        project = Project.objects.create(tenant=self.tenant, name='Tatva', key='TAT')
        src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='A', base_url='https://a.test',
                                                 config_json={'active_folder_id': 'x', 'active_folder_name': 'TATVA / TATVA Team'})
        sprint = Sprint.objects.create(external_id='o1', source_config_id=src.id, name='Other Team Sprint',
                                       start_date=at(1), end_date=at(14), status='other_team')

        MetricService.populate_sprint_metrics(sprint.id)

        self.assertFalse(SprintMetrics.objects.filter(sprint_name='Other Team Sprint', project=project).exists())

    # AI GENERATED CODE START
    def test_clickup_folder_scope_does_not_drop_bugs(self):
        """OCS bugs sit in a QA list outside the scoped folder; they must still count for the sprint."""
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import Sprint, SprintMetrics, WorkItem

        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C', base_url='https://c.test',
                                                 config_json={'active_folder_id': 'f1'})
        sprint = Sprint.objects.create(external_id='s43', source_config_id=src.id, name='Sprint 43',
                                       start_date=at(1), end_date=at(14), status='active')
        WorkItem.objects.create(source_config_id=src.id, external_id='b1', title='b1', item_type='bug', status='open',
                                status_category='todo', sprint=sprint, created_at=at(2), updated_at=at(3),
                                raw_source_data={'folder': {'id': 'qa'}, 'list': {'id': 'reported-bugs'}})

        MetricService.populate_sprint_metrics(sprint.id)

        self.assertEqual(SprintMetrics.objects.get(sprint_name='Sprint 43', project=project).defects_found_post_release, 1)
    # AI GENERATED CODE END


# AI GENERATED CODE START
class CoAssignedBugsTest(TenantTestCase):
    """A ClickUp bug counts for every assignee on it, not only the first one stored as assignee_email."""

    def setUp(self):
        from data.models import WorkItem
        from data.signals import work_item_telemetry_signal

        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        super().setUp()

    def test_shared_bug_counts_for_second_assignee(self):
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import DeveloperMetrics, Sprint, WorkItem

        project = Project.objects.create(tenant=self.tenant, name='OCS', key='OCS')
        src = SourceConfiguration.objects.create(project=project, source_type='clickup', name='C', base_url='https://c.test')
        sprint = Sprint.objects.create(external_id='s41', source_config_id=src.id, name='Sprint 41',
                                       start_date=at(1), end_date=at(14), status='completed')

        def bug(ext, assignees, status='done'):
            WorkItem.objects.create(
                external_id=ext, source_config_id=src.id, sprint=sprint, title=ext, item_type='bug',
                status=status, status_category=status, assignee_email=assignees[0], resolved_at=at(5),
                raw_source_data={'assignees': [{'email': e} for e in assignees]}, created_at=at(2), updated_at=at(5),
            )

        bug('b1', ['anushka@x.test', 'niharika@x.test', 'qa@x.test'])
        bug('b2', ['niharika@x.test'])
        # AI GENERATED CODE START
        bug('b3', ['niharika@x.test'], status='in_progress')  # open bug: not counted, like the dashboard KPI
        WorkItem.objects.create(  # done before the sprint started: ClickUp's report leaves it out, so does the KPI
            external_id='b4', source_config_id=src.id, sprint=sprint, title='b4', item_type='bug', status='done',
            status_category='done', assignee_email='niharika@x.test', resolved_at=at(1) - timedelta(days=3), created_at=at(1) - timedelta(days=5), updated_at=at(1) - timedelta(days=3),
        )
        # AI GENERATED CODE END
        MetricService.populate_developer_metrics(sprint.id)

        defects = dict(DeveloperMetrics.objects.filter(sprint_name='Sprint 41').values_list('developer_email', 'defects_attributed'))
        self.assertEqual(defects['niharika@x.test'], 2)
        self.assertEqual(defects['anushka@x.test'], 1)
        self.assertNotIn('qa@x.test', defects)  # only a co-assignee here: no all-zero row
# AI GENERATED CODE END

    # AI GENERATED CODE START
    def test_developer_custom_ai_usage_counts_bugs(self):
        """Custom AI % on the Metrics page averages bugs and sub-tasks under a bug too; epics stay out."""
        from configuration.models import Project, SourceConfiguration
        from data.analytics.metrics import MetricService
        from data.models import DeveloperMetrics, Sprint, WorkItem

        project = Project.objects.create(tenant=self.tenant, name='Lic', key='LIC')
        src = SourceConfiguration.objects.create(project=project, source_type='azure_devops', name='A', base_url='https://a.test')
        sprint = Sprint.objects.create(external_id='s4', source_config_id=src.id, name='Sprint 4',
                                       start_date=at(1), end_date=at(14), status='completed')
        made = {}
        for ext, item_type, ai, parent in (('t1', 'task', 50, None), ('b1', 'bug', 100, None), ('bs1', 'task', 75, 'b1'),
                                           ('e1', 'epic', 0, None)):
            made[ext] = WorkItem.objects.create(source_config_id=src.id, external_id=ext, title=ext, item_type=item_type,
                                                status='Done', status_category='done', sprint=sprint, parent=made.get(parent),
                                                assignee_email='dev@samta.ai', ai_usage_percent=ai,
                                                created_at=at(2), updated_at=at(3), resolved_at=at(3))

        MetricService.populate_developer_metrics(sprint.id)

        self.assertEqual(DeveloperMetrics.objects.get(developer_email='dev@samta.ai', project=project).ai_usage_percent, 75)
    # AI GENERATED CODE END
