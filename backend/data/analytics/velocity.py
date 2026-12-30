# AI GENERATED CODE START
"""
Individual velocity by planned effort ("DMT velocity calculation formula", Dec 2026):

    Velocity = sum over approved items of  Story points x person's planned task hours / item's planned task hours

  - Item: a top-level story or bug of the sprint whose status is in the source's
    config_json["velocity_approved_statuses"] (its approval status) or Done / Closed after it. Story points are read
    from the item only; points on its sub-tasks are ignored.
  - Planned hours of a task (a leaf sub-task): ADO / Jira = Original Estimate; ClickUp = Mon-Fri days from its
    start to due date x 8 x the person's sprint allocation % (ClickUp dates are calendar time, not effort).
  - An item without sub-tasks gives all its points to its assignee(s), split equally between several.
  - When any assigned task has no planned hours (or they add up to 0), the points are split equally per task.

A source without velocity_approved_statuses keeps the old velocity (MetricService.populate_developer_metrics).

Each tool's estimate and planned dates are read from the raw payload the connectors store, in one unit
(hours, IST calendar days): effort_fields() is used by the connectors and the backfill command alike.
  ClickUp: time_estimate / time_spent in ms, start_date / due_date as ms timestamps.
  Jira:    timeoriginalestimate / timespent in seconds, duedate and the mapped Start date as 'YYYY-MM-DD'.
  ADO:     Scheduling.OriginalEstimate / CompletedWork in hours, Scheduling.StartDate / TargetDate (or DueDate, or
           FinishDate: the one the teams fill in, as a plan, before the work is done) as ISO.
"""
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone as dt_timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger(__name__)


# ── Planned effort from the raw payload (used by the connectors) ──────────────

ADO_SOURCE_TYPES = ('azure_devops', 'azure_boards')
EFFORT_FIELDS = ('original_estimate_hours', 'time_spent_hours', 'planned_start_date', 'planned_end_date')


def _hours(value: Any, divisor: float) -> Optional[float]:
    """value / divisor as hours; None when blank, not a number or negative."""
    if value is None or value == '':
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0:
        return None
    return round(number / divisor, 4)


def _date_from_ms(value: Any) -> Optional[date]:
    """A ms epoch timestamp as its IST calendar day (independent of the server's clock zone)."""
    if value is None or value == '':
        return None
    try:
        moment = datetime.fromtimestamp(int(value) / 1000, tz=dt_timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return timezone.localtime(moment).date()


def _date_from_iso(value: Any) -> Optional[date]:
    """'YYYY-MM-DD' as that day; a full ISO timestamp as its IST calendar day."""
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) == 10:
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None
    try:
        moment = datetime.fromisoformat(text)  # 3.11+: reads 'Z' and Jira's '+0000' offsets
    except ValueError:
        return None
    if timezone.is_naive(moment):
        return moment.date()
    return timezone.localtime(moment).date()


def effort_fields(source_type: str, raw: Dict[str, Any], config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    {original_estimate_hours, time_spent_hours, planned_start_date, planned_end_date} from a work item's raw
    payload; a value the tool didn't send (or sent blank) is None. Unknown source types give all None.
    """
    raw = raw or {}
    config = config or {}
    result = dict.fromkeys(EFFORT_FIELDS)

    if source_type == 'clickup':
        result['original_estimate_hours'] = _hours(raw.get('time_estimate'), 3_600_000)
        result['time_spent_hours'] = _hours(raw.get('time_spent'), 3_600_000)
        result['planned_start_date'] = _date_from_ms(raw.get('start_date'))
        result['planned_end_date'] = _date_from_ms(raw.get('due_date'))

    elif source_type == 'jira':
        fields = raw.get('fields') or {}
        start_field = (config.get('field_mapping') or {}).get('start_date_id')
        result['original_estimate_hours'] = _hours(fields.get('timeoriginalestimate'), 3600)
        result['time_spent_hours'] = _hours(fields.get('timespent'), 3600)
        result['planned_start_date'] = _date_from_iso(fields.get(start_field)) if start_field else None
        result['planned_end_date'] = _date_from_iso(fields.get('duedate'))

    elif source_type in ADO_SOURCE_TYPES:
        fields = raw.get('fields') or {}
        result['original_estimate_hours'] = _hours(fields.get('Microsoft.VSTS.Scheduling.OriginalEstimate'), 1)
        result['time_spent_hours'] = _hours(fields.get('Microsoft.VSTS.Scheduling.CompletedWork'), 1)
        result['planned_start_date'] = _date_from_iso(fields.get('Microsoft.VSTS.Scheduling.StartDate'))
        result['planned_end_date'] = _date_from_iso(
            fields.get('Microsoft.VSTS.Scheduling.TargetDate') or fields.get('Microsoft.VSTS.Scheduling.DueDate')
            or fields.get('Microsoft.VSTS.Scheduling.FinishDate'))

    return result


def planned_working_days(start: Optional[date], end: Optional[date]) -> Optional[int]:
    """
    Mon-Fri days from start to end, both days counted (Mon -> Mon = 1, Thu -> Tue = 4). Holidays are not
    removed. None when a date is missing or end is before start; 0 when the whole span is a weekend.
    """
    if not start or not end or end < start:
        return None
    days = 0
    step = start
    while step <= end:
        if step.weekday() < 5:
            days += 1
        step += timedelta(days=1)
    return days


# ── Velocity ──────────────────────────────────────────────────────────────────

HOURS_PER_DAY = 8
ROOT_PARENT_TYPES = ['epic', 'feature', 'portfolio']


# ── Pure helpers (no database) ────────────────────────────────────────────────

def split_story_points(story_points: float, tasks: Iterable[Tuple[str, Optional[float]]]) -> Tuple[Dict[str, float], bool]:
    """
    Points per person from (person, planned hours) per task. By effort when every task has hours and they add up
    to more than 0; otherwise equally per task. Returns (points, split_by_effort).
    """
    tasks = list(tasks)
    if not tasks or not story_points:
        return {}, False
    points: Dict[str, float] = defaultdict(float)
    total = sum(h for _, h in tasks if h)
    if total > 0 and all(h is not None for _, h in tasks):
        for person, hours in tasks:
            points[person] += story_points * hours / total
        return dict(points), True
    for person, _ in tasks:
        points[person] += story_points / len(tasks)
    return dict(points), False


def working_days_by_month(start: date, end: date) -> Dict[Tuple[int, int], int]:
    """Mon-Fri days from start to end (both included), per (year, month)."""
    days: Dict[Tuple[int, int], int] = defaultdict(int)
    step = start
    while step <= end:
        if step.weekday() < 5:
            days[(step.year, step.month)] += 1
        step += timedelta(days=1)
    return dict(days)


def weighted_allocation(month_days: Dict[Tuple[int, int], int],
                        percent_by_month: Dict[Tuple[int, int], Optional[float]]) -> Optional[float]:
    """Allocation % over a span: each month's % weighted by its working days. None if any month has none."""
    total = sum(month_days.values())
    if not total:
        return None
    weighted = 0.0
    for month, days in month_days.items():
        percent = percent_by_month.get(month)
        if percent is None:
            return None
        weighted += float(percent) * days
    return weighted / total


# ── Database side ─────────────────────────────────────────────────────────────

LATER_STATUSES = ['done', 'closed']   # an approved item that moved on keeps its points


def approved_statuses(source_config) -> List[str]:
    """The source's approval statuses plus Done / Closed, lower-case; empty = effort velocity is off for it."""
    statuses = ((source_config.config_json or {}).get('velocity_approved_statuses') or []) if source_config else []
    statuses = [str(s).strip().lower() for s in statuses if str(s).strip()]
    return list(dict.fromkeys(statuses + LATER_STATUSES)) if statuses else []


class AllocationLookup:
    """A person's published allocation % on a project over a sprint, weighted by the working days per month."""

    def __init__(self, project, sprint):
        self.project = project
        start, end = sprint.start_date, sprint.end_date
        self.month_days = (working_days_by_month(timezone.localtime(start).date(), timezone.localtime(end).date())
                           if start and end else {})
        self._cache: Dict[str, Optional[float]] = {}

    def percent(self, email: str) -> Optional[float]:
        if email not in self._cache:
            self._cache[email] = weighted_allocation(
                self.month_days, {month: self._month_percent(email, *month) for month in self.month_days})
        return self._cache[email]

    def _month_percent(self, email, year, month) -> Optional[float]:
        """That month's published %, else the latest published month before it (as _get_combined_metrics does)."""
        from users.models import ResourceAllocation
        published = ResourceAllocation.objects.filter(developer__email__iexact=email, project=self.project,
                                                      status='PUBLISHED')
        value = (published.filter(year=year, month=month).values_list('percentage_allocated', flat=True).first())
        if value is None:
            value = (published.filter(Q(year__lt=year) | Q(year=year, month__lt=month))
                     .order_by('-year', '-month').values_list('percentage_allocated', flat=True).first())
        return None if value is None else float(value)


def _leaf_tasks(item) -> list:
    """The item's leaf sub-tasks (any depth); [item] when it has none."""
    children = [c for c in item.subtasks.all() if not c.deleted_at]
    if not children:
        return [item]
    leaves = []
    for child in children:
        leaves.extend(_leaf_tasks(child))
    return leaves


def _planned_hours(task, source_type: str, allocation: AllocationLookup, email: str) -> Optional[float]:
    if source_type == 'clickup':
        days = planned_working_days(task.planned_start_date, task.planned_end_date)
        percent = allocation.percent(email)
        if days is None or percent is None:
            return None
        return days * HOURS_PER_DAY * percent / 100
    return task.original_estimate_hours


def approved_items(sprint, source_config, statuses: List[str]):
    """Top-level stories and bugs of the sprint in an approved status (ClickUp carry-over rules as counted_done)."""
    from data.models import WorkItem
    from .metrics import counted_done, in_sprint

    is_clickup = source_config.source_type == 'clickup'
    root = Q(parent__isnull=True) if is_clickup else Q(parent__isnull=True) | Q(parent__item_type__in=ROOT_PARENT_TYPES)
    status_q = Q()
    for status in statuses:
        status_q |= Q(status__iexact=status)
    items = (WorkItem.objects.filter(root, status_q, in_sprint(sprint), source_config_id=source_config.id,
                                     deleted_at__isnull=True)
             .exclude(item_type__in=ROOT_PARENT_TYPES)
             .prefetch_related('subtasks__subtasks__subtasks'))
    return counted_done(items, sprint, is_clickup)


def effort_velocity(sprint, source_config, resolver) -> Optional[Dict[str, float]]:
    """
    Story points per canonical email for the sprint, or None when the source has no velocity_approved_statuses
    (the caller then keeps the old velocity).
    """
    statuses = approved_statuses(source_config)
    if not statuses:
        return None
    allocation = AllocationLookup(source_config.project, sprint)
    totals: Dict[str, float] = defaultdict(float)
    by_effort = equal = 0
    for item in approved_items(sprint, source_config, statuses):
        if not item.story_points:
            continue
        leaves = _leaf_tasks(item)
        if leaves == [item]:
            people = [resolver.resolve(c.get('email')) for c in (item.assignee_contributions or []) if c.get('email')]
            if not people and item.assignee_email:
                people = [resolver.resolve(item.assignee_email)]
            people = [p for p in people if p]
            for person in people:
                totals[person] += item.story_points / len(people)
            continue
        tasks = []
        for task in leaves:
            person = resolver.resolve(task.assignee_email) if task.assignee_email else None
            if person:
                tasks.append((person, _planned_hours(task, source_config.source_type, allocation, person)))
        points, split_by_effort = split_story_points(item.story_points, tasks)
        if tasks:
            by_effort, equal = by_effort + split_by_effort, equal + (not split_by_effort)
        for person, value in points.items():
            totals[person] += value
    logger.info('Effort velocity %s / %s: %d items split by effort, %d equally (planned hours missing)',
                source_config.id, sprint.name, by_effort, equal)
    return dict(totals)
# AI GENERATED CODE END
