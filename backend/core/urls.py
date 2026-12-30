from django.contrib import admin
from django.conf import settings
# Trigger reload
from django.urls import path, include
from rest_framework_simplejwt.views import TokenRefreshView
from data.views import (
    MetricDashboardView, ForecastView, AIInsightFeedbackView,
    DashboardSummaryView, VelocityView, ThroughputView, DefectDensityView,
    ComplianceView, BlockedItemsView, PRHealthView,
    DeveloperListView, DeveloperMetricsView, DeveloperComparisonView,
    ComplianceFlagListView, ComplianceFlagResolveView, ComplianceSummaryView, ComplianceFixedLaterView, SprintListView, AIInsightListView,
    AssigneeDistributionView, AIInsightRefreshView, WorkloadWarningsView
)
from django.conf.urls.static import static
# AI GENERATED CODE START
from data.views import DeveloperEffortView, DeveloperTrendsView
# AI GENERATED CODE END
from data.sprint_comparison_views import SprintComparisonView
from data.company_baseline_views import CompanyBaselineView
from data.leaderboard_views import LeaderboardView
from data.exports import ExportSprintView, ExportDeveloperView, ExportComplianceView
from data.identity_views import UserIdentityMappingViewSet
from tenants.views import TenantViewSet, SystemHealthView, ActivityLogView, SystemSettingsView, ServiceDetailView, ServiceRestartView, CheckTenantView
from users.views import (
    RegisterView, CustomTokenObtainPairView, UserProfileView, LogoutView, 
    UserViewSet, InviteUserView, PasswordResetRequestView,ResetPasswordConfirmView,UploadUserDataView
)
from core.search_views import GlobalSearchAPIView
from rest_framework.routers import DefaultRouter

from configuration.views import ProjectViewSet, SourceConfigurationViewSet
from notifications.views import NotificationViewSet

from users.views import RoleViewSet
from users.views import (
    UserHierarchyAPIView, GetAllRolesDropdown, UserAutocompleteAPIView, GetAllDepartmentsDropdown, UserSprintTaskSummaryAPIView,
    AllocationDeveloperListAPIView, AllocationProjectListAPIView, ResourceAllocationSaveAPIView, ResourceAllocationPublishAPIView, ResourceAllocationOverviewAPIView
)


router = DefaultRouter()

router.register(r'roles', RoleViewSet, basename='roles')
router.register(r'admin/tenants', TenantViewSet, basename='tenants')
router.register(r'admin/users', UserViewSet, basename='users')
router.register(r'admin/projects', ProjectViewSet, basename='projects')
router.register(r'admin/sources', SourceConfigurationViewSet, basename='source_configurations')
router.register(r'notifications', NotificationViewSet, basename='notifications')

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/check-tenant/', CheckTenantView.as_view(), name='check_tenant'),
    path('api/auth/register/', RegisterView.as_view(), name='register'),
    path('api/auth/token/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('api/auth/profile/', UserProfileView.as_view(), name='user_profile'),
    path('api/auth/logout/', LogoutView.as_view(), name='logout'),
    path('api/auth/password-reset-request/', PasswordResetRequestView.as_view(), name='password_reset_request'),
    path('api/auth/password-reset/confirm/', ResetPasswordConfirmView.as_view(), name='password_reset_confirm'),
    path('api/users/upload/', UploadUserDataView.as_view(), name='upload_user_data'),
    
    # Analytics & Dashboard
    path('api/analytics/metrics/', MetricDashboardView.as_view(), name='metrics_dashboard'),
    path('api/dashboard/forecast/', ForecastView.as_view(), name='forecast'),
    path('api/dashboard/summary/', DashboardSummaryView.as_view(), name='dashboard_summary'),
    path('api/dashboard/velocity/', VelocityView.as_view(), name='dashboard_velocity'),
    path('api/dashboard/throughput/', ThroughputView.as_view(), name='dashboard_throughput'),
    path('api/dashboard/defect-density/', DefectDensityView.as_view(), name='dashboard_defect_density'),
    path('api/dashboard/compliance/', ComplianceView.as_view(), name='dashboard_compliance'),
    path('api/dashboard/blocked-items/', BlockedItemsView.as_view(), name='dashboard_blocked_items'),
    path('api/dashboard/pr-health/', PRHealthView.as_view(), name='dashboard_pr_health'),
    path('api/dashboard/assignee-distribution/', AssigneeDistributionView.as_view(), name='assignee_distribution'),
    path('api/dashboard/workload-warnings/', WorkloadWarningsView.as_view(), name='workload_warnings'),
    path('api/dashboard/sprint-comparison/', SprintComparisonView.as_view(), name='sprint_comparison'),
    path('api/admin/company-baseline/', CompanyBaselineView.as_view(), name='company_baseline'),
    path('api/dashboard/leaderboard/', LeaderboardView.as_view(), name='leaderboard'),
    
    # User management
    path('api/users/<int:pk>/invite/', InviteUserView.as_view(), name='user_invite'),
    
    # Developers
    path('api/developers/', DeveloperListView.as_view(), name='developer_list'),
    path('api/developers/<str:id>/metrics/', DeveloperMetricsView.as_view(), name='developer_metrics'),
    # AI GENERATED CODE START
    path('api/developers/<str:id>/trends/', DeveloperTrendsView.as_view(), name='developer_trends'),
    path('api/developers/<str:id>/effort/', DeveloperEffortView.as_view(), name='developer_effort'),
    # AI GENERATED CODE END
    path('api/developers/<str:id>/comparison/', DeveloperComparisonView.as_view(), name='developer_comparison'),
    path('api/me/metrics/', DeveloperMetricsView.as_view(), name='my_metrics'), # Needs filtering logic adjustment in view if used

    # Compliance
    path('api/compliance-flags/', ComplianceFlagListView.as_view(), name='compliance_flags'),
    path('api/compliance-flags/<str:id>/resolve/', ComplianceFlagResolveView.as_view(), name='compliance_resolve'),
    path('api/compliance-summary/', ComplianceSummaryView.as_view(), name='compliance_summary'),
    path('api/compliance-fixed-later/', ComplianceFixedLaterView.as_view(), name='compliance_fixed_later'),
    path('api/sprints/', SprintListView.as_view(), name='sprint_list'),
    
    # AI Insights
    path('api/ai-insights/', AIInsightListView.as_view(), name='ai_insights'),
    path('api/ai-insights/refresh/', AIInsightRefreshView.as_view(), name='ai_insights_refresh'),
    path('api/ai-insights/<int:insight_id>/feedback/', AIInsightFeedbackView.as_view(), name='ai_feedback'),

    # Exports
    path('api/exports/sprint/', ExportSprintView.as_view(), name='export_sprint'),
    path('api/exports/developer/', ExportDeveloperView.as_view(), name='export_developer'),
    path('api/exports/compliance/', ExportComplianceView.as_view(), name='export_compliance'),

    # Admin / System
    path('api/admin/health/', SystemHealthView.as_view(), name='system_health'),
    path('api/admin/health/services/<str:service_name>/', ServiceDetailView.as_view(), name='service_detail'),
    path('api/admin/services/<str:service_name>/restart/', ServiceRestartView.as_view(), name='service_restart'),
    path('api/admin/activity-log/', ActivityLogView.as_view(), name='activity_log'),
    path('api/admin/settings/', SystemSettingsView.as_view(), name='system_settings'),
    # Notification custom actions — must be listed BEFORE router.urls
    # to prevent DRF's /{pk}/ pattern from greedily matching "send" / "send-bulk"
    path('api/notifications/send/', NotificationViewSet.as_view({'post': 'send_notification'}), name='notification_send'),
    path('api/notifications/send-bulk/', NotificationViewSet.as_view({'post': 'send_notification_bulk'}), name='notification_send_bulk'),
    path('api/notifications/quick-update/', NotificationViewSet.as_view({'get': 'quick_update'}), name='notification_quick_update'),
    
    # Identity Mapping explicit routes (to avoid router 404s)
    path('api/admin/identity-mappings/', UserIdentityMappingViewSet.as_view({'get': 'list', 'post': 'create'}), name='identity-list'),
    path('api/admin/identity-mappings/suggestions/', UserIdentityMappingViewSet.as_view({'get': 'suggestions'}), name='identity-suggestions'),
    path('api/admin/identity-mappings/search/', UserIdentityMappingViewSet.as_view({'get': 'search'}), name='identity-search'),
    path('api/admin/identity-mappings/<int:pk>/', UserIdentityMappingViewSet.as_view({'get': 'retrieve', 'patch': 'partial_update', 'delete': 'destroy'}), name='identity-detail'),

    path('api/', include(router.urls)),


    # Newsapp
    path('api/news/', include('newsapp.urls')),

    # Centralize Knowledge Base 
    path('api/kb/', include('knowledge_base.urls')),

    # Homepage
    path('api/homepage/', include('homepage.urls')),

    # Global Search
    path('api/search/', GlobalSearchAPIView.as_view(), name='global_search'),


    # org chart - 
    path(
        'api/org-chart/',
        UserHierarchyAPIView.as_view()
    ),

    # PUT update user
    # DELETE soft delete
    path(
        'api/org-chart/<int:pk>/',
        UserHierarchyAPIView.as_view()
    ),


    # get users autocomplete -
    path('api/org-users/autocomplete/', UserAutocompleteAPIView.as_view()),

    # get all roles data -
    path('api/org-roles/', GetAllRolesDropdown.as_view()),

    # get all departments data -
    path('api/org-departments/', GetAllDepartmentsDropdown.as_view()),

    # get user sprint task summary -
    path('api/user-sprint-task-summary/', UserSprintTaskSummaryAPIView.as_view()),

    # Resource Allocation APIs
    path('api/allocations/developers/', AllocationDeveloperListAPIView.as_view(), name='allocation_developers'),
    path('api/allocations/projects/', AllocationProjectListAPIView.as_view(), name='allocation_projects'),
    path('api/allocations/', ResourceAllocationSaveAPIView.as_view(), name='allocation_save'),
    path('api/allocations/publish/', ResourceAllocationPublishAPIView.as_view(), name='allocation_publish'),
    path('api/allocations/overview/', ResourceAllocationOverviewAPIView.as_view(), name='allocation_overview'),


]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
