from django.db import models
from django.conf import settings

class Notification(models.Model):
    TYPE_INFO = 'info'
    TYPE_SUCCESS = 'success'
    TYPE_WARNING = 'warning'
    TYPE_ERROR = 'error'
    
    # PRD Types
    TYPE_COMPLIANCE_FAILURE = 'compliance_failure'
    TYPE_ETL_FAILURE = 'etl_failure'
    TYPE_PASSWORD_RESET = 'password_reset'
    TYPE_QUCIK_UPDATE = 'qucik_update'

    # Types a user may send by hand (send / send-bulk); these make up quick-update chats.
    MANUAL_TYPES = (TYPE_QUCIK_UPDATE, TYPE_INFO, TYPE_SUCCESS, TYPE_WARNING, TYPE_ERROR)

    TYPE_CHOICES = [
        (TYPE_INFO, 'Info'),
        (TYPE_SUCCESS, 'Success'),
        (TYPE_WARNING, 'Warning'),
        (TYPE_ERROR, 'Error'),
        (TYPE_COMPLIANCE_FAILURE, 'Compliance Failure'),
        (TYPE_ETL_FAILURE, 'ETL Failure'),
        (TYPE_PASSWORD_RESET, 'Password Reset'),
        (TYPE_QUCIK_UPDATE, 'Qucik Update'),
    ]

    tenant = models.ForeignKey('tenants.Tenant', on_delete=models.CASCADE, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='sent_notifications')
    title = models.CharField(max_length=255, default='Notification')
    message = models.TextField()
    notification_type = models.CharField(max_length=30, choices=TYPE_CHOICES, default=TYPE_INFO)
    data = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'is_read']),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.notification_type} - {self.message[:20]}..."


def admin_recipients(tenant):
    """Who gets operational alerts for a tenant: its staff users plus platform admins and superusers."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    scope = Q(is_platform_admin=True) | Q(is_superuser=True)
    if tenant:
        scope |= Q(tenant=tenant, is_staff=True)
    return get_user_model().objects.filter(scope, is_active=True).distinct()

import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

logger = logging.getLogger(__name__)


@receiver(post_save, sender=Notification)
def broadcast_notification(sender, instance, created, **kwargs):
    """Push a new notification to the user's socket after commit. The row is the source of truth, so a
    channel-layer outage is logged instead of failing the request or the sync that created it."""
    if not created:
        return
    payload = {
        'type': 'notification_message',
        'data': {
            'id': instance.id,
            'title': instance.title,
            'message': instance.message,
            'notification_type': instance.notification_type,
            'is_read': instance.is_read,
            'data': instance.data,
            'created_at': instance.created_at.isoformat(),
        }
    }
    group_name = f'user_{instance.user_id}'

    def send():
        try:
            async_to_sync(get_channel_layer().group_send)(group_name, payload)
        except Exception:
            logger.exception("Notification %s broadcast to %s failed", instance.id, group_name)

    transaction.on_commit(send)
