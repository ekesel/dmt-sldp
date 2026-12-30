from __future__ import annotations
import logging
from rest_framework import viewsets, status
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from django.db.models import Sum, Count, Avg, F, Max, Q
import functools
import operator
from django.utils import timezone
from datetime import timedelta, date, datetime
from django.db import connection

from .models import WorkItem, SprintMetrics, DeveloperMetrics, AIInsight, PullRequest, Sprint
from .serializers import (
    WorkItemSerializer, SprintMetricsSerializer, DeveloperMetricsSerializer, 
    DeveloperListSerializer, AIInsightSerializer
)
from .ai.tasks import refresh_ai_insights
from core.utils.ai_client import AIClient
from tenants.models import Tenant
from .analytics.metrics import MetricService
from .analytics.forecasting import ForecastingService
from configuration.models import SourceConfiguration, Project
from .analytics.identity_resolver import IdentityResolver
from users.models import User
from django.utils import timezone
from configuration.models import SourceConfiguration
from django.db.models import Sum
from users.models import ResourceAllocation

logger = logging.getLogger(__name__)

# --- Restored Views ---
class MetricDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        summary = MetricService.get_dashboard_summary()
        return Response(summary)

class ForecastView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        remaining_items = int(request.query_params.get('remaining_items', 10))
            
        forecast = ForecastingService.simulate_delivery_dates(project_id, remaining_items)
        if not forecast:
            return Response({"error": "No historical data for simulation"}, status=404)
            
        return Response(forecast)
class DashboardSummaryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        if project_id in ['null', 'undefined', '']:
            project_id = None
        start_date = request.query_params.get('start_date')
        if start_date in ['null', 'undefined', '']:
            start_date = None
        end_date = request.query_params.get('end_date')
        if end_date in ['null', 'undefined', '']:
            end_date = None
        
        if start_date and not end_date:
            end_date = timezone.localdate().strftime('%Y-%m-%d')
        date_range_picked = bool(start_date or end_date)  # before sprint_ids overwrite the dates below

        from .analytics.metrics import MetricService
        from .models import PullRequest
        from django.db.models import Avg
        from configuration.models import SourceConfiguration
        sprint_names = None
        sprint_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
        if project_id and sprint_ids:
            from .models import Sprint
            from django.db.models import Min, Max
            sel = Sprint.objects.filter(id__in=sprint_ids)
            sprint_names = list(sel.values_list('name', flat=True))
            # PR window = span of the selected sprints
            span = sel.aggregate(a=Min('start_date'), b=Max('end_date'))
            start_date = timezone.localtime(span['a']).date().isoformat() if span['a'] else None
            end_date = timezone.localtime(span['b']).date().isoformat() if span['b'] else None
        summary = MetricService.get_dashboard_summary(project_id, start_date=start_date, end_date=end_date, sprint_names=sprint_names)

        # Compute code_ai_usage_percent LIVE from analyzed PRs
        # (SprintMetrics may be stale if not re-populated after PR diff analysis)
        # All analyzed PRs, including 0% ones — averaging only PRs with AI overstated usage.
        from .analytics.metrics import ANALYZED_PRS
        pr_qs = PullRequest.objects.filter(ANALYZED_PRS)
        if project_id:
            source_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
            pr_qs = pr_qs.filter(source_config_id__in=source_ids)
        if start_date:
            pr_qs = pr_qs.filter(created_at__date__gte=start_date)
        if end_date:
            pr_qs = pr_qs.filter(created_at__date__lte=end_date)
        if not (start_date or end_date):
            # No filter: same period as the other cards — each project's last 5 completed sprints
            # (was all-time PRs).
            window = Q(pk__in=[])
            project_ids = [project_id] if project_id else list(Project.objects.values_list('id', flat=True))
            for pid in project_ids:
                spans = list(SprintMetrics.objects.filter(
                    project_id=pid, sprint_end_date__lt=timezone.localdate()
                ).order_by('-sprint_end_date').values_list('sprint_start_date', 'sprint_end_date')[:5])
                if spans:
                    window |= Q(
                        source_config_id__in=SourceConfiguration.objects.filter(project_id=pid).values_list('id', flat=True),
                        created_at__date__gte=min(s for s, _ in spans),
                        created_at__date__lte=max(e for _, e in spans),
                    )
            pr_qs = pr_qs.filter(window)
        live_code_ai = pr_qs.aggregate(avg=Avg('ai_code_percent'))['avg'] or 0

        
        # Card must reconcile with the Velocity History graph: built from the exact rows VelocityView returns.
        # A date range can span sprints, so it shows the total points done in that range, not an average.
        rows = VelocityView().get(request).data
        if date_range_picked:
            card_velocity = sum(p['total_story_points_completed'] for p in rows)
        else:
            points = [p['velocity'] for p in rows]
            card_velocity = round(sum(points) / len(points), 1) if points else summary.get('velocity', 0)

        data = {
            "velocity": card_velocity,
            "compliance_rate": round(summary['compliance_rate'], 2),
            "bugs_resolved": summary['bugs_resolved'],
            "cycle_time": summary['avg_cycle_time'],
            "ai_usage_percent": summary.get('ai_usage_percent', 0),
            "code_ai_usage_percent": round(live_code_ai, 1),
            "analyzed_prs_count": pr_qs.count(),
        }
        return Response(data)

def _window_story_points(items_qs, start_date, end_date):
    """Done story points in the date window — same rules as MetricService.get_dashboard_summary:
    stories only (no subtasks/bugs/epics), item placed by resolved_at (updated_at if never resolved)."""
    from django.db.models.functions import Coalesce
    items_qs = items_qs.filter(status_category='done').filter(
        (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio']))
        & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')
    ).annotate(ref_date=Coalesce('resolved_at', 'updated_at'))
    if start_date:
        items_qs = items_qs.filter(ref_date__date__gte=start_date)
    if end_date:
        items_qs = items_qs.filter(ref_date__date__lte=end_date)
    return items_qs.aggregate(pts=Sum('story_points'))['pts']


def _sprint_points_in_window(m, source_ids, start_date, end_date):
    """Velocity of one SprintMetrics row under a date filter. A sprint lying fully inside the range
    shows its full sprint velocity (matches the tool); a sprint only partly inside counts just the
    story points completed within the range."""
    from datetime import date
    inside = ((not start_date or m.sprint_start_date >= date.fromisoformat(str(start_date)))
              and (not end_date or m.sprint_end_date <= date.fromisoformat(str(end_date))))
    if inside:
        return m.velocity or 0
    return _window_story_points(WorkItem.objects.filter(source_config_id__in=source_ids, sprint__name=m.sprint_name),
                                start_date, end_date) or 0


def _velocity_window(metrics_qs, start_date, end_date):
    """SprintMetrics rows the Velocity History graph is built from. No date range: completed sprints
    only (the running one would show partial numbers). With a range: every sprint overlapping it, the
    running one included — _sprint_points_in_window counts just the points done inside the range.
    Matching on sprint end date alone left the graph empty for a range inside a sprint, while the
    KPI cards (built from items resolved in the range) still showed numbers."""
    if not (start_date or end_date):
        return metrics_qs.filter(sprint_end_date__lt=timezone.localdate())
    if start_date:
        metrics_qs = metrics_qs.filter(sprint_end_date__gte=start_date)
    return metrics_qs.filter(sprint_start_date__lte=end_date or timezone.localdate())


class VelocityView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .models import Sprint, WorkItem
        from configuration.models import SourceConfiguration
        from django.db.models import Sum, Q
        
        project_id = request.query_params.get('project_id')
        if project_id in ['null', 'undefined', '']:
            project_id = None
        start_date = request.query_params.get('start_date')
        if start_date in ['null', 'undefined', '']:
            start_date = None
        end_date = request.query_params.get('end_date')
        if end_date in ['null', 'undefined', '']:
            end_date = None

        data = []

        if project_id and project_id not in ['null', 'undefined']:
            metrics_qs = SprintMetrics.objects.filter(project_id=project_id).order_by('-sprint_end_date')
            sprint_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
            if sprint_ids:
                # Same rule as DashboardSummaryView: explicit sprint pick overrides the date window.
                names = Sprint.objects.filter(id__in=sprint_ids).values_list('name', flat=True)
                metrics_qs = metrics_qs.filter(sprint_name__in=list(names))
                start_date = end_date = None
            else:
                metrics_qs = _velocity_window(metrics_qs, start_date, end_date)
            metrics = list(metrics_qs) if (start_date or end_date or sprint_ids) else list(metrics_qs[:5])

            source_conf_ids = list(SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True))

            for m in metrics:
                base_sprint = (m.sprint_name or "Unknown Sprint").split(' (')[0]
                velocity_val = m.velocity or 0
                total_pts_val = m.total_story_points_completed or m.velocity or 0

                # If specific start_date and end_date filters are provided by user, calculate velocity dynamically for items finished in range
                if start_date or end_date:
                    velocity_val = total_pts_val = _sprint_points_in_window(m, source_conf_ids, start_date, end_date)

                data.append({
                    "sprint_name": base_sprint,
                    "velocity": int(round(velocity_val)),
                    "total_story_points_completed": int(round(total_pts_val))
                })
        else:
            # Global view: Group by project and aggregate velocity across each project's last 5 sprints
            projects = Project.objects.all()
           
            for proj in projects:
                proj_qs = _velocity_window(SprintMetrics.objects.filter(project=proj), start_date, end_date).order_by('-sprint_end_date')
                last_5 = list(proj_qs[:5]) if not (start_date or end_date) else list(proj_qs)
                if last_5:
                    if start_date or end_date:
                        sc_ids = list(SourceConfiguration.objects.filter(project=proj).values_list('id', flat=True))
                        # Same per-sprint rule as the project view, so All Projects reconciles with it.
                        calc_points = sum(_sprint_points_in_window(m, sc_ids, start_date, end_date) for m in last_5)
                        avg_vel = calc_points / len(last_5) if len(last_5) > 0 else 0
                        total_pts = calc_points
                    else:
                        avg_vel = sum(m.velocity or 0 for m in last_5) / len(last_5)
                        total_pts = sum(m.total_story_points_completed or m.velocity or 0 for m in last_5)

                    data.append({
                        "sprint_name": proj.name,
                        "velocity": int(round(avg_vel)),
                        "total_story_points_completed": int(round(total_pts))
                    })
            
            # Fallback if no per-project metrics exist
            if not data:
                global_qs = _velocity_window(SprintMetrics.objects.filter(project__isnull=True), start_date, end_date).order_by('-sprint_end_date')
                metrics = list(global_qs[:5]) if not (start_date or end_date) else list(global_qs)
                for m in metrics:
                    base_sprint = (m.sprint_name or "Unknown Sprint").split(' (')[0]
                    data.append({
                        "sprint_name": base_sprint,
                        "velocity": int(round(m.velocity or 0)),
                        "total_story_points_completed": int(round(m.total_story_points_completed or 0))
                    })

        
        if not data and SprintMetrics.objects.count() == 0:
             # Fallback: Calculate from WorkItems
             
             # Get last 5 sprints
             sprints = Sprint.objects.exclude(status='backlog').filter(end_date__lt=timezone.now()).order_by('-end_date')[:5]
             
             for sprint in sprints:
                 wi_qs = WorkItem.objects.filter(sprint=sprint, status_category='done')
                 if project_id and project_id not in ['null', 'undefined']:
                     source_config_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
                     wi_qs = wi_qs.filter(source_config_id__in=source_config_ids)
                     sprint_label = sprint.name
                 else:
                     sprint_label = sprint.name
                 
                 # Using story_points sum
                 velocity = wi_qs.aggregate(Sum('story_points'))['story_points__sum'] or 0
                 
                 data.append({
                     "sprint_name": sprint_label,
                     "velocity": int(round(velocity or 0)),
                     "total_story_points_completed": int(round(velocity or 0))
                 })

        data.reverse() # Oldest to newest for graph
        return Response(data)

class ThroughputView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        metrics = SprintMetrics.objects.order_by('-sprint_end_date')[:5]
        data = [{
            "sprint": m.sprint_name or "Unknown Sprint",
            "stories": m.stories_completed,
            "bugs": m.bugs_completed,
            "total": m.items_completed
        } for m in metrics]
        return Response(data)

class DefectDensityView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        metrics = SprintMetrics.objects.order_by('-sprint_end_date')[:5]
        data = [{
            "sprint": m.sprint_name or "Unknown Sprint",
            "density": m.defect_density_per_100_points
        } for m in metrics]
        return Response(data)

class ComplianceView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        if project_id in ['null', 'undefined', '']:
            project_id = None
        start_date = request.query_params.get('start_date')
        if start_date in ['null', 'undefined', '']:
            start_date = None
        end_date = request.query_params.get('end_date')
        if end_date in ['null', 'undefined', '']:
            end_date = None
        
        if start_date and not end_date:
            end_date = timezone.localdate().strftime('%Y-%m-%d')

        metrics_qs = SprintMetrics.objects.order_by('-sprint_end_date')
        sprint_ids = []

        if project_id:
            # This project's own rollup rows — matching by sprint name alone also pulled in other
            # projects' (and the global) rows for sprints with the same name.
            metrics_qs = metrics_qs.filter(project_id=project_id)
            sprint_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
            if sprint_ids:
                # Same rule as DashboardSummaryView: explicit sprint pick overrides the date window.
                names = Sprint.objects.filter(id__in=sprint_ids).values_list('name', flat=True)
                metrics_qs = metrics_qs.filter(sprint_name__in=list(names))
                start_date = end_date = None
        if not sprint_ids:
            # Only completed sprints; the running sprint would show partial numbers.
            metrics_qs = metrics_qs.filter(sprint_end_date__lt=timezone.localdate())

        if start_date:
            metrics_qs = metrics_qs.filter(sprint_end_date__gte=start_date)
        if end_date:
            metrics_qs = metrics_qs.filter(sprint_end_date__lte=end_date)

        metrics = metrics_qs if (start_date or end_date or sprint_ids) else metrics_qs[:5]

        
        if not metrics and SprintMetrics.objects.count() == 0:
             # Fallback: Calculate from WorkItems (Sprint/WorkItem are module-level imports; a local
             # import here would make `Sprint` local to the whole function and break the sprint_ids branch)
             sprints = Sprint.objects.filter(end_date__lt=timezone.now()).order_by('-end_date')[:5]
             data = []
             
             for sprint in sprints:
                 wi_qs = WorkItem.objects.filter(sprint=sprint)
                 if project_id:
                     source_config_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
                     wi_qs = wi_qs.filter(source_config_id__in=source_config_ids)
                 
                 total = wi_qs.count()
                 compliant = wi_qs.filter(dmt_compliant=True).count()
                 rate = (compliant / total * 100) if total > 0 else 0
                 
                 data.append({
                     "sprint": sprint.name,
                     "rate": round(rate, 1)
                 })
             return Response(data)

        data = [{
            "sprint": m.sprint_name,
            "rate": m.compliance_rate_percent
        } for m in metrics]
        return Response(data)

class BlockedItemsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        items = WorkItem.objects.filter(is_blocked=True, status_category__in=['todo', 'in_progress'])
        serializer = WorkItemSerializer(items, many=True)
        return Response(serializer.data)

class PRHealthView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        metrics = SprintMetrics.objects.order_by('-sprint_end_date')[:5]
        data = [{
            "sprint": m.sprint_name,
            "avg_review_time": m.avg_time_to_first_review_hours,
            "reviewed_percent": m.prs_with_reviews_percent
        } for m in metrics]
        return Response(data)

class DeveloperListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        
        
        resolver = IdentityResolver()
        resolver.load()
        project_id = request.query_params.get('project_id')
        
        from data.analytics.identity_resolver import get_inactive_user_emails_expanded, get_non_developer_user_emails_expanded
        inactive_user_emails = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        non_dev_emails = get_non_developer_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        # AI GENERATED CODE START
        # Whitelist: only users whose role_category is DEVELOPER (role-less sync users are excluded)
        from data.analytics.identity_resolver import get_developer_user_emails_expanded
        developer_emails = get_developer_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        # AI GENERATED CODE END

        queryset = DeveloperMetrics.objects.exclude(developer_email__isnull=True).exclude(developer_email='')
        
        exclude_emails = set(inactive_user_emails).union(set(non_dev_emails))
        queryset = queryset.exclude(developer_email__in=list(exclude_emails))
        
        if project_id and project_id not in ['null', 'undefined', '']:
            queryset = queryset.filter(project_id=project_id)
            
        all_metrics = queryset.order_by('developer_email').values(
            'developer_email', 'developer_name', 'project__id', 'project__name'
        )
        
        # Pre-fetch all active users' names for email resolution
        active_users = User.objects.filter(is_active=True).values('email', 'first_name', 'last_name')
        user_name_map = {}
        for u in active_users:
            if u['email']:
                full_name = f"{u['first_name']} {u['last_name']}".strip()
                user_name_map[u['email'].lower()] = full_name

        # Deduplicate in Python using IdentityResolver
        dev_map = {}  # canonical_email (lowercase) -> {info dict}
        for m in all_metrics:
            raw_email = (m['developer_email'] or '').strip().lower()
            if not raw_email:
                continue

            email = resolver.resolve(raw_email)
            # AI GENERATED CODE START
            if raw_email not in developer_emails and email.lower() not in developer_emails:
                continue
            # AI GENERATED CODE END

            # Find the actual name:
            # 1. Check if the canonical email (or any alias) has a registered name in User table
            full_name = ""
            aliases = list(set(resolver.all_aliases(email)) | {email})
            for alias in aliases:
                alias_lower = alias.lower()
                if alias_lower in user_name_map and user_name_map[alias_lower]:
                    full_name = user_name_map[alias_lower]
                    break
                    
            # 2. Fallback to developer_name from metrics if not found in User table
            if not full_name:
                full_name = (m['developer_name'] or '').strip()
                
            # 3. If name is still an email or empty, clean it from the username part of the email
            if not full_name or '@' in full_name:
                fallback_source = full_name if '@' in full_name else email
                username_part = fallback_source.split('@')[0]
                full_name = ' '.join(p.capitalize() for p in username_part.replace('.', ' ').replace('_', ' ').replace('-', ' ').split())

            if email not in dev_map:
                dev_map[email] = {
                    'developer_email': email,
                    'developer_name': full_name,
                    'id': email,  # Use canonical email as consistent ID
                    'projects': {}
                }
            else:
                existing_name = dev_map[email]['developer_name']
                # Prefer actual names over email/cleaned email names, and prefer longer descriptive names
                if '@' in existing_name or (' ' not in existing_name and ' ' in full_name and '@' not in full_name):
                    dev_map[email]['developer_name'] = full_name
                elif len(full_name) > len(existing_name) and ' ' in full_name and '@' not in full_name and '@' not in existing_name:
                    dev_map[email]['developer_name'] = full_name
            
            # Accumulate unique projects
            if m['project__id']:
                dev_map[email]['projects'][m['project__id']] = {
                    'id': m['project__id'],
                    'name': m['project__name']
                }
        
        # Fetch active resource allocations for target month & year to flag project active state
        now = timezone.now()
        target_month = request.query_params.get('month', now.month)
        target_year = request.query_params.get('year', now.year)
        try:
            target_month = int(target_month)
            target_year = int(target_year)
        except ValueError:
            target_month = now.month
            target_year = now.year

        
        # Fetch PUBLISHED resource allocations for target month & year to flag project active state
        alloc_qs = ResourceAllocation.objects.filter(
            month=target_month,
            year=target_year,
            status='PUBLISHED',
            percentage_allocated__gt=0
        ).select_related('developer', 'project')

        # Fallback to most recent published allocations if target month has no published allocations
        if not alloc_qs.exists():
            fallback_pub = ResourceAllocation.objects.filter(
                status='PUBLISHED',
                percentage_allocated__gt=0
            ).filter(
                Q(year__lt=target_year) | Q(year=target_year, month__lte=target_month)
            ).order_by('-year', '-month').first()

            if fallback_pub:
                alloc_qs = ResourceAllocation.objects.filter(
                    month=fallback_pub.month,
                    year=fallback_pub.year,
                    status='PUBLISHED',
                    percentage_allocated__gt=0
                ).select_related('developer', 'project')


        # Build mapping: (developer_email.lower(), project_id) -> True
        allocated_dev_projects = set()
        for alloc in alloc_qs:
            if alloc.developer and alloc.developer.email:
                c_email = resolver.resolve(alloc.developer.email.strip().lower())
                all_dev_aliases = set(resolver.all_aliases(c_email)) | {c_email, alloc.developer.email.strip().lower()}
                for a_email in all_dev_aliases:
                    allocated_dev_projects.add((a_email.lower(), alloc.project_id))

        result = []
        for email_key, dev in sorted(dev_map.items()):
            # Only include developers with a @samta.ai email address
            if dev['developer_email'].endswith('@samta.ai'):
                project_list = []
                dev_email_lower = dev['developer_email'].strip().lower()

                for proj in dev['projects'].values():
                    p_id = proj['id']
                    # Check if developer has allocation > 0% for this project
                    is_allocated = (dev_email_lower, p_id) in allocated_dev_projects
                    project_list.append({
                        'id': p_id,
                        'name': proj['name'],
                        'active': is_allocated
                    })

                result.append({
                    'developer_email': dev['developer_email'],
                    'developer_name': dev['developer_name'],
                    'id': dev['id'],
                    'projects': project_list
                })

            
        return Response(result)



# AI GENERATED CODE START
def _started_sprints_only(metrics_qs):
    """
    Drop DeveloperMetrics rows of sprints that have not started. Items planned for the next sprint give it a
    0-point row with the latest end date, which was then shown as the developer's current sprint.
    """
    planned = Sprint.objects.filter(
        Q(start_date__gt=timezone.now()) | Q(start_date__isnull=True, status='future')
    ).values_list('source_config_id', 'name', 'start_date', 'end_date')
    project_of = dict(SourceConfiguration.objects.values_list('id', 'project_id'))
    skip = Q()
    for source_id, name, start, end in planned:
        if source_id in project_of and (end or start):
            skip |= Q(project_id=project_of[source_id], sprint_name=name, sprint_end_date=(end or start).date())
    return metrics_qs.exclude(skip) if skip else metrics_qs
# AI GENERATED CODE END


# AI GENERATED CODE START
def _allocated_project_ids(developer_email):
    """The developer's projects of this month's published allocation (else of their latest one); [] = no allocation."""
    now = timezone.now()
# AI GENERATED CODE END

    # 1. Fetch published allocations for this developer to restrict projects if allocations exist
    allocated_project_ids = list(
        ResourceAllocation.objects.filter(
            developer__email__iexact=developer_email,
            status='PUBLISHED',
            percentage_allocated__gt=0,
            month=now.month,
            year=now.year
        ).values_list('project_id', flat=True)
    )

    # Fallback to recent published allocations if current month has no published entries
    if not allocated_project_ids:
        fallback_pub = ResourceAllocation.objects.filter(
            developer__email__iexact=developer_email,
            status='PUBLISHED',
            percentage_allocated__gt=0
        ).order_by('-year', '-month').first()

        if fallback_pub:
            allocated_project_ids = list(
                ResourceAllocation.objects.filter(
                    developer__email__iexact=developer_email,
                    status='PUBLISHED',
                    percentage_allocated__gt=0,
                    month=fallback_pub.month,
                    year=fallback_pub.year
                ).values_list('project_id', flat=True)
            )

    # AI GENERATED CODE START
    return allocated_project_ids
    # AI GENERATED CODE END


def _clickup_member_lookup(resolver):
    """
    member_email(assignee) -> email of the active portal user behind a raw ClickUp assignee (matched by ClickUp id,
    then email, then full name, as UserResolver does), else None. Also returns {email: user row} of active users.
    """
    from users.models import ExternalIdentity

    active_users = {
        u['email'].lower(): u
        for u in User.objects.filter(is_active=True).values('id', 'email', 'first_name', 'last_name')
        if u['email']
    }
    clickup_users = dict(
        ExternalIdentity.objects.filter(provider='clickup', user__is_active=True).values_list('external_id', 'user__email')
    )
    by_name = {f"{u['first_name']} {u['last_name']}".strip().lower(): e for e, u in active_users.items()}

    def member_email(assignee):
        email = (clickup_users.get(str(assignee.get('id') or '')) or resolver.resolve(assignee.get('email')) or '')
        email = email.lower().strip()
        if email in active_users:
            return email
        return by_name.get((assignee.get('username') or '').strip().lower())

    return member_email, active_users


def _workload_credits(work_items, row_fields, resolver, tenant=None):
    """
    (email, name, user id, is portal user, row) once per person per item, the way the Team Workload card counts:
    the resolved portal user (active only), else the raw assignee (inactive people left out), plus every
    co-assignee on the item itself (ClickUp). Not assignee_contributions: that also credits sub-task workers.
    """
    from collections import defaultdict
    from .analytics.identity_resolver import get_inactive_user_emails_expanded
    from .analytics.workload import co_assigned

    credited = defaultdict(set)
    resolved_rows = (
        work_items.filter(resolved_assignee__isnull=False, resolved_assignee__is_active=True)
        .values('resolved_assignee__id', 'resolved_assignee__first_name',
                'resolved_assignee__last_name', 'resolved_assignee__email', *row_fields)
    )
    for row in resolved_rows:
        email = (row['resolved_assignee__email'] or '').lower().strip()
        if email:
            credited[row['id']].add(email)
            name = f"{row['resolved_assignee__first_name']} {row['resolved_assignee__last_name']}".strip()
            yield email, name, row['resolved_assignee__id'], True, row

    fallback_rows = (
        work_items.filter(resolved_assignee__isnull=True, assignee_email__isnull=False)
        .exclude(assignee_email='')
        .exclude(assignee_email__in=get_inactive_user_emails_expanded(tenant=tenant))
        .values('assignee_email', 'assignee_name', *row_fields)
    )
    for row in fallback_rows:
        email = (row['assignee_email'] or '').lower().strip()
        if email:
            credited[row['id']].add(email)
            yield email, row['assignee_name'], None, False, row

    member_email, active_users = _clickup_member_lookup(resolver)
    for row in co_assigned(work_items).values('co_assignees', *row_fields):
        for a in row['co_assignees']:
            email = member_email(a)
            if email and email not in credited[row['id']]:
                credited[row['id']].add(email)
                user = active_users[email]
                yield email, f"{user['first_name']} {user['last_name']}".strip(), user['id'], True, row


# AI GENERATED CODE START
def _dashboard_workload_row(project_id, sprint_ids, me, resolver):
    """
    The developer's row of the dashboard Team Workload card for these sprints (None = the card's default, All
    Sprints), or None if not on it.
    """
    from types import SimpleNamespace
    from tenants.models import Tenant

    # AI GENERATED CODE START
    if sprint_ids is not None and not sprint_ids:
        return None
    params = {'sprint_ids': ','.join(map(str, sprint_ids))} if sprint_ids else {}
    if project_id:
        params['project_id'] = str(project_id)  # None = All Projects card
    request = SimpleNamespace(
        query_params=params,
        user=SimpleNamespace(tenant=Tenant.objects.filter(schema_name=connection.schema_name).first()),
    )
    # AI GENERATED CODE END
    rows = AssigneeDistributionView().get(request).data
    row = next((r for r in rows if resolver.resolve(r['email'].strip().lower()).lower() == me), None)
    if not row:
        return None
    keys = ('total', 'in_progress', 'completed', 'todo', 'percentile', 'effective_load', 'capacity', 'ideal_min', 'ideal_max',
            'has_allocation', 'allocation_warning')
    return {**{k: row.get(k) for k in keys}, 'status': row['workload_status']}
# AI GENERATED CODE END


# AI GENERATED CODE START
def _inject_workload(data_list, resolved_id, project_id=None, shown_sprint=None):
    """shown_sprint: the one row that gets the dashboard Team Workload numbers (None = every row)."""
# AI GENERATED CODE END
    from .analytics.identity_resolver import IdentityResolver
    from .models import WorkItem, Sprint
    from configuration.models import SourceConfiguration
    from collections import defaultdict
    from .analytics.workload import (
        get_workload_settings, team_workload, workload_items, allocation_timeline,
        sprint_day, settings_timeline, workload_bucket,
        # AI GENERATED CODE START
        allocation_totals, allocation_for,
        # AI GENERATED CODE END
    )

    # 1. Fetch all linked email aliases (GitHub, Jira, etc.) of the developer
    resolver = IdentityResolver()
    resolver.load()
    developer_emails = list(set(resolver.all_aliases(resolved_id)) | {resolved_id})
    me = resolver.resolve(resolved_id.strip().lower()).lower()
    settings_tl = settings_timeline()
    workload_settings = get_workload_settings(timeline=settings_tl)
    
    # 2. Fetch project source configurations if project-specific filtering is required
    project_source_ids = None
    is_valid_project = project_id and project_id not in ['null', 'undefined', 'all']
    if is_valid_project:
        project_source_ids = list(
            SourceConfiguration.objects.filter(project_id=project_id)
            .values_list('id', flat=True)
        )
        
    # Capacity uses the developer's share of time on the selected project; All Projects = 100%.
    alloc_tl = allocation_timeline(project_id) if is_valid_project else None

    for item in data_list:
        sprint_name = item.get('sprint_name')
        
        if not sprint_name:
            item['workload'] = None
            continue
            
        # 3. Fetch tasks for the specific sprint name (team = everyone in that sprint)
        sprint_items = WorkItem.objects.filter(sprint__name=sprint_name)
        # Level, settings and allocation as of the sprint's start day.
        sprints = Sprint.objects.filter(name=sprint_name)
        if project_source_ids is not None:
            sprints = sprints.filter(source_config_id__in=project_source_ids)
        first = sprints.order_by(F('start_date').asc(nulls_last=True)).values_list('start_date', 'end_date').first()
        days = [sprint_day(*first) if first else timezone.localdate()]
        # AI GENERATED CODE START
        # Project + sprint: same numbers as the dashboard Team Workload card for that sprint
        # (carried-over items, co-assignees, allocation rules). Not on it (not allocated) -> old count below.
        if project_source_ids is not None and shown_sprint in (None, sprint_name):
            row = _dashboard_workload_row(project_id, list(sprints.values_list('id', flat=True)), me, resolver)
            if row:
                item['workload'] = row
                continue
        # AI GENERATED CODE END
        if project_source_ids is not None:
            sprint_items = sprint_items.filter(source_config_id__in=project_source_ids)
        sprint_items = workload_items(sprint_items, workload_settings)
        tasks = sprint_items.filter(assignee_email__in=developer_emails)
            
        # 4. Count tasks based on their status
        buckets = [workload_bucket(s, c) for s, c in tasks.values_list('status', 'status_category')]
        total_tasks = len(buckets)
        in_progress_count = buckets.count('in_progress')
        completed_count = buckets.count('done')
        todo_count = buckets.count('todo')
        
        # 5. Workload status: items vs the developer's ideal range (level x allocation); percentile = rank.
        # Uses all assigned items (done + in progress + todo), so the day of the sprint doesn't matter.
        team_counts = defaultdict(int)
        rows = (
            sprint_items.exclude(assignee_email__isnull=True).exclude(assignee_email='')
            .values('assignee_email').annotate(n=Count('id'))
        )
        for row in rows:
            team_counts[resolver.resolve(row['assignee_email'].strip().lower()).lower()] += row['n']
        team_counts[me] = total_tasks
        # AI GENERATED CODE START
        totals = allocation_totals()
        workload = team_workload(team_counts, days, alloc_tl, settings_tl, resolver, totals=totals)[0].get(me)
        not_allocated = (
            alloc_tl and get_workload_settings(days[0], settings_tl)['use_allocation']
            and not any(allocation_for(alloc_tl, me, d) for d in days)
        )
        if workload is None and not_allocated:
            # No items and no share on the project in the sprint's month: nothing to judge.
            workload = {'percentile': None, 'status': 'Not allocated', 'effective_load': 0,
                        'capacity': None, 'ideal_min': None, 'ideal_max': None}
        elif workload is None:
            # No items in the sprint: the ideal range still comes from level x allocation (count doesn't matter).
            ideal = team_workload({me: 1}, days, alloc_tl, settings_tl, resolver, totals=totals)[0][me]
            workload = {'percentile': None, 'status': 'Underutilised', 'effective_load': 0,
                        'capacity': ideal['capacity'], 'ideal_min': ideal['ideal_min'], 'ideal_max': ideal['ideal_max']}
        # AI GENERATED CODE END
        workload_status = workload['status']
            
        # 6. Inject the workload data into the response item
        item['workload'] = {
            'total': total_tasks,
            'in_progress': in_progress_count,
            'completed': completed_count,
            'todo': todo_count,
            'status': workload_status,
            'percentile': workload['percentile'],
            'effective_load': workload['effective_load'],
            'capacity': workload.get('capacity'),
            'ideal_min': workload.get('ideal_min'),
            'ideal_max': workload.get('ideal_max'),
            # AI GENERATED CODE START
            # Same fields as the dashboard card row: False + warning when the sprint's month has no share.
            'has_allocation': not not_allocated,
            'allocation_warning': (
                f'No allocation on this project in {days[0]:%b %Y}. Workload status may not be accurate.'
                if not_allocated else None
            ),
            # AI GENERATED CODE END
        }


# AI GENERATED CODE START
def _project_sprint(sprint_id, project_id):
    """
    (sprint, error) for the picked sprint. No sprint picked: (None, None). A sprint id that is not a number,
    unknown, or of another project: (None, 400 response). The UI only offers the project's own sprints, so
    this is a bad API call; it used to raise a 500.
    """
    if sprint_id in (None, '', 'null', 'undefined'):
        return None, None
    sprint = Sprint.objects.filter(id=sprint_id).first() if str(sprint_id).isdecimal() else None
    if sprint and SourceConfiguration.objects.filter(id=sprint.source_config_id, project_id=project_id).exists():
        return sprint, None
    return None, Response({"error": "Sprint does not belong to this project"}, status=400)
# AI GENERATED CODE END


# AI GENERATED CODE START
def _picked_sprints(request, project_id):
    """
    (pick, error) from ?sprint_ids=, the dashboard's sprint filter. "all" = All Sprints, "1,2" = those sprints
    ([Sprint]), None = not sent. Ignored without a project, like on the dashboard.
    """
    raw = (request.query_params.get('sprint_ids') or '').strip()
    if raw in ('', 'null', 'undefined') or not project_id or project_id in ['null', 'undefined', 'all']:
        return None, None
    if not project_id.isdecimal():
        return None, Response({"error": "Invalid project_id"}, status=400)
    if raw == 'all':
        return 'all', None
    sprints = []
    for sprint_id in dict.fromkeys(i.strip() for i in raw.split(',')):
        sprint, error = _project_sprint(sprint_id, project_id)
        if error:
            return None, error
        if sprint:
            sprints.append(sprint)
    return sprints or 'all', None


def _sprint_rows(email, project_id=None, pick='all', limit=5):
    """
    The developer's rows per project and sprint end date: ({project id: {end date: [rows]}}, ids of those sprints,
    {(project id, end date): sprint names}). No rows on a date = the developer was not in that sprint (N/A, not 0).
    No project = All Projects: the developer's allocated, active ones where they had a sprint lately.
    pick: "all" = last `limit` completed sprints of each project, as the dashboard's All Sprints (the running one
    has partial numbers); [Sprint] = exactly these.
    """
    rows = DeveloperMetrics.objects.filter(developer_email__iexact=email, project__isnull=False)
    if project_id:
        rows = rows.filter(project_id=project_id)
    else:
        rows = rows.filter(project__is_active=True)
        allocated = _allocated_project_ids(email)
        if allocated:
            rows = rows.filter(project_id__in=allocated)
    if pick == 'all':
        rows = rows.filter(sprint_end_date__lt=timezone.localdate())

    ids_of = {}  # (project id, sprint name, end date) -> sprint ids
    if isinstance(pick, list):
        for s in pick:
            end = s.end_date or s.start_date
            # A picked backlog list has no dates: its row carries a made-up one, so match it by name.
            ends = [end.date()] if end else rows.filter(sprint_name=s.name).values_list('sprint_end_date', flat=True)
            for day in ends:
                ids_of.setdefault((int(project_id), s.name, day), []).append(s.id)
    else:
        # Only real sprints that have started. A backlog list has no dates: its row carries a made-up one (1 January).
        project_of = dict(SourceConfiguration.objects.values_list('id', 'project_id'))
        for sid, source_id, name, start, end, status in Sprint.objects.values_list(
                'id', 'source_config_id', 'name', 'start_date', 'end_date', 'status'):
            if (end or start) and (start <= timezone.now() if start else status != 'future'):
                ids_of.setdefault((project_of.get(source_id), name, (end or start).date()), []).append(sid)

    by_project = {}
    for r in rows.select_related('project').order_by('sprint_name'):
        if (r.project_id, r.sprint_name, r.sprint_end_date) in ids_of:
            by_project.setdefault(r.project_id, {}).setdefault(r.sprint_end_date, []).append(r)

    # The project's own sprints, whether the developer was in them or not: where the dashboard reads them too.
    if isinstance(pick, list):
        sprints = [key for key in ids_of if any(s.end_date or s.start_date for s in pick if s.name == key[1])]
    else:
        sprints = SprintMetrics.objects.filter(sprint_end_date__lt=timezone.localdate())
        sprints = sprints.filter(project_id=project_id) if project_id else sprints.filter(project_id__in=list(by_project))
        sprints = [key for key in sprints.order_by('sprint_name').values_list('project_id', 'sprint_name', 'sprint_end_date')
                   if key in ids_of]
    names = {}
    for pid, name, end in sprints:
        by_project.setdefault(pid, {}).setdefault(end, [])
        names.setdefault((pid, end), []).append(name)
    for pid, by_date in by_project.items():
        for end, same_day in by_date.items():
            if same_day:
                names[(pid, end)] = list(dict.fromkeys(r.sprint_name for r in same_day))

    if not isinstance(pick, list):
        by_project = {pid: {end: by_date[end] for end in sorted(by_date)[-limit:]} for pid, by_date in by_project.items()}
    if not project_id:
        # A project the developer left long ago is not current work. Same cut-off as the dashboard's Team Workload:
        # ponytail: five 2-week sprints; store sprint length if teams differ a lot.
        cutoff = timezone.localdate() - timedelta(days=5 * 14)
        by_project = {pid: by_date for pid, by_date in by_project.items()
                      if any(same_day and end >= cutoff for end, same_day in by_date.items())}
    sprint_ids = {sid for pid, by_date in by_project.items() for end in by_date
                  for name in names[(pid, end)] for sid in ids_of[(pid, name, end)]}
    return by_project, sorted(sprint_ids), names


def _average(values):
    """Mean of what is known; None when nothing is."""
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _sprints_label(pick):
    if pick == 'all':
        return 'All Sprints'
    return pick[0].name if len(pick) == 1 else f'{len(pick)} Sprints Selected'


def _points_per_sprint(rows):
    """
    Average story points of a sprint per project; several projects (All Projects) are added up: someone working
    on two projects delivers both (effort velocity, Dec 2026).
    """
    sprints = {}  # project id -> {sprint: points}
    for r in rows:
        of_project = sprints.setdefault(r.project_id, {})
        key = (r.sprint_name, r.sprint_end_date)
        of_project[key] = of_project.get(key, 0) + (r.story_points_completed or 0)
    return sum(sum(p.values()) / len(p) for p in sprints.values())


def _sprints_summary(rows, pick):
    """One row for the cards over several sprints: points per sprint and rates are averages, counts are totals.
    Only over the sprints the developer was in; all null (N/A) if they were in none."""
    average = lambda field: _average(getattr(r, field) for r in rows)
    counts = ('items_completed', 'commits_count', 'prs_authored', 'prs_merged', 'prs_reviewed', 'defects_attributed')
    summary = {
        'story_points_completed': round(_points_per_sprint(rows), 1),
        **{f: sum(getattr(r, f) or 0 for r in rows) for f in counts},
        'avg_review_time_hours': average('avg_review_time_hours'),
        'coverage_avg_percent': average('coverage_avg_percent'),
        'ai_usage_percent': average('ai_usage_percent') or 0,
        'code_ai_usage_percent': average('code_ai_usage_percent') or 0,
        'dmt_compliance_rate': average('dmt_compliance_rate'),
        'sprint_name': _sprints_label(pick),
        'sprint_end_date': None,
        'is_selected': True,
        'is_summary': True,
    }
    if not rows:
        summary.update(dict.fromkeys(
            ('story_points_completed', *counts, 'ai_usage_percent', 'code_ai_usage_percent'), None))
    return summary
# AI GENERATED CODE END


class DeveloperMetricsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        # 'id' here is the developer_email
        project_id = request.query_params.get('project_id')
        sprint_id = request.query_params.get('sprint_id')
        try:
            limit = int(request.query_params.get('limit', 5))
            if limit > 50: limit = 50
            # AI GENERATED CODE START
            limit = max(limit, 1)
            # AI GENERATED CODE END
        except ValueError:
            limit = 5

        from .analytics.identity_resolver import IdentityResolver, get_inactive_user_emails_expanded
        resolver = IdentityResolver()
        resolver.load()
        resolved_id = resolver.resolve(id)

        inactive_user_emails = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        if resolved_id in inactive_user_emails or id in inactive_user_emails:
            return Response({"error": "Developer is inactive"}, status=403)

        # AI GENERATED CODE START
        metrics_qs = _started_sprints_only(
            DeveloperMetrics.objects.filter(developer_email__iexact=resolved_id)
        ).order_by('-sprint_end_date')
        # AI GENERATED CODE END

        # AI GENERATED CODE START
        pick, error = _picked_sprints(request, project_id)
        if error:
            return error
        all_projects = not project_id or project_id in ['null', 'undefined', 'all']
        if all_projects:
            project_id, pick = None, 'all'
        if pick:
            # --- All Projects, or one project with All Sprints / several picked: a summary row for the cards, then
            # the sprints, newest first ---
            by_project, sprint_ids, _ = _sprint_rows(resolved_id, project_id, pick, limit)
            rows = [r for by_date in by_project.values() for same_day in by_date.values() for r in same_day]
            rows.sort(key=lambda r: (r.project.name, r.sprint_name))
            rows.sort(key=lambda r: r.sprint_end_date, reverse=True)
            summary = _sprints_summary(rows, pick)
            if all_projects:
                sprint_ids = None  # the dashboard's own All Projects card
                # The page drops the row with this name from its charts.
                summary['sprint_name'] = 'All Projects (Current)'
                summary['project_names'] = sorted({r.project.name for r in rows})
            elif isinstance(pick, list):
                sprint_ids = [s.id for s in pick]
            summary['workload'] = _dashboard_workload_row(
                project_id, sprint_ids, resolver.resolve(resolved_id.strip().lower()).lower(), resolver)
            data = DeveloperMetricsSerializer(rows, many=True).data
            for item, r in zip(data, rows):
                item['story_points_completed'] = round(item['story_points_completed'] or 0, 1)  # effort shares are fractions
                item['project_name'] = r.project.name
                item['project_id'] = r.project_id
            return Response([summary, *data])
        # AI GENERATED CODE END

        if project_id:
            # --- Specific project, one sprint ---
            metrics = list(metrics_qs.filter(project_id=project_id)[:limit])
            
            # AI GENERATED CODE START
            sprint_obj, error = _project_sprint(sprint_id, project_id)
            if error:
                return error
            if sprint_obj:
                # Same-name sprints of two sources can end on different days: prefer the picked one's row.
                # Read straight from the table: it may be outside the top rows, or a sprint that has not started.
                end = sprint_obj.end_date or sprint_obj.start_date
                rows = DeveloperMetrics.objects.filter(
                    developer_email__iexact=resolved_id, project_id=project_id, sprint_name=sprint_obj.name
                )
                sprint_metric = min(rows, key=lambda m: not end or m.sprint_end_date != end.date(), default=None)

                if not sprint_metric or sprint_metric.pk not in {m.pk for m in metrics}:
                    if sprint_metric:
                        metrics.append(sprint_metric)
                    else:
                        # Doesn't exist at all, construct an empty synthetic metric
                        sprint_metric = DeveloperMetrics(
                            developer_email=resolved_id,
                            project_id=project_id,
                            sprint_name=sprint_obj.name,
                            sprint_end_date=sprint_obj.end_date.date() if sprint_obj.end_date else timezone.localdate(),
                            story_points_completed=0,
                            items_completed=0,
                            commits_count=0,
                            prs_authored=0,
                            prs_merged=0,
                            prs_reviewed=0,
                            avg_review_time_hours=0,
                            defects_attributed=0,
                            coverage_avg_percent=0,
                            dmt_compliance_rate=None,
                            ai_usage_percent=0
                        )
                        metrics.append(sprint_metric)

                # Re-sort to maintain chronological order for the TrendingChart
                def _get_sort_date(m):
                    d = m.sprint_end_date
                    if not d:
                        return date.min
                    # This should no longer be needed now that we cast to date,
                    # but keeping it for safety in case of DB anomalies.
                    if isinstance(d, datetime):
                        return d.date()
                    return d

                metrics.sort(key=_get_sort_date, reverse=True)
            # AI GENERATED CODE END

            if metrics and hasattr(metrics[0], '__dict__'):
                serializer = DeveloperMetricsSerializer(metrics, many=True)
                data = serializer.data
                
                # Inject workload stats
                # AI GENERATED CODE START
                # The page shows the selected sprint's row (else the first): only it needs the full team calculation.
                shown = sprint_obj.name if sprint_obj else (data[0].get('sprint_name') if data else None)
                _inject_workload(data, resolved_id, project_id, shown_sprint=shown)
                # AI GENERATED CODE END

                # Inject is_selected field into the serialized output and format integers
                for item in data:
                    if 'story_points_completed' in item and item['story_points_completed'] is not None:
                        item['story_points_completed'] = int(round(item['story_points_completed']))
                    # AI GENERATED CODE START
                    if sprint_obj and item.get('id') == sprint_metric.pk:
                        item['is_selected'] = True
                    # AI GENERATED CODE END
                return Response(data)
            return Response(metrics)


# AI GENERATED CODE START
class DeveloperTrendsView(APIView):
    """
    Velocity History and Compliance Trend of the developer page: one line per project.
    ?project_id= one project; without it All Projects (allocated, active, with a sprint lately).
    ?limit= completed sprints per project (default 5). ?sprint_ids= as in DeveloperMetricsView (project only).
    points = the places on the X axis, oldest first. The projects' sprints end on different days, so a place is not a
    date but "Latest sprint", "2nd last sprint"...: every project's newest sprint is on the last one. With one project
    the places are named after its sprints. Values are keyed by project id; a project with fewer sprints has no key on
    the first places. Null story points = the developer was not in that sprint (N/A); only compliance null = nothing
    to score in it. Story points are the stored velocity of the sprint, the same number the cards average.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        from django.contrib.humanize.templatetags.humanize import ordinal
        from .analytics.identity_resolver import IdentityResolver, get_inactive_user_emails_expanded
        try:
            limit = min(max(int(request.query_params.get('limit', 5)), 1), 50)
        except ValueError:
            limit = 5
        resolver = IdentityResolver()
        resolver.load()
        email = resolver.resolve(id)
        inactive = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        if email in inactive or id in inactive:
            return Response({"error": "Developer is inactive"}, status=403)

        project_id = request.query_params.get('project_id')
        if not project_id or project_id in ['null', 'undefined', 'all']:
            project_id = None
        elif not project_id.isdecimal():  # isdigit() also accepts '²', which is no id
            return Response({"error": "Invalid project_id"}, status=400)
        pick, error = _picked_sprints(request, project_id)
        if error:
            return error
        by_project, _, sprint_names = _sprint_rows(email, project_id, pick or 'all', limit)
        projects = dict(Project.objects.filter(id__in=list(by_project)).values_list('id', 'name'))

        places = max(map(len, by_project.values()), default=0)
        points = [{'label': f'{ordinal(n)} last sprint' if n > 1 else 'Latest sprint',
                   'sprints': {}, 'end_dates': {}, 'story_points': {}, 'compliance': {}} for n in range(places, 0, -1)]
        for pid, by_date in by_project.items():
            # Two teams' sprints can end together: one point.
            for point, (end, same_day) in zip(points[places - len(by_date):], sorted(by_date.items())):
                scored = [r.dmt_compliance_rate for r in same_day if r.dmt_compliance_rate is not None]
                key = str(pid)
                names = sprint_names[(pid, end)]
                point['sprints'][key] = ' + '.join(names)
                point['end_dates'][key] = end
                if project_id:  # without the dates some names carry, like the dashboard's graph
                    point['label'] = ' + '.join(n.split(' (')[0] for n in names)
                point['story_points'][key] = round(sum(r.story_points_completed or 0 for r in same_day), 1) if same_day else None
                point['compliance'][key] = round(sum(scored) / len(scored), 2) if scored else None
        return Response({
            'projects': [{'id': pid, 'name': name} for pid, name in sorted(projects.items(), key=lambda p: p[1].lower())],
            'points': points,
        })
# AI GENERATED CODE END


# AI GENERATED CODE START
class DeveloperEffortView(APIView):
    """
    Effort card and its details: planned vs actual hours over the velocity card's sprints. All Projects, or a project
    without a picked sprint: per-sprint average of the last 5 completed ones. ?project_id=&sprint_id=: that sprint.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        from .analytics.effort import developer_effort
        from .analytics.identity_resolver import get_inactive_user_emails_expanded
        resolver = IdentityResolver()
        resolver.load()
        email = resolver.resolve(id)
        inactive = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        if email in inactive or id in inactive:
            return Response({"error": "Developer is inactive"}, status=403)

        project_id = request.query_params.get('project_id')
        if not project_id or project_id in ['null', 'undefined', 'all']:
            project_id = None
        elif not project_id.isdecimal():
            return Response({"error": "Invalid project_id"}, status=400)
        pick, error = _picked_sprints(request, project_id)
        if project_id and not pick and not error:
            sprint, error = _project_sprint(request.query_params.get('sprint_id'), project_id)
            pick = [sprint] if sprint else None
        if error:
            return error
        if not isinstance(pick, list):
            pick = Sprint.objects.filter(id__in=_sprint_rows(email, project_id)[1])
        return Response(developer_effort(email, pick, resolver))
# AI GENERATED CODE END


class DeveloperComparisonView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, id):
        # 'id' is developer_email
        project_id = request.query_params.get('project_id')
        is_all_projects = not project_id or project_id in ['null', 'undefined', 'all']

        from .analytics.identity_resolver import IdentityResolver, get_inactive_user_emails_expanded
        resolver = IdentityResolver()
        resolver.load()
        resolved_id = resolver.resolve(id)

        inactive_user_emails = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))
        if resolved_id in inactive_user_emails or id in inactive_user_emails:
            return Response({"error": "Developer is inactive"}, status=403)

        if is_all_projects:
            # AI GENERATED CODE START
            return Response(self._over_sprints(resolved_id, None, 'all', inactive_user_emails))
            # AI GENERATED CODE END

        else:
            # --- Specific Project ---
            # AI GENERATED CODE START
            pick, error = _picked_sprints(request, project_id)
            if error:
                return error
            if pick:
                return Response(self._over_sprints(resolved_id, project_id, pick, inactive_user_emails))
            sprint_obj, error = _project_sprint(request.query_params.get('sprint_id'), project_id)
            if error:
                return error
            if sprint_obj:
                sprint_name = sprint_obj.name
            else:
                # No sprint picked: the sprint the Velocity card shows — the developer's latest row in this
                # project (same order as DeveloperMetricsView). Taking the project's latest SprintMetrics row
                # instead picked the running sprint (0 / 0) and a different sprint than the card's value.
                latest_row = _started_sprints_only(DeveloperMetrics.objects.filter(
                    developer_email__iexact=resolved_id, project_id=project_id
                )).order_by('-sprint_end_date').first()
                if latest_row:
                    sprint_name = latest_row.sprint_name
                else:
                    # Developer has no rows here: the project's latest completed sprint for the team average.
                    latest_done = SprintMetrics.objects.filter(
                        project_id=project_id, sprint_end_date__lt=timezone.localdate()
                    ).order_by('-sprint_end_date').first()
                    if not latest_done:
                        return Response({})
                    sprint_name = latest_done.sprint_name

            last_sprint = SprintMetrics.objects.filter(
                project_id=project_id, sprint_name=sprint_name
            ).order_by('-sprint_end_date').first()

            dev_agg = DeveloperMetrics.objects.filter(
                developer_email__iexact=resolved_id,
                sprint_name=sprint_name,
                # AI GENERATED CODE END
                project_id=project_id
            ).aggregate(
                story_points_completed=Sum('story_points_completed'),
                dmt_compliance_rate=Avg('dmt_compliance_rate')
            )
            dev_points = dev_agg['story_points_completed'] or 0
            dev_compliance = dev_agg['dmt_compliance_rate'] or 0

            # Team average from DeveloperMetrics for this sprint + project
            
            from data.analytics.identity_resolver import get_inactive_user_emails_expanded
            inactive_user_emails = get_inactive_user_emails_expanded(tenant=getattr(request.user, 'tenant', None))

            team_agg = DeveloperMetrics.objects.filter(
                # AI GENERATED CODE START
                sprint_name=sprint_name,
                # AI GENERATED CODE END
                project_id=project_id
            ).exclude(developer_email__in=inactive_user_emails).values('developer_email').annotate(
                total_points=Sum('story_points_completed')
            ).aggregate(avg_points=Avg('total_points'))
            team_avg_points = round(team_agg['avg_points'] or 0, 2)

            res_data = {
                "velocity": {"you": round(dev_points, 2), "team_avg": team_avg_points},
                "compliance": {
                    "you": round(dev_compliance, 2),
                    # AI GENERATED CODE START
                    # A picked sprint with no rollup row yet shows 0, as before.
                    "team_avg": round(last_sprint.compliance_rate_percent or 0, 2) if last_sprint else 0,
                },
                "sprint_name": sprint_name,
                # AI GENERATED CODE END
            }
            _inject_workload([res_data], resolved_id, project_id)
            return Response(res_data)

    # AI GENERATED CODE START
    def _over_sprints(self, email, project_id, pick, inactive_emails):
        """You vs the team over the same sprints as the cards: each sprint's team average, averaged (All Projects:
        per project, then added up over the projects, like "you")."""
        by_project, _, _ = _sprint_rows(email, project_id, pick)
        mine = [r for by_date in by_project.values() for same_day in by_date.values() for r in same_day]
        sprints = {(r.project_id, r.sprint_name, r.sprint_end_date) for r in mine}
        if not sprints and pick != 'all':  # not in the picked sprints: N/A against their team average
            sprints = {(int(project_id), s.name, (s.end_date or s.start_date).date())
                       for s in pick if s.end_date or s.start_date}
        if not sprints:
            return {}
        these = functools.reduce(operator.or_, (
            Q(project_id=pid, sprint_name=name, sprint_end_date=end) for pid, name, end in sprints))
        team = {}  # project id -> {sprint: {developer: points}}
        for pid, name, end, dev, points in DeveloperMetrics.objects.filter(these).exclude(
                developer_email__in=inactive_emails).values_list(
                'project_id', 'sprint_name', 'sprint_end_date', 'developer_email', 'story_points_completed'):
            devs = team.setdefault(pid, {}).setdefault((name, end), {})
            devs[dev] = devs.get(dev, 0) + (points or 0)
        # Same as the dashboard's compliance card: compliant items / all items of these sprints.
        totals = SprintMetrics.objects.filter(these).aggregate(total=Sum('total_items'), compliant=Sum('compliant_items'))
        data = {
            'velocity': {
                'you': round(_points_per_sprint(mine), 2) if mine else None,
                # Same basis as "you": each project's average over these sprints, added up over the projects.
                'team_avg': round(sum(
                    _average(sum(d.values()) / len(d) for d in by_sprint.values()) or 0 for by_sprint in team.values()), 2),
            },
            'compliance': {
                'you': round(_average(r.dmt_compliance_rate for r in mine) or 0, 2) if mine else None,
                'team_avg': round(100 * (totals['compliant'] or 0) / totals['total'], 2) if totals['total'] else 0,
            },
            'sprint_name': _sprints_label(pick),
        }
        if project_id is None:
            data['sprint_name'] = 'All Projects (Current)'
            data['project_names'] = sorted({r.project.name for r in mine})
        return data
    # AI GENERATED CODE END


class SprintListView(APIView):
    """
    Returns sprints for a given project (ordered newest first),
    or the single latest sprint across all projects if no project_id given.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')

        from django.db.models import F
        if project_id and project_id not in ['null', 'undefined', '']:
            from configuration.models import SourceConfiguration
            source_config_ids = SourceConfiguration.objects.filter(
                project_id=project_id
            ).values_list('id', flat=True)
            sprints = Sprint.objects.filter(
                source_config_id__in=source_config_ids
            ).order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
        else:
            # All-projects mode: return the single latest sprint
            sprints = Sprint.objects.order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))[:1]

        data = [{
            'id': s.id,
            'name': s.name,
            'start_date': s.start_date,
            'end_date': s.end_date,
            'status': s.status,
        } for s in sprints]
        return Response(data)


def _valid_compliance_sprint(project_id, sprint_id):
    """Drop a sprint the screen can't be showing: a stale one left in the URL (notification link or the
    previous project) that isn't the chosen project's, or any sprint on All Projects (it has no sprint
    picker). The views then fall back to each project's latest sprint instead of returning nothing."""
    if not str(sprint_id or '').isdigit():
        return None
    if not str(project_id or '').isdigit():
        return None
    sources = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
    return sprint_id if Sprint.objects.filter(id=sprint_id, source_config_id__in=list(sources)).exists() else None


def _compliance_sprint_ids(project_id, sprint_id):
    """Sprints the Compliance screen covers: the chosen one, else each project's latest started sprint
    (same order as the sprint dropdown, skipping sprints that haven't begun — the SprintSelector default
    does the same), so All Projects = every project's default view combined."""
    if sprint_id and sprint_id not in ['null', 'undefined', '']:
        return [sprint_id]
    used_sources = Sprint.objects.values_list('source_config_id', flat=True).distinct()
    sources = SourceConfiguration.objects.filter(id__in=list(used_sources))
    if project_id and project_id not in ['null', 'undefined', '']:
        sources = sources.filter(project_id=project_id)
    by_project = {}
    for sid, pid in sources.values_list('id', 'project_id'):
        by_project.setdefault(pid, []).append(sid)
    order = (F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
    started = Q(start_date__isnull=True) | Q(start_date__lte=timezone.now())
    ids = []
    for src in by_project.values():
        project_sprints = Sprint.objects.filter(source_config_id__in=src).order_by(*order)
        # A project whose only sprints are still in the future keeps the old pick rather than showing nothing.
        ids.append((project_sprints.filter(started).values_list('id', flat=True).first()
                    or project_sprints.values_list('id', flat=True).first()))
    return [i for i in ids if i]


class ComplianceFlagListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        sprint_id = request.query_params.get('sprint_id')
        sprint_id = _valid_compliance_sprint(project_id, sprint_id)
        
        severity_filter = request.query_params.get('severity')
        if severity_filter:
            severity_filter = severity_filter.lower().strip()
            if severity_filter == 'warnings':
                severity_filter = 'warning'


        # 1. Query root/story work items that are active and not compliant (exclude subtasks, epics, and bugs)
        story_filter = (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio'])) & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')
        
        items = WorkItem.objects.filter(
            story_filter,
            dmt_compliant=False,
            status_category__in=['todo', 'in_progress', 'done']
        ).order_by('-updated_at')

        # 2. Query root/story work items that had violations but are now compliant (fixed later)
        fixed_later_items = WorkItem.objects.filter(
            story_filter,
            had_violations=True,
            dmt_compliant=True,
        ).order_by('-violations_cleared_at')

        # Apply same project filters
        if project_id and project_id not in ['null', 'undefined', '']:
            from configuration.models import SourceConfiguration
            source_config_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
            items = items.filter(source_config_id__in=source_config_ids)
            fixed_later_items = fixed_later_items.filter(source_config_id__in=source_config_ids)

        # work_item_id (from a notification link) is deliberately not a filter: the page highlights that
        # item in the full list, and filtering trapped the list on one item since the URL keeps the id.
        sprint_ids = _compliance_sprint_ids(project_id, sprint_id)
        items = items.filter(sprint_id__in=sprint_ids)
        fixed_later_items = fixed_later_items.filter(sprint_id__in=sprint_ids)

        flags = []
        
        # Get project mapping for efficiency
        from configuration.models import Project, SourceConfiguration
        source_to_project = {
            s['id']: s['project__name'] 
            for s in SourceConfiguration.objects.values('id', 'project__name')
        }

        _AC_VIOLATIONS = {'missing_ac_quality'}
        _TECH_VIOLATIONS = {'missing_pr_link', 'unit_testing_not_done', 'missing_dmt_signoff', 'ai_used_without_exception',
                            'ai_usage_not_reported'}

        # Helper to get assignee names
        # Testers don't own code-level violations (PR link, unit tests, DMT signoff): leave them off those flags.
        from data.analytics.identity_resolver import IdentityResolver
        resolver = IdentityResolver()
        resolver.load()
        # QA = role category/name OR org-chart title says QA/test/quality ("Team Lead" + title "QA Lead" is QA).
        def is_qa(user):
            label = ' '.join(filter(None, [user.role.role_name if user.role else '', user.role.role_category if user.role else '',
                                           user.custom_title])).lower()
            return any(k in label for k in ('qa', 'test', 'quality'))

        users_by_id = {u.id: u for u in User.objects.select_related('role').order_by('is_active')}
        users_by_email = {u.email.lower(): u for u in users_by_id.values() if u.email}  # active wins
        qa_emails = set()
        for u in users_by_id.values():
            if u.email and is_qa(u):
                canonical = resolver.resolve(u.email.lower())
                qa_emails.update(e.lower() for e in resolver.all_aliases(canonical))
                qa_emails.update({u.email.lower(), canonical.lower()})

        # Responsible Tech Lead = first non-QA "lead" at or above EACH developer on the ticket in the org chart
        # (User.parent), so a backend + frontend story shows both the backend and the frontend TL instead of
        # whichever contributor happened to be listed first. Testers are skipped. Falls back to the ticket's
        # Tech Lead field when the org chart has no lead for them.
        def org_chart_tech_lead(work_item):
            emails = [c.get('email') for c in (work_item.assignee_contributions or [])] + [work_item.assignee_email]
            leads = []
            for email in emails:
                email = (email or '').strip().lower()
                if not email or email in qa_emails:
                    continue
                dev = users_by_email.get(resolver.resolve(email).lower()) or users_by_email.get(email)
                seen = set()
                node = dev  # a contributor who is a lead (e.g. AI Team Lead) is the lead for their own part
                while node and node.id not in seen:
                    label = f"{node.role.role_name if node.role else ''} {node.custom_title or ''}".lower()
                    if 'lead' in label and not is_qa(node):
                        name = node.get_full_name() or node.email
                        if name not in leads:
                            leads.append(name)
                        break
                    seen.add(node.id)
                    node = users_by_id.get(node.parent_id)
            return ', '.join(leads) or None

        qa_names = {' '.join(u.get_full_name().split()).casefold() for u in users_by_id.values()
                    if u.get_full_name() and u.email and u.email.lower() in qa_emails}

        def ticket_tech_lead(work_item):
            """Fallback: the ticket's own Tech Lead field, unless that person is QA (matched by email or name)."""
            email = (work_item.tech_lead_email or '').strip().lower()
            name = ' '.join((work_item.tech_lead_name or '').split())
            if (email and email in qa_emails) or (name and name.casefold() in qa_names):
                return None
            return name or email or None

        def get_assignee_names(work_item, code_level=False):
            def keep(email):
                return not (code_level and email and email.strip().lower() in qa_emails)
            if work_item.assignee_contributions and len(work_item.assignee_contributions) > 1:
                names = [c.get('name') or c.get('email', '') for c in work_item.assignee_contributions
                         if c.get('email') and keep(c['email'])]
                return names or ['Unassigned']
            if not keep(work_item.assignee_email):
                return ['Unassigned']
            primary = work_item.assignee_name
            if not primary or primary == 'None':
                primary = work_item.assignee_email
            if not primary or primary == 'None':
                primary = 'Unassigned'
            return [primary]

        def detected_at(work_item):
            """When the item's latest violation episode was detected (the card date); last update if unknown."""
            history = work_item.violation_history or []
            last = history[-1] if history and isinstance(history[-1], dict) else {}
            return last.get('detected_at') or work_item.updated_at

        # Process active non-compliant items
        for item in items:
            project_name = source_to_project.get(item.source_config_id, "Unknown Project")

            for failure in item.compliance_failures:
                if failure in _AC_VIOLATIONS:
                    responsible_role = 'PM'
                    responsible_name = item.pm_name or item.pm_email or None
                elif failure in _TECH_VIOLATIONS:
                    responsible_role = 'Tech Lead'
                    responsible_name = org_chart_tech_lead(item) or ticket_tech_lead(item)
                else:
                    responsible_role = None
                    responsible_name = None

                severity = "critical" if item.status_category == 'done' else "warning"
                
                if severity_filter and severity_filter != severity:
                    continue

                assignee_names = get_assignee_names(item, code_level=failure in _TECH_VIOLATIONS)
                flags.append({
                    "id": f"{item.id}-{failure}",
                    "work_item_id": item.id,
                    "work_item_title": item.title,
                    "flag_type": failure,
                    "severity": severity,
                    "created_at": detected_at(item),
                    "project_name": project_name,
                    "assignee_name": assignee_names[0],
                    "assignee_names": assignee_names,
                    "responsible_role": responsible_role,
                    "responsible_name": responsible_name,
                    "fixed_later": False,
                    "violations_cleared_at": None,
                })

        # Process historical fixed later items (resolved, so never part of a critical/warning filter or its card count)
        for item in ([] if severity_filter else fixed_later_items):
            project_name = source_to_project.get(item.source_config_id, "Unknown Project")

            # Get historical failures from violation history
            historical_failures = []
            if item.violation_history and isinstance(item.violation_history, list):
                last_entry = item.violation_history[-1]
                if isinstance(last_entry, dict):
                    historical_failures = last_entry.get('failures', [])
            
            if not historical_failures:
                historical_failures = ['unknown']

            for failure in historical_failures:
                if failure in _AC_VIOLATIONS:
                    responsible_role = 'PM'
                    responsible_name = item.pm_name or item.pm_email or None
                elif failure in _TECH_VIOLATIONS:
                    responsible_role = 'Tech Lead'
                    responsible_name = org_chart_tech_lead(item) or ticket_tech_lead(item)
                else:
                    responsible_role = None
                    responsible_name = None

                severity = "critical" if item.status_category == 'done' else "warning"
                
                if severity_filter and severity_filter != severity:
                    continue

                assignee_names = get_assignee_names(item, code_level=failure in _TECH_VIOLATIONS)
                flags.append({
                    "id": f"{item.id}-{failure}",
                    "work_item_id": item.id,
                    "work_item_title": item.title,
                    "flag_type": failure,
                    "severity": severity,
                    "created_at": detected_at(item),
                    "project_name": project_name,
                    "assignee_name": assignee_names[0],
                    "assignee_names": assignee_names,
                    "responsible_role": responsible_role,
                    "responsible_name": responsible_name,
                    "fixed_later": True,
                    "violations_cleared_at": item.violations_cleared_at,
                })

        # Pagination support
        try:
            page = int(request.query_params.get('page', 1))
        except ValueError:
            page = 1

        try:
            page_size = int(request.query_params.get('page_size', 10))
        except ValueError:
            page_size = 10

        # total_count = active violations only, so it equals the Critical + Warning cards;
        # fixed-later rows still page through the list (total_pages) and are counted separately.
        fixed_later_count = sum(1 for f in flags if f['fixed_later'])
        total_count = len(flags) - fixed_later_count
        import math
        total_pages = math.ceil(len(flags) / page_size) if flags else 0

        start_idx = (page - 1) * page_size
        end_idx = start_idx + page_size
        paginated_flags = flags[start_idx:end_idx]

        # AI GENERATED CODE START
        # A notification link names its item: tell the page which page holds it (null = not in this list),
        # so it jumps there instead of fetching page after page.
        extra = {}
        focus = request.query_params.get('work_item_id', '')
        if focus.isdigit():
            idx = next((i for i, f in enumerate(flags) if f['work_item_id'] == int(focus)), None)
            extra['target_page'] = idx // page_size + 1 if idx is not None and page_size > 0 else None
        # AI GENERATED CODE END

        return Response({
            "status_code": 200,
            "message": "Data retrieved successfully",
            "data": paginated_flags,
            "current_page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "total_count": total_count,
            "fixed_later_count": fixed_later_count,
            # AI GENERATED CODE START
            **extra,
            # AI GENERATED CODE END
        })

class ComplianceFlagResolveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, id):
        # ID format: "{item_id}-{failure_type}"
        try:
            item_id, failure_type = id.split('-')
            # Resolution logic depends on failure type. 
            # For now, we might just mark it as exception approved if user has rights
            item = WorkItem.objects.get(id=item_id)
            item.dmt_exception_required = True
            item.dmt_exception_reason = "Manual resolution via portal"
            item.exception_approver = request.user.username
            item.save()
            return Response({"status": "resolved"})
        except Exception as e:
            return Response({"error": str(e)}, status=400)

class ComplianceSummaryView(APIView):
    """
    Returns KPI summary stats for the Compliance page, all from live WorkItem counts:
    - overall_health: compliant_items / total_items
    - critical_count: one per failure on non-compliant items with status_category == 'done'
    - warning_count: one per failure on non-compliant items in todo / in_progress
    - compliant_items / total_items
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        sprint_id = request.query_params.get('sprint_id')
        sprint_id = _valid_compliance_sprint(project_id, sprint_id)

        story_filter = (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio'])) & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')

        # --- Live violation counts from WorkItems (filtered by sprint, exclude subtasks and epics/features) ---
        items_qs = WorkItem.objects.filter(
            story_filter,
            status_category__in=['todo', 'in_progress', 'done']
        )
        if project_id and project_id not in ['null', 'undefined', '']:
            from configuration.models import SourceConfiguration
            source_config_ids = SourceConfiguration.objects.filter(
                project_id=project_id
            ).values_list('id', flat=True)
            items_qs = items_qs.filter(source_config_id__in=source_config_ids)

        items_qs = items_qs.filter(sprint_id__in=_compliance_sprint_ids(project_id, sprint_id))

        total = items_qs.count()
        compliant = items_qs.filter(dmt_compliant=True).count()
        non_compliant = items_qs.filter(dmt_compliant=False)
        # One flag per failure (what ComplianceFlagListView lists), not one per item.
        critical_count = warning_count = 0
        for status_cat, failures in non_compliant.values_list('status_category', 'compliance_failures'):
            n = len(failures or [])
            if status_cat == 'done':
                critical_count += n
            else:
                warning_count += n

        # Same counts as the cards next to it. The SprintMetrics rollup was used when within 5 pts, so the
        # card could disagree with its own total/compliant (61.9% shown for 6 of 10 compliant).
        overall_health = round((compliant / total * 100), 1) if total > 0 else 0

        return Response({
            "overall_health": overall_health,
            "critical_count": critical_count,
            "warning_count": warning_count,
            "total_items": total,
            "compliant_items": compliant,
        })

class ComplianceFixedLaterView(APIView):
    """
    Returns work items that had violations at some point but are now compliant.
    had_violations=True AND dmt_compliant=True → "fixed later" items.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        sprint_id = request.query_params.get('sprint_id')
        sprint_id = _valid_compliance_sprint(project_id, sprint_id)

        
        story_filter = (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio'])) & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')

        items = WorkItem.objects.filter(
            story_filter,
            had_violations=True,
            dmt_compliant=True,
        ).order_by('-violations_cleared_at')

        if project_id and project_id not in ['null', 'undefined', '']:
            from configuration.models import SourceConfiguration
            source_config_ids = SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True)
            items = items.filter(source_config_id__in=source_config_ids)

        items = items.filter(sprint_id__in=_compliance_sprint_ids(project_id, sprint_id))

        from configuration.models import SourceConfiguration
        source_to_project = {
            s['id']: s['project__name']
            for s in SourceConfiguration.objects.values('id', 'project__name')
        }

        result = []
        for item in items:
            assignee = item.assignee_name or item.assignee_email or "Unassigned"
            if assignee == 'None':
                assignee = "Unassigned"
            result.append({
                "id": item.id,
                "work_item_id": item.id,  # same id the flags list uses
                "external_id": item.external_id,
                "work_item_title": item.title,
                "assignee_name": assignee,
                "project_name": source_to_project.get(item.source_config_id, "Unknown Project"),
                "violations_cleared_at": item.violations_cleared_at,
                "violation_history": item.violation_history,
                "updated_at": item.updated_at,
            })

        return Response(result)


class AIInsightListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        insight_type = request.query_params.get('insight_type', 'general')
        insights_qs = AIInsight.objects.filter(insight_type=insight_type).order_by('-created_at')

        if project_id and project_id != 'null':
            insights_qs = insights_qs.filter(project_id=project_id)
        else:
            # Return global insights (not specific to any project)
            insights_qs = insights_qs.filter(project__isnull=True)

        insights = list(insights_qs[:10])
        
        # Filter suggestions to only show 'pending' ones in the response
        for insight in insights:
            if insight.suggestions and isinstance(insight.suggestions, list):
                insight.suggestions = [s for s in insight.suggestions if s.get('status', 'pending') == 'pending']
                
        serializer = AIInsightSerializer(insights, many=True)
        return Response(serializer.data)

    def post(self, request):
        # Trigger fresh insight generation (Streaming)
        # Get tenant config
        try:
            tenant = Tenant.objects.get(schema_name=connection.schema_name)
            if not tenant.ai_api_key:
                return Response({"error": "AI not configured"}, status=400)
                
            client = AIClient(tenant.ai_api_key, tenant.ai_base_url, tenant.ai_model)
            
            # Streaming response
            def event_stream():
                messages = request.data.get('messages', [])
                for chunk in client.stream_chat(messages):
                    yield f"data: {chunk}\n\n"
            
            from django.http import StreamingHttpResponse
            return StreamingHttpResponse(event_stream(), content_type='text/event-stream')
            
        except Tenant.DoesNotExist:
            return Response({"error": "Tenant context missing"}, status=400)

class AIInsightRefreshView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        project_id = request.data.get('project_id')
        insight_type = request.data.get('insight_type', 'general')
        sprint_id = request.data.get('sprint_id')
        schema_name = getattr(request.user, 'tenant', None).schema_name if hasattr(request.user, 'tenant') else connection.schema_name
        
        # Trigger Celery task
        from .ai.tasks import analyze_sprint
        if insight_type == 'deep_sprint' and sprint_id:
            analyze_sprint.delay(sprint_id=sprint_id, project_id=project_id, schema_name=schema_name)
        else:
            refresh_ai_insights.delay(project_id=project_id, schema_name=schema_name)
        
        return Response({
            "status": "success",
            "message": "AI insight refresh triggered"
        })


class AIInsightFeedbackView(APIView):
    permission_classes = [IsAuthenticated]
    
    def patch(self, request, insight_id):
        suggestion_id = request.data.get('suggestion_id')
        status = request.data.get('status')
        
        if not all([insight_id, suggestion_id, status]):
            return Response({"error": "Missing required fields"}, status=400)
            
        try:
            insight = AIInsight.objects.get(id=insight_id)
            
            # Find and update the suggestion
            updated = False
            for suggestion in insight.suggestions:
                if str(suggestion.get('id')) == str(suggestion_id):
                    suggestion['status'] = status
                    from django.utils import timezone
                    suggestion['updated_at'] = timezone.now().isoformat()
                    updated = True
                    break
                    
            if not updated:
                return Response({"error": "Suggestion not found in insight"}, status=404)
                
            insight.save(update_fields=['suggestions'])
            return Response({"success": True})
            
        except AIInsight.DoesNotExist:
            return Response({"error": "AIInsight not found"}, status=404)


class WorkloadWarningsView(APIView):
    """
    GET /api/dashboard/workload-warnings/?project_id=&sprint_ids=1,2
    Setup gaps for the workload screen banner: {"warnings": [{"code", "message"}]}.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .analytics.workload import workload_warnings

        project_id = request.query_params.get('project_id')
        if project_id in (None, '', 'null', 'undefined', 'all'):
            project_id = None
        elif not str(project_id).isdigit():
            return Response({'error': 'project_id must be a number.'}, status=400)
        sprint_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
        return Response({'warnings': workload_warnings(project_id, sprint_ids or None)})


class AssigneeDistributionView(APIView):
    """
    GET /api/dashboard/assignee-distribution/
    Returns per-assignee workload breakdown for the given project (or globally).
    Prefers linked User records but falls back to raw assignee_email strings.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        project_id = request.query_params.get('project_id')
        start_date = request.query_params.get('start_date')
        end_date = request.query_params.get('end_date')
        
        if start_date and not end_date:
            end_date = timezone.localdate().strftime('%Y-%m-%d')
        date_filtered = bool(start_date or end_date)


        from .models import Sprint, SprintMetrics
        from configuration.models import SourceConfiguration
        from django.db.models import Q
        from collections import defaultdict

        # Identify sprints — date range when provided, otherwise the last `sprint_window`
        # completed sprints (the running one is left out, same as the KPI cards).
        from django.db.models import F
        from .analytics.workload import (
            get_workload_settings, team_workload, workload_items, co_assigned, allocation_timeline, allocation_for, sprint_day,
            member_allocations, workload_note, allocation_note, allocation_gaps, with_carried_over, workload_bucket,
            allocation_warning, average_allocation, settings_timeline,
            # AI GENERATED CODE START
            capacity_parts, capacity_days, allocation_totals,
            # AI GENERATED CODE END
        )
        settings_tl = settings_timeline()  # read once: every settings lookup below is by day off this timeline
        workload_settings = get_workload_settings(timeline=settings_tl)
        window = workload_settings['sprint_window']
        now = timezone.now()
        # Default window = last N completed sprints, same as the KPI cards (running sprint: pick it explicitly).
        completed = Q(end_date__lt=now)
        # One judging day per sprint in the window (level, settings and allocation in effect then).
        days = []
        # AI GENERATED CODE START
        day_of_sprint = {}  # sprint id -> its judging day
        project_of_sprint = {}  # All Projects: sprint id -> its project id
        passed = {}  # carried-over item id -> window sprint ids it passed through
        # AI GENERATED CODE END
        project_parts = []  # All Projects: (project id, Q of its window items, judging days) per project
        try:
            if project_id and project_id not in ['null', 'undefined']:
                source_ids = list(SourceConfiguration.objects.filter(project_id=project_id).values_list('id', flat=True))

                sprint_qs = Sprint.objects.filter(source_config_id__in=source_ids).order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
                sprint_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
                if sprint_ids:
                    # Explicit sprint pick overrides the date window (same rule as the summary).
                    sprint_qs = sprint_qs.filter(id__in=sprint_ids)
                elif date_filtered:
                    # Date range: only completed sprints inside it.
                    sprint_qs = sprint_qs.filter(end_date__lt=now)
                    if start_date:
                        sprint_qs = sprint_qs.filter(end_date__gte=start_date)
                    if end_date:
                        sprint_qs = sprint_qs.filter(end_date__lte=end_date)
                else:
                    sprint_qs = sprint_qs.filter(completed)[:window]
                    
                rows = list(sprint_qs.values_list('id', 'start_date', 'end_date'))
                relevant_sprint_ids = [r[0] for r in rows]
                days = [sprint_day(start, end) for _, start, end in rows]
                # AI GENERATED CODE START
                day_of_sprint = {sid: sprint_day(start, end) for sid, start, end in rows}
                # AI GENERATED CODE END

                if relevant_sprint_ids:
                    # AI GENERATED CODE START
                    work_items = WorkItem.objects.filter(with_carried_over(relevant_sprint_ids, passed))
                    # AI GENERATED CODE END
                else:
                    work_items = WorkItem.objects.filter(source_config_id__in=source_ids).none()
            else:
                # Global view: grab the last 5 sprints per active project
            
                projects = Project.objects.all()
                relevant_sprint_ids = []
                # AI GENERATED CODE START
                # Explicit sprint pick (e.g. each project's running sprint for the developer page) overrides the window.
                picked_ids = [i for i in (request.query_params.get('sprint_ids') or '').split(',') if i.isdigit()]
                # AI GENERATED CODE END
                # Old sprints of projects that stopped running sprints don't belong in "last N sprints".
                # ponytail: assumes 2-week sprints for the cut-off; store sprint length if teams differ a lot.
                cutoff = now - timezone.timedelta(days=window * 14)
                recent = Q(end_date__gte=cutoff) | Q(end_date__isnull=True, start_date__gte=cutoff)
                
                for proj in projects:
                    proj_source_ids = list(SourceConfiguration.objects.filter(project=proj).values_list('id', flat=True))
                    if not proj_source_ids:
                        continue
                    sprint_qs = Sprint.objects.filter(source_config_id__in=proj_source_ids).order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
                    # AI GENERATED CODE START
                    if picked_ids:
                        sprint_qs = sprint_qs.filter(id__in=picked_ids)
                    elif date_filtered:
                    # AI GENERATED CODE END
                        sprint_qs = sprint_qs.filter(end_date__lt=now)
                        if start_date:
                            sprint_qs = sprint_qs.filter(end_date__gte=start_date)
                        if end_date:
                            sprint_qs = sprint_qs.filter(end_date__lte=end_date)
                    else:
                        sprint_qs = sprint_qs.filter(completed).filter(recent)[:window]
                    rows = list(sprint_qs.values_list('id', 'start_date', 'end_date'))
                    if rows:
                        relevant_sprint_ids.extend(r[0] for r in rows)
                        # AI GENERATED CODE START
                        project_parts.append((proj.id, with_carried_over([r[0] for r in rows], passed),
                                              [sprint_day(s, e) for _, s, e in rows]))
                        for sid, s, e in rows:
                            day_of_sprint[sid] = sprint_day(s, e)
                            project_of_sprint[sid] = proj.id
                        # AI GENERATED CODE END

                if project_parts:
                    work_items = WorkItem.objects.filter(functools.reduce(operator.or_, (q for _, q, _ in project_parts)))
                else:
                    work_items = WorkItem.objects.none()
        except Exception:
            # Bad project_id / sprint data: show an empty card, but leave a trace instead of hiding the cause.
            logger.exception('Team workload: could not load work items (project_id=%s)', project_id)
            work_items = WorkItem.objects.none()

        work_items = workload_items(work_items, workload_settings)

        # Use a dict to aggregate stats by email
        # Key: lowercased email
        # Value: { 'name': str, 'email': str, 'id': int|None, 'is_portal_user': bool, 'total': int, 'in_progress': int, 'completed': int, 'durations': list }
        aggregation = {}
        holiday_dates = MetricService.holiday_dates()
        # Cycle time uses the dashboard's items (stories only: no subtasks/bugs/epics); counts keep bugs.
        cycle_ids = set(work_items.filter(
            (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio']))
            & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug'),
            status_category='done',
        ).values_list('id', flat=True))

        def credit(email, name, user_id, is_portal, row):
            """Count one item for one person: total, in progress / done, and its cycle time when done."""
            if email not in aggregation:
                aggregation[email] = {
                    'id': user_id, 'name': name or email, 'email': email, 'is_portal_user': is_portal,
                    'total': 0, 'in_progress': 0, 'completed': 0, 'durations': [],
                    # AI GENERATED CODE START
                    'worked_sprints': set(),
                    # AI GENERATED CODE END
                }
            agg = aggregation[email]
            agg['total'] += 1
            # AI GENERATED CODE START
            # Window sprints the item sits in; a carried-over one sits in a later sprint, so the ones it passed.
            if row['sprint_id'] in day_of_sprint:
                agg['worked_sprints'].add(row['sprint_id'])
            else:
                agg['worked_sprints'].update(passed.get(row['id'], ()))
            # AI GENERATED CODE END
            bucket = workload_bucket(row['status'], row['status_category'])
            if bucket == 'in_progress':
                agg['in_progress'] += 1
            elif bucket == 'done':
                agg['completed'] += 1
                # Same rule as the dashboard: stories only, no start date = no cycle time, working days.
                if row['id'] in cycle_ids and row['resolved_at'] and row['started_at']:
                    end = MetricService.cycle_end(row['resolved_at'], row[MetricService.FIRST_RESOLUTION])
                    duration = MetricService.working_days(row['started_at'], end, holiday_dates)
                    if duration is not None:
                        agg['durations'].append(duration)

        # AI GENERATED CODE START
        row_fields = ('id', 'sprint_id', 'status', 'status_category', 'resolved_at', 'started_at', MetricService.FIRST_RESOLUTION)
        # AI GENERATED CODE END
        resolver = IdentityResolver()
        resolver.load()
        for credited_row in _workload_credits(work_items, row_fields, resolver, getattr(request.user, 'tenant', None)):
            credit(*credited_row)
        member_email, _ = _clickup_member_lookup(resolver)

        # 4. Finalize result list
        result = []
        for email, agg in aggregation.items():
            avg_ct = round(sum(agg['durations']) / len(agg['durations']), 1) if agg['durations'] else None
            result.append({
                'id': agg['id'],
                'name': agg['name'],
                'email': agg['email'],
                'is_portal_user': agg['is_portal_user'],
                'total': agg['total'],
                'in_progress': agg['in_progress'],
                'completed': agg['completed'],
                'avg_cycle_time_days': avg_ct,
            })

        # Project selected: show only members currently allocated to it (latest published month <= now).
        # No published allocation for the project at all -> keep everyone (nothing to filter by).
        alloc_tl = None
        parts = None
        if project_id and project_id not in ['null', 'undefined', '']:
            alloc_tl = allocation_timeline(project_id)
            # Members = people allocated by the months of the sprints being viewed: their latest published month
            # on or before it, as the capacity uses (missing from one month's sheet keeps them). No one -> today.
            emails = [r['email'] for r in result]
            members = {e for e in emails for day in days if allocation_for(alloc_tl, e, day, earlier_only=True)}
            if not members:
                today = timezone.localdate()
                members = {e for e in emails if allocation_for(alloc_tl, e, today, earlier_only=True)}
            if members:
                result = [r for r in result if r['email'] in members]
        elif project_parts:
            # All Projects: each member's capacity adds up over the projects they worked on, each project's
            # sprints with that project's allocation.
            parts = []
            for proj_id, in_window, proj_days in project_parts:
                keys = set()
                rows = (
                    work_items.filter(in_window)
                    .values_list('resolved_assignee__email', 'resolved_assignee__is_active', 'assignee_email')
                    .distinct()
                )
                for resolved_email, active, raw_email in rows:
                    email = resolved_email if resolved_email and active else raw_email
                    if email:
                        keys.add(email.lower().strip())
                for assignees in co_assigned(work_items.filter(in_window)).values_list('co_assignees', flat=True):
                    keys.update(filter(None, map(member_email, assignees)))
                parts.append((keys, proj_days, allocation_timeline(proj_id)))

        # Workload status: items vs each member's ideal range (level x allocation per sprint); percentile = rank.
        # AI GENERATED CODE START
        totals = allocation_totals()  # gap months count what the person's other projects leave free
        # Project view: sprints before joining / in a gap add capacity only where the person has items.
        # One day per sprint (two sprints on one day = that day twice).
        worked = {
            e: [day_of_sprint[sid] for sid in agg['worked_sprints'] if sid in day_of_sprint]
            for e, agg in aggregation.items()
        } if alloc_tl is not None else None
        # All Projects: the same per project ({project id: {email: days}}), so a project's sprints before joining
        # add capacity only where the person has items in that project.
        worked_by_project = {}
        if parts is not None:
            for e, agg in aggregation.items():
                for sid in agg['worked_sprints']:
                    if sid in project_of_sprint:
                        worked_by_project.setdefault(project_of_sprint[sid], {}).setdefault(e, []).append(day_of_sprint[sid])
        part_worked = [worked_by_project.get(pid, {}) for pid, _, _ in project_parts] if parts is not None else None
        statuses, levels = team_workload({r['email']: r['total'] for r in result}, days, alloc_tl, settings_tl, resolver, parts=parts, totals=totals, worked=worked, part_worked=part_worked)
        # AI GENERATED CODE END
        # Tooltip: allocation per project in the latest viewed sprint's month, and one plain line on the status.
        unset_project = None  # project view: the person has no allocation on it, so it counts at 100%
        gap_parts = []  # (project id, name, member keys, viewed days, allocation timeline)
        if parts is not None:
            ref_day = max((d for _, _, part_days in project_parts for d in part_days), default=timezone.localdate())
            sprint_count = max((len(part_days) for _, _, part_days in project_parts), default=1)
            timelines = {proj_id: tl for (proj_id, _, _), (_, _, tl) in zip(project_parts, parts)}
            project_names = dict(Project.objects.filter(id__in=timelines).values_list('id', 'name'))
            gap_parts = [
                (proj_id, project_names.get(proj_id, str(proj_id)), keys, proj_days, tl)
                for (proj_id, _, proj_days), (keys, _, tl) in zip(project_parts, parts)
            ]
        else:
            ref_day = max(days, default=timezone.localdate())
            sprint_count = len(days) or 1
            timelines = {}
            if alloc_tl is not None and str(project_id).isdigit():
                timelines = {int(project_id): alloc_tl}
                unset_project = Project.objects.filter(id=project_id).values_list('name', flat=True).first()
                gap_parts = [(int(project_id), unset_project, [r['email'] for r in result], days, alloc_tl)]
        # AI GENERATED CODE START
        # Allocation in the latest viewed sprint's month (not today's): feeds the missing-allocation warning.
        allocations = member_allocations([r['email'] for r in result], ref_day, timelines)
        # AI GENERATED CODE END
        use_allocation = get_workload_settings(ref_day, settings_tl)['use_allocation']
        # AI GENERATED CODE START
        if parts is not None:
            gap_worked = {pid: worked_by_project.get(pid, {}) for pid, _, _ in project_parts}
        else:
            gap_worked = {gap_parts[0][0]: worked} if worked is not None and gap_parts else None
        gaps = allocation_gaps(gap_parts, gap_worked) if use_allocation else {}
        # AI GENERATED CODE END
        # AI GENERATED CODE START
        # All Projects tooltip: per project the average share over its viewed sprints (what the capacity used),
        # only projects the person worked on and was ever allocated to in those sprints.
        avg_allocations = {}
        if parts is not None:
            # Same projects the capacity counted (team_workload drops never-allocated ones).
            counted = capacity_parts([(keys, d, tl) for _, _, keys, d, tl in gap_parts], settings_tl, timezone.localdate())
            for (proj_id, name, _, proj_days, tl), (keys, _, _) in zip(gap_parts, counted):
                for k in keys:
                    if not any(allocation_for(tl, k, d) for d in proj_days):
                        continue
                    # AI GENERATED CODE START
                    k_days = [d for d, _ in capacity_days([(d, get_workload_settings(d, settings_tl)) for d in proj_days], k, tl, worked_by_project.get(proj_id, {}))]
                    share = average_allocation(tl, k, k_days, settings_tl, totals)
                    # AI GENERATED CODE END
                    if share:
                        avg_allocations.setdefault(k, []).append({'project_id': proj_id, 'project': name, 'percent': share})
            for rows in avg_allocations.values():
                rows.sort(key=lambda a: (-a['percent'], a['project']))
        # AI GENERATED CODE END
        for r in result:
            r['todo'] = r['total'] - r['in_progress'] - r['completed']
            r['seniority'] = levels.get(r['email']) or 'mid'
            r.update(statuses.get(r['email'], {'percentile': None, 'status': None, 'effective_load': 0}))
            r['workload_status'] = r.pop('status')
            r['allocations'] = allocations.get(r['email'], [])
            r['workload_note'] = workload_note(r['total'], r['ideal_min'], r['ideal_max'], r.get('sprints') or sprint_count) if r['workload_status'] else None
            # AI GENERATED CODE START
            # Unset = no share on any viewed sprint (a gap at the latest one alone is not unset).
            unset = unset_project and use_allocation and not any(
                allocation_for(alloc_tl, r['email'], d) for d in (days or [ref_day])
            )
            # AI GENERATED CODE END
            r['allocation_gaps'] = gaps.get(r['email'], [])
            # Badge tooltip line 2 = the allocation the capacity used. Project view: the average share over the
            # viewed sprints (each sprint uses its month's share). Allocation off: nothing to say.
            if not use_allocation:
                r['allocation_note'] = None
            elif alloc_tl is not None:
                # AI GENERATED CODE START
                # Average over the sprints the capacity counted for them (not the skipped pre-join / gap ones).
                k_days = [d for d, _ in capacity_days([(d, get_workload_settings(d, settings_tl)) for d in days or [ref_day]], r['email'], alloc_tl, worked)]
                share = average_allocation(alloc_tl, r['email'], k_days, settings_tl, totals)
                # AI GENERATED CODE START
                # Unset: show the share the capacity used (100% - other projects before joining); full 100% stays 'Counted at 100%'.
                if unset and share == 100:
                    share = None
                # AI GENERATED CODE END
                # AI GENERATED CODE END
                r['allocation_note'] = allocation_note(r['allocations'], unset_project or 'this project', share)
            else:
                # AI GENERATED CODE START
                r['allocation_note'] = allocation_note(avg_allocations.get(r['email'], []))
                # AI GENERATED CODE END
            # Missing-allocation icon: hover shows allocation_warning.
            # AI GENERATED CODE START
            unset_label = f'{unset_project} in {ref_day:%b %Y}' if unset else None
            warning = allocation_warning(r['allocations'], unset_label, r['allocation_gaps']) if use_allocation else None
            # AI GENERATED CODE END
            r['has_allocation'] = warning is None
            r['allocation_warning'] = warning

        # Sort by most total work first
        result.sort(key=lambda x: x['total'], reverse=True)
        return Response(result)
