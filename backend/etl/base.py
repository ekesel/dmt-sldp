from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional, Callable
import logging
# AI GENERATED CODE START
import re
import requests
# AI GENERATED CODE END
from django.db.models import Q

logger = logging.getLogger(__name__)

# Sub-task names containing these words indicate a "role node" (Pattern C)
_ROLE_KEYWORDS = frozenset([
    'backend', 'back end', 'back-end', 'be', 'api', 'server', 'service',
    'frontend', 'front end', 'front-end', 'fe', 'ui', 'ux', 'web', 'mobile',
    'ios', 'android', 'react', 'flutter', 'qa', 'quality assurance', 'quality assurance engineer'
])


# AI GENERATED CODE START
def _names_role(title: str, keywords) -> bool:
    """True if the title names one of the keywords as a whole word: "Frontend UI" and "API work" match,
    but "feedback", "Embeddings", "websearch" and "Feature" do not (a substring test matches 'fe'/'be'/'web')."""
    title = (title or '').lower()
    return any(re.search(r'(?<![a-z0-9])' + re.escape(kw) + r'(?![a-z0-9])', title) for kw in keywords)
# AI GENERATED CODE END


# AI GENERATED CODE START
# What an admin sees when a sync fails. Fixed texts only: a raw error can hold the response body or a token.
SYNC_FAILURE_REASONS = {
    401: "The token is invalid or has expired (401). Add a new token and retry.",
    403: "The token does not have the required permission (403).",
    404: "The project, board or repository was not found (404).",
    429: "The source is limiting requests (429). Retry after some time.",
    'no_repo': "No repository is selected for this source. Select one and retry.",
    'timeout': "The source did not respond in time (timeout). Retry after some time.",
    'connection': "Could not connect to the source. Check the URL and retry.",
    'other': "The sync could not be completed because of an unexpected error. Retry, or contact support.",
}


class SyncError(Exception):
    """A sync that did not get all its data. `status`: HTTP status or a key above. Its text is always safe to show."""

    def __init__(self, status):
        status = 401 if status == 203 else status  # Azure DevOps answers 203 + a sign-in page to a bad token
        super().__init__(SYNC_FAILURE_REASONS.get(status, f"The source returned an error ({status}). Retry after some time."))


def sync_failure_reason(error) -> str:
    """The fixed text for any exception that ended a sync."""
    if isinstance(error, SyncError):
        return str(error)
    if isinstance(error, requests.Timeout):
        return SYNC_FAILURE_REASONS['timeout']
    if isinstance(error, requests.ConnectionError):
        return SYNC_FAILURE_REASONS['connection']
    return SYNC_FAILURE_REASONS['other']
# AI GENERATED CODE END


class BaseConnector(ABC):
    """
    Abstract base class for all source connectors (Jira, ClickUp, ADO, etc.)
    """
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.base_url = config.get('base_url', '')
        self.api_key = config.get('api_token', '') or config.get('api_key', '')
        self.username = config.get('username', '')

        from data.analytics.identity_resolver import IdentityResolver
        self.identity_resolver = IdentityResolver()
        self.identity_resolver.load()

    # AI GENERATED CODE START
    _sync_error = None  # first required API call that failed in this sync

    def _fetch(self, url: str, ok: tuple = (), json=None, **kwargs):
        """
        GET (POST when `json` is given) that the sync needs. A failure is remembered, so the sync can go on with
        the rest and still end as failed in _finish_sync(). `ok`: statuses that are normal for this call.
        """
        try:
            if json is None:
                resp = requests.get(url, timeout=60, **kwargs)
            else:
                resp = requests.post(url, json=json, timeout=60, **kwargs)
        except requests.RequestException as e:
            self._sync_error = self._sync_error or e
            raise
        # GitHub also reports its rate limit as 403. More calls would only be refused too, so stop here.
        limited = resp.status_code == 429 or resp.status_code == 403 and (
            resp.headers.get('X-RateLimit-Remaining') == '0' or 'Retry-After' in resp.headers)
        if limited and 429 not in ok:
            self._sync_error = self._sync_error or SyncError(429)
            raise self._sync_error
        if resp.status_code != 200 and resp.status_code not in ok:
            logger.warning("Sync call failed: HTTP %s %s", resp.status_code, url.split('?')[0])
            self._sync_error = self._sync_error or SyncError(resp.status_code)
        return resp

    def _finish_sync(self):
        """Last line of every sync(): "success" only if every required call worked."""
        if self._sync_error:
            raise self._sync_error
    # AI GENERATED CODE END

    @abstractmethod
    def test_connection(self) -> bool:
        """
        Validate credentials and connectivity.
        Returns True if successful, raises Exception if failed.
        """
        pass

    def fetch_folders(self) -> List[Dict[str, str]]:
        """
        Fetch available scope folders (e.g. ClickUp Folders, ADO Teams).
        Returns a list of dicts: [{'id': '...', 'name': '...'}]
        Defaults to empty list if not implemented.
        """
        return []

    @abstractmethod
    def sync(self, tenant_id: int, source_id: int, progress_callback: Optional[Callable[[int, str], None]] = None) -> Dict[str, Any]:
        """
        Perform full sync of data.
        Should return stats dict: {'items_synced': int, 'prs_synced': int}
        """
        pass

    def normalize_status(self, raw_status: str) -> str:
        """
        Map external status to DMT status categories ('todo', 'in_progress', 'done').
        Override this in subclasses for specific mapping logic.
        """
        status = raw_status.lower()
        if status in ['done', 'complete', 'closed', 'resolved', 'verified']:
            return 'done'
        elif status in ['in progress', 'active', 'development', 'review']:
            return 'in_progress'
        return 'todo'

    # ─── Violation History ────────────────────────────────────────────────────

    def _track_violation_history(
        self,
        source_id: int,
        external_id: str,
        new_compliant: bool,
        new_failures: list,
        defer_rolled_up: bool = True,
    ) -> dict:
        """
        Compare the incoming compliance result against the stored record and
        maintain a chronological violation history.  Returns a dict of fields
        to merge into the WorkItem update_or_create defaults.

        defer_rolled_up (the connectors' per-item call): for a root story with sub-tasks, return
        its stored compliance unchanged and leave the decision to the post-sync recheck, which
        passes False.
        """
        from data.models import WorkItem
        from django.utils import timezone

        now = timezone.now()

        try:
            existing = WorkItem.objects.get(source_config_id=source_id, external_id=external_id)
            if defer_rolled_up and self._compliance_settled_after_rollup(existing):
                # Its DMT fields come from its sub-tasks, which this sync rolls up again before
                # re-checking it. Judging it now on the story's own fields logged a violation that
                # the rollup cleared seconds later, on every sync (a false "fixed later"). Keep the
                # last result; _post_sync_attribution / _recompute_root_compliance settle it.
                return {
                    'dmt_compliant': existing.dmt_compliant,
                    'compliance_failures': existing.compliance_failures,
                    'violation_history': existing.violation_history,
                    'had_violations': existing.had_violations,
                    'violations_cleared_at': existing.violations_cleared_at,
                }
        except WorkItem.DoesNotExist:
            # Brand-new item
            history = []
            if not new_compliant:
                history = [{'failures': list(new_failures), 'detected_at': now.isoformat(), 'cleared_at': None}]
            return {
                'violation_history': history,
                'had_violations': bool(history),
                'violations_cleared_at': None,
            }

        history = list(existing.violation_history or [])
        had_violations = existing.had_violations
        violations_cleared_at = existing.violations_cleared_at
        prev_compliant = existing.dmt_compliant  # may be None on very first sync

        if prev_compliant is None:
            # First time we have a definitive result
            if not new_compliant:
                history.append({'failures': list(new_failures), 'detected_at': now.isoformat(), 'cleared_at': None})
                had_violations = True

        elif prev_compliant and not new_compliant:
            # Regression: was clean, now failing
            history.append({'failures': list(new_failures), 'detected_at': now.isoformat(), 'cleared_at': None})
            had_violations = True

        elif not prev_compliant and new_compliant:
            # Fixed: close the most recent open entry
            if history and history[-1].get('cleared_at') is None:
                history[-1]['cleared_at'] = now.isoformat()
            violations_cleared_at = now
            had_violations = True  # permanently set; cleared ≠ never happened

        elif not prev_compliant and not new_compliant:
            # Still failing: refresh the open entry, or create one if history is missing
            if history and history[-1].get('cleared_at') is None:
                history[-1]['failures'] = list(new_failures)
            elif not history:
                # Inconsistent state (e.g. cleared by bulk update) — re-open
                history.append({'failures': list(new_failures), 'detected_at': now.isoformat(), 'cleared_at': None})
                had_violations = True

        return {
            'violation_history': history,
            'had_violations': had_violations,
            'violations_cleared_at': violations_cleared_at,
        }

    # ─── Post-sync Attribution ────────────────────────────────────────────────

    def _post_sync_attribution(self, source_id: int):
        """
        After all items are synced and parent links are resolved, walk every
        root-level work item and:

          Pattern A – flat single assignee (nothing extra needed).
          Pattern B – sub-tasks carry assignees / SPs; bubble up.
          Pattern C – backend/frontend role sub-tasks each with their own
                      leaf sub-sub-tasks; two-level bubble.
          Pattern D – multiple raw assignees on the story itself; split SP.

        Also re-runs ComplianceEngine on any parent whose DMT fields were
        updated from sub-task data.
        """
        from data.models import WorkItem
        from etl.transformers import ComplianceEngine

        # Root/Story items are the story-level tasks (exclude subtasks and epics/features)
        
        story_filter = (Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio'])) & ~Q(item_type__in=['epic', 'feature', 'portfolio']) & ~Q(item_type__iexact='bug')
        
        root_items = WorkItem.objects.filter(
            story_filter,
            source_config_id=source_id,
            deleted_at__isnull=True,
        ).prefetch_related('subtasks')

        # AI GENERATED CODE START
        overrides = {}  # root pk -> fields compliance reads instead of the stored ones
        # AI GENERATED CODE END
        for item in root_items:
            children = [c for c in item.subtasks.all() if not c.deleted_at]

            # ── Pattern D: multiple raw assignees on the story itself ──────────
            raw_assignees = (item.raw_source_data or {}).get('assignees', [])
            if len(raw_assignees) > 1 and not children:
                sp_each = round((item.story_points or 0) / len(raw_assignees), 2)
                contributions = []
                for a in raw_assignees:
                    email = self.identity_resolver.resolve(a.get('email'))
                    if email:
                        contributions.append({
                            'email': email,
                            'name': a.get('username') or a.get('name') or email,
                            'story_points': sp_each,
                            'role': 'developer',
                        })
                if contributions:
                    item.assignee_contributions = contributions
                    item.dmt_fields_source = 'self'
                    item.save(update_fields=['assignee_contributions', 'dmt_fields_source'])
                continue

            if not children:
                # Pattern A: clear any stale attribution from a previous sync
                if item.assignee_contributions or item.dmt_fields_source:
                    item.assignee_contributions = []
                    item.dmt_fields_source = ''
                    item.save(update_fields=['assignee_contributions', 'dmt_fields_source'])
                continue

            # AI GENERATED CODE START
            # Compliance follows the QA rule set (Step 3): role nodes are sub-tasks whose title names a role as a
            # whole word, a sub-task AC Quality of any value counts, and sub-task PR links replace the story's own.
            _, doc_leaves = self._rollup_leaves(item, children, whole_word=True)
            dmt_updates = self._collect_from_leaves(doc_leaves, from_raw=True)[1] if doc_leaves else {}
            compliance_pr_links = dmt_updates.pop('pr_links', None) or self._own_pr_links(item)
            overrides[item.pk] = {'pr_links': compliance_pr_links}

            # Attribution and the stored PR links stay as before (substring role match, story + sub-task PR links
            # merged): contributions, PR matching and analytics read them, not compliance.
            source, leaf_items = self._rollup_leaves(item, children, whole_word=False)
            contributions = None
            if leaf_items:
                contributions, stored_updates = self._collect_from_leaves(leaf_items, use_sp_override=True)
                if 'pr_links' in stored_updates:
                    dmt_updates['pr_links'] = stored_updates['pr_links']  # merged with the story's in _apply_to_item
            self._apply_to_item(item, contributions, dmt_updates, source, overrides[item.pk])

        self._recompute_root_compliance(source_id, overrides)
            # AI GENERATED CODE END

    def _notify_compliance(self, source_id: int):
        """Compliance alerts go out once per sync from final state (covers .update() paths; no per-save signal).
        Call last, after assignee inference, so inferred assignees are alerted in the same sync."""
        from data.compliance_notifications import notify_compliance_failures
        try:
            notify_compliance_failures(source_id)
        except Exception:
            logger.exception("Compliance notifications failed for source %s", source_id)

    # Item types a connector exempts from DMT even at root level (ADO clears leaf tasks).
    _compliance_exempt_types: tuple = ()

    _AI_FLAGS = ('ai_used_without_exception', 'ai_usage_not_reported')

    def _ai_flags(self, item_pk=None, own=None) -> list:
        """AI flags for a root item on a source that forbids AI (config_json "ai_not_allowed"), from the item
        and its sub-tasks. Each row shows AI use via its % AI Usage field or AI code found in its PRs:
        used without an AI Exception -> ai_used_without_exception; an AI Exception with no AI use shown
        anywhere -> ai_usage_not_reported. `own` = (ai_exception, ai_usage_percent, code_ai_usage_percent)
        replaces the item's stored row while it is being re-fetched (not saved yet)."""
        if not self.config.get('ai_not_allowed'):
            return []
        from data.models import WorkItem
        rows = [own] if own is not None else []
        if item_pk:
            scope = Q(parent_id=item_pk) | Q(parent__parent_id=item_pk)
            if own is None:
                scope |= Q(pk=item_pk)
            rows += list(WorkItem.objects.filter(scope, deleted_at__isnull=True)
                         .values_list('ai_exception', 'ai_usage_percent', 'code_ai_usage_percent'))
        found = set()
        for exception, field_pct, code_pct in rows:
            used = (field_pct or 0) > 0 or (code_pct or 0) > 0
            if used and not exception:
                found.add('ai_used_without_exception')
            if exception and not used:
                found.add('ai_usage_not_reported')
        return [f for f in self._AI_FLAGS if f in found]

    def _compliance_settled_after_rollup(self, item) -> bool:
        """
        True for a stored root item with sub-tasks: the post-sync rollup rewrites its DMT fields and
        _recompute_root_compliance re-checks it (same root filter as there), so the per-item result
        the connector computes from the story's own fields is only an intermediate one.
        """
        if item.dmt_compliant is None or item.deleted_at is not None:
            return False
        if item.item_type in ['epic', 'feature', 'portfolio', *self._compliance_exempt_types]:
            return False
        if item.parent_id is not None and item.parent.item_type not in ['epic', 'feature', 'portfolio']:
            return False
        return item.subtasks.filter(deleted_at__isnull=True).exists()

    # AI GENERATED CODE START
    def _recompute_root_compliance(self, source_id: int, overrides: Optional[dict] = None):
    # AI GENERATED CODE END
        """
        Re-run compliance on every root item from its stored fields.

        Compliance is otherwise only computed for items the sync re-fetched, or whose
        bubbled DMT fields changed — so an untouched item keeps a result from an older
        rule or an older rollup forever (stale compliant/violated).
        """
        from data.models import WorkItem
        from etl.transformers import ComplianceEngine

        # Same "root" as the dashboard's story filter: stories under an epic count too, even
        # though each connector's post-sync bulk-clear treats every parented item as a sub-task.
        roots = WorkItem.objects.filter(
            Q(parent__isnull=True) | Q(parent__item_type__in=['epic', 'feature', 'portfolio']),
            source_config_id=source_id,
            deleted_at__isnull=True,
        ).exclude(item_type__in=['epic', 'feature', 'portfolio', *self._compliance_exempt_types])

        # AI GENERATED CODE START
        overrides = overrides or {}
        for item in roots.iterator():
            own = overrides.get(item.pk) or {'pr_links': self._own_pr_links(item)}
        # AI GENERATED CODE END
            is_compliant, failures = ComplianceEngine.check_compliance({
                'parent': None,  # an epic parent must not make a story exempt
                'item_type': item.item_type,
                'status': item.status,
                'status_category': item.status_category,
                'ac_quality': item.ac_quality,
                'unit_testing_status': item.unit_testing_status,
                # AI GENERATED CODE START
                'pr_links': own['pr_links'],
                # AI GENERATED CODE END
                'reviewer_dmt_signoff': item.reviewer_dmt_signoff,
                'ai_flags': self._ai_flags(item.pk),
            })
            if is_compliant == item.dmt_compliant and failures == (item.compliance_failures or []):
                continue
            history = self._track_violation_history(source_id, item.external_id, is_compliant, failures,
                                                    defer_rolled_up=False)
            WorkItem.objects.filter(pk=item.pk).update(
                dmt_compliant=is_compliant, compliance_failures=failures, **history
            )

    @staticmethod
    def _extract_person_field(val):
        """
        Normalise a PM tool person/text field value into (name, raw_email).
        Handles ClickUp people arrays, Jira accountId dicts, ADO identity objects, and plain strings.
        Returns (name_str_or_None, email_str_or_None).
        """
        if not val:
            return None, None
        if isinstance(val, list) and val:
            val = val[0]
        if isinstance(val, dict):
            name = (val.get('username') or val.get('displayName') or
                    val.get('name') or val.get('fullName') or '')
            email = (val.get('email') or val.get('emailAddress') or
                     val.get('uniqueName') or '')
            return name or None, email or None
        raw = str(val).strip()
        # If it looks like an email, use as both
        if '@' in raw:
            return raw, raw
        return raw or None, None

    # AI GENERATED CODE START
    def _is_role_node(self, item, whole_word: bool = False) -> bool:
        """True if this item's title contains a role keyword. whole_word (the compliance rollup) only counts a
        keyword standing as its own word; the substring test (attribution) also matches 'fe' in "feedback"."""
        if whole_word:
            return _names_role(item.title, _ROLE_KEYWORDS)
    # AI GENERATED CODE END
        title = (item.title or '').lower()
        return any(kw in title for kw in _ROLE_KEYWORDS)

    def _extract_role(self, item) -> str:
        """Extract a role label from a role node's title."""
        title = (item.title or '').lower()
        for kw in ('backend', 'back end', 'back-end', 'be', 'api', 'server', 'service'):
            if kw in title:
                return 'backend'
        for kw in ('frontend', 'front end', 'front-end', 'fe', 'ui', 'ux', 'web',
                   'mobile', 'ios', 'android', 'react', 'flutter'):
            if kw in title:
                return 'frontend'
        return 'developer'

    # AI GENERATED CODE START
    # Source payload readers for the compliance rollup; connectors override them.
    def _raw_ac_quality_text(self, item):
        """The item's AC Quality as written in the source payload (raw_source_data), or None."""
        return None

    def _raw_pr_links(self, item) -> Optional[list]:
        """The item's own PR links parsed from raw_source_data; None when the payload is not there."""
        return None

    def _own_pr_links(self, item) -> list:
        """The item's own PR links (the stored ones can also hold links merged up from its sub-tasks)."""
        links = self._raw_pr_links(item)
        return list(item.pr_links or []) if links is None else links

    def _ac_quality_for_rollup(self, item):
        """The stored AC Quality, or 'incomplete' when the source has some other value (e.g. "Needs Review"):
        that is set, so it is the sub-task AC the story takes (Step 3), and fails like Incomplete (Step 5)."""
        if item.ac_quality:
            return item.ac_quality
        text = self._raw_ac_quality_text(item)
        if text is not None and str(text).strip().lower() not in ('', 'none', 'null'):
            return 'incomplete'
        return None

    def _rollup_leaves(self, item, children: list, whole_word: bool):
        """
        The sub-tasks a story's fields roll up from, with the attribution source label:
        Pattern C ('sub_subtask') when role-named sub-tasks have sub-tasks of their own (their leaves plus
        the role nodes), else Pattern B ('subtask'): the assigned direct sub-tasks. (None, []) if none.
        Sets the transient _role_hint/_sp_override that _collect_from_leaves reads.
        """
        for c in children:  # a previous call may have annotated the same sub-task objects
            c.__dict__.pop('_role_hint', None)
            c.__dict__.pop('_sp_override', None)

        role_nodes = [c for c in children if self._is_role_node(c, whole_word)]
        role_nodes_with_leaves = [
            c for c in role_nodes
            if c.subtasks.filter(deleted_at__isnull=True).exists()
        ]
        if role_nodes_with_leaves:
            leaf_items = []
            for role_node in role_nodes_with_leaves:
                role = self._extract_role(role_node)
                leaves = list(role_node.subtasks.filter(deleted_at__isnull=True))
                for leaf in leaves:
                    leaf._role_hint = role  # transient annotation
                leaf_items.extend(leaves)
                # Also include the role node itself for DMT field bubbling
                # (PR links, ac_quality etc. are often set on the role node, not its leaves)
                # _sp_override=0 prevents double-counting SP already on the leaves
                role_node._role_hint = role
                role_node._sp_override = 0
                leaf_items.append(role_node)
            # Also include role nodes that have NO children (act as their own leaf)
            for role_node in role_nodes:
                if role_node not in role_nodes_with_leaves:
                    role_node._role_hint = self._extract_role(role_node)
                    leaf_items.append(role_node)
            return 'sub_subtask', leaf_items

        children_with_assignees = [c for c in children if c.assignee_email]
        if not children_with_assignees:
            return None, []
        parent_sp = item.story_points or 0
        for c in children_with_assignees:
            c._role_hint = 'developer'
            c._sp_override = round(parent_sp / len(children_with_assignees), 2)
        return 'subtask', children_with_assignees
    # AI GENERATED CODE END

    # AI GENERATED CODE START
    def _collect_from_leaves(
        self,
        leaf_items: list,
        use_sp_override: bool = False,
        from_raw: bool = False,
    ):
        """
        Aggregate assignee contributions and DMT fields from a list of leaf items.
        Returns (contributions_list, dmt_updates_dict). from_raw (the compliance rollup) reads each leaf's
        PR links and AC Quality from its source payload (_own_pr_links / _ac_quality_for_rollup).
        """
    # AI GENERATED CODE END
        contributions: Dict[str, dict] = {}
        pr_links: list = []
        ac_quality = None
        reviewer_dmt_signoff = False
        unit_testing_statuses: list = []

        # AI GENERATED CODE START
        # Fixed order (earliest-created sub-task first): "the AC Quality of a sub-task that has one" takes the
        # first one found, and unordered querysets made that flip between syncs when sub-tasks disagree.
        for leaf in sorted(leaf_items, key=lambda l: getattr(l, 'pk', None) or 0):
        # AI GENERATED CODE END
            email = leaf.assignee_email
            if email:
                if use_sp_override:
                    sp = getattr(leaf, '_sp_override', leaf.story_points or 0)
                else:
                    sp = leaf.story_points or 0

                role = getattr(leaf, '_role_hint', 'developer')

                if email in contributions:
                    contributions[email]['story_points'] = round(
                        contributions[email]['story_points'] + sp, 2
                    )
                else:
                    contributions[email] = {
                        'email': email,
                        'name': leaf.assignee_name or email,
                        'story_points': sp,
                        'role': role,
                    }

            # AI GENERATED CODE START
            leaf_pr_links = self._own_pr_links(leaf) if from_raw else leaf.pr_links
            if leaf_pr_links:
                pr_links.extend(leaf_pr_links)
            leaf_ac_quality = self._ac_quality_for_rollup(leaf) if from_raw else leaf.ac_quality
            if leaf_ac_quality and not ac_quality:
                ac_quality = leaf_ac_quality
            # AI GENERATED CODE END
            if leaf.reviewer_dmt_signoff:
                reviewer_dmt_signoff = True
            if leaf.unit_testing_status:
                unit_testing_statuses.append(leaf.unit_testing_status)

        dmt_updates: Dict[str, Any] = {}
        if pr_links:
            dmt_updates['pr_links'] = list(dict.fromkeys(pr_links))  # deduplicate, preserve order
        if ac_quality:
            dmt_updates['ac_quality'] = ac_quality
        if reviewer_dmt_signoff:
            dmt_updates['reviewer_dmt_signoff'] = True
        if unit_testing_statuses:
            # An approved exception waives every DMT check, so the story only inherits it when all of
            # its sub-tasks have one. Otherwise one exempt sub-task made the whole story compliant
            # while its other sub-tasks were untested (and its own AC Quality was empty).
            others = [s for s in unit_testing_statuses if s != 'exception_approved']
            if not others:
                dmt_updates['unit_testing_status'] = 'exception_approved'
            else:
                for p in ['done', 'in_progress', 'not_started']:
                    if p in others:
                        dmt_updates['unit_testing_status'] = p
                        break

        return list(contributions.values()), dmt_updates

    # AI GENERATED CODE START
    def _apply_to_item(self, item, contributions: Optional[list], dmt_updates: dict, source: str,
                       compliance_overrides: Optional[dict] = None):
        """
        Write contributions and bubbled DMT fields onto a root WorkItem and
        re-run compliance if anything changed. contributions=None leaves the attribution untouched;
        compliance_overrides are fields compliance reads instead of the stored ones (e.g. pr_links).
        """
        # AI GENERATED CODE END
        from etl.transformers import ComplianceEngine

        if not contributions and not dmt_updates:
            return

        changed_fields = []

        # AI GENERATED CODE START
        if contributions is not None:
            # Always overwrite contributions to clear stale data from previous syncs
            item.assignee_contributions = contributions
            item.dmt_fields_source = source if contributions else ''
            changed_fields += ['assignee_contributions', 'dmt_fields_source']
        # AI GENERATED CODE END

        if contributions:
            # Infer/update primary assignee if none from source or previously inferred
            if not item.assignee_email or item.inferred_assignee:
                primary = max(contributions, key=lambda c: c.get('story_points', 0))
                item.assignee_email = primary['email']
                item.assignee_name = primary['name']
                item.inferred_assignee = True
                changed_fields += ['assignee_email', 'assignee_name', 'inferred_assignee']

        # The story's own PR links count too; sub-task links used to replace them.
        if 'pr_links' in dmt_updates:
            dmt_updates['pr_links'] = list(dict.fromkeys([*(item.pr_links or []), *dmt_updates['pr_links']]))

        dmt_changed = False
        for field, value in dmt_updates.items():
            if getattr(item, field, None) != value:
                setattr(item, field, value)
                changed_fields.append(field)
                dmt_changed = True

        if dmt_changed:
            # Re-evaluate compliance with the updated DMT fields
            item_data = {
                # AI GENERATED CODE START
                # Only roots get here: an epic parent must not make a story exempt (that closed its episode,
                # then _recompute_root_compliance re-opened it as a new one and re-alerted). Exempt types stay exempt.
                'parent': item.item_type in self._compliance_exempt_types,
                # AI GENERATED CODE END
                'item_type': item.item_type,
                'status': item.status,
                'status_category': item.status_category,
                'ac_quality': item.ac_quality,
                'unit_testing_status': item.unit_testing_status,
                'pr_links': item.pr_links,
                'reviewer_dmt_signoff': item.reviewer_dmt_signoff,
                'ai_flags': self._ai_flags(item.pk),
                # AI GENERATED CODE START
                **(compliance_overrides or {}),
                # AI GENERATED CODE END
            }
            prev_compliant = item.dmt_compliant
            is_compliant, failures = ComplianceEngine.check_compliance(item_data)
            item.dmt_compliant = is_compliant
            item.compliance_failures = failures
            changed_fields += ['dmt_compliant', 'compliance_failures']

            # Track violation history — _apply_to_item bypasses _track_violation_history so
            # we mirror the same state-machine logic here for root stories updated via attribution.
            from django.utils import timezone as tz
            now = tz.now()
            history = list(item.violation_history or [])

            if (prev_compliant is None or prev_compliant) and not is_compliant:
                # New or regression: open a violation entry
                history.append({'failures': list(failures), 'detected_at': now.isoformat(), 'cleared_at': None})
                item.had_violations = True
                item.violation_history = history
                changed_fields += ['had_violations', 'violation_history']
            elif prev_compliant is False and is_compliant:
                # Fixed: close the most recent open entry
                if history and history[-1].get('cleared_at') is None:
                    history[-1]['cleared_at'] = now.isoformat()
                item.violations_cleared_at = now
                item.had_violations = True
                item.violation_history = history
                changed_fields += ['had_violations', 'violation_history', 'violations_cleared_at']
            elif prev_compliant is False and not is_compliant:
                # Still failing: refresh the open entry, or create one if history is missing
                if history and history[-1].get('cleared_at') is None:
                    history[-1]['failures'] = list(failures)
                    item.violation_history = history
                    changed_fields.append('violation_history')
                elif not history:
                    history.append({'failures': list(failures), 'detected_at': now.isoformat(), 'cleared_at': None})
                    item.had_violations = True
                    item.violation_history = history
                    changed_fields += ['had_violations', 'violation_history']

        if changed_fields:
            item.save(update_fields=list(set(changed_fields)))
