# AI GENERATED CODE START
from django.utils import timezone
from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIRequestFactory, force_authenticate


class LeaderboardDevelopersOnlyTest(TenantTestCase):
    """Leaderboard and Star Performer list only users with a DEVELOPER role."""

    def test_only_developers_and_no_zero_review_winners(self):
        from configuration.models import Project
        from data.leaderboard_views import LeaderboardView
        from data.models import DeveloperMetrics
        from homepage.views import StarPerformerAPIView
        from users.models import RoleTable, User

        dev = RoleTable.objects.create(role_name='Backend Developer', role_code='BACKEND_DEVELOPER', role_category='DEVELOPER')
        hr = RoleTable.objects.create(role_name='HR', role_code='HR')
        project = Project.objects.create(tenant=self.tenant, name='P', key='P')
        today = timezone.now().date()
        for name, role, compliance, reviews in (
                ('Dev', dev, 60, 3), ('idle', dev, 50, 0), ('norole', None, 100, 9), ('hr', hr, 100, 9)):
            User.objects.create_user(username=name, email=f'{name}@x.test', password='p', role=role, tenant=self.tenant)
            DeveloperMetrics.objects.create(
                developer_source_id=name, developer_email=f'{name}@x.test', sprint_name='S', project=project,
                sprint_end_date=today, items_completed=1, dmt_compliance_rate=compliance, prs_reviewed=reviews)

        def get(view):
            request = APIRequestFactory().get('/')
            force_authenticate(request, user=User.objects.get(username='Dev'))
            return view.as_view()(request).data

        board = get(LeaderboardView)['current_month']
        emails = lambda rows: [r['email'] for r in rows]
        self.assertEqual(emails(board['quality']), ['Dev@x.test', 'idle@x.test'])
        self.assertEqual(emails(board['reviewer']), ['Dev@x.test'])
        for rows in board.values():
            self.assertFalse({'norole@x.test', 'hr@x.test'} & set(emails(rows)))
        self.assertEqual(emails(get(StarPerformerAPIView)['top_performers']['quality']), ['Dev@x.test'])
# AI GENERATED CODE END
