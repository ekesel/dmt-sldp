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

    # sprint_ids: "all" = the last 5 completed sprints (as on the dashboard), "1,2" = these
    def test_all_sprints(self):
        from data.models import DeveloperMetrics, SprintMetrics
        DeveloperMetrics.objects.create(developer_source_id=self.alice, developer_email=self.alice, developer_name='A',
                                        project=self.project, sprint_name='S3', story_points_completed=100,
                                        sprint_end_date=self.sprints['S3'].end_date.date())  # running: left out
        DeveloperMetrics.objects.filter(developer_email=self.alice, sprint_name='S2').update(
            dmt_compliance_rate=80, commits_count=3, avg_review_time_hours=4)
        DeveloperMetrics.objects.filter(developer_email=self.alice, sprint_name='S1').update(commits_count=2)
        SprintMetrics.objects.filter(sprint_name='S1').update(total_items=30, compliant_items=3)
        SprintMetrics.objects.filter(sprint_name='S2').update(total_items=10, compliant_items=5)
        for dev in (self.alice, self.alias):
            card, *rows = self.metrics(dev, sprint_ids='all').data
            self.assertEqual([r['sprint_name'] for r in rows], ['S2', 'S1'])
            self.assertEqual({k: card[k] for k in ('sprint_name', 'story_points_completed', 'commits_count', 'dmt_compliance_rate',
                                                   'avg_review_time_hours', 'is_selected')},
                             {'sprint_name': 'All Sprints', 'story_points_completed': 6.5, 'commits_count': 5,
                              'dmt_compliance_rate': 80, 'avg_review_time_hours': 4, 'is_selected': True})
        data = self.comparison(self.alice, sprint_ids='all').data
        self.assertEqual(data['velocity'], {'you': 6.5, 'team_avg': 5.5})  # S1: 5, S2: (8 + 4) / 2
        self.assertEqual(data['compliance'], {'you': 80, 'team_avg': 20})  # 8 of 40 items
        self.assertEqual(len(self.metrics(self.alice, sprint_ids='all', limit=1).data), 2)

    def test_several_picked_sprints(self):
        ids = lambda *names: ','.join(str(self.sprints[n].id) for n in names)
        card, *rows = self.metrics(self.alice, sprint_ids=ids('S1', 'S2')).data
        self.assertEqual((card['sprint_name'], card['story_points_completed'], len(rows)), ('2 Sprints Selected', 6.5, 2))
        card, *rows = self.metrics(self.alice, sprint_ids=ids('S1')).data
        self.assertEqual((card['sprint_name'], card['story_points_completed'], len(rows)), ('S1', 5, 1))
        card, *rows = self.metrics(self.alice, sprint_ids=ids('S3')).data  # not in that sprint: N/A, not 0
        self.assertEqual((card['story_points_completed'], card['items_completed'], card['dmt_compliance_rate'], rows), (None, None, None, []))
        self.assertEqual(self.comparison(self.alice, sprint_ids=ids('S3')).data['velocity']['you'], None)
        self.assertEqual(self.comparison('bob@example.com', sprint_ids=ids('S2', 'S3')).data['velocity'],
                         {'you': 2, 'team_avg': 3})

    def test_bad_or_empty_sprint_ids(self):
        for call in (self.metrics, self.comparison, self.trends):
            for bad in (self.other_sprint.id, 'abc', '²', f"{self.sprints['S1'].id},999999"):
                self.assertEqual(call(self.alice, sprint_ids=bad).status_code, 400, (call.__name__, bad))
            self.assertEqual(call(self.alice, sprint_ids='all', project_id='abc').status_code, 400)
            for dev in (self.alice, 'nobody@example.com'):
                self.assertEqual(call(dev, sprint_ids='all').status_code, 200, (call.__name__, dev))
            self.assertEqual(call(self.alice, sprint_ids='all', project_id='all').status_code, 200)

    def trends(self, dev, **params):
        from data.views import DeveloperTrendsView
        return self.call(DeveloperTrendsView, dev, **params)

    def test_trends_follow_the_pick(self):
        names = lambda **q: [list(p['sprints'].values())[0] for p in self.trends('bob@example.com', **q).data['points']]
        self.assertEqual(names(), ['S1', 'S2'])  # S3 is running
        self.assertEqual(names(sprint_ids='all'), ['S1', 'S2'])
        self.assertEqual(names(sprint_ids=self.sprints['S3'].id), ['S3'])

    def test_all_projects_is_the_last_completed_sprints_of_each_project(self):
        from data.models import DeveloperMetrics, SprintMetrics
        other, other_id = self.other_sprint, other_project_id(self.other_sprint)

        def row(dev, project_id, sprint, points, **kw):
            DeveloperMetrics.objects.create(developer_source_id=dev, developer_email=dev, developer_name=dev, project_id=project_id,
                                            sprint_name=sprint.name, sprint_end_date=sprint.end_date.date(),
                                            story_points_completed=points, **kw)
        row(self.alice, self.project.id, self.sprints['S3'], 100, commits_count=50)  # running: left out
        row(self.alice, other_id, other, 20, commits_count=2, dmt_compliance_rate=40)
        row('bob@example.com', other_id, other, 10)
        SprintMetrics.objects.filter(sprint_name='S1').update(total_items=30, compliant_items=3)
        SprintMetrics.objects.create(project_id=other_id, sprint_name='QX', sprint_end_date=other.end_date.date(),
                                     sprint_start_date=other.start_date.date(), total_items=10, compliant_items=7)

        card, *rows = self.metrics(self.alice, project_id='all').data
        self.assertEqual([(r['project_name'], r['sprint_name']) for r in rows], [('Q', 'QX'), ('P', 'S2'), ('P', 'S1')])
        # P: (5 + 8) / 2 = 6.5, Q: 20 -> projects added up (effort velocity, Dec 2026), not 33 / 3
        self.assertEqual((card['story_points_completed'], card['commits_count'], card['dmt_compliance_rate']), (26.5, 2, 40))
        self.assertEqual((card['project_names'], card['is_summary']), (['P', 'Q'], True))
        self.assertIn('workload', card)
        data = self.comparison(self.alice, project_id='all').data
        self.assertEqual(data['velocity'], {'you': 26.5, 'team_avg': 20.5})  # P: (5 + 6) / 2 + Q: 15
        self.assertEqual(data['compliance'], {'you': 40, 'team_avg': 25})      # 10 of 40 items
        rows = self.metrics(self.alice, project_id='all', limit=1).data[1:]
        self.assertEqual([r['sprint_name'] for r in rows], ['QX', 'S2'])


def other_project_id(sprint):
    from configuration.models import SourceConfiguration
    return SourceConfiguration.objects.get(id=sprint.source_config_id).project_id
# AI GENERATED CODE END
