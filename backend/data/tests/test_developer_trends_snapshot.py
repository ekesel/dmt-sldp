# AI GENERATED CODE START
from datetime import datetime, timedelta, timezone as tz
from unittest.mock import patch

from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

DEV = 'dev@x.test'


def utc(day, hour=0, month=9):
    return datetime(2026, month, day, hour, tzinfo=tz.utc)


class DeveloperTrendsSnapshotTest(TenantTestCase):
    """Numbers behind Performance Trends and Sprint Snapshot on the developer page."""

    def setUp(self):
        for target in ('data.signals.get_channel_layer', 'data.signals.async_to_sync'):
            p = patch(target, side_effect=(lambda x: x) if target.endswith('async_to_sync') else None)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        from configuration.models import Project
        from users.models import User
        self.user = User.objects.create_user(username='dev', email=DEV, password='p')
        self.project = Project.objects.create(tenant=self.tenant, name='P', key='P')
        self.src = self.source('azure_devops')

    def source(self, source_type):
        from configuration.models import SourceConfiguration
        return SourceConfiguration.objects.create(project=self.project, source_type=source_type, name=source_type,
                                                  base_url=f'https://{source_type}.test')

    def sprint(self, name, start, end, src=None, **kw):
        from data.models import Sprint
        src = src or self.src
        return Sprint.objects.create(external_id=f'{name}-{src.id}', name=name, source_config_id=src.id,
                                     start_date=start, end_date=end, **kw)

    def item(self, ext, sprint, item_type='story', category='done', points=5, email=DEV, **kw):
        from data.models import WorkItem
        return WorkItem.objects.create(
            external_id=ext, source_config_id=sprint.source_config_id, sprint=sprint, title=ext, item_type=item_type,
            status=category, status_category=category, assignee_email=email, story_points=points,
            created_at=sprint.start_date, updated_at=sprint.start_date, **kw)

    def pr(self, ext, created, merged):
        from data.models import PullRequest
        return PullRequest.objects.create(
            external_id=ext, source_config_id=self.src.id, title=ext, author_email=DEV, status='completed',
            repository_name='r', source_branch='a', target_branch='b', created_at=created, updated_at=merged, merged_at=merged)

    def commit(self, ext, when, email=DEV):
        from data.models import Commit
        Commit.objects.create(external_id=ext, source_config_id=self.src.id, repository_name='r', author_email=email,
                              committed_at=when)

    def rollup(self, *sprints):
        from data.analytics.metrics import MetricService
        for sprint in sprints:
            MetricService.populate_developer_metrics(sprint.id)

    def rows(self, name):
        from data.models import DeveloperMetrics
        return list(DeveloperMetrics.objects.filter(sprint_name=name, developer_email__iexact=DEV).order_by('sprint_end_date'))

    def api(self, view='DeveloperMetricsView', **params):
        from data import views
        request = APIRequestFactory().get('/', params)
        force_authenticate(request, user=self.user)
        return getattr(views, view).as_view()(request, id=DEV).data

    def test_planned_sprint_is_not_the_current_one(self):
        now = timezone.now()
        current = self.sprint('Current', now - timedelta(days=5), now + timedelta(days=5), status='active')
        planned = self.sprint('Next', now + timedelta(days=6), now + timedelta(days=16), status='planned')
        self.item('a', current, resolved_at=now)
        self.item('b', planned, category='todo')
        self.rollup(current, planned)

        self.assertEqual([r['sprint_name'] for r in self.api(project_id=self.project.id)], ['Current'])
        self.assertEqual(self.api('DeveloperComparisonView', project_id=self.project.id)['velocity'], {'you': 5, 'team_avg': 5})
        # All Projects: completed sprints only, so there is nothing yet.
        self.assertEqual([(r['sprint_name'], r['items_completed']) for r in self.api()], [('All Projects (Current)', None)])
        self.assertEqual(self.api('DeveloperComparisonView'), {})
        # Picking the planned sprint still shows it.
        picked = [r['sprint_name'] for r in self.api(project_id=self.project.id, sprint_id=planned.id) if r.get('is_selected')]
        self.assertEqual(picked, ['Next'])

    def test_same_sprint_name_in_two_sources(self):
        jira = self.source('jira')
        ado_sprint, jira_sprint = self.sprint('S', utc(1), utc(14)), self.sprint('S', utc(1), utc(14), jira)
        self.item('a', ado_sprint, points=5)
        self.item('b', jira_sprint, points=3)
        for order in ((ado_sprint, jira_sprint), (jira_sprint, ado_sprint)):
            self.rollup(*order)
            self.assertEqual([(r.story_points_completed, r.items_completed) for r in self.rows('S')], [(8, 2)])

    def test_same_sprint_name_with_other_end_date_keeps_both(self):
        jira = self.source('jira')
        early, late = self.sprint('S', utc(1), utc(14)), self.sprint('S', utc(5), utc(20), jira)
        self.item('a', early, points=5)
        self.item('b', late, points=3)
        self.rollup(early, late)
        self.assertEqual([r.story_points_completed for r in self.rows('S')], [5, 3])
        selected = [r['story_points_completed'] for r in self.api(project_id=self.project.id, sprint_id=early.id)
                    if r.get('is_selected')]
        self.assertEqual(selected, [5])

    def test_sprint_of_a_deleted_source_does_not_wipe_other_projects(self):
        gone = self.source('jira')
        sprint, orphan = self.sprint('Sprint 1', utc(1), utc(14)), self.sprint('Sprint 1', utc(1), utc(14), gone)
        self.item('a', sprint, points=5)
        self.item('b', orphan, points=3)
        gone.delete()
        self.rollup(sprint, orphan)
        self.assertEqual([r.story_points_completed for r in self.rows('Sprint 1')], [5])

    def test_trends_have_one_line_per_project(self):
        from configuration.models import Project, SourceConfiguration
        from data.models import DeveloperMetrics
        from users.models import ResourceAllocation

        def project(name, **kw):
            p = Project.objects.create(tenant=self.tenant, name=name, key=name, **kw)
            return p, SourceConfiguration.objects.create(project=p, source_type='jira', name=name, base_url='https://j.test')

        def row(src, name, end, points, rate, start=None, dated=True):
            self.sprint(name, start or (end - timedelta(days=13) if dated else None), end if dated else None, src)
            DeveloperMetrics.objects.create(developer_source_id=DEV, developer_email=DEV, sprint_name=name, project=src.project,
                                            sprint_end_date=end.date(), story_points_completed=points, dmt_compliance_rate=rate)
        day = lambda n: timezone.now() - timedelta(days=40 - n)
        two, two_src = project('A two')
        closed, closed_src = project('Closed', is_active=False)
        for i in range(1, 8):  # 7 sprints: more than the limit, and they must not push out the other project's
            row(self.src, f'S{i}', day(1 + i), i, 10.0 * i)
        row(two_src, 'Team X', day(-10), 2, 50.0)
        row(two_src, 'Team Y', day(-10), 3, None)      # ends the same day
        row(two_src, 'Empty', day(8), 0, None)                # same day as S7
        row(two_src, 'Backlog', day(20), 60, 90.0, dated=False)
        row(two_src, 'Planned', timezone.now() + timedelta(days=20), 0, 0.0, start=timezone.now() + timedelta(days=5))
        row(closed_src, 'Old', day(8), 9, 9.0)
        left, left_src = project('Left')                      # active, but the developer's last sprint is long ago
        row(left_src, 'L1', day(-40), 9, 9.0)

        one, b = str(self.project.id), str(two.id)
        data = self.api('DeveloperTrendsView')
        self.assertEqual([p['name'] for p in data['projects']], ['A two', 'P'])
        line = lambda pid, key: [p[key][pid] for p in data['points'] if pid in p[key]]
        self.assertEqual(line(one, 'story_points'), [3, 4, 5, 6, 7])
        self.assertEqual(line(one, 'compliance'), [30, 40, 50, 60, 70])
        self.assertEqual((line(b, 'story_points'), line(b, 'compliance')), ([5, 0], [50, None]))
        self.assertEqual(line(b, 'sprints'), ['Team X + Team Y', 'Empty'])
        # Five places whatever the dates: the newest sprint of each project is on the last one.
        self.assertEqual([p['label'] for p in data['points']],
                         ['5th last sprint', '4th last sprint', '3rd last sprint', '2nd last sprint', 'Latest sprint'])
        self.assertEqual([sorted(p['sprints']) for p in data['points']], [[one]] * 3 + [sorted([one, b])] * 2)
        self.assertEqual(data['points'][-2]['end_dates'], {one: day(7).date(), b: day(-10).date()})

        data = self.api('DeveloperTrendsView', project_id=self.project.id, limit=2)
        self.assertEqual(([p['name'] for p in data['projects']], line(one, 'story_points')), (['P'], [6, 7]))
        self.assertEqual(len(self.api('DeveloperTrendsView', project_id=left.id)['points']), 1)  # picked: still there
        self.assertEqual([p['label'] for p in data['points']], ['S6', 'S7'])  # one project: its sprint names
        row(two_src, 'Sprint 46 (12/9 - 12/22)', day(9), 1, None)
        last = self.api('DeveloperTrendsView', project_id=two.id)['points'][-1]
        self.assertEqual((last['label'], last['sprints'][b]), ('Sprint 46', 'Sprint 46 (12/9 - 12/22)'))

        ResourceAllocation.objects.create(developer=self.user, project=two, month=timezone.now().month, year=timezone.now().year,
                                          percentage_allocated=50, status='PUBLISHED')
        self.assertEqual([p['name'] for p in self.api('DeveloperTrendsView')['projects']], ['A two'])

    def test_sprints_the_developer_was_not_in_are_na(self):
        """In sprints 1-5, away for 10, back for the last 3: the last 5 sprints, the first two of them N/A."""
        from data.models import DeveloperMetrics, SprintMetrics
        end = lambda n: timezone.now() - timedelta(days=14 * (18 - n))
        for n in range(1, 18):
            self.sprint(f'S{n}', end(n) - timedelta(days=13), end(n))
            SprintMetrics.objects.create(sprint_name=f'S{n}', project=self.project, sprint_start_date=end(n).date(),
                                         sprint_end_date=end(n).date(), total_items=1, compliant_items=1)
            if n <= 5 or n >= 15:
                DeveloperMetrics.objects.create(
                    developer_source_id=DEV, developer_email=DEV, sprint_name=f'S{n}', project=self.project,
                    sprint_end_date=end(n).date(), story_points_completed=0 if n == 15 else n + 0.25, dmt_compliance_rate=50)
        pid = str(self.project.id)
        for params in ({'project_id': pid, 'sprint_ids': 'all'}, {}):
            points = self.api('DeveloperTrendsView', **params)['points']
            self.assertEqual([p['sprints'][pid] for p in points], ['S13', 'S14', 'S15', 'S16', 'S17'])
            self.assertEqual([p['story_points'][pid] for p in points], [None, None, 0, 16.2, 17.2])  # 0 = there, nothing done
            self.assertEqual([p['compliance'][pid] for p in points], [None, None, 50, 50, 50])
            card, *rows = self.api(**params)
            self.assertEqual([r['sprint_name'] for r in rows], ['S17', 'S16', 'S15'])
            self.assertEqual(card['story_points_completed'], 11.2)  # (0 + 16.25 + 17.25) / 3, not / 5

        DeveloperMetrics.objects.filter(sprint_name__in=['S15', 'S16', 'S17']).delete()  # never came back
        card, *rows = self.api(project_id=pid, sprint_ids='all')
        self.assertEqual((card['story_points_completed'], card['defects_attributed'], rows), (None, None, []))
        self.assertEqual({p['story_points'][pid] for p in self.api('DeveloperTrendsView', project_id=pid)['points']}, {None})
        self.assertEqual(self.api('DeveloperTrendsView'), {'projects': [], 'points': []})

    def test_trends_edge_cases(self):
        now = timezone.now()
        sprint = self.sprint('S', now - timedelta(days=20), now - timedelta(days=6))
        self.item('a', sprint, points=2)
        self.rollup(sprint)
        for project_id in ('²', 'abc', '-1'):
            self.assertIn('error', self.api('DeveloperTrendsView', project_id=project_id), project_id)
        for project_id in ('0', '99999999999999999999'):
            self.assertEqual(self.api('DeveloperTrendsView', project_id=project_id), {'projects': [], 'points': []})
        for params in ({}, {'project_id': 'all'}, {'project_id': 'null'}, {'limit': '0'}, {'limit': 'abc'}):
            self.assertEqual(len(self.api('DeveloperTrendsView', **params)['points']), 1, params)

    def test_error_while_recalculating_keeps_the_old_rows(self):
        from data.analytics.metrics import MetricService
        sprint = self.sprint('S', utc(1), utc(14))
        self.item('a', sprint, points=2)
        self.rollup(sprint)
        with patch('data.analytics.metrics.counted_done', side_effect=RuntimeError), self.assertRaises(RuntimeError):
            MetricService.populate_developer_metrics(sprint.id)
        self.assertEqual([r.story_points_completed for r in self.rows('S')], [2])

    def test_changed_end_date_leaves_no_old_row(self):
        sprint = self.sprint('S', utc(1), utc(14))
        self.item('a', sprint)
        self.rollup(sprint)
        sprint.end_date = utc(16)
        sprint.save()
        self.rollup(sprint)
        self.assertEqual([r.sprint_end_date.day for r in self.rows('S')], [16])

    def test_last_day_counts_but_next_day_does_not(self):
        from data.models import PullRequestReviewer
        sprint = self.sprint('S', utc(1), utc(14))  # ADO sends the last day as 00:00 UTC
        self.item('a', sprint)
        self.commit('c1', utc(14, 8))
        self.commit('c2', utc(15, 8))
        pr = self.pr('1', utc(14, 6), utc(14, 8))
        PullRequestReviewer.objects.create(pull_request=pr, reviewer_email=DEV, vote=10, reviewed_at=utc(14, 8))
        self.rollup(sprint)
        row, = self.rows('S')
        self.assertEqual((row.commits_count, row.prs_merged, row.prs_reviewed), (1, 1, 1))

    def test_jira_keeps_its_exact_end_time(self):
        jira = self.source('jira')
        first, second = self.sprint('A', utc(1, 5), utc(14, 5), jira), self.sprint('B', utc(14, 5), utc(28, 5), jira)
        self.item('a', first)
        self.item('b', second)
        self.commit('c', utc(14, 8))
        self.rollup(first, second)
        self.assertEqual([self.rows(n)[0].commits_count for n in 'AB'], [0, 1])

    def test_merged_pr_counts_in_the_sprint_it_was_merged(self):
        first, second = self.sprint('A', utc(1), utc(14)), self.sprint('B', utc(15), utc(28))
        self.item('a', first)
        self.pr('1', utc(12), utc(17))
        self.rollup(first, second)  # no item in B: the merge alone gives the developer a row
        self.assertEqual([(r.prs_authored, r.prs_merged) for n in 'AB' for r in self.rows(n)], [(1, 0), (0, 1)])

    def test_email_casing_is_one_person(self):
        sprint = self.sprint('S', utc(1), utc(14))
        self.item('a', sprint)
        self.item('b', sprint, email='Dev@X.test')
        self.commit('c', utc(5), 'DEV@x.test')
        self.rollup(sprint)
        self.assertEqual([(r.items_completed, r.commits_count) for r in self.rows('S')], [(2, 1)])

    def test_nothing_to_score_is_null_not_zero(self):
        ago = lambda n: timezone.now() - timedelta(days=n)
        scored, bugs_only = self.sprint('A', ago(40), ago(27)), self.sprint('B', ago(26), ago(13))
        self.item('a', scored, dmt_compliant=True)
        self.item('b', bugs_only, item_type='bug')
        self.rollup(scored, bugs_only)
        self.assertEqual([r['dmt_compliance_rate'] for r in self.api(project_id=self.project.id)], [None, 100])
        self.assertEqual(self.api()[0]['dmt_compliance_rate'], 100)  # the sprint with nothing to score stays out
        for params, you in (({'project_id': self.project.id}, 0), ({}, 100)):
            self.assertEqual(self.api('DeveloperComparisonView', **params)['compliance']['you'], you)
# AI GENERATED CODE END
