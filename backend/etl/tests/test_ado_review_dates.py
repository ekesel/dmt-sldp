# AI GENERATED CODE START
from unittest.mock import MagicMock, patch

from django_tenants.test.cases import TenantTestCase

CREATED, VOTED, MERGED = '2026-09-10T08:00:00Z', '2026-09-12T08:00:00Z', '2026-09-20T08:00:00Z'


def vote_thread(voter, vote, when, by_identity=False):
    props = {'CodeReviewThreadType': 'VoteUpdate', 'CodeReviewVoteResult': str(vote)}
    props['CodeReviewVotedByIdentity' if by_identity else 'CodeReviewVotedByTfId'] = '1' if by_identity else voter
    return {'publishedDate': when, 'identities': {'1': {'id': voter}} if by_identity else None,
            'properties': {k: {'$type': 'System.String', '$value': v} for k, v in props.items()}}


class AdoReviewDateTest(TenantTestCase):
    """A review counts on the day of the vote, not on the day the PR was merged or created."""

    def sync(self, threads, vote=10, status='completed', http=200):
        from data.models import PullRequestReviewer
        from etl.connectors.ado import AzureDevOpsConnector
        connector = AzureDevOpsConnector({'api_key': 'k', 'base_url': 'https://dev.azure.com/org/p'})
        pr = {'pullRequestId': 7, 'title': 't', 'status': status, 'creationDate': CREATED,
              'createdBy': {'uniqueName': 'a@x.test'},
              'reviewers': [{'id': 'BOB-ID', 'uniqueName': 'bob@x.test', 'displayName': 'Bob', 'vote': vote}]}
        if status == 'completed':
            pr['closedDate'] = MERGED
        with patch('etl.connectors.ado.requests.get',
                   return_value=MagicMock(status_code=http, json=lambda: {'value': threads})) as get, \
                patch.object(AzureDevOpsConnector, '_get_pr_diff_text', return_value=''):
            connector._process_pr(pr, 'r', 'rid', 'p', 1, {})
        self.calls = get.call_count
        return PullRequestReviewer.objects.get().reviewed_at.day

    def test_vote_date_not_merge_date(self):
        self.assertEqual(self.sync([{'publishedDate': MERGED, 'properties': None}, vote_thread('bob-id', 10, VOTED)]), 12)

    def test_voter_given_as_identity_key(self):
        self.assertEqual(self.sync([vote_thread('bob-id', 10, VOTED, by_identity=True)]), 12)

    def test_open_pr_uses_vote_date(self):
        self.assertEqual(self.sync([vote_thread('bob-id', 10, VOTED)], status='active'), 12)

    def test_latest_vote_with_the_current_value(self):
        self.assertEqual(self.sync([vote_thread('bob-id', 10, '2026-09-14T08:00:00Z'), vote_thread('bob-id', -5, '2026-09-11T08:00:00Z'),
                                    vote_thread('bob-id', 10, VOTED), vote_thread('eve-id', 10, '2026-09-16T08:00:00Z')]), 14)

    def test_falls_back_to_merge_date(self):
        self.assertEqual(self.sync([]), 20)
        self.assertEqual(self.sync([], http=500), 20)

    def test_not_voted_keeps_creation_date_without_a_call(self):
        self.assertEqual((self.sync([], vote=0), self.calls), (10, 0))

    def test_resync_repairs_old_date_then_stops_calling(self):
        self.sync([])  # what is stored today: the merge date
        self.assertEqual((self.sync([vote_thread('bob-id', 10, VOTED)]), self.calls), (12, 1))
        self.assertEqual((self.sync([]), self.calls), (12, 0))
# AI GENERATED CODE END
