from django.db import models
from django.conf import settings
from django.utils import timezone

class SoftDeleteMixin(models.Model):
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True

    def delete(self, using=None, keep_parents=False):
        self.deleted_at = timezone.now()
        self.save()

    def hard_delete(self):
        super().delete()


class Sprint(SoftDeleteMixin, models.Model):
    external_id = models.CharField(max_length=100)
    source_config_id = models.IntegerField(db_index=True, null=True, blank=True) # ID of SourceConfiguration in public schema
    name = models.CharField(max_length=255)
    start_date = models.DateTimeField(null=True, blank=True)
    end_date = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    
    # multiple sprints can be 'active' simultaneously
    status = models.CharField(max_length=50, default='active', db_index=True)
    
    class Meta:
        db_table = 'data_sprint'
        unique_together = ('source_config_id', 'external_id')

    def __str__(self):
        return self.name

class WorkItem(SoftDeleteMixin, models.Model):
    ITEM_TYPES = [
        ('story', 'Story'),
        ('bug', 'Bug'),
        ('task', 'Task'),
        ('epic', 'Epic'),
    ]
    
    # Source tracking
    external_id = models.CharField(max_length=100) # Original ID from PM tool
    source_config_id = models.IntegerField(db_index=True) # ID of SourceConfiguration in public schema
    source_url = models.URLField(blank=True, null=True)
    
    # Core fields
    sprint = models.ForeignKey(Sprint, on_delete=models.SET_NULL, null=True, blank=True, related_name='work_items')
    # Every sprint the item sits in (ClickUp carry-over keeps a task in several sprint lists); `sprint` is only the latest.
    sprints = models.ManyToManyField(Sprint, blank=True, related_name='member_items')
    parent = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='subtasks')
    item_type = models.CharField(max_length=20, choices=ITEM_TYPES, default='task')
    title = models.TextField()
    description = models.TextField(blank=True, null=True)
    priority = models.CharField(max_length=50, blank=True, null=True)
    story_points = models.FloatField(null=True, blank=True)
    ai_usage_percent = models.FloatField(null=True, blank=True)
    code_ai_usage_percent = models.FloatField(null=True, blank=True)
    ai_exception = models.BooleanField(default=False)  # AI use approved for this item (ClickUp "AI Exception")
    
    # Status tracking
    status = models.CharField(max_length=50)
    status_category = models.CharField(max_length=20, choices=[
        ('todo', 'To Do'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ], default='todo')
    inferred_assignee = models.BooleanField(default=False)
    
    # Timestamps
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True, blank=True) # First In Progress
    resolved_at = models.DateTimeField(null=True, blank=True) # Done At
    
    # Assignment
    creator_email = models.EmailField(blank=True, null=True)
    assignee_email = models.EmailField(blank=True, null=True)
    assignee_name = models.CharField(max_length=255, blank=True, null=True)
    resolved_assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, null=True, blank=True, related_name='work_items')
    
    # DMT Quality Fields (normalized from source)
    ac_quality = models.CharField(max_length=20, blank=True, choices=[
        ('incomplete', 'Incomplete'),
        ('testable', 'Testable'),
        ('final', 'Final'),
    ])
    unit_test_task_present = models.BooleanField(null=True, blank=True)
    unit_testing_status = models.CharField(max_length=30, blank=True, choices=[
        ('not_started', 'Not Started'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
        ('exception_approved', 'Exception Approved'),
    ])
    coverage_percent = models.FloatField(null=True, blank=True)
    pr_links = models.JSONField(default=list, blank=True)  # List of PR URLs
    ci_evidence_links = models.JSONField(default=list, blank=True)
    reviewer_dmt_signoff = models.BooleanField(null=True, blank=True)
    dmt_exception_required = models.BooleanField(default=False)
    dmt_exception_reason = models.TextField(blank=True)
    exception_approver = models.CharField(max_length=255, blank=True)
    
    # Blocked tracking
    is_blocked = models.BooleanField(default=False)
    blocked_reason = models.TextField(blank=True)
    blocked_at = models.DateTimeField(null=True, blank=True)
    blocked_days_total = models.IntegerField(default=0)
    
    # Raw data for auditing/debugging
    raw_source_data = models.JSONField(default=dict, blank=True)
    
    # Compliance calculation (denormalized)
    dmt_compliant = models.BooleanField(null=True, blank=True)
    compliance_failures = models.JSONField(default=list, blank=True) # ['missing_pr_link', 'low_coverage']

    # Multi-assignee attribution: [{"email": "...", "name": "...", "story_points": 5.0, "role": "backend"}]
    assignee_contributions = models.JSONField(default=list, blank=True)

    # Violation tracking
    violation_history = models.JSONField(default=list, blank=True)
    had_violations = models.BooleanField(default=False, db_index=True)
    violations_cleared_at = models.DateTimeField(null=True, blank=True)

    # Responsible parties (pulled from PM tool custom fields)
    pm_name = models.CharField(max_length=255, blank=True, null=True)
    pm_email = models.EmailField(blank=True, null=True)
    tech_lead_name = models.CharField(max_length=255, blank=True, null=True)
    tech_lead_email = models.EmailField(blank=True, null=True)

    # Where DMT fields were sourced from when bubbled up
    dmt_fields_source = models.CharField(
        max_length=20, blank=True,
        choices=[('self', 'Self'), ('subtask', 'Sub-task'), ('sub_subtask', 'Sub-sub-task')]
    )

    # AI GENERATED CODE START
    # Planned effort for individual velocity (data/analytics/velocity.py): the tool's estimate and planned dates, in hours
    # and IST calendar days. Null = the tool sent nothing. dev_approved_at: when the item reached the source's
    # approved status (filled by the velocity work, not yet by the connectors).
    original_estimate_hours = models.FloatField(null=True, blank=True)
    time_spent_hours = models.FloatField(null=True, blank=True)
    planned_start_date = models.DateField(null=True, blank=True)
    planned_end_date = models.DateField(null=True, blank=True)
    dev_approved_at = models.DateTimeField(null=True, blank=True)
    # AI GENERATED CODE END

    created_in_system_at = models.DateTimeField(auto_now_add=True)
    updated_in_system_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'data_workitem'
        unique_together = ('source_config_id', 'external_id')
        indexes = [
            models.Index(fields=['dmt_compliant', 'status_category']),
            models.Index(fields=['source_config_id', 'external_id']),
        ]

    def __str__(self):
        return f"[{self.external_id}] {self.title[:50]}"

class PullRequest(models.Model):
    external_id = models.CharField(max_length=100)
    source_config_id = models.IntegerField(db_index=True)
    work_item = models.ForeignKey(WorkItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='pull_requests')
    
    title = models.CharField(max_length=500)
    author_email = models.EmailField()
    author_name = models.CharField(max_length=255, null=True, blank=True)
    resolved_author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, null=True, blank=True, related_name='pull_requests')
    status = models.CharField(max_length=50) # open, merged, closed
    
    repository_name = models.CharField(max_length=255)
    source_branch = models.CharField(max_length=255)
    target_branch = models.CharField(max_length=255)
    
    # Diff Analytics
    pr_url = models.URLField(null=True, blank=True)
    ai_code_percent = models.FloatField(null=True, blank=True)
    ai_generated_lines = models.IntegerField(null=True, blank=True)
    total_changed_lines = models.IntegerField(null=True, blank=True)
    diff_analyzed_at = models.DateTimeField(null=True, blank=True)
    
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    merged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('source_config_id', 'repository_name', 'external_id')

    def __str__(self):
        return f"PR #{self.external_id}: {self.title}"

class PullRequestStatus(models.Model):
    pull_request = models.ForeignKey(PullRequest, on_delete=models.CASCADE, related_name='statuses')
    name = models.CharField(max_length=255) # e.g., "build", "lint", "test"
    state = models.CharField(max_length=50) # e.g., "success", "failure", "pending"
    target_url = models.URLField(null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.pull_request} - {self.name}: {self.state}"

class PullRequestReviewer(models.Model):
    pull_request = models.ForeignKey(PullRequest, on_delete=models.CASCADE, related_name='reviewers')
    reviewer_email = models.EmailField()
    reviewer_name = models.CharField(max_length=255, blank=True)
    resolved_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, null=True, blank=True, related_name='pull_request_reviews')
    vote = models.IntegerField(null=True, blank=True)  # E.g., ADO: 10=approved, 5=approved with suggestions
    reviewed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.reviewer_email} - {self.pull_request}"

class Commit(models.Model):
    external_id = models.CharField(max_length=100) # SHA
    source_config_id = models.IntegerField(db_index=True)
    repository_name = models.CharField(max_length=255)
    
    author_email = models.EmailField()
    author_name = models.CharField(max_length=255, blank=True)
    resolved_author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.DO_NOTHING, null=True, blank=True, related_name='commits')
    
    message = models.TextField(blank=True)
    additions = models.IntegerField(default=0)
    deletions = models.IntegerField(default=0)
    
    committed_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'data_commit'
        unique_together = ('source_config_id', 'external_id')
        indexes = [
            models.Index(fields=['source_config_id', 'author_email']),
            models.Index(fields=['committed_at']),
        ]

    def __str__(self):
        return f"Commit {self.external_id[:8]} by {self.author_email}"

class AIInsight(models.Model):
    INSIGHT_TYPES = [
        ('general', 'General'),
        ('deep_sprint', 'Deep Sprint Analysis'),
    ]
    
    project = models.ForeignKey('configuration.Project', on_delete=models.CASCADE, null=True, blank=True)
    source_config_id = models.IntegerField(db_index=True, null=True, blank=True)
    insight_type = models.CharField(max_length=20, choices=INSIGHT_TYPES, default='general', db_index=True)
    summary = models.TextField()
    suggestions = models.JSONField()  # List of {title, impact, description}
    forecast = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        target = f"Project {self.project_id}" if self.project_id else "Global"
        return f"AI Insight ({target}) at {self.created_at}"


class TaskLog(models.Model):
    TASK_STATUS = (
        ('pending', 'Pending'),
        ('running', 'Running'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    )
    
    task_name = models.CharField(max_length=255)
    target_id = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=20, choices=TASK_STATUS, default='pending')
    error_message = models.TextField(null=True, blank=True)
    execution_time_ms = models.IntegerField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.task_name} - {self.status} ({self.created_at})"

class DailyMetric(models.Model):
    date = models.DateField(db_index=True)
    total_work_items = models.IntegerField(default=0)
    compliant_work_items = models.IntegerField(default=0)
    compliance_rate = models.FloatField(default=0.0)
    avg_cycle_time_hours = models.FloatField(default=0.0)
    prs_merged_count = models.IntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('date',)
        ordering = ['-date']

    def __str__(self):
        return f"Metrics for {self.date}"

class SprintMetrics(models.Model):
    """
    Pre-calculated sprint metrics for fast dashboard loading.
    Updated by ETL after each sprint close or nightly sync.
    """
    sprint_name = models.CharField(max_length=100)
    sprint_start_date = models.DateField()
    sprint_end_date = models.DateField()
    project = models.ForeignKey('configuration.Project', on_delete=models.CASCADE, null=True, blank=True)
    
    # Velocity
    total_story_points_committed = models.FloatField(default=0)
    total_story_points_completed = models.FloatField(default=0)
    velocity = models.FloatField(default=0)
    
    # Throughput
    items_completed = models.IntegerField(default=0)
    stories_completed = models.IntegerField(default=0)
    bugs_completed = models.IntegerField(default=0)
    
    # Quality
    defects_found_post_release = models.IntegerField(default=0)
    defect_density_per_100_points = models.FloatField(default=0)
    
    # DMT Compliance
    total_items = models.IntegerField(default=0)
    compliant_items = models.IntegerField(default=0)
    compliance_rate_percent = models.FloatField(default=0)
    
    # Timing
    avg_cycle_time_days = models.FloatField(null=True, blank=True)
    avg_lead_time_days = models.FloatField(null=True, blank=True)
    
    # Blocked time
    total_blocked_days = models.IntegerField(default=0)
    avg_blocked_days_per_item = models.FloatField(default=0)
    
    # PR Metrics
    total_prs_merged = models.IntegerField(default=0)
    avg_time_to_first_review_hours = models.FloatField(null=True, blank=True)
    prs_with_reviews_percent = models.FloatField(default=0)
    
    # AI Usage
    ai_usage_percent = models.FloatField(default=0) # Subjective (Custom Field)
    code_ai_usage_percent = models.FloatField(default=0) # Objective (Analyzed PRs)
    
    calculated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'data_sprintmetrics'
        unique_together = ['sprint_name', 'sprint_end_date', 'project']
        indexes = [
            models.Index(fields=['sprint_end_date']),
        ]

    def __str__(self):
        return f"Metrics for {self.sprint_name}"

class DeveloperMetrics(models.Model):
    """
    Individual developer metrics (denormalized).
    """
    developer_source_id = models.CharField(max_length=100)
    developer_email = models.EmailField()
    developer_name = models.CharField(max_length=255)
    
    sprint_name = models.CharField(max_length=100)
    sprint_end_date = models.DateField()
    project = models.ForeignKey('configuration.Project', on_delete=models.CASCADE, null=True, blank=True)
    
    # Work items
    story_points_completed = models.FloatField(default=0)
    items_completed = models.IntegerField(default=0)
    
    # Code activity
    commits_count = models.IntegerField(default=0)
    prs_authored = models.IntegerField(default=0)
    prs_merged = models.IntegerField(default=0)
    
    # Review activity
    prs_reviewed = models.IntegerField(default=0)
    avg_review_time_hours = models.FloatField(null=True, blank=True)
    
    # Quality
    defects_attributed = models.IntegerField(default=0)
    coverage_avg_percent = models.FloatField(null=True, blank=True)
    
    # DMT
    # AI GENERATED CODE START
    dmt_compliance_rate = models.FloatField(null=True, blank=True)  # null = nothing to score in this sprint
    # AI GENERATED CODE END
    ai_usage_percent = models.FloatField(default=0)     # Subjective (Custom)
    code_ai_usage_percent = models.FloatField(default=0) # Objective (PR Analyzed)
    
    calculated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'data_developermetrics'
        unique_together = ['developer_source_id', 'sprint_name', 'sprint_end_date', 'project']
        indexes = [
            models.Index(fields=['developer_source_id', 'sprint_end_date', 'project']),
        ]

    def __str__(self):
        return f"{self.developer_name} - {self.sprint_name}"


class UserIdentityMapping(models.Model):
    """
    Maps various source identities (emails) to a single canonical user identity.
    """
    canonical_email = models.EmailField(db_index=True, unique=True)
    canonical_name = models.CharField(max_length=255)
    # List of identities: [{"system": "clickup", "email": "..."}, {"system": "azure_devops", "email": "..."}]
    source_identities = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'data_useridentitymapping'

    def __str__(self):
        return f"Mapping for {self.canonical_name} ({self.canonical_email})"


