# AI GENERATED CODE START
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, schema_context


class Command(BaseCommand):
    help = ("Re-link compliance alerts to the row the Compliance screen lists (re-imported items, sub-tasks, "
            "current sprint), so clicking an old notification opens it. Every sync does this for its source; "
            "run this once to fix existing alerts now.")

    def add_arguments(self, parser):
        parser.add_argument('--days', type=int, default=30, help='Alerts created in the last N days (bell shows 30).')
        parser.add_argument('--dry-run', action='store_true', help='Only count what would change.')

    def handle(self, *args, days, dry_run, **options):
        from data.compliance_notifications import relink_alerts
        from notifications.models import Notification
        from tenants.models import Tenant

        since = timezone.now() - timedelta(days=days)
        for tenant in Tenant.objects.exclude(schema_name=get_public_schema_name()):
            alerts = Notification.objects.filter(tenant=tenant, created_at__gte=since,
                                                 notification_type=Notification.TYPE_COMPLIANCE_FAILURE)
            total = alerts.count()
            if not total:
                continue
            with schema_context(tenant.schema_name):
                counts = relink_alerts(alerts, dry_run=dry_run)
            summary = ', '.join(f'{reason}: {n}' for reason, n in counts.most_common())
            self.stdout.write(f"{tenant.schema_name}: {total} alerts{' (dry run)' if dry_run else ''} -> {summary}")
# AI GENERATED CODE END
