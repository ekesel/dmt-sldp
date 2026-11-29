"""Compliance-failure notifications, sent once per sync from each root story's final compliance state."""
from datetime import timedelta

from django.db import connection
from django.db.models import Q
from django.utils import timezone

FLAG_LABELS = {
    'missing_ac_quality': 'AC Quality Missing',
    'missing_pr_link': 'Missing PR Link',
    'unit_testing_not_done': 'Unit Testing Not Done',
    'missing_dmt_signoff': 'DMT Signoff Missing',
}

# Same rows the Compliance screen lists: root stories (incl. under an epic), no bugs/epics/sub-tasks.
STORY_FILTER = (
    (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio']))
    & ~Q(item_type__in=['epic', 'feature', 'portfolio'])
    & ~Q(item_type__iexact='bug')
)

# ponytail: fixed window keeps a first sync from alerting on years-old sprints; make it a setting if teams ask.
SPRINT_GRACE = timedelta(days=14)


def _open_episode(item):
    """detected_at of the item's current (uncleared) violation episode, '' if history is missing."""
    history = item.violation_history or []
    last = history[-1] if history and isinstance(history[-1], dict) else {}
    if last.get('cleared_at') is not None:
        return ''
    return last.get('detected_at') or ''


# Code-level flags a tester doesn't own (same split as ComplianceFlagListView).
TECH_FLAGS = {'missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff'}


def _recipients(tenant):
    """(email -> user id, QA user ids) for this tenant; emails include identity-resolver canonicals."""
    from data.analytics.identity_resolver import IdentityResolver
    from users.models import User

    resolver = IdentityResolver()
    resolver.load()
    users = User.objects.filter(tenant=tenant, is_active=True).exclude(email='')
    by_email = {}
    for uid, email in users.values_list('id', 'email'):
        for e in {email.lower(), (resolver.resolve(email.lower()) or '').lower()} - {''}:
            by_email.setdefault(e, uid)
    # Same QA rule as the Compliance screen: role name/category or org-chart title mentions QA/test/quality.
    qa_ids = {u.id for u in users.select_related('role')
              if any(k in ' '.join(filter(None, [u.role.role_name if u.role else '', u.role.role_category if u.role else '',
                                                 u.custom_title])).lower() for k in ('qa', 'test', 'quality'))}

    def lookup(email):
        email = (email or '').strip().lower()
        return by_email.get(email) or by_email.get((resolver.resolve(email) or '').lower()) if email else None
    return lookup, qa_ids


def notify_compliance_failures(source_id: int) -> int:
    """Notify every assignee of a failing story once per violation episode + their failure set, and mark
    alerts read once they're stale (item fixed, or superseded by a newer alert). Returns count sent."""
    from configuration.models import SourceConfiguration
    from data.models import WorkItem
    from notifications.models import Notification
    from tenants.models import Tenant

    tenant = Tenant.objects.filter(schema_name=connection.schema_name).first()
    project_id = SourceConfiguration.objects.filter(id=source_id).values_list('project_id', flat=True).first()
    cutoff = timezone.now() - SPRINT_GRACE
    lookup, qa_ids = _recipients(tenant)
    alerts = Notification.objects.filter(tenant=tenant, notification_type=Notification.TYPE_COMPLIANCE_FAILURE)

    # Fixed items: their alerts are no longer actionable.
    unread_ids = set(alerts.filter(is_read=False).values_list('data__work_item_id', flat=True))
    fixed_ids = list(WorkItem.objects.filter(id__in=[i for i in unread_ids if isinstance(i, int)],
                                             source_config_id=source_id, dmt_compliant=True)
                     .values_list('id', flat=True))
    if fixed_ids:
        alerts.filter(is_read=False, data__work_item_id__in=fixed_ids).update(is_read=True)

    items = WorkItem.objects.filter(
        STORY_FILTER,
        source_config_id=source_id,
        deleted_at__isnull=True,
        dmt_compliant=False,
        sprint__isnull=False,
        status_category__in=['todo', 'in_progress', 'done'],
    ).filter(Q(sprint__end_date__isnull=True) | Q(sprint__end_date__gte=cutoff))

    sent = 0
    for item in items.iterator():
        all_failures = sorted(item.compliance_failures or [])
        if not all_failures:
            continue
        user_ids = {item.resolved_assignee_id} - {None}
        user_ids |= {lookup(c.get('email')) for c in (item.assignee_contributions or [])} - {None}
        if not user_ids:
            user_ids = {lookup(item.assignee_email)} - {None}
        episode = _open_episode(item)
        severity = 'critical' if item.status_category == 'done' else 'warning'

        for user_id in user_ids:
            failures = [f for f in all_failures if user_id not in qa_ids or f not in TECH_FLAGS]
            if not failures:
                continue
            existing = alerts.filter(user_id=user_id, data__work_item_id=item.id)
            # Severity is part of the key: a failing item moving to Done must re-alert as critical.
            already = existing.filter(data__episode=episode, data__failures=failures, data__severity=severity).exists()
            # Alerts from before episodes existed cover the episode they were raised in, until a
            # new-format alert exists for this item (then flag/severity changes take over).
            if not already and episode and not existing.filter(data__has_key='episode').exists():
                already = existing.filter(~Q(data__has_key='episode'), created_at__gte=episode).exists()
            if already:
                continue

            existing.filter(is_read=False).update(is_read=True)  # superseded by this one
            labels = ', '.join(FLAG_LABELS.get(f, f) for f in failures)
            Notification.objects.create(
                tenant=tenant,
                user_id=user_id,
                notification_type=Notification.TYPE_COMPLIANCE_FAILURE,
                title=f"Compliance Failure: {item.external_id}",
                message=f"Work item {item.title} does not meet DMT standards ({severity}): {labels}.",
                data={
                    'work_item_id': item.id,
                    'sprint_id': item.sprint_id,
                    'project_id': project_id,
                    'failures': failures,
                    'severity': severity,
                    'episode': episode,
                },
            )
            sent += 1
    return sent
