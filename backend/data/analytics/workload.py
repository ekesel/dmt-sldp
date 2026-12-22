"""
Capacity-based workload status (Team Workload card + Individual workload).

capacity    = seniority_weight * allocation   (share of time on the project: the sprint month's published %,
              else the person's nearest published month, else 1.0)
ideal range = sum of ceil(under * capacity) .. sum of ceil(over * capacity) - 1 items, each sprint rounded first
Level, weights/limits and allocation are effective-dated: each sprint uses the values in effect on its start day.
  Overloaded    : items above the ideal range
  Underutilised : items below the ideal range
  Balanced      : inside it
The team percentile of items / capacity is always returned as a rank. With use_percentile on, it also
gates the status (above overload_percentile / at or below underutil_percentile) for teams of small_team_min+.
"""
from bisect import bisect_left, bisect_right
# AI GENERATED CODE START
from collections import Counter
# AI GENERATED CODE END
from math import ceil

DEFAULT_SETTINGS = {
    'sprint_window': 5,
    # Off: status comes from each person's ideal range alone; the percentile is only a rank.
    'use_percentile': False,
    'overload_percentile': 80,
    'underutil_percentile': 40,
    'per_sprint_limits': {'under': 3, 'over': 6},
    'small_team_min': 3,
    # Expected share of development time vs a mid dev; lower it for roles with meeting-heavy days.
    'seniority_weights': {'junior': 0.7, 'mid': 1.0, 'senior': 1.3},
    # False: count only top-level items (no parent, or parent is an epic); sub-tasks repeat their parent's work.
    'count_subtasks': False,
    # Scale capacity by the developer's published allocation on the project being viewed.
    'use_allocation': True,
    # Floor (in %) so a tiny allocation doesn't turn one item into a huge load.
    'min_allocation': 10,
}


def workload_items(qs, settings):
    """
    WorkItem queryset narrowed to what counts as workload: never epics, sub-tasks only if enabled, and never
    items closed without being done (Closed / duplicate / not a bug / invalid / won't fix: no work happened).
    """
    from django.db.models import Q
    from data.analytics.metrics import NOT_FIXED_BUG_STATUSES

    # ponytail: 'Closed' read as "dropped" everywhere; OCS Sprint 1-2 used it as done (see counted_done),
    # move to a per-source status setting if old sprints must count.
    from configuration.models import SourceConfiguration

    qs = qs.exclude(item_type='epic').exclude(Q(status_category='done') & NOT_FIXED_BUG_STATUSES)
    if not settings['count_subtasks']:
        # Azure DevOps Tasks/Bugs under an Issue/Story are the actual work items there, not sub-tasks.
        ado = SourceConfiguration.objects.filter(source_type__in=['azure_devops', 'azure_boards']).values('id')
        # AI GENERATED CODE START
        # But a Task under a Bug or another Task is a breakdown of it: counting both counts the same work twice.
        ado_breakdown = Q(item_type='task') & Q(parent__item_type__in=['bug', 'task'])
        qs = qs.filter(
            Q(parent__isnull=True) | Q(parent__item_type='epic') | (Q(source_config_id__in=ado) & ~ado_breakdown)
        )
        # AI GENERATED CODE END
    return qs


# 'approved': ADO 'Dev Approved' is done for the PM, but sits in ADO's in-progress category (CORA, Website Revamp).
DONE_WORDS = ('done', 'complete', 'resolved', 'verified', 'fixed', 'released', 'deployed', 'approved')
IN_PROGRESS_WORDS = ('progress', 'doing', 'review', 'test', 'qa', 'uat', 'blocked', 'hold', 'reopen')


def workload_bucket(status, status_category):
    """
    'todo' / 'in_progress' / 'done' for the workload split, by status name as the PM counts it: review / testing /
    QA / blocked / on hold / reopened are still in progress even where the tool's category says done (ADO).
    Names matching neither list keep the tool's category.
    """
    name = (status or '').lower()
    if any(w in name for w in DONE_WORDS):
        return 'done'
    if any(w in name for w in IN_PROGRESS_WORDS):
        return 'in_progress'
    return status_category


def co_assigned(qs):
    """Items with 2+ assignees on the item itself (ClickUp raw `assignees`), annotated `co_assignees`."""
    from django.db.models.fields.json import KeyTransform

    return qs.filter(raw_source_data__assignees__1__isnull=False).annotate(
        co_assignees=KeyTransform('assignees', 'raw_source_data'),
    )


def with_carried_over(sprint_ids, passed=None):
    """
    Q for the items of these sprints plus unfinished Jira issues that passed through one of them and were
    carried over to a later sprint (an issue is stored in its latest sprint only; Jira lists every sprint).
    passed: dict filled with {carried item id: ids of these sprints it passed through}.
    """
    import re
    from django.db.models import Q
    from data.models import Sprint, WorkItem

    sprint_ids = list(sprint_ids)
    # AI GENERATED CODE START
    jira_rows = list(
        Sprint.objects.filter(id__in=sprint_ids, external_id__startswith='jira_sprint_')
        .values_list('id', 'external_id', 'source_config_id')
    )
    jira = {ext: src for _, ext, src in jira_rows}
    sprint_of = {}  # Jira sprint number -> window sprint ids
    for sid, ext, _ in jira_rows:
        sprint_of.setdefault(ext.rsplit('_', 1)[-1], []).append(sid)
    window = set(sprint_of)
    # AI GENERATED CODE END
    carried = []
    if window:
        # ponytail: scans open issues of these sources in Python (the sprint field id differs per Jira site);
        # store every sprint of an issue if this gets slow.
        open_items = (
            WorkItem.objects.filter(source_config_id__in=set(jira.values()), sprint__isnull=False)
            .exclude(sprint_id__in=sprint_ids).exclude(status_category='done')
            .values_list('id', 'raw_source_data__fields')
        )
        for item_id, fields in open_items.iterator():
            for key, value in (fields or {}).items():
                if not key.startswith('customfield_') or not isinstance(value, list):
                    continue
                ids = set()
                for v in value:  # sprint field only: other list fields have ids too
                    if isinstance(v, dict) and ('boardId' in v or 'state' in v) and v.get('id') is not None:
                        ids.add(str(v['id']))
                    elif isinstance(v, str) and 'sprint' in v.lower():
                        ids.update(re.findall(r'id=(\d+)', v))
                if ids & window:
                    carried.append(item_id)
                    # AI GENERATED CODE START
                    if passed is not None:
                        passed[item_id] = {sid for n in ids & window for sid in sprint_of[n]}
                    # AI GENERATED CODE END
                    break
    return Q(sprint_id__in=sprint_ids) | Q(id__in=carried)


def latest_sprint_ids_per_project():
    """Id of the latest started sprint of each project in the current tenant schema."""
    from django.db.models import F, Q
    from django.utils import timezone
    from configuration.models import SourceConfiguration
    from data.models import Sprint

    now = timezone.now()
    sprints = list(
        Sprint.objects.filter(Q(start_date__lte=now) | Q(end_date__lt=now))
        .order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
        .values_list('id', 'source_config_id')
    )
    project_of = dict(
        SourceConfiguration.objects.filter(id__in={src for _, src in sprints}).values_list('id', 'project_id')
    )
    latest = {}
    for sprint_id, src in sprints:
        latest.setdefault(project_of.get(src), sprint_id)
    latest.pop(None, None)
    return list(latest.values())


def window_sprints(project_id=None, sprint_ids=None, window=None):
    """
    {project id: [(sprint id, judging day), ...]} of the sprints the team card shows by default: the last
    `window` completed sprints of the project (All Projects: of every project still running sprints), or the
    picked sprint_ids.
    """
    from django.db.models import F, Q
    from django.utils import timezone
    from configuration.models import SourceConfiguration
    from data.models import Sprint

    window = window or get_workload_settings()['sprint_window']
    now = timezone.now()
    qs = Sprint.objects.all()
    if project_id:
        qs = qs.filter(source_config_id__in=SourceConfiguration.objects.filter(project_id=project_id).values('id'))
    if sprint_ids:
        qs = qs.filter(id__in=sprint_ids)  # a picked running sprint counts, as on the card
    else:
        qs = qs.filter(end_date__lt=now)  # completed only, same as the team card and KPI cards
    if not sprint_ids and not project_id:
        # Same cut-off as the team card: projects that stopped running sprints are left out.
        cutoff = now - timezone.timedelta(days=window * 14)
        qs = qs.filter(Q(end_date__gte=cutoff) | Q(end_date__isnull=True, start_date__gte=cutoff))
    rows = list(
        qs.order_by(F('end_date').desc(nulls_last=True), F('start_date').desc(nulls_last=True))
        .values_list('id', 'source_config_id', 'start_date', 'end_date')
    )
    project_of = dict(SourceConfiguration.objects.filter(id__in={r[1] for r in rows}).values_list('id', 'project_id'))
    out = {}
    for sprint_id, src, start, end in rows:
        pid = project_of.get(src)
        if pid is not None and (sprint_ids or len(out.get(pid, [])) < window):
            out.setdefault(pid, []).append((sprint_id, sprint_day(start, end)))
    return out


def merge_settings(overrides):
    """Overrides merged over DEFAULT_SETTINGS (nested dicts merged key by key)."""
    overrides = overrides or {}
    merged = {**DEFAULT_SETTINGS, **overrides}
    for key in ('per_sprint_limits', 'seniority_weights'):
        merged[key] = {**DEFAULT_SETTINGS[key], **(overrides.get(key) or {})}
    return merged


def _as_of(timeline, when):
    """Value of the last (start, value) entry starting on or before `when`; None if `when` is earlier."""
    value = None
    for start, v in timeline:
        if start > when:
            break
        value = v
    return value


def sprint_day(start, end=None):
    """Local day a sprint is judged on (level, settings, allocation): its start, else its end, else today."""
    from django.utils import timezone

    when = start or end
    return timezone.localdate(when) if when else timezone.localdate()


def settings_timeline():
    """[(effective_from, overrides), ...] of the saved workload settings versions, oldest first."""
    from django_tenants.utils import schema_context
    from configuration.models import WorkloadSettingsVersion

    with schema_context('public'):
        return list(WorkloadSettingsVersion.objects.order_by('effective_from').values_list('effective_from', 'overrides'))


def get_workload_settings(day=None, timeline=None):
    """Settings in effect on `day` (default today) merged over DEFAULT_SETTINGS; defaults before the first version."""
    from django.utils import timezone

    if timeline is None:
        timeline = settings_timeline()
    return merge_settings(_as_of(timeline, day or timezone.localdate()))


def level_timelines(emails, resolver=None):
    """
    {lowercased email: [(effective_from, level), ...]} for portal users with a saved level.
    An email matches a portal user by the user's own email first, else by a linked identity alias.
    """
    from collections import defaultdict
    from django.db.models.functions import Lower
    from users.models import UserLevelHistory
    from .identity_resolver import IdentityResolver

    if resolver is None:
        resolver = IdentityResolver()
        resolver.load()
    key_of = {}  # any alias -> the requested key
    for email in emails:
        key = email.lower()
        for alias in set(resolver.all_aliases(resolver.resolve(key))) | {key}:
            key_of.setdefault(alias.lower(), key)
    rows = (
        UserLevelHistory.objects.annotate(email_l=Lower('user__email'))
        .filter(email_l__in=list(key_of))
        .order_by('effective_from')
        .values_list('email_l', 'user_id', 'effective_from', 'seniority')
    )
    per_user = defaultdict(dict)  # key -> {user_id: (user email, timeline)}; one portal account per key
    for email, user_id, day, level in rows:
        per_user[key_of[email]].setdefault(user_id, (email, []))[1].append((day, level))
    out = {}
    for key, users in per_user.items():
        exact = [tl for email, tl in users.values() if email == key]
        out[key] = exact[0] if exact else next(iter(users.values()))[1]
    return out


def level_on(timeline, day):
    """Level on `day`; before the first row the earliest known level applies. None = mid."""
    if not timeline:
        return None
    earlier = [level for start, level in timeline if start <= day]
    return earlier[-1] if earlier else timeline[0][1]


def allocation_timeline(project_id):
    """[((year, month), {lowercased email or alias: fraction}), ...] for the project's published months, oldest first."""
    from users.models import ResourceAllocation
    from .identity_resolver import IdentityResolver

    rows = list(
        ResourceAllocation.objects.filter(project_id=project_id, status='PUBLISHED', percentage_allocated__gt=0)
        .values_list('year', 'month', 'developer__email', 'percentage_allocated')
    )
    if not rows:
        return []
    resolver = IdentityResolver()
    resolver.load()
    months = {}
    for year, month, email, pct in rows:
        if not email:
            continue
        email = email.strip().lower()
        canonical = resolver.resolve(email)
        month_map = months.setdefault((year, month), {})
        for key in set(resolver.all_aliases(canonical)) | {canonical, email}:
            month_map[key.lower()] = float(pct) / 100
    return sorted(months.items())


def allocation_on(timeline, day):
    """Allocation map of the latest published month on or before `day`'s month; {} if none."""
    return _as_of(timeline, (day.year, day.month)) or {}


# AI GENERATED CODE START
def allocation_for(timeline, key, day, earlier_only=False):
    """
    key's share in `day`'s month: their latest published month on or before it; None before their first month
    (joined later: counted like a gap by capacity_share) or if never allocated to the project.
    Left the project = later sheets were published without them and they never come back: None.
    A gap (missing from one month's published sheet, back later) = None for that month; earlier_only keeps
    the earlier share (membership).
    """
    # AI GENERATED CODE END
    own = [(month, alloc) for month, alloc in ((m, mp.get(key)) for m, mp in timeline) if alloc]
    if not own:
        return None
    month = (day.year, day.month)
    share = _as_of(own, month)
    last = own[-1][0]
    if share and last < month and any(last < m <= month for m, _ in timeline):
        return None
    # AI GENERATED CODE START
    # Gap: the month's sheet (latest published <= it) is out without them = 0% there (counted at 100%), not the
    # earlier share. earlier_only (membership) still keeps them as members.
    if share and not earlier_only and not (_as_of(timeline, month) or {}).get(key):
        return None
    return share
    # AI GENERATED CODE END


def member_allocations(keys, day, timelines=None):
    """
    {key: [{'project_id', 'project', 'percent'}, ...]}: the share on every project of this tenant in `day`'s
    month (nearest published month, as the capacity uses it), largest first.
    timelines: {project id: allocation_timeline} already loaded, reused instead of reloading.
    """
    from django.db import connection
    from configuration.models import Project
    from users.models import ResourceAllocation

    project_ids = set(
        ResourceAllocation.objects.filter(
            status='PUBLISHED', percentage_allocated__gt=0, project__tenant__schema_name=connection.schema_name,
        ).values_list('project_id', flat=True)
    )
    names = dict(Project.objects.filter(id__in=project_ids).values_list('id', 'name'))
    out = {k: [] for k in keys}
    timelines = timelines or {}
    for pid in project_ids:
        tl = timelines[pid] if pid in timelines else allocation_timeline(pid)
        for k in keys:
            share = allocation_for(tl, k, day)
            if share:
                out[k].append({'project_id': pid, 'project': names.get(pid, str(pid)), 'percent': round(share * 100)})
    for rows in out.values():
        rows.sort(key=lambda a: (-a['percent'], a['project']))
    return out


def allocation_gaps(parts, worked=None):
    """
    parts: [(project_id, project name, keys, days, allocation_timeline)].
    {key: [{'project_id', 'project', 'month': 'YYYY-MM'}]}: months of the viewed sprints whose sheet is published
    for that project but has no share for the person (0% or not listed).
    worked: {project_id: {key: days of the sprints they have items in}}. A month before the person's first share
    on the project (not joined yet) is flagged only when they have items in it; without worked, never.
    """
    out = {}
    for pid, name, keys, days, tl in parts:
        by_month = dict(tl or [])
        for month in sorted({(d.year, d.month) for d in days}):
            sheet = by_month.get(month)
            if not sheet:
                continue  # month not published: reported as an unpublished sheet instead
            for k in keys:
                # AI GENERATED CODE START
                # Not joined yet: no capacity counted there unless they have items, so flag only months with items.
                joined_later = not any(mp.get(k) for m, mp in tl if m < month) and any(mp.get(k) for m, mp in tl if m > month)
                if joined_later:
                    k_days = ((worked or {}).get(pid) or {}).get(k, ())
                    if not any((d.year, d.month) == month for d in k_days):
                        continue
                if not sheet.get(k):
                    # AI GENERATED CODE END
                    out.setdefault(k, []).append({'project_id': pid, 'project': name, 'month': f'{month[0]}-{month[1]:02d}'})
    return out


def month_label(month):
    """'2026-10' -> 'Oct 2026'."""
    from calendar import month_abbr
    year, mon = month.split('-')
    return f'{month_abbr[int(mon)]} {year}'


def gaps_text(gaps):
    """'Oct 2026 (OCS), Sep 2026 (DMT)'."""
    return ', '.join(f"{month_label(g['month'])} ({g['project']})" for g in gaps)


def workload_note(items, ideal_min, ideal_max, sprints):
    """Badge tooltip line 1, the reason for the status, e.g. '22 tasks · ideal 10–19 (5 sprints)'."""
    span = f' ({sprints} sprints)' if sprints > 1 else ''
    return f'{items} tasks · ideal {ideal_min}–{ideal_max}{span}'


def allocation_note(allocations, project=None, share=None):
    """
    Badge tooltip line 2: the allocation the capacity used, nothing else.
    Project view (project = its name): 'Avg 80% on OCS', share = average over the viewed sprints; None = not
    allocated there. All Projects: 'Avg allocation: OCS 80% · DMT 10%'. Not allocated: 'Counted at 100%'.
    Allocation problems (missing months, under 100%) are only in allocation_warning (the warning icon).
    """
    # AI GENERATED CODE START
    # 'Avg' label: the share is the average over the viewed sprints.
    if project:
        return f'Avg {share}% on {project}' if share else 'Counted at 100%'
    if not allocations:
        return 'Counted at 100%'
    return 'Avg allocation: ' + ' · '.join(f"{a['project']} {a['percent']}%" for a in allocations)
    # AI GENERATED CODE END


def allocation_warning(allocations, unset_project=None, gaps=None):
    """
    Hover text for the missing-allocation icon, or None when the allocation behind the status is complete:
    worked in viewed sprint months whose sheet lacks the person, no allocation (counted at 100%), or under 100% in all.
    """
    parts = []
    if gaps:
        parts.append(f'No allocation in {gaps_text(gaps)} but has work in these sprints')
    if unset_project:
        # AI GENERATED CODE START
        parts.append(f'No allocation on {unset_project}')  # e.g. 'VEDA in May 2026'
        # AI GENERATED CODE END
    elif not allocations and not gaps:
        parts.append('No allocation set (counted at 100%)')
    total = sum(a['percent'] for a in allocations)
    if allocations and total < 100:
        parts.append(f'Only {total}% allocated')
    if not parts:
        return None
    return ' · '.join(parts) + '. Workload status may not be accurate.'


# AI GENERATED CODE START
def allocation_totals():
    """
    [allocation_timeline of each of this tenant's projects with published rows]: what a person's other
    projects take in a month (as allocation_for reads them, latest published sheet carried forward).
    """
    from django.db import connection
    from users.models import ResourceAllocation

    ids = (
        ResourceAllocation.objects.filter(
            status='PUBLISHED', percentage_allocated__gt=0, project__tenant__schema_name=connection.schema_name,
        ).values_list('project_id', flat=True).distinct()
    )
    # ponytail: one query + resolver load per project; batch into one query if project counts grow.
    return [allocation_timeline(pid) for pid in ids]


def _in_gap(timeline, key, month):
    """key has a share on the project after `month` (in a gap, or not joined yet) but none in `month` itself."""
    return any(m > month and mp.get(key) for m, mp in timeline)


def capacity_share(timeline, key, day, totals=None):
    """
    Share the capacity uses on `day`: the allocation; never allocated = 100%. Except a month the person has no
    share in on a project they are allocated to in another month (gap / left / not joined yet) while totals
    (every project's timeline) are given:
    100% - what their other projects take that month, split equally with their other projects in a gap then;
    floored by the caller's min_allocation.
    """
    share = allocation_for(timeline, key, day)
    if share:
        return share
    month = (day.year, day.month)
    if totals is None or not any(mp.get(key) for _, mp in timeline):
        return 1.0
    taken, gaps, own = 0.0, 1, False
    for tl in totals:
        if not own and tl == timeline:
            own = True  # skip only the project itself: another project may have an identical timeline
            continue
        other = allocation_for(tl, key, day)
        if other:
            taken += other
        elif _in_gap(tl, key, month):
            gaps += 1
    return max(1.0 - taken, 0.0) / gaps


# AI GENERATED CODE END
def average_allocation(timeline, key, days, settings_tl=None, totals=None):
    """
    Percent share of `key` the capacity used on average over the sprints judged on `days` (same floor and
    100%-when-unallocated rule as member_capacity); None when allocation is off on every one of those days.
    """
    shares = []
    for day in days:
        s = get_workload_settings(day, settings_tl)
        if s['use_allocation']:
            # AI GENERATED CODE START
            shares.append(min(max(capacity_share(timeline, key, day, totals), s['min_allocation'] / 100), 1.0))
            # AI GENERATED CODE END
    return round(sum(shares) / len(shares) * 100) if shares else None


# AI GENERATED CODE START
def capacity_days(per_day, key, alloc_tl=None, worked=None):
    """
    The (day, settings) sprints that add capacity for `key`. worked: {key: days of the sprints they have items
    in, one entry per sprint (a Counter or list: two sprints on one day = that day twice)}. Given, a sprint of
    someone allocated to the project in other months but not in that sprint's month (not joined yet / gap /
    left) counts only if they have items in it. Nothing left = every sprint, as before.
    """
    if worked is None or not alloc_tl or not any(mp.get(key) for _, mp in alloc_tl):
        return per_day
    left = Counter(worked.get(key, ()))
    out = []
    for day, s in per_day:
        if not s['use_allocation'] or allocation_for(alloc_tl, key, day):
            out.append((day, s))
        elif left[day] > 0:  # one sprint with items per entry, so same-day sprints aren't both counted
            left[day] -= 1
            out.append((day, s))
    return out or per_day


# AI GENERATED CODE END
def member_capacity(keys, days, settings_tl, levels, alloc_tl=None, totals=None, worked=None, counted=None):
    """
    {key: (capacity, ideal_low, ideal_high)} summed over the sprints, one judging `day` each: every sprint
    uses the level, weights, limits and allocation in effect on its day. alloc_tl None = allocation not used.
    worked: {key: days of the sprints they have items in}, see capacity_days.
    counted: dict filled with {key: number of sprints that added capacity}.
    """
    per_day = [(day, get_workload_settings(day, settings_tl)) for day in days]
    out = {}
    for k in keys:
        cap = low = high = 0.0
        # AI GENERATED CODE START
        k_days = capacity_days(per_day, k, alloc_tl, worked)
        for day, s in k_days:
            # AI GENERATED CODE END
            alloc = 1.0
            if alloc_tl is not None and s['use_allocation']:
                # AI GENERATED CODE START
                alloc = capacity_share(alloc_tl, k, day, totals)  # never allocated = 100%; gap = what's left free
                # AI GENERATED CODE END
            alloc = min(max(alloc, s['min_allocation'] / 100), 1.0)
            c = (s['seniority_weights'].get(level_on(levels.get(k), day) or 'mid') or 1.0) * alloc
            cap += c
            # Whole items per sprint, then summed (5 sprints = 5 x ceil(3 x capacity)), as the PM calculates it.
            # Rounds first so 3 * 0.7 = 2.0999... doesn't become 3 by float noise.
            low += ceil(round(s['per_sprint_limits']['under'] * c, 6))
            high += ceil(round(s['per_sprint_limits']['over'] * c, 6))
        out[k] = (cap, low, high)
        # AI GENERATED CODE START
        if counted is not None:  # sprints behind this capacity, for the per-sprint figure
            counted[k] = len(k_days)
        # AI GENERATED CODE END
    return out


# AI GENERATED CODE START
def capacity_parts(parts, settings_tl, today):
    """
    All Projects parts [(keys, days, alloc_tl)] as the capacity uses them: a project someone was never allocated
    to (today) adds no capacity when another project has them allocated (its items still count); left it = the
    same. Joining it later (a share in a month after today) keeps it: capacity_share counts what their other
    projects leave free. Allocated nowhere = every project at 100%. Allocation off today = parts unchanged.
    """
    if not get_workload_settings(today, settings_tl)['use_allocation']:
        return parts
    # AI GENERATED CODE START
    this_month = (today.year, today.month)
    allocated = [
        {k for k in keys if allocation_for(tl or [], k, today) or any(m > this_month and mp.get(k) for m, mp in tl or [])}
        for keys, _, tl in parts
    ]
    # AI GENERATED CODE END
    anywhere = set().union(*allocated)
    return [
        ([k for k in keys if k in known or k not in anywhere], part_days, tl)
        for (keys, part_days, tl), known in zip(parts, allocated)
    ]


# AI GENERATED CODE END
def team_workload(counts, days, alloc_tl=None, settings_tl=None, resolver=None, parts=None, totals=None, worked=None,
                  part_worked=None):
    """
    Classify a team over sprints judged on `days` (empty = today).
    parts: [(keys, days, alloc_tl), ...] for a team spread over several projects (All Projects): each member's
    capacity is summed over the projects they have items in, each with that project's sprints and allocation;
    `days` / `alloc_tl` are then unused.
    settings_tl / resolver: pass them when calling repeatedly to avoid reloading per call.
    worked: {key: days of the sprints they have items in}, project view only (see member_capacity).
    part_worked: All Projects, the same per part ([{key: days}], aligned with parts).
    Returns ({key: classify_workload result}, {key: level today}).
    """
    from django.utils import timezone

    today = timezone.localdate()
    active = [k for k, c in counts.items() if c > 0]
    if settings_tl is None:
        settings_tl = settings_timeline()
    if parts is None:
        parts = [(active, days, alloc_tl)]
    else:
        # AI GENERATED CODE START
        parts = capacity_parts(parts, settings_tl, today)
        # AI GENERATED CODE END
    levels = level_timelines(counts, resolver)
    capacity = {}
    # AI GENERATED CODE START
    counted = {} if worked is not None else None  # project view: sprints each person is judged on
    for i, (keys, part_days, part_alloc) in enumerate(parts):
        part_keys = [k for k in keys if counts.get(k, 0) > 0]
        k_worked = part_worked[i] if part_worked is not None else worked
        for k, (cap, low, high) in member_capacity(part_keys, list(part_days) or [today], settings_tl, levels, part_alloc, totals, k_worked, counted).items():
            # AI GENERATED CODE END
            prev = capacity.get(k, (0.0, 0.0, 0.0))
            capacity[k] = (prev[0] + cap, prev[1] + low, prev[2] + high)
    missing = [k for k in active if k not in capacity]
    if missing:  # items outside every part: judge them on today at 100%
        capacity.update(member_capacity(missing, [today], settings_tl, levels))
    sprint_count = max((len(part_days) for _, part_days, _ in parts), default=0) or 1
    # AI GENERATED CODE START
    result = classify_workload(counts, capacity, sprint_count, get_workload_settings(today, settings_tl), counted)
    # AI GENERATED CODE END
    return result, {k: level_on(t, today) for k, t in levels.items()}


def ideal_range(low, high):
    """
    Whole-item ideal range (min, max) from low = sum of ceil(Min x capacity), high = sum of ceil(Max x capacity)
    over the sprints: min = low, max = high - 1 (never below min); Overloaded from max + 1.
    E.g. Junior 80% over 5 sprints: 5 x ceil(1.68) = 10 .. 5 x ceil(3.36) - 1 = 19.
    """
    ideal_min = round(low)
    return ideal_min, max(round(high) - 1, ideal_min)


def level_ranges(settings):
    """{level: {'min', 'max'}} ideal tasks per sprint at 100% allocation (Company Baseline preview)."""
    limits = settings['per_sprint_limits']
    return {
        level: dict(zip(('min', 'max'), ideal_range(ceil(round(limits['under'] * w, 6)), ceil(round(limits['over'] * w, 6)))))
        for level, w in settings['seniority_weights'].items()
    }


def classify_workload(counts, capacity, sprint_count, settings, sprints_of=None):
    """
    counts: {key: item_count}; capacity: {key: (capacity, ideal_low, ideal_high)} from member_capacity;
    settings: the current settings (percentile gate only).
    sprints_of: {key: sprints their capacity covers} where it differs per person (else sprint_count for all).
    Returns {key: {'percentile', 'status', 'effective_load', 'capacity', 'ideal_min', 'ideal_max', 'sprints'}}
    for keys with at least one item; 'capacity' is per sprint.
    """
    sprints = max(sprint_count, 1)
    loads = {k: c / capacity[k][0] for k, c in counts.items() if c > 0}
    n = len(loads)
    ordered = sorted(loads.values())
    gate = settings['use_percentile'] and n >= settings['small_team_min']

    result = {}
    for k, load in loads.items():
        fewer = bisect_left(ordered, load)
        same = bisect_right(ordered, load) - fewer
        pct = (fewer + 0.5 * same) / n * 100
        cap, low, high = capacity[k]
        ideal_min, ideal_max = ideal_range(low, high)
        overload_from = ideal_max + 1
        items = counts[k]
        if items >= overload_from and (not gate or pct > settings['overload_percentile']):
            status = 'Overloaded'
        elif items < ideal_min and (not gate or pct <= settings['underutil_percentile']):
            status = 'Underutilised'
        else:
            status = 'Balanced'
        # AI GENERATED CODE START
        k_sprints = max((sprints_of or {}).get(k) or sprints, 1)
        result[k] = {
            'percentile': round(pct, 2), 'status': status, 'effective_load': round(load, 2),
            'capacity': round(cap / k_sprints, 2), 'ideal_min': ideal_min, 'ideal_max': ideal_max,
            'sprints': k_sprints,
        }
        # AI GENERATED CODE END
    return result


def workload_warnings(project_id=None, sprint_ids=None):
    """
    Setup gaps that make the workload screen less accurate, as [{'code', 'message'}] for a banner.
    Members = active portal users assigned in the latest started sprint (of the project, or of every project).
    Allocation gaps cover the months of the sprints the team card shows (sprint_ids, else its default window).
    """
    from calendar import month_name
    from django.utils import timezone
    from configuration.models import SourceConfiguration
    from data.models import WorkItem
    from django.db import connection
    from users.models import ResourceAllocation, User, UserLevelHistory

    warnings = []
    today = timezone.localdate()
    timeline = settings_timeline()
    settings = get_workload_settings(today, timeline)

    if not timeline:
        warnings.append({'code': 'settings_not_set', 'message': (
            'Workload settings are not set in Company Baseline, so default level weights and Min/Max limits '
            'are used. Please update them from Company Baseline.')})

    this_month = f'{month_name[today.month]} {today.year}'
    # This tenant's (or project's) sheet; MonthlyAllocationStatus is global across tenants, so not used.
    published = ResourceAllocation.objects.filter(month=today.month, year=today.year, status='PUBLISHED')
    published = published.filter(project_id=project_id) if project_id else published.filter(
        project__tenant__schema_name=connection.schema_name)
    if settings['use_allocation'] and not published.exists():
        warnings.append({'code': 'allocation_not_published', 'message': (
            f'Allocation sheet for {this_month} is not completed. Workload may be affected. '
            'Please complete and publish it from Resource Allocation.')})

    latest_ids = latest_sprint_ids_per_project()
    items = WorkItem.objects.filter(sprint_id__in=latest_ids)
    if project_id:
        items = items.filter(
            source_config_id__in=SourceConfiguration.objects.filter(project_id=project_id).values('id')
        )
    if not items.exists():
        warnings.append({'code': 'no_sprint_data', 'message': (
            'No sprint data found for the current sprint. Please check the project sync.')})
        return warnings

    members = list(
        User.objects.filter(id__in=items.filter(resolved_assignee__is_active=True).values('resolved_assignee_id'))
        .order_by('first_name', 'last_name')
    )

    def names(users):
        shown = ', '.join((u.get_full_name() or u.email) for u in users[:5])
        return shown + (f' and {len(users) - 5} more' if len(users) > 5 else '')

    with_level = set(UserLevelHistory.objects.filter(user__in=members).values_list('user_id', flat=True))
    no_level = [u for u in members if u.id not in with_level]
    if no_level:
        warnings.append({'code': 'level_not_set', 'message': (
            f'Level is not set for {len(no_level)} employee(s): {names(no_level)}. They are counted as Mid. '
            'Please set it from Users.')})

    if settings['use_allocation']:
        # Viewed sprints' months (not just this one): a published sheet without the person's share.
        from configuration.models import Project
        windows = window_sprints(project_id, sprint_ids, settings['sprint_window'])
        names_of = dict(Project.objects.filter(id__in=windows).values_list('id', 'name'))
        gap_parts = []
        # AI GENERATED CODE START
        worked = {}  # {project id: {email: days of sprints with items}}
        # AI GENERATED CODE END
        for pid, rows in windows.items():
            # AI GENERATED CODE START
            day_of = dict(rows)
            passed = {}  # carried-over items count in the viewed sprints they passed through, as on the card
            users = (
                WorkItem.objects.filter(with_carried_over(list(day_of), passed), resolved_assignee__is_active=True)
                .values_list('resolved_assignee__email', 'sprint_id', 'id').distinct()
            )
            pid_worked = worked.setdefault(pid, {})
            for email, sid, item_id in users:
                if email:
                    sids = [sid] if sid in day_of else passed.get(item_id, ())
                    pid_worked.setdefault(email.lower(), set()).update(day_of[x] for x in sids)
            keys = list(pid_worked)
            # AI GENERATED CODE END
            gap_parts.append((pid, names_of.get(pid, str(pid)), keys, [d for _, d in rows], allocation_timeline(pid)))
        # AI GENERATED CODE START
        gaps = allocation_gaps(gap_parts, worked)
        # AI GENERATED CODE END
        people = []
        if gaps:
            from django.db.models.functions import Lower
            people = list(
                User.objects.annotate(email_l=Lower('email')).filter(email_l__in=list(gaps))
                .order_by('first_name', 'last_name')
            )
        if people:
            shown = '; '.join(f'{u.get_full_name() or u.email} ({gaps_text(gaps[u.email.lower()])})' for u in people[:5])
            more = f' and {len(people) - 5} more' if len(people) > 5 else ''
            warnings.append({'code': 'allocation_not_set', 'message': (
                f'No allocation in the viewed sprints for {len(people)} employee(s): {shown}{more}. '
                # AI GENERATED CODE START
                'Those months count the share their other projects leave free (100% if never allocated to that '
                'project). Please update it from Resource Allocation.')})
                # AI GENERATED CODE END
    if not project_id and settings['use_allocation']:
        # All Projects: items on a project the person was never allocated to add no capacity (see team_workload).
        project_of = dict(SourceConfiguration.objects.values_list('id', 'project_id'))
        worked = {
            (user_id, project_of.get(src))
            for user_id, src in items.filter(resolved_assignee__in=members)
            .values_list('resolved_assignee_id', 'source_config_id').distinct()
        }
        allocated = set(
            ResourceAllocation.objects.filter(status='PUBLISHED', percentage_allocated__gt=0, developer__in=members)
            .values_list('developer_id', 'project_id')
        )
        allocated_users = {user_id for user_id, _ in allocated}
        gaps = {user_id for user_id, proj in worked if user_id in allocated_users and (user_id, proj) not in allocated}
        no_alloc = [u for u in members if u.id in gaps]
        if no_alloc:
            warnings.append({'code': 'allocation_missing_project', 'message': (
                f'{len(no_alloc)} employee(s) have items on a project they are not allocated to: {names(no_alloc)}. '
                'That project adds no capacity for them in All Projects. Please update it from Resource Allocation.')})
    return warnings
