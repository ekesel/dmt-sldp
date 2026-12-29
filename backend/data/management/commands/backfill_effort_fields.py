# AI GENERATED CODE START
from collections import Counter

from django.core.management.base import BaseCommand
from django_tenants.utils import get_public_schema_name, schema_context

from data.analytics.velocity import EFFORT_FIELDS, effort_fields


class Command(BaseCommand):
    help = ("Fill the planned-effort fields (estimate, time spent, planned start/end date) of stored work items "
            "from their raw payload, the same way a sync now does. Jira's estimate and due date are not in "
            "payloads synced before this change: those fill on the next Jira sync.")

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Only count what would change.')
        parser.add_argument('--source-id', type=int, help='Only this SourceConfiguration id.')
        parser.add_argument('--batch-size', type=int, default=500)

    def handle(self, *args, dry_run, source_id, batch_size, **options):
        from configuration.models import SourceConfiguration
        from data.models import WorkItem
        from tenants.models import Tenant

        for tenant in Tenant.objects.exclude(schema_name=get_public_schema_name()):
            with schema_context(tenant.schema_name):
                sources = SourceConfiguration.objects.all()
                if source_id:
                    sources = sources.filter(id=source_id)
                for source in sources:
                    items = (WorkItem.objects.filter(source_config_id=source.id, deleted_at__isnull=True)
                             .only('id', 'raw_source_data', *EFFORT_FIELDS))
                    pending, filled, total, updated = [], Counter(), 0, 0
                    for item in items.iterator(chunk_size=batch_size):
                        total += 1
                        values = effort_fields(source.source_type, item.raw_source_data, source.config_json)
                        filled.update(name for name, value in values.items() if value is not None)
                        if all(getattr(item, name) == value for name, value in values.items()):
                            continue
                        updated += 1
                        if dry_run:
                            continue
                        for name, value in values.items():
                            setattr(item, name, value)
                        pending.append(item)
                        if len(pending) >= batch_size:
                            WorkItem.objects.bulk_update(pending, EFFORT_FIELDS)
                            pending = []
                    if pending:
                        WorkItem.objects.bulk_update(pending, EFFORT_FIELDS)
                    if not total:
                        continue
                    found = ', '.join(f'{name} {filled[name]}' for name in EFFORT_FIELDS)
                    action = 'would update' if dry_run else 'updated'
                    self.stdout.write(f'{tenant.schema_name} | source {source.id} ({source.source_type}): '
                                      f'{total} items, {action} {updated}. Values found: {found}')
# AI GENERATED CODE END
