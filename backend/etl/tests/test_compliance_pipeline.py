from django.db.models.signals import post_save
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


class CompliancePipelineTest(TenantTestCase):
    """Each connector's real post-sync chain (link → attribution/recompute → infer → notify): the story under
    an epic alerts its assignee + sub-task contributor once, the sub-task never alerts, a re-sync adds nothing."""

    def setUp(self):
        from data.models import AIInsight, WorkItem
        from data.signals import ai_insight_telemetry_signal, work_item_telemetry_signal
        post_save.disconnect(work_item_telemetry_signal, sender=WorkItem)
        post_save.disconnect(ai_insight_telemetry_signal, sender=AIInsight)
        super().setUp()

    def run_pipeline(self, connector_cls, source_type, story_type, sub_type):
        from configuration.models import Project, SourceConfiguration
        from data.models import Sprint, WorkItem
        from notifications.models import Notification
        from users.models import User

        dev = User.objects.create_user(username=f'dev-{source_type}', email=f'dev.{source_type}@example.com',
                                       password='p', tenant=self.tenant)
        sub_dev = User.objects.create_user(username=f'sub-{source_type}', email=f'sub.{source_type}@example.com',
                                           password='p', tenant=self.tenant)
        project = Project.objects.create(tenant=self.tenant, name=source_type, key=source_type.upper())
        src = SourceConfiguration.objects.create(project=project, source_type=source_type, name=source_type,
                                                 base_url='https://src.example.com')
        sprint = Sprint.objects.create(external_id='S', source_config_id=src.id, name='S', end_date=timezone.now())
        now = timezone.now()
        common = dict(source_config_id=src.id, sprint=sprint, status='done', status_category='done',
                      created_at=now, updated_at=now)
        epic = WorkItem.objects.create(external_id='E', title='epic', item_type='epic', dmt_compliant=True, **common)
        story = WorkItem.objects.create(
            external_id='ST', title='story', item_type=story_type, parent=epic, assignee_email=dev.email,
            resolved_assignee=dev, ac_quality='complete', unit_testing_status='done', reviewer_dmt_signoff=True,
            dmt_compliant=True, **common)  # missing PR link → flagged by recompute
        WorkItem.objects.create(external_id='SUB', title='sub', item_type=sub_type, parent=story,
                                assignee_email=sub_dev.email, resolved_assignee=sub_dev,
                                dmt_compliant=False, compliance_failures=['missing_ac_quality'], **common)

        connector = connector_cls({'api_key': 'x', 'base_url': 'https://src.example.com'})
        for _ in range(2):  # second run = a re-sync with nothing changed
            connector._post_sync_linking(src.id)
            connector._post_sync_attribution(src.id)
            connector._infer_unassigned_assignees(src.id)
            connector._notify_compliance(src.id)

        story.refresh_from_db()
        self.assertEqual(story.compliance_failures, ['missing_pr_link'])
        alerts = Notification.objects.filter(tenant=self.tenant, data__work_item_id=story.id)
        self.assertEqual(sorted(alerts.values_list('user__username', flat=True)), sorted([dev.username, sub_dev.username]))
        self.assertIn('(critical): Missing PR Link', alerts.first().message)
        self.assertFalse(Notification.objects.filter(data__work_item_id=WorkItem.objects.get(external_id='SUB', source_config_id=src.id).id).exists())

    def test_jira(self):
        from etl.connectors.jira import JiraConnector
        self.run_pipeline(JiraConnector, 'jira', 'story', 'sub-task')

    def test_clickup(self):
        from etl.connectors.clickup import ClickupConnector
        self.run_pipeline(ClickupConnector, 'clickup', 'story', 'task')

    def test_azure_devops(self):
        from etl.connectors.ado import AzureDevOpsConnector
        self.run_pipeline(AzureDevOpsConnector, 'azure_devops', 'user story', 'task')
