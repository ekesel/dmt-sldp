# AI GENERATED CODE START
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from django_tenants.test.cases import TenantTestCase


def review(login, state, day):
    return {'user': {'login': login} if login else None, 'state': state,
            'submitted_at': None if state == 'PENDING' else f'2026-09-{day:02d}T10:00:00Z'}


class GitHubReviewSyncTest(TenantTestCase):
    """One row per reviewer: a later comment must not wipe an approval."""

    def sync(self, *reviews):
        from data.models import PullRequest, PullRequestReviewer
        from etl.connectors.github_pr import GitHubPRConnector
        when = datetime(2026, 9, 1, tzinfo=timezone.utc)
        pr, _ = PullRequest.objects.get_or_create(
            external_id='1', source_config_id=1, repository_name='o/r',
            defaults=dict(title='t', author_email='a@x.test', status='active', source_branch='a', target_branch='b',
                          created_at=when, updated_at=when))
        connector = GitHubPRConnector.__new__(GitHubPRConnector)
        connector.api_base = 'https://api.github.test'
        connector.identity_resolver = MagicMock(resolve=lambda login: login)
        with patch('etl.connectors.github_pr.requests.get',
                   return_value=MagicMock(status_code=200, json=lambda: list(reviews))):
            connector._sync_pr_reviews('o/r', '1', pr, {})
        return {r.reviewer_email: (r.vote, r.reviewed_at and r.reviewed_at.day) for r in PullRequestReviewer.objects.all()}

    def test_comment_or_draft_after_approval_keeps_the_approval(self):
        self.assertEqual(self.sync(review('bob', 'APPROVED', 3), review('bob', 'COMMENTED', 5), review('bob', 'PENDING', 6)),
                         {'bob': (10, 3)})

    def test_latest_real_review_wins(self):
        self.assertEqual(self.sync(review('bob', 'COMMENTED', 2), review('bob', 'CHANGES_REQUESTED', 3), review('bob', 'APPROVED', 5)),
                         {'bob': (10, 5)})

    def test_comment_only_and_deleted_user(self):
        self.assertEqual(self.sync(review('bob', 'COMMENTED', 2), review(None, 'APPROVED', 3)), {'bob': (0, 2)})

    def test_resync_repairs_a_wiped_approval(self):
        self.sync(review('bob', 'COMMENTED', 5))
        self.assertEqual(self.sync(review('bob', 'APPROVED', 3), review('bob', 'COMMENTED', 5)), {'bob': (10, 3)})
# AI GENERATED CODE END
