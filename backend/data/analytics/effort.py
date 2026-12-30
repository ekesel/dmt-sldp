# AI GENERATED CODE START
"""
Effort card: a person's planned vs actual hours per sprint, over the same sprints as the velocity card.

    Variance % = (Actual - Planned) / Planned x 100

  - Tasks: the person's own items without sub-tasks (a parent would count its sub-tasks' work twice), of the
    sprint's own source, moved to Done between the sprint's start and end.
  - Planned = the tool's original estimate, actual = its logged time (see velocity.effort_fields).
  - Few tasks have an estimate; without one (always for ClickUp) planned comes from the task's planned start to end
    date: each Mon-Fri day is 8 h x the person's allocation %, shared equally by all their tasks planned on that day
    (else ten parallel tasks make one day 80 h). Actual is logged time only: the done date says when the status
    changed, not the hours worked.
  - A task with a blank or 0 planned or actual is left out of both totals and counted in tasks_missing_hours.
  - One sprint shows its totals. Several show each project's average per sprint, added up over the projects, like
    velocity. A sprint where no task has both hours is unknown, not 0: it is left out of the average.
  - When no task at all has both, the planned hours are shown alone, with actual and variance None.

Actual hours are shown here only; velocity never reads them.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.db.models import Exists, F, OuterRef, Q

from configuration.models import SourceConfiguration

from ..models import WorkItem
from .metrics import activity_window, email_in
from .velocity import HOURS_PER_DAY, ROOT_PARENT_TYPES, AllocationLookup

Span = Tuple[date, date]


def variance_percent(planned: Optional[float], actual: Optional[float]) -> Optional[float]:
    """None when either side is blank or 0: there is nothing to compare."""
    if not planned or not actual:
        return None
    return round((actual - planned) / planned * 100, 1) + 0.0  # + 0.0: no "-0.0"


def _rounded(hours: Optional[float]) -> Optional[float]:
    return None if hours is None else round(hours, 1)


def _workdays(start: date, end: date) -> List[date]:
    days = (start + timedelta(days=n) for n in range((end - start).days + 1))
    return [day for day in days if day.weekday() < 5]


def shared_day_hours(spans: Dict[Any, Span], all_spans: Iterable[Span], hours_per_day: float) -> Dict[Any, float]:
    """Planned hours per key of `spans`: each workday's hours split equally over all_spans (these included) on it."""
    if not spans:
        return {}
    first, last = min(start for start, _ in spans.values()), max(end for _, end in spans.values())
    tasks_on = Counter(day for start, end in all_spans for day in _workdays(max(start, first), min(end, last)))
    return {key: sum(hours_per_day / tasks_on[day] for day in _workdays(*span)) for key, span in spans.items()}


def _own_tasks(items, emails):
    """The person's items without sub-tasks, no epics."""
    sub_tasks = WorkItem.objects.filter(parent=OuterRef('pk'), deleted_at__isnull=True)
    return (items.filter(email_in('assignee_email', emails))
            .exclude(item_type__in=ROOT_PARENT_TYPES)
            .filter(~Exists(sub_tasks)))


def _sprint_tasks(email, emails, sprint, source_type, project):
    """(id, title, planned hours, actual hours) of the person's tasks done inside the sprint's dates."""
    items = WorkItem.objects.filter(source_config_id=sprint.source_config_id, deleted_at__isnull=True)
    in_dates = Q(status_category='done', resolved_at__range=activity_window(sprint.start_date, sprint.end_date,
                                                                            exact=source_type == 'jira'))
    # ClickUp 'Closed' is dropped work once the workspace has a separate Done status (see metrics.counted_done).
    is_clickup = source_type == 'clickup'
    if is_clickup and items.filter(in_dates).exclude(status__iexact='closed').exists():
        items = items.exclude(status__iexact='closed')
    own = _own_tasks(items, emails)
    rows = list(own.filter(in_dates).values_list('id', 'title', 'original_estimate_hours', 'time_spent_hours',
                                                 'planned_start_date', 'planned_end_date'))
    planned = {} if is_clickup else {pk: estimate for pk, _, estimate, _, _, _ in rows if estimate}
    spans = {pk: (start, end) for pk, _, _, _, start, end in rows
             if pk not in planned and start and end and start <= end}
    percent = AllocationLookup(project, sprint).percent(email) if spans else None
    if percent is not None:
        # Done or not: whatever else was planned on a day took its share of it.
        all_spans = own.filter(planned_start_date__lte=F('planned_end_date')).values_list(
            'planned_start_date', 'planned_end_date')
        planned.update(shared_day_hours(spans, all_spans, HOURS_PER_DAY * percent / 100))
    return [(pk, title, planned.get(pk), actual) for pk, title, _, actual, _, _ in rows]


def developer_effort(email: str, sprints, resolver) -> Dict[str, Any]:
    """The Effort card and its details for one person over these sprints. A sprint without dates has no tasks."""
    sources = {source.id: source for source in SourceConfiguration.objects.select_related('project')}
    emails = resolver.all_aliases(email)

    # project id -> {sprint: [planned, actual]}. Same name and end = one sprint, as in velocity.
    hours = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    planned_only = defaultdict(lambda: defaultdict(float))
    missing = 0
    tasks = {}
    for sprint in sprints:
        if sprint.source_config_id not in sources or not sprint.start_date or not sprint.end_date:
            continue
        source = sources[sprint.source_config_id]
        key = (sprint.name, sprint.end_date.date())
        for pk, title, planned, actual in _sprint_tasks(email, emails, sprint, source.source_type, source.project):
            if pk in tasks:  # two teams' sprints at the same time
                continue
            variance = variance_percent(planned, actual)
            if variance is None:
                missing += 1
                if planned:
                    planned_only[source.project_id][key] += planned
            else:
                totals = hours[source.project_id][key]
                totals[0] += planned
                totals[1] += actual
            tasks[pk] = {'id': pk, 'title': title, 'project_name': source.project.name, 'sprint_name': sprint.name,
                         'planned_hours': _rounded(planned), 'actual_hours': _rounded(actual),
                         'variance_percent': variance}

    planned, actual = (float(sum(sum(t[side] for t in per_sprint.values()) / len(per_sprint)
                                 for per_sprint in hours.values())) for side in (0, 1))
    if not hours and planned_only:
        planned = sum(sum(per_sprint.values()) / len(per_sprint) for per_sprint in planned_only.values())
        actual = None
    return {
        'planned_hours': _rounded(planned),
        'actual_hours': _rounded(actual),
        'variance_percent': variance_percent(planned, actual),
        'tasks_missing_hours': missing,
        # Largest gaps first, tasks without hours last.
        'tasks': sorted(tasks.values(), key=lambda t: (t['variance_percent'] is None,
                                                       -abs(t['variance_percent'] or 0), t['id'])),
    }
# AI GENERATED CODE END
