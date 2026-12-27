from django_tenants.test.cases import TenantTestCase
from rest_framework.test import APIRequestFactory, force_authenticate


class NotificationTypeRulesTest(TenantTestCase):
    """Manual send types, chat history, password-reset dedupe and new-post audience."""

    def setUp(self):
        from users.models import User
        super().setUp()
        self.factory = APIRequestFactory()
        self.a = User.objects.create_user(username='a', email='a@x.test', password='p', tenant=self.tenant)
        self.b = User.objects.create_user(username='b', email='b@x.test', password='p', tenant=self.tenant)

    def call(self, action, method, user, data=None, params=None):
        from notifications.views import NotificationViewSet
        request = getattr(self.factory, method)('/', data or params or {}, format='json' if data else None)
        force_authenticate(request, user=user)
        return NotificationViewSet.as_view({method: action})(request)

    def test_send_validates_type_and_chat_history_shows_manual_messages(self):
        bad = self.call('send_notification', 'post', self.a,
                        {'recipient_id': self.b.id, 'message': 'x', 'notification_type': 'compliance_failure'})
        self.assertEqual(bad.status_code, 400)
        bad_bulk = self.call('send_notification_bulk', 'post', self.a,
                             {'recipient_ids': [self.b.id], 'message': 'x', 'notification_type': 'password_reset'})
        self.assertEqual(bad_bulk.status_code, 400)

        ok = self.call('send_notification_bulk', 'post', self.a,
                       {'recipient_ids': [self.b.id], 'message': 'hi', 'notification_type': 'warning'})
        self.assertEqual(ok.data['sent'], 1)
        history = self.call('chat_history', 'get', self.b, params={'user_id': self.a.id})
        self.assertEqual([m['message'] for m in history.data['data']], ['hi'])

    def test_password_reset_alerts_admins_once_per_day(self):
        from notifications.models import Notification
        from users.models import User
        from users.views import PasswordResetRequestView

        User.objects.create_user(username='admin', email='admin@x.test', password='p', is_superuser=True)
        User.objects.create_user(username='r', email='reset.me@example.com', password='p', tenant=self.tenant)
        for _ in range(3):
            request = self.factory.post('/', {'email': 'reset.me@example.com'}, format='json')
            self.assertEqual(PasswordResetRequestView.as_view()(request).status_code, 200)
        self.assertEqual(Notification.objects.filter(notification_type='password_reset').count(), 1)

    def test_new_post_reaches_only_active_tenant_users(self):
        from newsapp.models import Post
        from notifications.models import Notification
        from users.models import User

        User.objects.create_user(username='gone', email='gone@x.test', password='p', tenant=self.tenant, is_active=False)
        lone = User.objects.create_user(username='lone', email='lone@x.test', password='p')  # no tenant
        Post.objects.create(title='t', content='c', category='news', author=self.a)
        self.assertEqual(list(Notification.objects.values_list('user__username', flat=True)), ['b'])

        Post.objects.create(title='t2', content='c', category='news', author=lone)
        self.assertEqual(Notification.objects.count(), 1)

    def test_viewset_is_read_delete_only_and_bad_ids_dont_500(self):
        from notifications.views import NotificationViewSet
        self.assertFalse(hasattr(NotificationViewSet, 'create') or hasattr(NotificationViewSet, 'partial_update'))
        res = self.call('send_notification', 'post', self.a, {'recipient_id': 'abc', 'message': 'x'})
        self.assertEqual(res.status_code, 404)
        res = self.call('send_notification_bulk', 'post', self.a, {'recipient_ids': ['abc'], 'message': 'x'})
        self.assertEqual((res.status_code, res.data['sent']), (201, 0))

    def test_broadcast_failure_is_logged_not_raised(self):
        from unittest import mock
        from notifications.models import Notification
        with mock.patch('notifications.models.get_channel_layer', side_effect=RuntimeError('redis down')), \
                self.assertLogs('notifications.models', level='ERROR'), \
                self.captureOnCommitCallbacks(execute=True):
            Notification.objects.create(user=self.b, message='x')
        self.assertEqual(Notification.objects.count(), 1)

    def test_sync_failure_alerts_admins_once_per_streak(self):
        from unittest import mock
        from configuration.models import Project, SourceConfiguration
        from configuration.tasks import perform_sync_task
        from notifications.models import Notification
        from users.models import User

        admin = User.objects.create_user(username='adm', email='adm@x.test', password='p', tenant=self.tenant,
                                         is_staff=True)
        project = Project.objects.create(tenant=self.tenant, name='P', key='P')
        src = SourceConfiguration.objects.create(project=project, source_type='jira', name='J',
                                                 base_url='https://j.test')
        broken = mock.Mock(**{'sync.side_effect': RuntimeError('401 token expired')})
        with mock.patch('configuration.tasks.get_channel_layer'), \
                mock.patch('configuration.tasks.update_all_sprint_metrics'), \
                mock.patch('configuration.tasks.ConnectorFactory.get_connector', return_value=broken):
            for _ in range(3):
                perform_sync_task.apply(args=[src.id])
        alerts = Notification.objects.filter(notification_type='etl_failure')
        self.assertEqual(list(alerts.values_list('user_id', flat=True)), [admin.id])   # on the first failure, once
        # AI GENERATED CODE START
        self.assertNotIn('401 token expired', alerts.get().message)  # never the raw error
        # AI GENERATED CODE END

        ok = mock.Mock(**{'sync.return_value': {'item_count': 0}})
        with mock.patch('configuration.tasks.get_channel_layer'), \
                mock.patch('configuration.tasks.update_all_sprint_metrics'), \
                mock.patch('configuration.tasks.ConnectorFactory.get_connector', return_value=ok):
            perform_sync_task.apply(args=[src.id])
        self.assertTrue(alerts.get().is_read)                                          # recovered
