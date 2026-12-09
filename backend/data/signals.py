from django.db.models.signals import post_save
from django.dispatch import receiver, Signal
from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import connection
from .models import WorkItem, AIInsight

from tenants.models import AuditLog

# Custom signals
data_sync_completed = Signal() # payload: DataSyncPayload

@receiver(post_save, sender=WorkItem)
def work_item_telemetry_signal(sender, instance, **kwargs):
    """
    Broadcasts real-time metrics update when a WorkItem is saved.
    """
    channel_layer = get_channel_layer()
    schema_name = connection.schema_name
    
    # We use tenant slug for the telemetry group to match consumers and tasks
    try:
        from tenants.models import Tenant
        tenant = Tenant.objects.get(schema_name=schema_name)
        group_name = f"telemetry_{tenant.slug}"
    except Exception:
        group_name = f"telemetry_{schema_name}" # Fallback
    
    # In a real implementation, we'd calculate the updated metrics here
    # For now, we signal that an update happened.
    message = {
        "type": "metrics_update",
        "data": {
            "work_item_id": instance.id,
            "status": instance.status,
            "is_compliant": instance.dmt_compliant,
            "timestamp": str(instance.updated_at)
        }
    }
    
    async_to_sync(channel_layer.group_send)(
        group_name,
        {
            "type": "telemetry_update",
            "message": message
        }
    )

@receiver(post_save, sender=AIInsight)
def ai_insight_telemetry_signal(sender, instance, created, **kwargs):
    """
    Broadcasts notification when a new AI Insight is generated.
    """
    if not created:
        return

    channel_layer = get_channel_layer()
    schema_name = connection.schema_name
    try:
        from tenants.models import Tenant
        tenant = Tenant.objects.get(schema_name=schema_name)
        group_name = f"telemetry_{tenant.slug}"
    except Exception:
        group_name = f"telemetry_{schema_name}"
    
    message = {
        "type": "insight_ready",
        "data": {
            "insight_id": instance.id,
            "summary": instance.summary[:100] + "...",
            "created_at": str(instance.created_at)
        }
    }
    
    async_to_sync(channel_layer.group_send)(
        group_name,
        {
            "type": "telemetry_update",
            "message": message
        }
    )

@receiver(data_sync_completed)
def trigger_ai_refresh(sender, payload, **kwargs):
    """
    Triggers AI insight refresh when a data sync completes.
    Uses typed DataSyncPayload.
    """
    if payload.status != 'success':
        return

    from .ai.tasks import refresh_ai_insights
    # AI GENERATED CODE START
    # integration_id is the SourceConfiguration id; the task wants the project id.
    from configuration.models import SourceConfiguration
    project_id = SourceConfiguration.objects.filter(id=payload.integration_id).values_list('project_id', flat=True).first()
    if project_id is None:
        return
    refresh_ai_insights.delay(
        project_id=project_id,
        schema_name=payload.schema_name
    )
    # AI GENERATED CODE END
