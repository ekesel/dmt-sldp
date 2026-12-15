# AI GENERATED CODE START
from datetime import timedelta
from unittest.mock import patch

from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIRequestFactory, force_authenticate


class DeveloperVelocityViewsTest(TenantTestCase):
    """Metrics page velocity: picked sprint of another project, alias emails, Relative Velocity sprint."""

    def setUp(self):
        for target in ('data.signals.get_channel_layer', 'data.signals.async_to_sync'):
            p = patch(target, side_effect=(lambda x: x) if target.endswith('async_to_sync') else None)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        from configuration.models import Project, SourceConfiguration
        from data.models import DeveloperMetrics, Sprint, SprintMetrics, UserIdentityMapping
        from users.models import User

        self.alice = 'alice@example.com'      # canonical
        self.alias = 'alice.git@example.com'  # tracker identity of the same person
        self.user = User.objects.create_user(username='alice', email=self.alice, password='p')
        User.objects.create_user(username='bob', email='bob@example.com', password='p')
        UserIdentityMapping.objects.create(canonical_email=self.alice, canonical_name='Alice',
                                           source_identities=[{'email': self.alias}, {'email': self.alice}])

        self.project = Project.objects.create(tenant=self.tenant, name='P', key='P')
        other = Project.objects.create(tenant=self.tenant, name='Q', key='Q')
        src = SourceConfiguration.objects.create(project=self.project, source_type='azure_devops', name='P ADO')
        other_src = SourceConfiguration.objects.create(project=other, source_type='azure_devops', name='Q ADO')

        now = timezone.now()
        self.sprints = {}
        # S1, S2 finished; S3 is running (the project's latest SprintMetrics row).
        for name, end_days in [('S1', -30), ('S2', -10), ('S3', 5)]:
            end = now + timedelta(days=end_days)
            self.sprints[name] = Sprint.objects.create(external_id=name, name=name, source_config_id=src.id,
                                                       start_date=end - timedelta(days=14), end_date=end,
                                                       status='active' if end_days > 0 else 'completed')
            SprintMetrics.objects.create(project=self.project, sprint_name=name, sprint_end_date=end.date(),
                                         sprint_start_date=(end - timedelta(days=14)).date(),
                                         compliance_rate_percent=50)
        self.other_sprint = Sprint.objects.create(external_id='QX', name='QX', source_config_id=other_src.id,
                                                  start_date=now - timedelta(days=20), end_date=now - timedelta(days=6))

        def row(email, sprint, pts):
            DeveloperMetrics.objects.create(developer_source_id=email, developer_email=email, developer_name=email,
                                            project=self.project, sprint_name=sprint,
                                            sprint_end_date=self.sprints[sprint].end_date.date(),
                                            story_points_completed=pts)
        row(self.alice, 'S1', 5)
        row(self.alice, 'S2', 8)
        row('bob@example.com', 'S2', 4)
        row('bob@example.com', 'S3', 0)

    def call(self, view_cls, dev, **params):
        request = APIRequestFactory().get('/', {'project_id': self.project.id, **params})
        force_authenticate(request, user=self.user)
        return view_cls.as_view()(request, id=dev)

    def metrics(self, dev, **params):
        from data.views import DeveloperMetricsView
        return self.call(DeveloperMetricsView, dev, **params)

    def comparison(self, dev, **params):
        from data.views import DeveloperComparisonView
        return self.call(DeveloperComparisonView, dev, **params)

    # Bug 1: a sprint of another project crashed the metrics API with a 500. The UI only offers the
    # project's own sprints, so the API now rejects anything else with a 400 and shows no data.
    def test_sprint_not_of_this_project_is_rejected(self):
        for call in (self.metrics, self.comparison):
            for sprint_id in (self.other_sprint.id, 'abc', 999999):
                resp = call(self.alice, sprint_id=sprint_id)
                self.assertEqual(resp.status_code, 400, (call.__name__, sprint_id))
                self.assertEqual(resp.data, {'error': 'Sprint does not belong to this project'})

    def test_no_sprint_param_is_not_an_error(self):
        for call in (self.metrics, self.comparison):
            for sprint_id in ('', 'null', 'undefined'):
                self.assertEqual(call(self.alice, sprint_id=sprint_id).status_code, 200, (call.__name__, sprint_id))

    # Bug 2: an alias email in the URL showed 0 for a picked sprint and for "you".
    def test_alias_email_finds_picked_sprint_outside_top_rows(self):
        resp = self.metrics(self.alias, sprint_id=self.sprints['S1'].id, limit=1)
        selected = [r for r in resp.data if r.get('is_selected')]
        self.assertEqual([(r['sprint_name'], r['story_points_completed']) for r in selected], [('S1', 5)])

    def test_alias_email_in_comparison(self):
        resp = self.comparison(self.alias, sprint_id=self.sprints['S2'].id)
        self.assertEqual(resp.data['velocity']['you'], 8)

    # Bug 3: Relative Velocity took the running sprint (0 / 0), not the sprint the card shows.
    def test_comparison_uses_the_card_sprint_not_the_running_one(self):
        card = self.metrics(self.alice).data[0]
        resp = self.comparison(self.alice)
        self.assertEqual(resp.data['sprint_name'], card['sprint_name'])
        self.assertEqual(resp.data['sprint_name'], 'S2')
        self.assertEqual(resp.data['velocity'], {'you': 8, 'team_avg': 6})

    def test_comparison_for_developer_without_rows_uses_latest_completed_sprint(self):
        resp = self.comparison('nobody@example.com')
        self.assertEqual(resp.data['sprint_name'], 'S2')
        self.assertEqual(resp.data['velocity']['you'], 0)

    def test_picked_sprint_still_wins(self):
        resp = self.comparison(self.alice, sprint_id=self.sprints['S3'].id)
        self.assertEqual(resp.data['sprint_name'], 'S3')
        self.assertEqual(resp.data['velocity'], {'you': 0, 'team_avg': 0})
# AI GENERATED CODE END
