"""Compliance-failure notifications, sent once per sync from each root story's final compliance state."""
# AI GENERATED CODE START
import logging
# AI GENERATED CODE END
from datetime import timedelta

from django.db import connection
from django.db.models import Q
from django.utils import timezone

# AI GENERATED CODE START
logger = logging.getLogger(__name__)
# AI GENERATED CODE END

FLAG_LABELS = {
    'missing_ac_quality': 'AC Quality Missing',
    'missing_pr_link': 'Missing PR Link',
    'unit_testing_not_done': 'Unit Testing Not Done',
    'missing_dmt_signoff': 'DMT Signoff Missing',
    'ai_used_without_exception': 'AI Used Without Exception',
    'ai_usage_not_reported': 'AI Usage Not Reported',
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
TECH_FLAGS = {'missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff', 'ai_used_without_exception',
              'ai_usage_not_reported'}


def _recipients(tenant):
    """(lookup, canon_id, QA user ids) for this tenant.

    A person can have several accounts (e.g. a nameless alias account auto-created for an
    @opencompliance.ai email next to their real @samta.ai one). Alerts must reach the account the identity
    mapping calls canonical, so: a user's own email always wins over another account's resolved canonical,
    and lookups try the canonical email before the raw alias."""
    from data.analytics.identity_resolver import IdentityResolver
    from users.models import User

    resolver = IdentityResolver()
    resolver.load()
    users = User.objects.filter(tenant=tenant, is_active=True).exclude(email='')
    # Named accounts first, so a nameless duplicate never claims a shared key.
    rows = sorted(users.values_list('id', 'email', 'first_name'), key=lambda r: (not (r[2] or '').strip(), r[0]))
    by_email = {}
    for uid, email, _ in rows:                      # pass 1: every account owns its own email
        by_email.setdefault(email.strip().lower(), uid)
    for uid, email, _ in rows:                      # pass 2: canonicals only fill gaps
        by_email.setdefault((resolver.resolve(email.strip().lower()) or '').lower(), uid)
    by_email.pop('', None)
    email_of = dict(User.objects.filter(tenant=tenant).exclude(email='').values_list('id', 'email'))
    # Same QA rule as the Compliance screen: role name/category or org-chart title mentions QA/test/quality.
    qa_ids = {u.id for u in users.select_related('role')
              if any(k in ' '.join(filter(None, [u.role.role_name if u.role else '', u.role.role_category if u.role else '',
                                                 u.custom_title])).lower() for k in ('qa', 'test', 'quality'))}

    def lookup(email):
        email = (email or '').strip().lower()
        if not email:
            return None
        return by_email.get((resolver.resolve(email) or '').lower()) or by_email.get(email)

    def canon_id(uid):
        """A stored user id (e.g. resolved_assignee) moved to that person's canonical account."""
        return (lookup(email_of.get(uid)) or uid) if uid else None

    return lookup, canon_id, qa_ids


# AI GENERATED CODE START
def _refresh_alert_links(alerts, source_id, project_id):
    """Point this source's alerts (read ones too) at their item's current sprint/project. A failing item usually
    carries over to the next sprint, and a link to the old sprint can't find it on the Compliance screen.
    bulk_update sends no post_save, so nothing is re-broadcast."""
    from data.models import WorkItem
    from notifications.models import Notification
    ids = [i for i in alerts.values_list('data__work_item_id', flat=True).distinct() if isinstance(i, int)]
    sprint_of = dict(WorkItem.objects.filter(id__in=ids, source_config_id=source_id, sprint__isnull=False)
                     .values_list('id', 'sprint_id'))
    stale = []
    for n in alerts.filter(data__work_item_id__in=list(sprint_of)).only('id', 'data'):
        sprint_id = sprint_of[n.data['work_item_id']]
        if (n.data.get('sprint_id'), n.data.get('project_id')) != (sprint_id, project_id):
            n.data = {**n.data, 'sprint_id': sprint_id, 'project_id': project_id}
            stale.append(n)
    Notification.objects.bulk_update(stale, ['data'], batch_size=500)
    return len(stale)


# AI GENERATED CODE END
def notify_compliance_failures(source_id: int) -> int:
    """Notify every assignee (or, if it has none, its PM) of a failing story once per violation episode +
    their failure set, and mark alerts read once they're stale (item fixed, or superseded by a newer alert). Returns count sent."""
    from configuration.models import SourceConfiguration
    from data.models import WorkItem
    from notifications.models import Notification
    from tenants.models import Tenant

    tenant = Tenant.objects.filter(schema_name=connection.schema_name).first()
    project_id = SourceConfiguration.objects.filter(id=source_id).values_list('project_id', flat=True).first()
    cutoff = timezone.now() - SPRINT_GRACE
    lookup, canon_id, qa_ids = _recipients(tenant)
    alerts = Notification.objects.filter(tenant=tenant, notification_type=Notification.TYPE_COMPLIANCE_FAILURE)
    # AI GENERATED CODE START
    try:  # stale links must never stop this sync's alerts
        _refresh_alert_links(alerts, source_id, project_id)
    except Exception:
        logger.exception("Refreshing compliance alert links failed for source %s", source_id)
    # AI GENERATED CODE END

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
        user_ids = {canon_id(item.resolved_assignee_id)} - {None}
        user_ids |= {lookup(c.get('email')) for c in (item.assignee_contributions or [])} - {None}
        if not user_ids:
            user_ids = {lookup(item.assignee_email)} - {None}
        # Nobody owns the ticket: its PM gets the full alert so they can assign it.
        unassigned = not user_ids
        if unassigned:
            user_ids = {lookup(item.pm_email)} - {None}
        else:  # once assigned, the PM's "unassigned" alert is stale
            alerts.filter(data__work_item_id=item.id, data__unassigned=True, is_read=False) \
                .exclude(user_id__in=user_ids).update(is_read=True)
        episode = _open_episode(item)
        severity = 'critical' if item.status_category == 'done' else 'warning'

        for user_id in user_ids:
            failures = all_failures if unassigned else [f for f in all_failures
                                                        if user_id not in qa_ids or f not in TECH_FLAGS]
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
                title=f"{'Unassigned ' if unassigned else ''}Compliance Failure: {item.external_id}",
                message=(f"Work item {item.title} does not meet DMT standards ({severity}): {labels}."
                         + (" It has no assignee; please assign it." if unassigned else "")),
                data={
                    'work_item_id': item.id,
                    'sprint_id': item.sprint_id,
                    'project_id': project_id,
                    'failures': failures,
                    'severity': severity,
                    'episode': episode,
                    'unassigned': unassigned,
                },
            )
            sent += 1
    return sent
