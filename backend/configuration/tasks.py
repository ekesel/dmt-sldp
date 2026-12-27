from celery import shared_task
from channels.layers import get_channel_layer
from asgiref.sync import async_to_sync
from django.utils import timezone
# AI GENERATED CODE START
from django.db.models import F, Q
from etl.base import sync_failure_reason
# AI GENERATED CODE END
from .models import SourceConfiguration
from etl.factory import ConnectorFactory
from django_tenants.utils import schema_context
from data.tasks import rollup_pr_ai_usage, update_all_sprint_metrics

GIT_SOURCE_TYPES = ('github', 'azure_devops', 'azure_devops_git')
import logging

logger = logging.getLogger(__name__)

@shared_task(bind=True)
def perform_sync_task(self, source_id: int):
    """
    Orchestrate full sync for a given source.
    Emits WS progress updates.
    """
    channel_layer = get_channel_layer()
    
    tenant_id = None
    group_names = []
    project_id = None

    def emit_progress(progress: int, message: str, status: str = 'in_progress', stats: dict = None):
        """Helper to send WS update"""
        try:
            event = {
                "type": "sync_progress",
                "source_id": source_id,
                "project_id": project_id,
                "progress": progress,
                "message": message,
                "status": status,
                "stats": stats
            }
            if group_names:
                for gn in group_names:
                    async_to_sync(channel_layer.group_send)(gn, event)
            else:
                 logger.warning(f"Attempted to emit progress before group_names was set for source {source_id}")
        except Exception as e:
            logger.error(f"Failed to emit WS progress for source {source_id}: {e}")

    try:
        source = SourceConfiguration.objects.get(id=source_id)
        tenant_id = source.project.tenant.id # Use tenant ID
        tenant_slug = source.project.tenant.slug # Use tenant slug
        group_names = [f"telemetry_{tenant_slug}", f"telemetry_{tenant_id}"] # Broadcast to both
        
        # We need nonlocal project_id logic or we can just push it into a dict,
        # wait! In Python, assigning to an outer variable requires `nonlocal`.
        # Alternatively, we can just replace project_id = None with a mutable dict!
        
        project_id = source.project.id
        
        # 1. Start
        source.last_sync_status = 'in_progress'
        source.current_task_id = self.request.id
        source.save()
        
        emit_progress(5, "Initializing sync...")

        # 2. Get Connector
        config = source.config_json or {}
        config.update({
            'base_url': source.base_url,
            'api_token': source.api_key,
            'username': source.username,
        })
        
        if source.api_token_encrypted:
            # Decrypt if needed
            # config['api_token'] = decrypt(source.api_token_encrypted)
            pass
        
        connector = ConnectorFactory.get_connector(source.source_type, config)
        if not connector:
            raise ValueError(f"No connector found for type: {source.source_type}")

        # 3. Sync
        emit_progress(20, f"Connecting to {source.source_type}...")
        
        # This is where the heavy lifting happens
        with schema_context(source.project.tenant.schema_name):
            stats = connector.sync(tenant_id, source_id, progress_callback=emit_progress)
        
        # 4. Backfill PM / Tech Lead names to items missing them
        with schema_context(source.project.tenant.schema_name):
            # AI GENERATED CODE START
            _fill_after_sync(source)
            # AI GENERATED CODE END

        # 5. Success
        # AI GENERATED CODE START
        record_sync_success(source)
        # AI GENERATED CODE END

        emit_progress(100, f"Sync completed. {stats.get('item_count', 0)} items processed.", status='success')
        
        # Signal dashboard to refresh metrics
        try:
            # First trigger recalculation on backend
            update_all_sprint_metrics.delay(schema_name=source.project.tenant.schema_name, project_id=source.project_id)
            
            # Then signal frontend to refetch (with a slight delay or after recap completes)
            # Frontend will refetch immediately, but since update_all_sprint_metrics is async,
            # we might want to also send another signal when recalculation finishes.
            # For now, this is a major improvement.
            for gn in group_names:
                async_to_sync(channel_layer.group_send)(
                    gn,
                    {
                        "type": "telemetry_update",
                        "message": {
                            "type": "metrics_update",
                            "project_id": source.project.id,
                            "sync_id": source_id
                        }
                    }
                )
        except Exception as e:
            logger.error(f"Failed to emit metrics_update after sync: {e}")
        
    except Exception as e:
        logger.exception(f"Sync failed for source {source_id}")
        
        # 5. Failure
        try:
            # AI GENERATED CODE START
            record_sync_failure(source_id, e)
            # AI GENERATED CODE END
        except Exception as db_err:
            logger.error(f"Failed to update source status after sync failure: {db_err}")
            
        # AI GENERATED CODE START
        emit_progress(0, f"Sync failed: {sync_failure_reason(e)}", status='failed')
        # AI GENERATED CODE END


# AI GENERATED CODE START
def record_sync_success(source):
    """Every sync path ends here or in record_sync_failure. Writes only the status fields: a full save() put back the
    token and settings read at the start, undoing what an admin changed during the sync."""
    SourceConfiguration.objects.filter(id=source.id).update(
        last_sync_status='success', last_sync_at=timezone.now(), last_error_message='',
        consecutive_failures=0, current_task_id=None)
    _clear_sync_failure_alerts(source.id)


def record_sync_failure(source_id, error):
    """last_sync_at is not touched: it stays the time of the last successful sync."""
    SourceConfiguration.objects.filter(id=source_id).update(
        last_sync_status='failed', last_error_message=sync_failure_reason(error),
        consecutive_failures=F('consecutive_failures') + 1, current_task_id=None)
    source = SourceConfiguration.objects.select_related('project__tenant').filter(id=source_id).first()
    if source:
        try:
            _alert_sync_failure(source, sync_failure_reason(error))
        except Exception:  # the failed status is saved either way
            logger.exception(f"Sync failure alert failed for source {source_id}")
        # The part that did arrive still counts: one refused list must not freeze the whole project's metrics.
        try:
            schema = source.project.tenant.schema_name
            with schema_context(schema):
                _fill_after_sync(source)
            update_all_sprint_metrics.delay(schema_name=schema, project_id=source.project_id)
        except Exception:
            logger.exception(f"Metrics refresh after the failed sync of source {source_id} failed")


def _fill_after_sync(source):
    """What the metrics need from freshly synced rows. Call inside the company's schema."""
    _backfill_pm_tech_lead(source.id)
    # Git sources analyze PR diffs during sync; carry that AI % onto the project's work items
    # (the OCS AI rule reads it). ponytail: board items synced earlier pick it up next sync.
    if source.source_type in GIT_SOURCE_TYPES:
        try:
            rollup_pr_ai_usage(source.project_id)
        except Exception:  # not a sync failure
            logger.exception(f"PR AI rollup failed for source {source.id}")


def _sync_alert_recipients(source):
    """Elevate admins, the company's managers, and the project's PM and Tech Lead when they have an account."""
    from data.models import WorkItem
    from notifications.models import admin_recipients
    from users.models import User
    tenant = source.project.tenant
    company = User.objects.filter(tenant=tenant, is_active=True)
    users = set(admin_recipients(tenant))
    users.update(company.filter(Q(is_manager=True) | Q(role__role_name__iexact='manager')))
    with schema_context(tenant.schema_name):
        items = WorkItem.objects.filter(source_config_id__in=list(source.project.sources.values_list('id', flat=True)))
        for role in ('pm', 'tech_lead'):
            name, email = f'{role}_name', f'{role}_email'
            # Same person the backfill below takes: the one on the latest updated item.
            person = items.filter(Q(**{f'{name}__gt': ''}) | Q(**{f'{email}__gt': ''})).order_by('-updated_at').values(name, email).first()
            if not person:
                continue
            found = list(company.filter(email__iexact=person[email])) if person[email] else []
            if not found and person[name]:
                found = [u for u in company if u.get_full_name().strip().lower() == person[name].strip().lower()]
            if len(found) == 1:  # two people with one name: do not guess
                users.update(found)
    return users


def _alert_sync_failure(source, reason):
    """One alert per failure streak, on its first failure. A streak lasts until the next successful sync."""
    from notifications.models import Notification
    sent = Notification.objects.filter(notification_type=Notification.TYPE_ETL_FAILURE, data__source_id=source.id)
    if source.last_sync_at:
        sent = sent.filter(created_at__gt=source.last_sync_at)
    if sent.exists():
        return
    failed_at = timezone.now()
    for user in _sync_alert_recipients(source):
        Notification.objects.create(
            user=user,
            tenant=source.project.tenant,
            notification_type=Notification.TYPE_ETL_FAILURE,
            title=f"Sync failed: {source.project.name} - {source.name}"[:255],
            message=(f"Project: {source.project.name}\nSource: {source.name} ({source.get_source_type_display()})\n"
                     f"Reason: {reason}\nFailed at: {timezone.localtime(failed_at):%d %b %Y, %I:%M %p}"),
            data={'source_id': source.id, 'project_id': source.project_id, 'project_name': source.project.name,
                  'source_name': source.name, 'reason': reason, 'failed_at': failed_at.isoformat()},
        )
# AI GENERATED CODE END


def _clear_sync_failure_alerts(source_id):
    """A successful sync makes this source's open failure alerts stale."""
    from notifications.models import Notification
    Notification.objects.filter(notification_type=Notification.TYPE_ETL_FAILURE, is_read=False,
                                data__source_id=source_id).update(is_read=True)


def _backfill_pm_tech_lead(source_id: int):
    """
    For each of PM and Tech Lead: find the most recently updated work item in this
    source that has a value, then fill it into all items that are missing one.
    """
    from data.models import WorkItem

    for name_field, email_field in [('pm_name', 'pm_email'), ('tech_lead_name', 'tech_lead_email')]:
        latest = (
            WorkItem.objects
            .filter(source_config_id=source_id)
            .exclude(**{f'{name_field}__isnull': True})
            .exclude(**{name_field: ''})
            .order_by('-updated_at')
            .values(name_field, email_field)
            .first()
        )
        if not latest:
            continue
        updated = WorkItem.objects.filter(
            source_config_id=source_id
        ).filter(
            **{f'{name_field}__isnull': True}
        ).update(**{name_field: latest[name_field], email_field: latest[email_field]})
        # also catch empty-string case
        WorkItem.objects.filter(
            source_config_id=source_id,
            **{name_field: ''}
        ).update(**{name_field: latest[name_field], email_field: latest[email_field]})
        logger.info(f"Backfilled {name_field} '{latest[name_field]}' to {updated} work items for source {source_id}")
