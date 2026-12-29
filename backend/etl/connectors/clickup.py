from typing import Dict, Any, List, Optional, Callable
import requests
import time
# AI GENERATED CODE START
from ..base import BaseConnector, SyncError
from data.analytics.velocity import effort_fields
# AI GENERATED CODE END
from data.models import WorkItem, Sprint
from django.utils import timezone
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

# Standard DMT custom-field names in ClickUp, used when a source has no explicit field_mapping.
DEFAULT_FIELD_NAMES = {
    'ac_quality_id': 'AC Quality',
    'pr_link_id': 'PR Link',
    'reviewer_dmt_signoff_id': 'Reviewer DMT Signoff',
    'unit_testing_status_id': 'Unit Testing Status',
    'pm_name_id': 'PM Name',
    'tech_lead_name_id': 'Tech Lead',
    'ai_usage_id': '% AI Usage',
    'coverage_id': 'Unit test Coverage %',
    'ai_exception_id': 'AI Exception',
}


class ClickupConnector(BaseConnector):
    def test_connection(self) -> bool:
        """
        Verify ClickUp API token by fetching user info.
        """
        if not self.api_key:
            raise ValueError("API Key is required for ClickUp")
            
        url = f"{self.base_url}/user" # https://api.clickup.com/api/v2/user
        headers = {'Authorization': self.api_key}
        
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            return True
        else:
            raise Exception(f"ClickUp Connection Failed: {response.text}")

    def fetch_folders(self) -> List[Dict[str, str]]:
        """
        Fetch available Folders and Lists from Clickup for the workspace.
        """
        headers = {'Authorization': self.api_key}
        folders_list = []
        
        # 1. Get Teams (Workspaces)
        teams_resp = requests.get(f"{self.base_url}/team", headers=headers)
        if teams_resp.status_code != 200:
             return []
             
        teams = teams_resp.json().get('teams', [])
        if not teams:
             return []
        
        team_id = teams[0]['id']
        
        # 2. Get Spaces
        spaces_resp = requests.get(f"{self.base_url}/team/{team_id}/space", headers=headers)
        if spaces_resp.status_code != 200:
            return []
            
        spaces = spaces_resp.json().get('spaces', [])
        
        for space in spaces:
            space_id = space['id']
            # 3. Get Folders
            folders_resp = requests.get(f"{self.base_url}/space/{space_id}/folder", headers=headers)
            if folders_resp.status_code == 200:
                for folder in folders_resp.json().get('folders', []):
                    folders_list.append({
                        'id': folder['id'],
                        'name': f"{space['name']} / {folder['name']} (Folder)"
                    })
            
            # 4. Get Folderless Lists
            lists_resp = requests.get(f"{self.base_url}/space/{space_id}/list", headers=headers)
            if lists_resp.status_code == 200:
                for lst in lists_resp.json().get('lists', []):
                    folders_list.append({
                        'id': lst['id'],
                        'name': f"{space['name']} / {lst['name']} (List)"
                    })
                    
        return folders_list

    def sync(self, tenant_id: int, source_id: int, progress_callback: Optional[Callable[[int, str], None]] = None) -> Dict[str, Any]:
        """
        Fetch workspaces, spaces, lists, and tasks from ClickUp and sync to WorkItem model.
        """
        headers = {'Authorization': self.api_key}
        item_count = 0
        
        def report(pct, msg):
            if progress_callback:
                progress_callback(pct, msg)

        # 1. Get Teams (Workspaces)
        report(25, "Fetching ClickUp workspaces...")
        # AI GENERATED CODE START
        teams_resp = self._get_with_retry(f"{self.base_url}/team", headers)
        self._finish_sync()  # nothing can be read without the workspace
        # AI GENERATED CODE END
             
        teams = teams_resp.json().get('teams', [])
        if not teams:
             return {'item_count': 0}
        
        # For MVP, we sync the first team/workspace
        team = teams[0]
        team_id = team['id']
        logger.info(f"Syncing ClickUp Team: {team['name']} ({team_id})")

        # 2. Get Spaces
        report(30, f"Fetching spaces for workspace {team['name']}...")
        # AI GENERATED CODE START
        spaces_resp = self._get_with_retry(f"{self.base_url}/team/{team_id}/space", headers)
        self._finish_sync()
        # AI GENERATED CODE END
        
        spaces = spaces_resp.json().get('spaces', [])
        
        all_lists = []
        sprint_lists = {} # list_id -> Sprint object
        self.sprint_lists = sprint_lists

        for i, space in enumerate(spaces):
            space_id = space['id']
            report(30 + int((i/len(spaces)) * 15), f"Scanning space: {space['name']}...")
            
            # 3. Get Folders -> Lists
            # AI GENERATED CODE START
            folders_resp = self._get_with_retry(f"{self.base_url}/space/{space_id}/folder", headers)
            # AI GENERATED CODE END
            if folders_resp.status_code == 200:
                folders = folders_resp.json().get('folders', [])
                print(f"Space {space['name']} has {len(folders)} folders.")
                for folder in folders:
                    # Identify Sprint folders via flag or name fallback
                    is_sprint = folder.get('is_sprint_folder', False) or 'sprint' in folder['name'].lower()
                    lists = folder.get('lists', [])
                    for lst in lists:
                        all_lists.append(lst)
                        if is_sprint:
                            # Create or update Sprint record
                            sprint_ext_id = f"clickup_sprint_{lst['id']}"
                            # ClickUp lists have start_date and due_date in ms
                            s_start = None
                            if lst.get('start_date'):
                                s_start = timezone.make_aware(datetime.fromtimestamp(int(lst['start_date']) / 1000))
                            s_end = None
                            if lst.get('due_date'):
                                s_end = timezone.make_aware(datetime.fromtimestamp(int(lst['due_date']) / 1000))
                            
                            # Determine status - Only timed lists are active/completed
                            now = timezone.now()
                            if not s_start or not s_end:
                                status = 'backlog' # Static lists (In Progress, Done, etc)
                            elif now > s_end:
                                status = 'completed'
                            elif now < s_start:
                                status = 'planned'
                            else:
                                status = 'active'

                            sprint_obj, _ = Sprint.objects.update_or_create(
                                source_config_id=source_id,
                                external_id=sprint_ext_id,
                                defaults={
                                    'name': lst['name'],
                                    'start_date': s_start,
                                    'end_date': s_end,
                                    'status': status
                                }
                            )
                            sprint_lists[lst['id']] = sprint_obj
            
            # 4. Get Folderless Lists
            # AI GENERATED CODE START
            lists_resp = self._get_with_retry(f"{self.base_url}/space/{space_id}/list", headers)
            # AI GENERATED CODE END
            if lists_resp.status_code == 200:
                lists = lists_resp.json().get('lists', [])
                all_lists.extend(lists)

        # 5. Get Tasks from each list
        total_lists = len(all_lists)
        for i, lst in enumerate(all_lists):
            list_id = lst['id']
            list_name = lst['name']

            report(50 + int((i/total_lists) * 40), f"Syncing tasks from list: {list_name}...")

            page = 0
            limit = 100
            while True:
                url = f"{self.base_url}/list/{list_id}/task?subtasks=true&include_closed=true&page={page}&limit={limit}"
                tasks_resp = self._get_with_retry(url, headers)
                # AI GENERATED CODE START
                if tasks_resp.status_code != 200:
                # AI GENERATED CODE END
                    break

                tasks_data = tasks_resp.json()
                tasks = tasks_data.get('tasks', [])
                if not tasks:
                    break

                for task in tasks:
                    self._sync_task(task, source_id, sprint_obj=sprint_lists.get(list_id))
                    item_count += 1

                if tasks_data.get('last_page') or len(tasks) < limit:
                    break
                page += 1

                # Memory optimization: Clear query log and collect GC
                from django.db import connection
                connection.queries_log.clear()
                import gc
                gc.collect()
        
        # 6. Post-Sync: Link Parent/Child and Aggregate Points
        report(93, "Resolving parent/child links and aggregating points...")
        self._post_sync_linking(source_id)

        # 7. Post-Sync: Resolve multi-assignee attribution and bubble DMT fields
        report(96, "Resolving assignee attribution from sub-tasks...")
        self._post_sync_attribution(source_id)

        # 8. Post-Sync: Infer assignees from PRs for unassigned work items
        self._infer_unassigned_assignees(source_id)
        self._notify_compliance(source_id)
        # AI GENERATED CODE START
        self._finish_sync()
        # AI GENERATED CODE END

        report(100, f"Sync complete. Processed {item_count} items.")
        return {'item_count': item_count}

    def _get_with_retry(self, url: str, headers: dict, max_retries: int = 3):
        """Perform a GET with automatic retry on rate limits (429) and ClickUp's own short server errors (5xx)."""
        # AI GENERATED CODE START
        retry_on = (429, 500, 502, 503, 504)
        # AI GENERATED CODE END
        for attempt in range(max_retries):
            # AI GENERATED CODE START
            resp = self._fetch(url, headers=headers, ok=retry_on)
            if resp.status_code in retry_on:
                retry_after = int(resp.headers.get('Retry-After', 10 if resp.status_code == 429 else 1))
                # AI GENERATED CODE END
                wait = retry_after + attempt * 5
                logger.warning(f"ClickUp answered {resp.status_code}, waiting {wait}s before retry {attempt + 1}/{max_retries}")
                time.sleep(wait)
                continue
            return resp
        logger.error(f"ClickUp request failed after {max_retries} retries: {url}")
        # AI GENERATED CODE START
        self._sync_error = self._sync_error or SyncError(resp.status_code)
        return resp
        # AI GENERATED CODE END

    def _post_sync_linking(self, source_id: int):
        """
        Link subtasks to parents and aggregate story points / AI usage.
        """
        from data.models import WorkItem

        # Resolve Parent Linkage (for items where parent wasn't synced yet)
        broken_links = WorkItem.objects.filter(source_config_id=source_id, parent__isnull=True, raw_source_data__parent__isnull=False)
        for item in broken_links:
            parent_ext_id = item.raw_source_data.get('parent')
            parent_obj = WorkItem.objects.filter(source_config_id=source_id, external_id=parent_ext_id).first()
            if parent_obj:
                item.parent = parent_obj
                item.save()

        # Sub-tasks must never carry violations — compliance is tracked at root level only.
        # Some sub-tasks may have been incorrectly flagged on first sync before their parent
        # was resolved. Bulk-clear them now that all parent links are established.
        WorkItem.objects.filter(
            source_config_id=source_id,
            parent__isnull=False,
        ).exclude(parent__item_type__in=['epic', 'feature', 'portfolio']).update(dmt_compliant=True, compliance_failures=[], had_violations=False, violation_history=[])

        # Avoid artificial rollup of story points to parents, as this leads to
        # double-counting during metric aggregations!
        # Points and AI Usage will remain exactly as defined in the source system.

    def _infer_unassigned_assignees(self, source_id: int):
        """
        Infers assignee_email from linked Pull Requests for unassigned work items.
        """
        from data.models import WorkItem, PullRequest
        from users.resolver import UserResolver
        from tenants.models import Tenant
        from django.db import connection

        unassigned_items = WorkItem.objects.filter(
            source_config_id=source_id,
            assignee_email__isnull=True
        ).exclude(pr_links=[])

        if not unassigned_items.exists():
            return

        logger.info(f"Checking {unassigned_items.count()} unassigned items for PR-based inference...")
        tenant = Tenant.objects.filter(schema_name=connection.schema_name).first()

        for item in unassigned_items:
            for link in item.pr_links:
                # Search for PR in DB by URL
                pr = PullRequest.objects.filter(pr_url=link).first()
                if not pr:
                    # Try fuzzy match if URL has slight variations
                    pr = PullRequest.objects.filter(pr_url__icontains=str(link).strip()).first()
                
                if pr and pr.author_email:
                    item.assignee_email = pr.author_email
                    item.assignee_name = pr.author_name or pr.author_email
                    item.inferred_assignee = True
                    
                    # Resolve the author to a User object
                    item.resolved_assignee = UserResolver.resolve_or_create(
                        provider='clickup',
                        external_user_id=pr.author_email,
                        email=pr.author_email,
                        name=pr.author_name or pr.author_email,
                        tenant=tenant
                    )
                    item.save()
                    logger.info(f"Inferred assignee {pr.author_email} for ClickUp Task {item.external_id} from PR {pr.external_id}")
                    break

    def normalize_status(self, raw_status: str) -> str:
        """
        Map ClickUp statuses to DMT status categories.
        """
        status = raw_status.lower().strip()
        if status in [
            'done', 'complete', 'closed', 'resolved', 'verified', 'completed',
            'verified - dev', 'fixed', 'fix', 'ready for release', 'released',
            'deployed', 'accepted', 'approved', 'won\'t fix', 'wontfix',
            'duplicate', 'invalid', 'won\'t do', 'not a bug'
        ]:
            return 'done'
        elif status in [
            'in progress', 'active', 'development', 'review', 'in review',
            'ready for testing', 'testing in progress', 'testing', 'dev scoping',
            'reopened', 'blocked', 'on hold', 'pending review', 'code review',
        ]:
            return 'in_progress'
        return 'todo'

    # AI GENERATED CODE START
    @staticmethod
    def _current_sprint(sprint_lists: Dict[str, Any], task: Dict[str, Any]):
        """
        The sprint a task is currently in (QA rule set, Step 1): the latest dated sprint list it sits in,
        home list or secondary. ClickUp returns Tasks-in-Multiple-Lists under 'locations', e.g. a task
        carried from Sprint 29 into Sprint 33 (counts only in Sprint 33) or a task in the undated
        "Sprint Backlog" list that was also added to Sprint 33 (counts in Sprint 33). With no dated
        sprint list it stays in its home sprint list, else the latest secondary one.
        """
        primary = sprint_lists.get((task.get('list') or {}).get('id'))
        secondary = task.get('locations') or task.get('lists') or []
        members = [sprint_lists[l.get('id')] for l in secondary if l.get('id') in sprint_lists]
        dated = [s for s in [primary] + members if s and s.start_date and s.end_date]
        if dated:
            return max(dated, key=lambda s: (s.end_date, s.start_date))
        if primary:
            return primary
        if members:
            return max(members, key=lambda s: s.end_date or s.start_date or timezone.now().replace(year=1970))
        return None

    @staticmethod
    def _cf_value(custom_fields: list, field_identifier):
        """A custom field's value by field ID or name; drop-down and label values resolved to their names."""
        if not field_identifier: return None
        for cf in custom_fields:
            if cf['id'] == field_identifier or cf['name'] == field_identifier:
                # Value extraction depends on type
                val = cf.get('value')
                
                # Handle labels (value is list of label IDs) -> Resolve to label text
                if cf.get('type') == 'labels' and val is not None:
                    options = cf.get('type_config', {}).get('options', [])
                    if isinstance(val, list) and val:
                        names = []
                        for label_id in val:
                            for opt in options:
                                if opt.get('id') == label_id:
                                    names.append(opt.get('label') or opt.get('name') or label_id)
                                    break
                        return names[0] if len(names) == 1 else (names if names else val)
                    return val

                # Handle drop_down (value is index) -> Resolve to Name
                if cf.get('type') == 'drop_down' and val is not None:
                    options = cf.get('type_config', {}).get('options', [])
                    try:
                        # 1. val can be an index (int) mapping to the element's orderindex
                        if isinstance(val, int):
                            for opt in options:
                                # Some ClickUp fields set 'orderindex'
                                if opt.get('orderindex') == val:
                                    return opt.get('name')
                            # Fallback to strict array indexing if orderindex isn't present
                            return options[val].get('name') if val < len(options) else str(val)
                        
                        # 2. val can be a string representation of an index ("0", "1")
                        if isinstance(val, str) and val.isdigit():
                            idx = int(val)
                            for opt in options:
                                if opt.get('orderindex') == idx:
                                    return opt.get('name')
                            # Fallback if orderindex is missing but it is an index string
                            if idx < len(options):
                                return options[idx].get('name')
                                
                        # 3. Sometimes ClickUp returns the option ID (UUID string) as value
                        if isinstance(val, str) and not val.isdigit():
                            for opt in options:
                                if opt.get('id') == val:
                                    return opt.get('name')
                    except (IndexError, KeyError, ValueError):
                        pass
                return val
        return None

    @staticmethod
    def _pr_link_value(custom_fields: list, config_mapping: dict):
        """The PR Link field's value, None for empty or NA."""
        pr_link = ClickupConnector._cf_value(custom_fields, config_mapping.get('pr_link_id'))
        # Filter out NA values
        if isinstance(pr_link, str) and pr_link.lower() in ['na', 'n/a', 'none']:
            pr_link = None
        return pr_link

    def _field_mapping(self, source_id: int) -> dict:
        """The source's DMT custom-field mapping; unmapped keys fall back to the standard DMT field names
        (get_cf_value matches id or name). Without this, a source with no field_mapping read none of the
        DMT fields -> 0% compliance."""
        from configuration.models import SourceConfiguration
        try:
            sc = SourceConfiguration.objects.get(id=source_id)
            config_mapping = sc.config_json.get('field_mapping', {}) if sc.config_json else {}
        except SourceConfiguration.DoesNotExist:
            config_mapping = {}
        return {**DEFAULT_FIELD_NAMES, **{k: v for k, v in config_mapping.items() if v}}

    def _cached_field_mapping(self, source_id: int) -> dict:
        cache = self.__dict__.setdefault('_field_mapping_cache', {})
        if source_id not in cache:
            cache[source_id] = self._field_mapping(source_id)
        return cache[source_id]

    def _raw_ac_quality_text(self, item):
        raw = item.raw_source_data or {}
        mapping = self._cached_field_mapping(item.source_config_id)
        return self._cf_value(raw.get('custom_fields') or [], mapping.get('ac_quality_id'))

    def _raw_pr_links(self, item):
        raw = item.raw_source_data or {}
        if 'custom_fields' not in raw:
            return None
        pr_link = self._pr_link_value(raw['custom_fields'] or [], self._cached_field_mapping(item.source_config_id))
        return [pr_link] if pr_link else []
    # AI GENERATED CODE END

    def _sync_task(self, task: Dict[str, Any], source_id: int, sprint_obj=None):
        """
        Map and save a single ClickUp task to the WorkItem model.
        """
        from users.resolver import UserResolver
        from etl.transformers import ComplianceEngine

        # AI GENERATED CODE START
        # Sprint the task is currently in (see _current_sprint); it also counts in every sprint list it
        # sits in (`sprints`).
        sprint_lists = getattr(self, 'sprint_lists', {})
        resolved_sprint = self._current_sprint(sprint_lists, task)
        member_sprints = [sprint_lists[l.get('id')] for l in (task.get('locations') or task.get('lists') or [])
                          if l.get('id') in sprint_lists]
        # AI GENERATED CODE END

        if resolved_sprint:
            sprint_obj = resolved_sprint

        external_id = task['id']
        
        # ClickUp timestamps are in milliseconds
        created_at = timezone.make_aware(datetime.fromtimestamp(int(task['date_created']) / 1000))
        updated_at = timezone.make_aware(datetime.fromtimestamp(int(task['date_updated']) / 1000))
        
        resolved_at = None
        # ClickUp sets date_done when a task reaches a "done"-type status and date_closed only for
        # "closed"-type statuses. Prefer date_done; without it, done items fell back to updated_at
        # (last edit), so old items edited later looked freshly resolved.
        done_ts = task.get('date_done') or task.get('date_closed')
        if done_ts:
            resolved_at = timezone.make_aware(datetime.fromtimestamp(int(done_ts) / 1000))
        
        # Capture specific started_at
        started_at = None
        if task.get('date_started'):
            started_at = timezone.make_aware(datetime.fromtimestamp(int(task['date_started']) / 1000))
        elif task.get('start_date'):
            started_at = timezone.make_aware(datetime.fromtimestamp(int(task['start_date']) / 1000))

        # Status and Category
        raw_status = task.get('status', {}).get('status', 'Open')
        status_category = self.normalize_status(raw_status)
        
        # Fallback for resolved_at if status is Done but no date_closed
        if not resolved_at and status_category == 'done':
            resolved_at = updated_at or timezone.now()
        
        priority = task.get('priority', {}).get('priority', 'normal') if task.get('priority') else 'normal'
        
        assignee_data = task.get('assignees', [{}])[0] if task.get('assignees') else {}
        assignee_email = self.identity_resolver.resolve(assignee_data.get('email'))
        assignee_name = assignee_data.get('username') or assignee_data.get('name')
        assignee_cu_id = str(assignee_data.get('id', '')) if assignee_data.get('id') else ''

        from tenants.models import Tenant
        from django.db import connection
        tenant = Tenant.objects.filter(schema_name=connection.schema_name).first()
        resolved_assignee = UserResolver.resolve_or_create(
            provider='clickup',
            external_user_id=assignee_cu_id or assignee_email or '',
            email=assignee_email,
            name=assignee_name,
            tenant=tenant,
        )

        # Generic Field Mapping from Config
        # AI GENERATED CODE START
        config_mapping = self._field_mapping(source_id)
        # AI GENERATED CODE END

        # Custom Fields Extraction
        custom_fields = task.get('custom_fields', [])
        
        # Helper to find value by field ID or Name
        def get_cf_value(field_identifier):
            # AI GENERATED CODE START
            return self._cf_value(custom_fields, field_identifier)
            # AI GENERATED CODE END

        # 1. AI Usage
        ai_field_id = config_mapping.get('ai_usage_id')
        ai_usage_percent = None
        if ai_field_id:
            val = get_cf_value(ai_field_id)
            if val is not None:
                try:
                    ai_usage_percent = float(val)
                except (ValueError, TypeError):
                    pass
        
        cov_id = config_mapping.get('coverage_id')
        coverage_percent = None
        if cov_id:
            try:
                coverage_percent = float(get_cf_value(cov_id))
            except (ValueError, TypeError):
                pass

        ai_exception_val = get_cf_value(config_mapping.get('ai_exception_id'))
        ai_exception = ai_exception_val is True or str(ai_exception_val).strip().lower() in ('y', 'yes', 'true', '1')

        # 2. PR Link
        # AI GENERATED CODE START
        pr_link = self._pr_link_value(custom_fields, config_mapping)
        # AI GENERATED CODE END
        
        # 3. AC Quality
        ac_quality_id = config_mapping.get('ac_quality_id')
        ac_quality_val = get_cf_value(ac_quality_id)
        ac_quality_db = ''
        
        if ac_quality_val:
            ac_quality_lower = str(ac_quality_val).lower()
            if ac_quality_lower == 'final':
                ac_quality_db = 'final'
            elif ac_quality_lower == 'testable':
                ac_quality_db = 'testable'
            elif ac_quality_lower == 'incomplete':
                ac_quality_db = 'incomplete'

        # 3b. Reviewer Signoff
        signoff_id = config_mapping.get('reviewer_dmt_signoff_id')
        reviewer_signoff_val = get_cf_value(signoff_id)
        reviewer_signoff = False
        if reviewer_signoff_val is not None:
            val_str = str(reviewer_signoff_val).strip().lower()
            if reviewer_signoff_val is True or val_str in ['y', 'yes', 'true', '1']:
                reviewer_signoff = True
            
        # 3c. Unit Testing Status
        unit_testing_id = config_mapping.get('unit_testing_status_id')
        unit_testing_val = get_cf_value(unit_testing_id)
        unit_testing_status_db = ''
        if unit_testing_val:
            # Map string to DB choice (e.g. 'Done' -> 'done', 'Exception Approved' -> 'exception_approved')
            raw_val = str(unit_testing_val).strip().lower()
            if raw_val == 'not started': unit_testing_status_db = 'not_started'
            elif raw_val == 'in progress': unit_testing_status_db = 'in_progress'
            elif raw_val == 'done': unit_testing_status_db = 'done'
            elif raw_val == 'exception approved': unit_testing_status_db = 'exception_approved'


        # 3d. PM Name / Tech Lead Name
        pm_name_val = get_cf_value(config_mapping.get('pm_name_id'))
        pm_name, pm_email_raw = self._extract_person_field(pm_name_val)
        pm_email = self.identity_resolver.resolve(pm_email_raw) if pm_email_raw else None

        tech_lead_val = get_cf_value(config_mapping.get('tech_lead_name_id'))
        tech_lead_name, tech_lead_email_raw = self._extract_person_field(tech_lead_val)
        tech_lead_email = self.identity_resolver.resolve(tech_lead_email_raw) if tech_lead_email_raw else None

        # 4. Story Points (Standard ClickUp field 'points')
        story_points = task.get('points')
        
        # 5. Parent ID (Subtasks)
        parent_id = task.get('parent')
        parent_obj = None
        if parent_id:
            try:
                parent_obj = WorkItem.objects.filter(source_config_id=source_id, external_id=parent_id).first()
            except Exception:
                pass

        # 6. Item Type Mapping (Custom Type or Tag)
        item_type = 'task' # default
        
        # Check explicit mapping if configured
        type_field_id = config_mapping.get('item_type_id')
        if type_field_id:
             item_type_val = get_cf_value(type_field_id)
             if item_type_val: item_type = str(item_type_val).lower()

        # Fallback 1: ClickUp custom_item_id (Modern ClickUp ID system)
        custom_item_id = task.get('custom_item_id')
        if item_type == 'task' and custom_item_id:
            cit_map = {
                1: 'epic',       # Milestone
                1001: 'story',   # Goal -> Story
                1002: 'story',   # User Story
                1006: 'bug',     # Bug
                1008: 'epic',    # Epic
                1007: 'epic',    # Initiative
            }
            if custom_item_id in cit_map:
                item_type = cit_map[custom_item_id]

        # Fallback 2: custom_type string (Deprecated but common)
        custom_type = task.get('custom_type')
        if item_type == 'task' and custom_type:
            ct_lower = custom_type.lower() if isinstance(custom_type, str) else ''
            if 'milestone' in ct_lower: item_type = 'epic'
            elif 'feature' in ct_lower: item_type = 'story'
            elif 'bug' in ct_lower: item_type = 'bug'
        
        # Fallback 3: tags for 'story'
        tags = [t['name'].lower() for t in task.get('tags', [])]
        if item_type == 'task' and ('story' in tags or 'feature' in tags):
            item_type = 'story'
        
        # Prepare data for model and compliance check
        work_item_data = {
            'source_config_id': source_id,
            'external_id': external_id,
            'title': task.get('name', 'Untitled'),
            'description': task.get('description', ''),
            'item_type': item_type,
            'status': raw_status,
            'status_category': status_category,
            'priority': priority,
            'story_points': story_points,
            'ai_usage_percent': ai_usage_percent,
            'ai_exception': ai_exception,
            'coverage_percent': coverage_percent,
            'parent': parent_obj,
            'creator_email': self.identity_resolver.resolve(task.get('creator', {}).get('email')),
            'assignee_email': assignee_email,
            'assignee_name': task.get('assignees', [{}])[0].get('username') if task.get('assignees') else None,
            'inferred_assignee': False,
            'created_at': created_at,
            'updated_at': updated_at,
            'resolved_at': resolved_at,
            'started_at': started_at,  # was computed but never saved, so cycle time fell back to created_at
            'raw_source_data': task,
            # AI GENERATED CODE START
            **effort_fields('clickup', task, self.config),
            # AI GENERATED CODE END
            'ac_quality': ac_quality_db,
            'reviewer_dmt_signoff': reviewer_signoff,
            'unit_testing_status': unit_testing_status_db,
            'pm_name': pm_name,
            'pm_email': pm_email,
            'tech_lead_name': tech_lead_name,
            'tech_lead_email': tech_lead_email,
        }

        # Clear assignee if none in ClickUp
        if not task.get('assignees'):
            work_item_data['assignee_email'] = None
            work_item_data['assignee_name'] = None
        
        if pr_link:
             work_item_data['pr_links'] = [pr_link]

        # Sub-tasks are never compliance targets — skip even if parent wasn't resolved yet.
        # _post_sync_linking will also bulk-clear any stale violations after all links resolve.
        if parent_id:
            # AI GENERATED CODE START
            # A parented task may be a story under an epic, which is a root: _recompute_root_compliance owns its
            # result and _post_sync_linking clears real sub-tasks. Wiping the stored result here reset its
            # violation episode every sync (a fresh alert each time, and a "compliant, never violated" row the
            # Compliance screen hides), so only a brand-new row starts clean.
            if WorkItem.objects.filter(source_config_id=source_id, external_id=external_id).exists():
                compliance = {}
            else:
                compliance = {'dmt_compliant': True, 'compliance_failures': [], 'violation_history': [],
                              'had_violations': False, 'violations_cleared_at': None}
            # AI GENERATED CODE END
        else:
            threshold = self.config.get('coverage_threshold', 80.0)
            # Own AI use from the fresh fields (+ PR analysis already stored on the row), sub-tasks from the DB.
            existing = WorkItem.objects.filter(source_config_id=source_id, external_id=external_id) \
                .values('pk', 'code_ai_usage_percent').first() or {}
            own = (ai_exception, ai_usage_percent, existing.get('code_ai_usage_percent'))
            work_item_data['ai_flags'] = self._ai_flags(existing.get('pk'), own=own)
            is_compliant, compliance_failures = ComplianceEngine.check_compliance(work_item_data, coverage_threshold=threshold)
            del work_item_data['ai_flags']
            violation_tracking = self._track_violation_history(source_id, external_id, is_compliant, compliance_failures)
            # AI GENERATED CODE START
            compliance = {'dmt_compliant': is_compliant, 'compliance_failures': compliance_failures, **violation_tracking}

        work_item_data.update(compliance)
        # AI GENERATED CODE END

        work_item, _ = WorkItem.objects.update_or_create(
            source_config_id=source_id,
            external_id=external_id,
            defaults={
                **work_item_data,
                'resolved_assignee': resolved_assignee,
                'sprint': sprint_obj
            }
        )
        work_item.sprints.set({s.id for s in member_sprints + [sprint_obj] if s})
