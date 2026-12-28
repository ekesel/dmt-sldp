from __future__ import annotations
# AI GENERATED CODE START
import functools
import operator
from django.db import transaction
# AI GENERATED CODE END
from ..models import WorkItem, Sprint, DailyMetric, AIInsight
from django.db.models import Avg, Sum, Count, F, Value
from django.db.models.functions import Coalesce
from .identity_resolver import get_inactive_user_emails_expanded
from django.db import connection
from tenants.models import Tenant
from django.db.models import Q
from configuration.models import SourceConfiguration, Project
from ..models import UserIdentityMapping
from django.contrib.auth import get_user_model
from datetime import timedelta
from homepage.models import Holiday
from configuration.models import Project
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.db.models import Sum, Avg

# Closed-but-not-fixed bug statuses: ClickUp maps them to 'done', but they are not resolved bugs.
NOT_FIXED_BUG_STATUSES = (
    Q(status__iexact='not a bug') | Q(status__iexact='duplicate') | Q(status__iexact='invalid')
    | Q(status__iexact="won't fix") | Q(status__iexact='wontfix') | Q(status__iexact="won't do")
    | Q(status__iexact='closed')  # only bugs moved to Done count as resolved
)

# AI GENERATED CODE START
# Resolved bugs: done only ('Dev Approved' not counted), minus bugs closed without a fix.
RESOLVED_BUGS = Q(item_type__iexact='bug') & Q(status_category='done') & ~NOT_FIXED_BUG_STATUSES
# AI GENERATED CODE END


def resolved_in_sprint(sprint):
    """
    Resolved between the sprint's start and its actual close (planned end if never closed), local days,
    inclusive — how Jira's sprint report counts. A bug carried into a later sprint after it was fixed,
    or fixed after the sprint closed, no longer counts here.
    """
    close = sprint.completed_at or sprint.end_date
    window = Q()
    if sprint.start_date:
        window &= Q(resolved_at__date__gte=timezone.localtime(sprint.start_date).date())
    if close:
        window &= Q(resolved_at__date__lte=timezone.localtime(close).date())
    return window


ADO_CLOSED_DATE = 'raw_source_data__fields__Microsoft.VSTS.Common.ClosedDate'
ADO_STATE_CHANGE_DATE = 'raw_source_data__fields__Microsoft.VSTS.Common.StateChangeDate'


def _dt(value):
    return parse_datetime(value) if isinstance(value, str) else None


def source_metric_rules(source_config_id):
    """
    Per-source overrides in SourceConfiguration.config_json, for boards whose PM counts differently
    from the tool's own done category. VEDA: {"metric_done_statuses": ["Done"],
    "metric_item_types": ["issue"], "cycle_time_start": "created"}. Empty = default rules.
    """
    cfg = SourceConfiguration.objects.filter(id=source_config_id).values_list('config_json', flat=True).first() or {}
    # AI GENERATED CODE START
    # 'Dev Approved' is not done, even where a source's saved rules still list it.
    done = [s for s in cfg.get('metric_done_statuses') or [] if s.strip().lower() != 'dev approved']
    cfg = {**cfg, 'metric_done_statuses': done}
    # AI GENERATED CODE END
    return {k: cfg[k] for k in ('metric_done_statuses', 'metric_item_types', 'cycle_time_start') if cfg.get(k)}


def apply_done_rules(work_items, rules):
    """The source's own done set (status names case-insensitive, item types as stored, lower-case)."""
    statuses = Q()
    for status in rules['metric_done_statuses']:
        statuses |= Q(status__iexact=status)
    done = work_items.filter(statuses)
    if rules.get('metric_item_types'):
        done = done.filter(item_type__in=[t.lower() for t in rules['metric_item_types']])
    return done


def in_sprint(sprint):
    """Items whose sprint is this one, or that also sit in its list (ClickUp carry-over / TIML, see WorkItem.sprints)."""
    members = WorkItem.sprints.through.objects.filter(sprint_id=sprint.id).values('workitem_id')
    return Q(sprint=sprint) | Q(id__in=members)


def counted_done(done_items, sprint, is_clickup):
    """
    ClickUp sprint report rules (matched against OCS Sprint 28-36): not items already done before the sprint
    started (added to a later sprint list after completion), and not 'Closed' (closed without being done).
    A task carried over and done later still counts in every sprint list it sits in, like ClickUp's report
    (OCS bulk-closed Sprint 29/30 work in Sprint 33). Jira/ADO are unchanged: not verified against their reports.
    """
    if not is_clickup:
        return done_items
    if sprint.start_date:
        done_items = done_items.exclude(resolved_at__date__lt=timezone.localtime(sprint.start_date).date())
    # 'Closed' means "not done" only once the workspace has a separate Done status: OCS Sprint 1-2 closed
    # everything as 'Closed', later sprints use 'done' and keep 'Closed' for dropped work.
    # ponytail: per-sprint guess; make it a per-source status setting if a workspace mixes both meanings.
    has_done_status = (WorkItem.objects.filter(in_sprint(sprint), source_config_id=sprint.source_config_id, status_category='done')
                       .exclude(status__iexact='closed').exists())
    if has_done_status:
        done_items = done_items.exclude(status__iexact='closed')
    return done_items


# AI GENERATED CODE START
def main_items():
    """
    Items that carry velocity and compliance on the dashboard and the developer page: no epics, bugs or sub-tasks
    (a sub-task repeats its parent's work). Jira/ADO stories sit under epics; in ClickUp any task with a parent
    (an Epic included) is a subtask.
    """
    clickup = SourceConfiguration.objects.filter(source_type='clickup').values('id')
    under_epic = Q(parent__item_type__in=['epic', 'feature', 'portfolio']) & ~Q(source_config_id__in=clickup)
    return ((Q(parent__isnull=True) | under_epic)
            & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug'))


def done_in_sprint(work_items, sprint, rules, is_clickup):
    """Items counted as done in the sprint: one rule for the dashboard's and each developer's velocity."""
    if rules.get('metric_done_statuses'):
        return apply_done_rules(work_items, rules)
    return counted_done(work_items.filter(status_category='done'), sprint, is_clickup)
# AI GENERATED CODE END


# A PR counts for AI % only if its diff was really analyzed and it added code. Connectors store
# 0% with total_changed_lines=0 when the diff fetch fails, so those must not drag the average down.
ANALYZED_PRS = Q(ai_code_percent__isnull=False, total_changed_lines__gt=0)


# AI GENERATED CODE START
def activity_window(start, end, exact):
    """
    (from, to) for commits, PRs and reviews of a sprint. ClickUp/ADO sprint dates mean whole days (ADO sends the
    last day as 00:00 UTC), so take full local days; otherwise the last day's work is lost. exact=True for Jira:
    its sprints have real start/end times, and the next one can start on the day this one ends.
    """
    if exact:
        return start, end
    return (timezone.localtime(start).replace(hour=0, minute=0, second=0, microsecond=0),
            timezone.localtime(end).replace(hour=23, minute=59, second=59, microsecond=999999))


def email_in(field, emails):
    """Case-insensitive `field__in`: git and GitHub keep the casing the user typed."""
    q = Q(pk__in=[])
    for email in filter(None, emails):
        q |= Q(**{f'{field}__iexact': email})
    return q
# AI GENERATED CODE END


class MetricService:
    @staticmethod
    def _drop_stale_rollups(model, sprint_name, project):
        """Rollup rows are keyed by sprint end date, so every time a sprint's dates were edited
        in Jira/ClickUp a new row was created and the old one stayed — the dashboard then summed
        them (e.g. SM Sprint 22: 0 + 2 + 5 = 7 bugs). Delete rows for this sprint name + project
        whose end date no longer matches any real sprint with that name."""
        from ..models import Sprint
        from configuration.models import SourceConfiguration
        real = Sprint.objects.filter(name=sprint_name)
        if project is not None:
            real = real.filter(source_config_id__in=SourceConfiguration.objects.filter(
                project=project).values_list('id', flat=True))
        valid = {(s.end_date or s.start_date).date() for s in real if (s.end_date or s.start_date)}
        # AI GENERATED CODE START
        if not valid and real.exists():
            valid = {timezone.now().date().replace(month=1, day=1)}  # undated sprint: its row moves every new year
        # AI GENERATED CODE END
        if valid:  # never wipe rows when we cannot tell which date is current
            model.objects.filter(sprint_name=sprint_name, project=project).exclude(sprint_end_date__in=valid).delete()

    @staticmethod
    def calculate_velocity(sprint_id, project_id=None):
        
        # Base query
        completed_items = WorkItem.objects.filter(sprint_id=sprint_id, status_category='done')
        
        # Apply project-specific filtering if project_id is provided
        active_sources = SourceConfiguration.objects.filter(is_active=True)
        if project_id:
            active_sources = active_sources.filter(project_id=project_id)
            source_conf_ids = active_sources.values_list('id', flat=True)
            completed_items = completed_items.filter(source_config_id__in=source_conf_ids)

        # Apply active folder filtering if configured
        # AI GENERATED CODE START
        # ClickUp scope (folder) no longer filters metrics: bugs live in other folders (e.g. QA lists).
        active_sources_with_folders = active_sources.exclude(config_json__active_folder_id__isnull=True).exclude(source_type='clickup')
        # AI GENERATED CODE END
        if active_sources_with_folders.exists():
            filters = Q()
            for source in active_sources_with_folders:
                folder_id = source.config_json.get('active_folder_id')
                if not folder_id: continue
                
                if source.source_type == 'clickup':
                    filters |= Q(source_config_id=source.id, raw_source_data__list__id=folder_id) | \
                               Q(source_config_id=source.id, raw_source_data__folder__id=folder_id)
                elif source.source_type in ['azure_devops', 'azure_boards']:
                    full_scope_name = source.config_json.get('active_folder_name', '')
                    scope_segments = [s.strip() for s in full_scope_name.split('/') if s.strip()]
                    
                    folder_filters = Q()
                    for segment in scope_segments:
                        folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': segment}) | \
                                         Q(raw_source_data__fields__contains={'System.IterationPath': segment})
                    
                    folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': full_scope_name}) | \
                                      Q(raw_source_data__fields__contains={'System.IterationPath': full_scope_name})
                    
                    filters |= Q(source_config_id=source.id) & folder_filters
            
            # Combine: Items must either belong to a source WITHOUT an active folder, OR match the active folder filter
            sources_with_folders = active_sources_with_folders.values_list('id', flat=True)
            completed_items = completed_items.filter(
                ~Q(source_config_id__in=sources_with_folders) | filters
            )

        total_points = completed_items.aggregate(total=Sum('story_points'))['total'] or 0
        return {
            'total_points': total_points,
            'item_count': completed_items.count()
        }

    @staticmethod
    def holiday_dates():
        try:
            return set(Holiday.objects.values_list('date', flat=True))
        except Exception:
            return set()

    @staticmethod
    def working_days(start, resolved, holiday_dates):
        """Working days after the start day up to the done day (Mon -> Tue = 1, same day = 0); None if done before start."""
        curr_date = timezone.localtime(start).date()
        end_date = timezone.localtime(resolved).date()
        if curr_date > end_date:
            return None
        days = 0
        step = curr_date + timedelta(days=1)
        while step <= end_date:
            if step.weekday() < 5 and step not in holiday_dates:
                days += 1
            step += timedelta(days=1)
        return days

    # Jira's own resolution date (first resolution), read from the raw issue.
    FIRST_RESOLUTION = 'raw_source_data__fields__resolutiondate'

    @staticmethod
    def cycle_end(resolved, first_resolution):
        """
        Cycle time end: Jira's resolutiondate (first resolution, as Jira reports cycle time) — SM moves Done
        issues through deployment back into Done on release day, which resolved_at (last Done move) picks up.
        Other tools have no such field and use resolved_at.
        """
        return (parse_datetime(first_resolution) if isinstance(first_resolution, str) else None) or resolved

    @staticmethod
    def calculate_cycle_time(items_qs, from_created=False):
        """
        Average cycle time in working days (weekends & holidays excluded), same as ClickUp:
        working days elapsed after the start day up to the done day (Mon -> Tue = 1, same day = 0).
        Items without a start date are skipped — created -> done is lead time, not cycle time.
        from_created (per-source 'cycle_time_start': 'created', ADO): created -> ADO close date, as the
        VEDA PM board counts it. items_qs is then already the source's own done set, so no
        status_category filter — 'Dev Approved' can sit outside ADO's done category.
        """
        if from_created:
            rows = items_qs.values_list('created_at', 'resolved_at', ADO_CLOSED_DATE, ADO_STATE_CHANGE_DATE)
            spans = [(created, _dt(closed) or _dt(changed) or resolved) for created, resolved, closed, changed in rows]
        else:
            rows = items_qs.filter(status_category='done', resolved_at__isnull=False, started_at__isnull=False) \
                .values_list('started_at', 'resolved_at', MetricService.FIRST_RESOLUTION)
            spans = [(start, MetricService.cycle_end(resolved, first)) for start, resolved, first in rows]
        if not spans:
            return 0

        holiday_dates = MetricService.holiday_dates()
        durations = [
            d for d in (MetricService.working_days(start, end, holiday_dates) for start, end in spans if start and end)
            if d is not None
        ]

        if not durations:
            return 0

        return round(sum(durations) / len(durations), 1)

    @staticmethod
    def populate_sprint_metrics(sprint_id):
        """
        Calculate and persist metrics for a specific sprint, both globally and per project.
        """
        from ..models import SprintMetrics, WorkItem, Sprint
        from configuration.models import Project, SourceConfiguration
        from django.db.models import Sum, Count, Q
        
        sprint = Sprint.objects.get(id=sprint_id)
        if not sprint.end_date:
            # Final fallback: use start_date if available, or Jan 1st of current year.
            # This ensures idempotency (same date every sync) for undated sprints.
            sprint_end = sprint.start_date or timezone.now().replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            sprint_end = sprint.end_date
            
        if not sprint.start_date:
            sprint_start = sprint_end - timezone.timedelta(days=14)
        else:
            sprint_start = sprint.start_date
            
        projects = list(Project.objects.all()) + [None] # All projects + Global (None)
        # Bugs Resolved uses the sprint's date window for Jira sprints only (see resolved_in_sprint).
        is_jira_sprint = SourceConfiguration.objects.filter(id=sprint.source_config_id, source_type='jira').exists()
        is_clickup_sprint = SourceConfiguration.objects.filter(id=sprint.source_config_id, source_type='clickup').exists()
        rules = source_metric_rules(sprint.source_config_id)
        
        results = []
        for project in projects:
            # 1. Base query for this sprint — exclude sub-tasks and epics/features to avoid double-counting
            # AI GENERATED CODE START
            work_items = WorkItem.objects.filter(main_items()).filter(in_sprint(sprint))
            # AI GENERATED CODE END
            
            # Apply project and folder filtering
            if project:
                sources = SourceConfiguration.objects.filter(project=project)
                source_conf_ids = sources.values_list('id', flat=True)
                work_items = work_items.filter(source_config_id__in=source_conf_ids)
                
                # Active Folder Filtering
                filters = Q()
                has_folder_filters = False
                for source in sources:
                    config = source.config_json or {}
                    folder_id = config.get('active_folder_id')
                    # AI GENERATED CODE START
                    # ClickUp scope (folder) no longer filters metrics: bugs live in other folders (e.g. QA lists).
                    if not folder_id or source.source_type == 'clickup': continue
                    # AI GENERATED CODE END
                    has_folder_filters = True
                    
                    if source.source_type == 'clickup':
                        filters |= Q(source_config_id=source.id, raw_source_data__list__id=folder_id) | \
                                   Q(source_config_id=source.id, raw_source_data__folder__id=folder_id)
                    elif source.source_type in ['azure_devops', 'azure_boards']:
                        # Robust ADO logic: Check if any segment of the Area/Iteration Path matches the scope name
                        # or if the scope name matches the path. This handles "VEDA / VEDA Team" vs "VEDA"
                        full_scope_name = config.get('active_folder_name', '')
                        scope_segments = [s.strip() for s in full_scope_name.split('/') if s.strip()]
                        
                        folder_filters = Q()
                        for segment in scope_segments:
                            folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': segment}) | \
                                             Q(raw_source_data__fields__contains={'System.IterationPath': segment})
                        
                        # Also include the full name as a fallback
                        folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': full_scope_name}) | \
                                          Q(raw_source_data__fields__contains={'System.IterationPath': full_scope_name})
                        
                        filters |= Q(source_config_id=source.id) & folder_filters
                
                if has_folder_filters:
                    sources_with_folders = sources.filter(
                        config_json__active_folder_id__isnull=False
                    # AI GENERATED CODE START
                    ).exclude(config_json__active_folder_id='').exclude(source_type='clickup').values_list('id', flat=True)
                    # AI GENERATED CODE END
                    work_items = work_items.filter(
                        ~Q(source_config_id__in=sources_with_folders) | filters
                    )
            
            if project is not None:
                # Existence check must include ALL item types (bugs included) — work_items above
                # excludes bugs via story_filter, so a bug-only sprint would otherwise be skipped
                # and its SprintMetrics row (incl. bugs_completed) would never get created/updated.
                all_items_qs = WorkItem.objects.filter(in_sprint(sprint), source_config_id__in=source_conf_ids)
                if has_folder_filters:
                    all_items_qs = all_items_qs.filter(~Q(source_config_id__in=sources_with_folders) | filters)
                # The project's own sprint still gets a row when empty, so it shows as 0 in the graph
                # like a sprint with items but no points (else it vanished). ClickUp syncs sprint lists
                # from every folder, so a folder-filtered ClickUp source can't tell its own empty sprint.
                # Finished status is 'completed' for ADO/ClickUp, 'closed' for Jira.
                # AI GENERATED CODE START
                clickup_scoped = [s.id for s in sources if s.source_type == 'clickup' and (s.config_json or {}).get('active_folder_id')]
                own_sprint = (sprint.status in ('active', 'completed', 'closed') and sources.filter(id=sprint.source_config_id)
                              .exclude(id__in=clickup_scoped).exists())
                # AI GENERATED CODE END
                if not own_sprint and not all_items_qs.exists():
                    # AI GENERATED CODE START
                    # A row left from a source that was deleted or moved to another project: nothing of this project
                    # is in any sprint of that name, so the dashboard was showing another project's sprint.
                    if not (Sprint.objects.filter(name=sprint.name, source_config_id__in=source_conf_ids).exists()
                            or WorkItem.objects.filter(Q(sprint__name=sprint.name) | Q(sprints__name=sprint.name),
                                                       source_config_id__in=source_conf_ids).exists()):
                        SprintMetrics.objects.filter(sprint_name=sprint.name, project=project).delete()
                    # AI GENERATED CODE END
                    continue # Skip projects with no items of any type in this sprint

            # AI GENERATED CODE START
            completed_items = done_in_sprint(work_items, sprint, rules, is_clickup_sprint)
            # AI GENERATED CODE END

            # 2. Velocity & Points
            points_stats = completed_items.aggregate(total_points=Sum('story_points'))
            velocity = points_stats['total_points'] or 0
            
            # 3. Throughput & Bugs (query all sprint work_items directly for bugs so ~Q(item_type__iexact='bug') in story_filter doesn't exclude them)
            all_sprint_items = WorkItem.objects.filter(in_sprint(sprint))
            if project:
                all_sprint_items = all_sprint_items.filter(source_config_id__in=source_conf_ids)
                if has_folder_filters:
                    all_sprint_items = all_sprint_items.filter(
                        ~Q(source_config_id__in=sources_with_folders) | filters
                    )
            
            done_bugs = all_sprint_items.filter(RESOLVED_BUGS)
            # ponytail: Jira only. ClickUp/ADO bugs are often bulk-closed weeks after the sprint
            # (40 Tatva bugs share one resolved date), so the window would zero them out.
            if is_jira_sprint:
                done_bugs = done_bugs.filter(resolved_in_sprint(sprint))
            else:
                done_bugs = counted_done(done_bugs, sprint, is_clickup_sprint)
            completed_bugs = done_bugs.count()
            completed_stories = completed_items.filter(item_type__iexact='story').count()
            
            # 4. Compliance (Standardized to ALL work items for dashboard consistency)
            total_count = work_items.count()
            compliant_count = work_items.filter(dmt_compliant=True).count()
            compliance_rate = (compliant_count / total_count * 100) if total_count > 0 else 0
            
            # 5. Quality
            defects = all_sprint_items.filter(item_type__iexact='bug').count()
            
            # 6. Cycle Time
            avg_cycle_time = MetricService.calculate_cycle_time(
                completed_items, from_created=rules.get('cycle_time_start') == 'created')

            # 7. AI Usage (Rollup from WorkItems and PRs)
            avg_ai_usage = work_items.filter(ai_usage_percent__gt=0).aggregate(avg=Avg('ai_usage_percent'))['avg'] or 0
            
            # Objective AI from PRs in this project/sprint
            from ..models import PullRequest
            pr_filter = Q(created_at__range=(sprint_start, sprint_end))
            if project:
                # source_conf_ids is only meaningful for a real project — for the Global (project=None)
                # entry it would otherwise leak the last project processed by this loop, since it's
                # never reset outside the `if project:` block above.
                pr_filter &= Q(source_config_id__in=source_conf_ids)
            avg_code_ai = PullRequest.objects.filter(pr_filter & ANALYZED_PRS).aggregate(avg=Avg('ai_code_percent'))['avg'] or 0

            MetricService._drop_stale_rollups(SprintMetrics, sprint.name, project)
            metrics_obj, created = SprintMetrics.objects.update_or_create(
                sprint_name=sprint.name,
                sprint_end_date=sprint_end.date(),
                project=project,
                defaults={
                    'sprint_start_date': timezone.localtime(sprint_start).date(),
                    'total_story_points_completed': velocity,
                    'velocity': velocity,
                    'items_completed': completed_items.count(),
                    'stories_completed': completed_stories,
                    'bugs_completed': completed_bugs,
                    'total_items': total_count,
                    'compliant_items': compliant_count,
                    'compliance_rate_percent': round(compliance_rate, 2),
                    'defects_found_post_release': defects,
                    'avg_cycle_time_days': avg_cycle_time,
                    'ai_usage_percent': avg_ai_usage,
                    'code_ai_usage_percent': avg_code_ai,
                }
            )
            results.append(metrics_obj)
            
        return results

    @staticmethod
    def get_dashboard_summary(project_id=None, start_date=None, end_date=None, sprint_names=None):
        from ..models import SprintMetrics, AIInsight
        from django.db import connection
        from tenants.models import AuditLog
        from configuration.models import SourceConfiguration

        if project_id in ['null', 'undefined', '']:
            project_id = None
        if start_date in ['null', 'undefined', '']:
            start_date = None
        if end_date in ['null', 'undefined', '']:
            end_date = None

        if connection.schema_name == 'public':
            return {
                'compliance_rate': 0,
                'active_sprint': None,
                'avg_cycle_time': 0,
                'bugs_resolved': 0,
                'latest_insight': None,
                'api_requests_count': AuditLog.objects.count()
            }

        sprints_qs = SprintMetrics.objects.order_by('-sprint_end_date')

        if project_id and sprint_names:
            # Explicit sprint selection overrides the date window; averages run over just these sprints.
            start_date = end_date = None
            last_5_metrics = list(SprintMetrics.objects.filter(
                project_id=project_id, sprint_name__in=sprint_names).order_by('-sprint_end_date'))
        elif project_id:
            # Only completed sprints; the running sprint would show partial numbers.
            sprints_qs = SprintMetrics.objects.filter(project_id=project_id, sprint_end_date__lt=timezone.localdate()).order_by('-sprint_end_date')
            if start_date:
                sprints_qs = sprints_qs.filter(sprint_end_date__gte=start_date)
            if end_date:
                sprints_qs = sprints_qs.filter(sprint_end_date__lte=end_date)
            last_5_metrics = list(sprints_qs) if (start_date or end_date) else list(sprints_qs[:5])
        else:
            # When viewing global dashboard (all projects), gather the last 5 sprints for EVERY project
            # so bugs_resolved sums all bugs resolved across each project's last 5 sprints,
            # and velocities/cycle times average appropriately across all projects' recent sprints.
            
            projects = Project.objects.all()
            last_5_metrics = []
            
            for proj in projects:
                proj_qs = SprintMetrics.objects.filter(project=proj, sprint_end_date__lt=timezone.localdate()).order_by('-sprint_end_date')
                if start_date:
                    proj_qs = proj_qs.filter(sprint_end_date__gte=start_date)
                if end_date:
                    proj_qs = proj_qs.filter(sprint_end_date__lte=end_date)
                
                last_5_metrics.extend(list(proj_qs[:5]) if not (start_date or end_date) else list(proj_qs))
            
            # If no per-project SprintMetrics exist, fallback to project__isnull=True metrics
            if not last_5_metrics:
                global_qs = SprintMetrics.objects.filter(project__isnull=True, sprint_end_date__lt=timezone.localdate()).order_by('-sprint_end_date')
                if start_date:
                    global_qs = global_qs.filter(sprint_end_date__gte=start_date)
                if end_date:
                    global_qs = global_qs.filter(sprint_end_date__lte=end_date)
                last_5_metrics = list(global_qs[:5]) if not (start_date or end_date) else list(global_qs)
        
        latest_insight_qs = AIInsight.objects.order_by('-created_at')
        if project_id:
            latest_insight_qs = latest_insight_qs.filter(project_id=project_id)
        else:
            latest_insight_qs = latest_insight_qs.filter(project__isnull=True)
            
        latest_insight = latest_insight_qs.first()
        
        now = timezone.localdate()

        # Rule: If start_date is selected but end_date is missing, automatically set end_date to today
        if start_date and not end_date:
            end_date = now.strftime('%Y-%m-%d')

        # If date filtering is active, compute metrics dynamically directly from WorkItems in the date window
        if start_date or end_date:
            work_items_qs = WorkItem.objects.all()
            if project_id:
                source_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
                work_items_qs = work_items_qs.filter(source_config_id__in=source_ids)

            # Items are placed in the window by when they were resolved (updated_at if never resolved).
            # The old OR across resolved/updated/created matched any item touched after start_date,
            # which inflated totals far beyond the sprint (e.g. 674 SP vs 230 SP in ClickUp).
            from django.db.models.functions import Coalesce
            work_items_qs = work_items_qs.annotate(ref_date=Coalesce('resolved_at', 'updated_at'))
            if start_date:
                work_items_qs = work_items_qs.filter(ref_date__date__gte=start_date)
            if end_date:
                work_items_qs = work_items_qs.filter(ref_date__date__lte=end_date)

            # Compliance, points and cycle time use stories only (no subtasks, bugs, epics/features) —
            # the same rule as the sprint rollup, so applying a date filter doesn't change the formula.
            story_items = work_items_qs.filter(
                (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio']))
                & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')
            )
            total_items = story_items.count()
            done_items = work_items_qs.filter(status_category='done')
            compliant_items = story_items.filter(dmt_compliant=True).count()
            compliance_rate = (compliant_items / total_items * 100) if total_items > 0 else 0

            total_pts = story_items.filter(status_category='done').aggregate(pts=Sum('story_points'))['pts'] or 0
            bugs_resolved = work_items_qs.filter(RESOLVED_BUGS).count()
            avg_ai = story_items.filter(ai_usage_percent__gt=0).aggregate(avg=Avg('ai_usage_percent'))['avg'] or 0
            avg_cycle = MetricService.calculate_cycle_time(story_items)

            return {
                'compliance_rate': round(compliance_rate, 2),
                'velocity': round(total_pts, 1),
                'ai_usage_percent': round(avg_ai, 1),
                'code_ai_usage_percent': 0,
                'active_sprint': {
                    'total_points': round(total_pts, 1),
                    'item_count': done_items.count()
                },
                'avg_cycle_time': round(avg_cycle, 1),
                'bugs_resolved': bugs_resolved,
                'latest_insight': {
                    'id': latest_insight.id,
                    'summary': latest_insight.summary,
                    'suggestions': latest_insight.suggestions
                } if latest_insight else None,
                'api_requests_count': AuditLog.objects.count()
            }

        if last_5_metrics:
            # Calculate averages across the last 5 (or fewer if not available)
            total_velocity = sum(m.velocity or 0 for m in last_5_metrics)
            total_items = sum(m.items_completed or 0 for m in last_5_metrics)
            total_bugs = sum(m.bugs_completed or 0 for m in last_5_metrics)
            count = len(last_5_metrics)
            
            avg_velocity = total_velocity / count
            avg_items = total_items / count
            # Cycle time: skip sprints with nothing finished (stored as 0/None) and weight by items
            # completed, so an empty sprint doesn't drag the average down.
            cycle_rows = [(m.avg_cycle_time_days, m.items_completed or 0) for m in last_5_metrics if m.avg_cycle_time_days]
            cycle_weight = sum(n for _, n in cycle_rows)
            if cycle_weight:
                avg_cycle_time = sum(c * n for c, n in cycle_rows) / cycle_weight
            else:
                avg_cycle_time = sum(c for c, _ in cycle_rows) / len(cycle_rows) if cycle_rows else 0
            
            # Weighted over the same sprints as the other cards (project: its last 5 / selected sprints;
            # All Projects: every project's last 5): Σcompliant ÷ Σtotal. Previously a single project
            # showed only its latest sprint.
            sum_total = sum(m.total_items or 0 for m in last_5_metrics)
            sum_compliant = sum(m.compliant_items or 0 for m in last_5_metrics)
            compliance_rate = (sum_compliant / sum_total * 100) if sum_total > 0 else 0
            avg_ai_usage = sum(m.ai_usage_percent or 0 for m in last_5_metrics) / count
            avg_code_ai = sum(m.code_ai_usage_percent or 0 for m in last_5_metrics) / count
            
            return {
                'compliance_rate': round(compliance_rate, 2),
                'velocity': round(avg_velocity, 1) if avg_velocity is not None else 0,
                'ai_usage_percent': round(avg_ai_usage, 1),
                'code_ai_usage_percent': round(avg_code_ai, 1),
                'active_sprint': {
                    'total_points': round(avg_velocity, 1) if avg_velocity is not None else 0,
                    'item_count': round(avg_items, 1) if avg_items is not None else 0
                },
                'avg_cycle_time': round(avg_cycle_time, 1) if avg_cycle_time is not None else 0,
                'bugs_resolved': total_bugs,
                'latest_insight': {
                    'id': latest_insight.id,
                    'summary': latest_insight.summary,
                    'suggestions': latest_insight.suggestions
                } if latest_insight else None,
                'api_requests_count': AuditLog.objects.count()
            }

        
        # Fallback to dynamic if no SprintMetrics
        sprints = Sprint.objects.exclude(status='backlog')
        total_items_qs = WorkItem.objects.all()
        if project_id:
            source_config_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
            total_items_qs = total_items_qs.filter(source_config_id__in=source_config_ids)
            # Scope the fallback sprint list to this project too — otherwise it picks the
            # globally most recent 5 sprints, which may not include any of this project's sprints.
            sprints = sprints.filter(source_config_id__in=source_config_ids)
        compliance_qs = total_items_qs
        if project_id and sprint_names:
            # Picked sprint(s) with no rollup row yet (e.g. the running sprint before its first rollup): count
            # those sprints' stories the way populate_sprint_metrics does, not every item the project ever had.
            picked = Sprint.objects.filter(name__in=sprint_names, source_config_id__in=source_config_ids)
            in_picked = Q(pk__in=[])
            stories = Q(pk__in=[])
            for s in picked:
                is_clickup = SourceConfiguration.objects.filter(id=s.source_config_id, source_type='clickup').exists()
                top_level = Q(parent__isnull=True) if is_clickup else Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio'])
                in_picked |= in_sprint(s)
                stories |= in_sprint(s) & top_level
            total_items_qs = total_items_qs.filter(in_picked).distinct()
            compliance_qs = total_items_qs.filter(stories).exclude(item_type__in=['epic', 'feature', 'portfolio']).exclude(item_type__iexact='bug')
            sprints = picked
        sprints = sprints.order_by('-end_date')[:5]

        total_count = compliance_qs.count()
        compliant_count = compliance_qs.filter(dmt_compliant=True).count()
        
        # Calculate dynamic average velocity if metrics missing
        dynamic_velocities = []
        total_bugs_dynamic = 0
        for s in sprints:
            v = MetricService.calculate_velocity(s.id, project_id=project_id)
            dynamic_velocities.append(v)
            # Add bugs completed in this sprint
            sprint_items = total_items_qs.filter(sprint=s)
            total_bugs_dynamic += sprint_items.filter(RESOLVED_BUGS).count()
        
        if dynamic_velocities:
            avg_points = sum(v['total_points'] for v in dynamic_velocities) / len(dynamic_velocities)
            avg_count = sum(v['item_count'] for v in dynamic_velocities) / len(dynamic_velocities)
            avg_cycle_time = MetricService.calculate_cycle_time(total_items_qs) # Global avg
        else:
            avg_points = 0
            avg_count = 0
            avg_cycle_time = 0
        
        return {
            'compliance_rate': (compliant_count / total_count * 100) if total_count > 0 else 0,
            'ai_usage_percent': total_items_qs.filter(ai_usage_percent__gt=0).aggregate(avg=Avg('ai_usage_percent'))['avg'] or 0,
            'code_ai_usage_percent': 0, # Fallback doesn't support deep PR analysis yet
            'active_sprint': {
                'total_points': round(avg_points, 1),
                'item_count': round(avg_count, 1)
            },
            'avg_cycle_time': avg_cycle_time,
            'bugs_resolved': total_bugs_dynamic,
            'latest_insight': {
                'id': latest_insight.id,
                'summary': latest_insight.summary,
                'suggestions': latest_insight.suggestions
            } if latest_insight else None,
            'api_requests_count': AuditLog.objects.count()
        }
    @staticmethod
    # AI GENERATED CODE START
    @transaction.atomic  # old rows are deleted first: an error, or a page opened meanwhile, must not see them gone
    # AI GENERATED CODE END
    def populate_developer_metrics(sprint_id):
        """
        Calculate and persist metrics for each developer in a specific sprint.
        Accounts for developers working across multiple projects.
        """
        from ..models import DeveloperMetrics, WorkItem, Sprint, PullRequest, PullRequestReviewer, Commit
        from configuration.models import Project, SourceConfiguration
        from django.db.models import Sum, Count, Q, Avg
        from .identity_resolver import IdentityResolver

        # Load identity mappings for resolution
        resolver = IdentityResolver()
        resolver.load()
        
        sprint = Sprint.objects.get(id=sprint_id)
        if not sprint.end_date:
            sprint_end = sprint.start_date or timezone.now().replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            sprint_end = sprint.end_date
            
        if not sprint.start_date:
            sprint_start = sprint_end - timezone.timedelta(days=14)
        else:
            sprint_start = sprint.start_date
            
        
        
        # A Sprint belongs to a specific source_config, which belongs to a specific Project.
        source_config = SourceConfiguration.objects.filter(id=sprint.source_config_id).first()
        if source_config and source_config.project:
            # AI GENERATED CODE START
            # Two sources of one project can both have a "Sprint 1": same end date = one row, computed over both;
            # other end dates = separate rows, so only this date's rows (and dates no sprint has any more) go.
            same_name = Sprint.objects.filter(
                name=sprint.name,
                source_config_id__in=SourceConfiguration.objects.filter(project=source_config.project).values_list('id', flat=True),
            )
            siblings = [sprint] + [s for s in same_name if s.id != sprint.id
                                   and (s.end_date or s.start_date) and (s.end_date or s.start_date).date() == sprint_end.date()]
            old_rows = DeveloperMetrics.objects.filter(sprint_name=sprint.name, project=source_config.project)
            if any(s.end_date or s.start_date for s in same_name):
                old_rows = old_rows.filter(sprint_end_date=sprint_end.date())
                MetricService._drop_stale_rollups(DeveloperMetrics, sprint.name, source_config.project)
            old_rows.delete()
            # AI GENERATED CODE END
            projects = [source_config.project]
        else:
            # AI GENERATED CODE START
            # No source on the sprint, or its source was deleted: only the projects that have items in it.
            # Deleting by name alone wiped the same-named sprint ("Sprint 1") of every other project.
            item_sources = WorkItem.objects.filter(in_sprint(sprint)).values_list('source_config_id', flat=True).distinct()
            projects = list(Project.objects.filter(sources__id__in=list(item_sources)).distinct())
            DeveloperMetrics.objects.filter(
                sprint_name=sprint.name, sprint_end_date=sprint_end.date(), project__in=projects
            ).delete()
            siblings = [sprint]
            # AI GENERATED CODE END

        # AI GENERATED CODE START
        source_types = dict(SourceConfiguration.objects.values_list('id', 'source_type'))
        sprint_items = functools.reduce(operator.or_, (in_sprint(s) for s in siblings))
        sprint_start = min([sprint_start] + [s.start_date for s in siblings if s.start_date])
        window = activity_window(sprint_start, sprint_end, exact=all(source_types.get(s.source_config_id) == 'jira' for s in siblings))
        # AI GENERATED CODE END

        tenant = Tenant.objects.filter(schema_name=connection.schema_name).first()
        inactive_emails = set(get_inactive_user_emails_expanded(tenant=tenant))
        # AI GENERATED CODE START
        # Story points split by planned effort (velocity.py), each same-name sprint by its own source, for sources
        # with velocity_approved_statuses; None = the points loop below. Keys are lower-case canonical emails.
        from .velocity import effort_velocity
        effort_points = None
        if source_config and source_config.project:
            sibling_sources = SourceConfiguration.objects.in_bulk({s.source_config_id for s in siblings})
            for s in siblings:
                sprint_points = effort_velocity(s, sibling_sources.get(s.source_config_id), resolver)
                if sprint_points is not None:
                    effort_points = effort_points if effort_points is not None else {}
                    for email, value in sprint_points.items():
                        effort_points[email.lower()] = effort_points.get(email.lower(), 0) + value
        # AI GENERATED CODE END

        
        results = []

        for project in projects:
            source_conf_ids = SourceConfiguration.objects.filter(project=project).values_list('id', flat=True)
            
            # 1. Collect developer emails from all work items in this sprint
            raw_emails = set(WorkItem.objects.filter(
                # AI GENERATED CODE START
                sprint_items,
                # AI GENERATED CODE END
                source_config_id__in=source_conf_ids,
            ).values_list('assignee_email', flat=True).distinct())

            # Also include developers who appear as sub-task contributors
            for contrib_item in WorkItem.objects.filter(
                # AI GENERATED CODE START
                sprint_items,
                # AI GENERATED CODE END
                source_config_id__in=source_conf_ids,
            ).exclude(assignee_contributions=[]).only('assignee_contributions'):
                for c in (contrib_item.assignee_contributions or []):
                    if c.get('email'):
                        raw_emails.add(c['email'])
            # AI GENERATED CODE START
            # Sub-task assignees of approved items: their sub-tasks may sit in no sprint (ClickUp).
            if effort_points:
                raw_emails.update(effort_points)
            # AI GENERATED CODE END


            # Include developers with PR activity (authored PRs or PR reviews) during this sprint
            all_project_source_ids = list(SourceConfiguration.objects.filter(project=project).values_list('id', flat=True))
            if sprint.start_date and sprint.end_date:
                pr_authors = PullRequest.objects.filter(
                    # AI GENERATED CODE START
                    Q(created_at__range=window) | Q(merged_at__range=window),
                    # AI GENERATED CODE END
                    source_config_id__in=all_project_source_ids,
                ).values_list('author_email', flat=True).distinct()
                raw_emails.update(e for e in pr_authors if e)

                pr_reviewers = PullRequestReviewer.objects.filter(
                    pull_request__source_config_id__in=all_project_source_ids,
                    # AI GENERATED CODE START
                    reviewed_at__range=window,
                    # AI GENERATED CODE END
                ).values_list('reviewer_email', flat=True).distinct()
                raw_emails.update(e for e in pr_reviewers if e)

            # Map raw emails to canonical emails: canonical_email -> set of raw_emails
            # AI GENERATED CODE START
            # Casing differences are the same person (a second row would double their numbers).
            by_key = {}
            for e in raw_emails:
                if e:
                    by_key.setdefault(resolver.resolve(e).lower(), set()).add(e)
            canonical_to_raw = {}
            for key, raws in by_key.items():
                names = {resolver.resolve(e) for e in raws}
                mapped = {resolver.resolve(e) for e in raws if resolver.resolve(e) != e}
                canonical = min(mapped) if mapped else (names.pop() if len(names) == 1 else key)
                canonical_to_raw[canonical] = raws
            # AI GENERATED CODE END

            for canonical_email, raw_aliases_list in canonical_to_raw.items():
                aliases = list(set(raw_aliases_list) | set(resolver.all_aliases(canonical_email)))
                # AI GENERATED CODE START
                if canonical_email.lower() in inactive_emails:
                    continue
                # AI GENERATED CODE END
                
                # Apply project and folder filtering
                sources = SourceConfiguration.objects.filter(project=project)
                source_conf_ids = sources.values_list('id', flat=True)

                # Get tasks where developer is either the direct assignee OR a contributor
                contrib_filter = Q(assignee_email__in=aliases)
                for email in aliases:
                    contrib_filter |= Q(assignee_contributions__contains=[{'email': email}])

                base_work_items = WorkItem.objects.filter(
                    contrib_filter,
                    # AI GENERATED CODE START
                    sprint_items,
                    # AI GENERATED CODE END
                    source_config_id__in=source_conf_ids,
                )
                # AI GENERATED CODE START
                # Bugs: also the ones they share as a later ClickUp assignee (raw `assignees`), like ClickUp counts.
                # Only resolved bugs, same rule as the dashboard Bugs KPI.
                bug_filter = contrib_filter
                for email in aliases:
                    bug_filter |= Q(raw_source_data__assignees__contains=[{'email': email}])
                dev_bugs = WorkItem.objects.filter(
                    bug_filter, RESOLVED_BUGS, sprint_items, source_config_id__in=source_conf_ids,
                )
                # AI GENERATED CODE END
                # AI GENERATED CODE START
                dev_work_items = base_work_items.filter(main_items())
                # AI GENERATED CODE END
                
                # Active Folder Filtering
                filters = Q()
                has_folder_filters = False
                for source in sources:
                    config = source.config_json or {}
                    folder_id = config.get('active_folder_id')
                    # AI GENERATED CODE START
                    # ClickUp scope (folder) no longer filters metrics: bugs live in other folders (e.g. QA lists).
                    if not folder_id or source.source_type == 'clickup': continue
                    # AI GENERATED CODE END
                    has_folder_filters = True
                    
                    if source.source_type == 'clickup':
                        filters |= Q(source_config_id=source.id, raw_source_data__list__id=folder_id) | \
                                   Q(source_config_id=source.id, raw_source_data__folder__id=folder_id)
                    elif source.source_type in ['azure_devops', 'azure_boards']:
                        full_scope_name = config.get('active_folder_name', '')
                        scope_segments = [s.strip() for s in full_scope_name.split('/') if s.strip()]
                        
                        folder_filters = Q()
                        for segment in scope_segments:
                            folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': segment}) | \
                                             Q(raw_source_data__fields__contains={'System.IterationPath': segment})
                        
                        folder_filters |= Q(raw_source_data__fields__contains={'System.AreaPath': full_scope_name}) | \
                                          Q(raw_source_data__fields__contains={'System.IterationPath': full_scope_name})
                        
                        filters |= Q(source_config_id=source.id) & folder_filters
                
                if has_folder_filters:
                    sources_with_folders = sources.filter(
                        config_json__active_folder_id__isnull=False
                    # AI GENERATED CODE START
                    ).exclude(config_json__active_folder_id='').exclude(source_type='clickup').values_list('id', flat=True)
                    # AI GENERATED CODE END
                    base_work_items = base_work_items.filter(
                        ~Q(source_config_id__in=sources_with_folders) | filters
                    )
                    dev_work_items = dev_work_items.filter(
                        ~Q(source_config_id__in=sources_with_folders) | filters
                    )
                    # AI GENERATED CODE START
                    dev_bugs = dev_bugs.filter(~Q(source_config_id__in=sources_with_folders) | filters)
                    # AI GENERATED CODE END
                
                # Expand aliases to include all known identities (e.g. ADO email, GitHub login username, no-reply emails)
                
                User = get_user_model()
                
                user_mapping = UserIdentityMapping.objects.filter(canonical_email=canonical_email).first()
                user_obj = User.objects.filter(email__iexact=canonical_email).first()
                
                additional_identities = []
                if user_mapping:
                    if user_mapping.canonical_name:
                        additional_identities.append(user_mapping.canonical_name)
                    from .identity_resolver import mapping_identities
                    additional_identities.extend(mapping_identities(user_mapping.source_identities))
                if user_obj:
                    if user_obj.username:
                        additional_identities.append(user_obj.username)
                    if user_obj.get_full_name():
                        additional_identities.append(user_obj.get_full_name())
                        
                all_known_aliases = list(set(resolver.all_aliases(canonical_email)) | set(aliases) | set(additional_identities))

                all_project_source_ids = list(SourceConfiguration.objects.filter(project=project).values_list('id', flat=True))

                # AI GENERATED CODE START
                author_prs = PullRequest.objects.filter(
                    email_in('author_email', all_known_aliases) | email_in('resolved_author__email', all_known_aliases),
                    source_config_id__in=all_project_source_ids,
                )
                dev_prs = author_prs.filter(created_at__range=window)
                # AI GENERATED CODE END

                # Calculate stats — use contribution SP for multi-assignee items
                # AI GENERATED CODE START
                # Each same-name sprint by its own tool's rules; keyed by id so an item in both counts once.
                completed_items = list({
                    wi.id: wi for s in siblings
                    for wi in done_in_sprint(dev_work_items.filter(in_sprint(s)), s, source_metric_rules(s.source_config_id),
                                             source_types.get(s.source_config_id) == 'clickup')
                }.values())
                # AI GENERATED CODE END
                points = 0
                items_count = len(completed_items)
                # AI GENERATED CODE START
                if effort_points is not None:
                    points = effort_points.get(canonical_email.lower(), 0)
                else:
                    me = canonical_email.lower()
                    for wi in completed_items:
                        shares = wi.assignee_contributions or []
                        total = sum(c.get('story_points') or 0 for c in shares)
                        if total:
                            # The item's own points (what the dashboard counts), split in proportion to the shares:
                            # those can hold sub-task points that add up to something else.
                            mine = sum(c.get('story_points') or 0 for c in shares
                                       if (resolver.resolve(c.get('email') or '') or '').lower() == me)
                            points += (wi.story_points or 0) * mine / total
                        elif (resolver.resolve(wi.assignee_email or '') or '').lower() == me:
                            points += wi.story_points or 0
                # AI GENERATED CODE END

                # DMT Compliance (Standardized to ALL work items)
                total_compliance_target = dev_work_items.count()
                compliant_count = dev_work_items.filter(dmt_compliant=True).count()
                # AI GENERATED CODE START
                # No countable items (e.g. only bugs): no score, not 0%.
                compliance_rate = round(compliant_count / total_compliance_target * 100, 2) if total_compliance_target > 0 else None
                # AI GENERATED CODE END
                
                # Quality
                # AI GENERATED CODE START
                # Same sprint rules as the dashboard Bugs KPI (populate_sprint_metrics).
                bug_ids = set()
                for s in siblings:
                    s_type = source_types.get(s.source_config_id)
                    s_bugs = dev_bugs.filter(in_sprint(s))
                    if s_type == 'jira':
                        s_bugs = s_bugs.filter(resolved_in_sprint(s))
                    else:
                        s_bugs = counted_done(s_bugs, s, s_type == 'clickup')
                    bug_ids.update(s_bugs.values_list('id', flat=True))
                defects = len(bug_ids)
                # AI GENERATED CODE END
                avg_coverage = dev_work_items.aggregate(avg=Avg('coverage_percent'))['avg']
                # AI GENERATED CODE START
                # Custom (self-reported) AI %: every item they worked on except epics/features — bugs and
                # sub-tasks under a bug count too (AI used on a fix is still AI use).
                # ClickUp sub-tasks carry no sprint of their own (e.g. a bug's fix sub-tasks sit in
                # "Reported Bugs"), so take their sub-tasks with no sprint from the sprint's items too.
                # Items they share as a later ClickUp assignee count too (bug_filter), as ClickUp counts them.
                # Blank AI % counts as 0, like ClickUp's per-sprint AI average.
                sprint_item_ids = WorkItem.objects.filter(
                    in_sprint(sprint), source_config_id__in=source_conf_ids,
                ).values('id')
                shared_items = WorkItem.objects.filter(bug_filter, in_sprint(sprint), source_config_id__in=source_conf_ids)
                sprintless_subtasks = WorkItem.objects.filter(
                    bug_filter, parent_id__in=sprint_item_ids, sprint__isnull=True, sprints__isnull=True,
                    source_config_id__in=source_conf_ids,
                )
                # Only items really assigned to them, like the tracker's "Assigned To": not an assignee the
                # sync inferred from sub-tasks (unassigned ADO parent), not items they only contributed to.
                own_filter = Q(assignee_email__in=aliases, inferred_assignee=False)
                for email in aliases:
                    own_filter |= Q(raw_source_data__assignees__contains=[{'email': email}])
                ai_items = WorkItem.objects.filter(own_filter).filter(
                    Q(id__in=base_work_items.values('id')) | Q(id__in=shared_items.values('id'))
                    | Q(id__in=sprintless_subtasks.values('id'))
                ).exclude(item_type__in=['epic', 'feature', 'portfolio'])
                avg_ai_usage = ai_items.aggregate(
                    avg=Avg(Coalesce('ai_usage_percent', Value(0.0)))
                )['avg'] or 0
                # AI GENERATED CODE END
                avg_code_ai = dev_prs.filter(ANALYZED_PRS).aggregate(avg=Avg('ai_code_percent'))['avg'] or 0
                
                # Fallback: if no PR-level AI scan data, use rollup on WorkItem.code_ai_usage_percent.
                # This covers PRs matched via pr_links (stored on WorkItem) rather than a direct FK.
                if not avg_code_ai:
                    avg_code_ai = dev_work_items.filter(
                        code_ai_usage_percent__isnull=False,
                        code_ai_usage_percent__gt=0
                    ).aggregate(avg=Avg('code_ai_usage_percent'))['avg'] or 0
                
                # Code Activity
                prs_authored = dev_prs.count()
                # AI GENERATED CODE START
                # By merge date: a PR opened last sprint and merged in this one belongs here.
                prs_merged = author_prs.filter(merged_at__range=window).count()
                # AI GENERATED CODE END

                # Fetch reviews done by this developer in this sprint (vote != 0 = actually reviewed)
                prs_reviewed = PullRequestReviewer.objects.filter(
                    # AI GENERATED CODE START
                    email_in('reviewer_email', all_known_aliases),
                    # AI GENERATED CODE END
                    pull_request__source_config_id__in=all_project_source_ids,
                    # AI GENERATED CODE START
                    reviewed_at__range=window,
                    # AI GENERATED CODE END
                ).exclude(vote=0).count()

                # Fetch commits by this developer in this sprint
                commits_count = Commit.objects.filter(
                    # AI GENERATED CODE START
                    email_in('author_email', all_known_aliases),
                    # AI GENERATED CODE END
                    source_config_id__in=all_project_source_ids,
                    # AI GENERATED CODE START
                    committed_at__range=window,
                    # AI GENERATED CODE END
                ).count()

                # Average Review Time integration could be added here later.

                # Name (Use Django User full_name first, then canonical mapping, else best fragment)
                
                User = get_user_model()
                user_obj = User.objects.filter(email__iexact=canonical_email).first()
                mapping = UserIdentityMapping.objects.filter(canonical_email=canonical_email).first()
                
                if user_obj and user_obj.get_full_name():
                    dev_name = user_obj.get_full_name()
                elif mapping and mapping.canonical_name:
                    dev_name = mapping.canonical_name
                else:
                    # AI GENERATED CODE START
                    dev_name = base_work_items.filter(assignee_email__in=aliases).order_by('-updated_at').values_list('assignee_name', flat=True).first() or canonical_email
                    # AI GENERATED CODE END

                metric_obj, created = DeveloperMetrics.objects.update_or_create(
                    developer_email=canonical_email,
                    sprint_name=sprint.name,
                    sprint_end_date=sprint_end.date(),
                    project=project,
                    defaults={
                        'developer_source_id': canonical_email,  # Use canonical email as consistent ID
                        'developer_name': dev_name,
                        'story_points_completed': points,
                        'items_completed': items_count,
                        'prs_authored': prs_authored,
                        'prs_merged': prs_merged,
                        'prs_reviewed': prs_reviewed,
                        'commits_count': commits_count,
                        'defects_attributed': defects,
                        'coverage_avg_percent': avg_coverage,
                        'ai_usage_percent': avg_ai_usage,
                        'code_ai_usage_percent': avg_code_ai,
                        # AI GENERATED CODE START
                        'dmt_compliance_rate': compliance_rate,
                        # AI GENERATED CODE END
                    }
                )
                results.append(metric_obj)
        
        # --- Automated Title Logic (Post-Calculation) ---
        MetricService._update_competitive_titles(sprint_id)
                
        return results

    @classmethod
    def _update_competitive_titles(cls, sprint_id):
        """
        Identify top performers across the tenant for this sprint and update User titles.
        """
        from django.contrib.auth import get_user_model
        from ..models import DeveloperMetrics, Sprint
        from django.db.models import Sum, Avg
        
        User = get_user_model()
        
        # 1. Clear ALL existing competitive titles for this tenant first
        # (This avoids multiple ghosts holding a title from previous syncs)
        User.objects.filter(tenant__isnull=False).update(
            competitive_title=None, 
            competitive_title_reason=None
        )

        try:
            sprint = Sprint.objects.get(id=sprint_id)
        except Sprint.DoesNotExist:
            return

        # Aggregate across all projects for this sprint per developer
        top_devs = DeveloperMetrics.objects.filter(
            sprint_name=sprint.name,
            sprint_end_date=sprint.end_date.date() if sprint.end_date else None
        ).values('developer_email', 'developer_name').annotate(
            total_points=Sum('story_points_completed'),
            avg_compliance=Avg('dmt_compliance_rate'),
            total_reviews=Sum('prs_reviewed'),
            avg_ai=Avg('ai_usage_percent')
        )

        if not top_devs.exists():
            return

        # Find category winners
        winners = {
            'Velocity King': max(top_devs, key=lambda x: x['total_points'] or 0),
            'Quality Champion': max(top_devs, key=lambda x: x['avg_compliance'] or 0),
            'Top Reviewer': max(top_devs, key=lambda x: x['total_reviews'] or 0),
            'AI Specialist': max(top_devs, key=lambda x: x['avg_ai'] or 0)
        }

        # Update User objects
        for title, stats in winners.items():
            email = stats['developer_email']
            user = User.objects.filter(email__iexact=email).first()
            if not user:
                continue

            reason = ""
            if title == 'Velocity King':
                reason = f"Velocity King with {round(stats['total_points'], 1)} story points completed this period."
            elif title == 'Quality Champion':
                # AI GENERATED CODE START
                reason = f"Quality Champion with {round(stats['avg_compliance'] or 0, 1)}% DMT compliance rate."
                # AI GENERATED CODE END
            elif title == 'Top Reviewer':
                reason = f"Top Reviewer with {stats['total_reviews']} pull requests reviewed."
            elif title == 'AI Specialist':
                reason = f"AI Specialist with {round(stats['avg_ai'], 1)}% AI usage in code."

            user.competitive_title = title
            user.competitive_title_reason = reason
            user.save(update_fields=['competitive_title', 'competitive_title_reason'])
