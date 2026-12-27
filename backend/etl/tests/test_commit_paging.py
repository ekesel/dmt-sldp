# AI GENERATED CODE START
from datetime import timedelta
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from django.utils import timezone
from django_tenants.test.cases import TenantTestCase


class CommitPagingTest(TenantTestCase):
    """Commit sync reads every page, not only the newest 100."""

    def fake_api(self, total, page_of, fail_after=None):
        """requests.get over `total` commits; page_of(query) -> (skip, size). Commit 0 has no author email."""
        when = timezone.now().strftime('%Y-%m-%dT%H:%M:%SZ')
        self.urls = []

        def get(url, headers=None, **kw):
            self.urls.append(url)
            skip, size = page_of({k: v[0] for k, v in parse_qs(urlparse(url).query).items()})
            if fail_after is not None and skip >= fail_after:
                return MagicMock(status_code=500)
            rows = []
            for i in range(skip, min(skip + size, total)):
                author = {'name': 'Dev', 'email': 'dev@x.test' if i else None, 'date': when}
                rows.append({'sha': f'c{i}', 'commitId': f'c{i}', 'author': author, 'commit': {'author': author, 'message': 'm'}})
            return MagicMock(status_code=200, json=lambda: {'value': rows} if 'api-version' in url else rows)
        return get

    def count(self):
        from data.models import Commit
        return Commit.objects.count()

    def github(self, total, method='_sync_commits', args=('o/r', 1, {}), **kw):
        from etl.connectors.github_pr import GitHubPRConnector
        api = self.fake_api(total, lambda q: ((int(q['page']) - 1) * 100, int(q['per_page'])), **kw)
        with patch('etl.connectors.github_pr.requests.get', side_effect=api):
            getattr(GitHubPRConnector({'api_key': 'k'}), method)(*args)
        return self.count()

    def ado(self, total, server_cap=1000, **kw):
        from etl.connectors.ado import AzureDevOpsConnector
        api = self.fake_api(total, lambda q: (int(q['searchCriteria.$skip']), min(server_cap, int(q['searchCriteria.$top']))), **kw)
        with patch('etl.connectors.ado.requests.get', side_effect=api):
            AzureDevOpsConnector({'api_key': 'k', 'base_url': 'https://dev.azure.com/org/p'})._sync_commits('r', 'rid', 'p', 1, {})
        return self.count()

    def test_github_reads_all_pages(self):
        self.assertEqual(self.github(250), 250)
        self.assertEqual(len(self.urls), 3)
        self.assertIn('since=', self.urls[0])

    def test_github_exact_page_and_empty_repo_stop(self):
        self.assertEqual(self.github(0), 0)
        self.assertEqual(self.github(100), 100)

    def test_github_pr_commits_read_all_pages(self):
        self.assertEqual(self.github(130, '_sync_pr_commits', ('o/r', '7', 1, {})), 130)

    def test_github_failed_page_keeps_earlier_ones(self):
        self.assertEqual(self.github(250, fail_after=100), 100)

    def sync_prs(self, total, days_apart=0, repo='o/r'):
        """`total` PRs, newest first, each updated `days_apart` days before the one above. PR 0 has no user."""
        from etl.connectors.github_pr import GitHubPRConnector
        self.urls = []

        def get(url, headers=None, **kw):
            self.urls.append(url)
            query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
            if '/pulls?' not in url:
                return MagicMock(status_code=200, json=lambda: [], text='')
            first = (int(query['page']) - 1) * 100
            rows = []
            for i in range(first, min(first + 100, total)):
                when = (timezone.now() - timedelta(days=i * days_apart)).strftime('%Y-%m-%dT%H:%M:%SZ')
                rows.append({'number': i, 'title': 't', 'state': 'open', 'merged_at': None, 'created_at': when, 'updated_at': when,
                             'user': {'login': 'dev'} if i else None, 'url': f'https://x.test/{i}'})
            return MagicMock(status_code=200, json=lambda: rows)
        with patch('etl.connectors.github_pr.requests.get', side_effect=get):
            return GitHubPRConnector({'api_key': 'k'})._sync_pull_requests(repo, 1, {})

    def test_github_prs_read_all_pages(self):
        from data.models import PullRequest
        self.assertEqual((self.sync_prs(130), PullRequest.objects.count()), (130, 130))

    def test_github_prs_stop_at_the_window(self):
        self.sync_prs(400, days_apart=1)  # 180 days = pages 1 and 2
        self.assertEqual(len([u for u in self.urls if '/pulls?' in u]), 2)

    def test_same_pr_number_in_two_repos_keeps_its_own_ai_percent(self):
        from data.models import PullRequest
        self.sync_prs(2, repo='o/a')
        PullRequest.objects.update(ai_code_percent=80)
        self.sync_prs(2, repo='o/b')
        self.assertEqual(set(PullRequest.objects.filter(repository_name='o/b').values_list('ai_code_percent', flat=True)), {0})

    def test_ado_reads_all_pages_even_if_server_caps_them(self):
        self.assertEqual(self.ado(250, server_cap=100), 250)
        self.assertIn('searchCriteria.fromDate=', self.urls[0])

    def test_ado_stops_if_the_server_repeats_a_page(self):
        from etl.connectors.ado import AzureDevOpsConnector
        api = self.fake_api(50, lambda q: (0, 50))
        with patch('etl.connectors.ado.requests.get', side_effect=api):
            AzureDevOpsConnector({'api_key': 'k', 'base_url': 'https://dev.azure.com/org/p'})._sync_commits('r', 'rid', 'p', 1, {})
        self.assertEqual((self.count(), len(self.urls)), (50, 2))

    def ado_pr(self, pages, status='active', fail=0):
        """Sync a repository with one PR; `pages` = commit ids per page of that PR. The repository list has only `main1`."""
        from etl.connectors.ado import AzureDevOpsConnector
        when = timezone.now().strftime('%Y-%m-%dT%H:%M:%SZ')
        rows = lambda ids: {'value': [{'commitId': i, 'comment': 'm', 'author': {'name': 'Dev', 'email': 'dev@x.test', 'date': when}} for i in ids]}

        def get(url, headers=None, **kw):
            query = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
            head, code = {}, 200
            if '/pullRequests/7/commits' in url:
                page = int(query.get('continuationToken', 0))
                data, code = rows(pages[page]), fail or 200
                head = {'x-ms-continuationtoken': str(page + 1)} if page + 1 < len(pages) else {}
            elif '/pullrequests?' in url:
                data = {'value': [{'pullRequestId': 7, 'title': 't', 'status': status, 'creationDate': when,
                                   'createdBy': {'uniqueName': 'dev@x.test', 'displayName': 'Dev'}}]}
            elif '/commits?' in url:
                data = rows(['main1'])
            elif url.split('?')[0].endswith('/git/repositories'):
                data = {'value': [{'id': 'rid', 'name': 'r'}]}
            else:
                data = {'value': []}
            return MagicMock(status_code=code, json=lambda: data, headers=head)
        connector = AzureDevOpsConnector({'api_key': 'k', 'base_url': 'https://dev.azure.com/org/p'})
        with patch('etl.connectors.ado.requests.get', side_effect=get):
            connector._sync_pull_requests('p', 1, {})
        from data.models import Commit
        return sorted(Commit.objects.values_list('external_id', flat=True)), connector._sync_error

    def test_ado_commits_of_an_unmerged_pr_count(self):
        for status in ('active', 'abandoned', 'completed'):
            # main1 is in the PR and in the repository list: one commit
            self.assertEqual(self.ado_pr([['a', 'b'], ['c', 'main1']], status), (['a', 'b', 'c', 'main1'], None))

    def test_ado_pr_commits_failure_is_reported(self):
        ids, error = self.ado_pr([['a']], fail=500)
        self.assertEqual(ids, ['main1'])
        self.assertIsNotNone(error)
        from etl.base import SyncError
        with self.assertRaises(SyncError):  # rate limit: stop, do not go on to the next PR
            self.ado_pr([['a']], fail=429)

    def test_ado_failed_page_keeps_earlier_ones(self):
        self.assertEqual(self.ado(250, server_cap=100, fail_after=200), 200)
# AI GENERATED CODE END
