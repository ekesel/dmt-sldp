# AI GENERATED CODE START
from django.db import connection
from django.db.models import Q
# AI GENERATED CODE END
from rest_framework import viewsets, permissions
from .models import Project, SourceConfiguration
from .serializers import ProjectSerializer, SourceConfigurationSerializer
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
import logging

logger = logging.getLogger(__name__)

class ProjectViewSet(viewsets.ModelViewSet):
    """
    API endpoint that allows projects to be viewed or edited.
    Standard access: Tenants see their own projects. Platform admins see al.
    """
    serializer_class = ProjectSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        tenant = getattr(user, 'tenant', None)
        is_platform_admin = getattr(user, 'is_platform_admin', False)

        # 1. Base filtering by user's own tenant (if not platform admin)
        if is_platform_admin:
            queryset = Project.objects.all()
        elif tenant:
            queryset = Project.objects.filter(tenant=tenant)
        else:
            return Project.objects.none()

        # 2. Optional target tenant filtering (for platform admins switching views)
        target_tenant = self.request.query_params.get('tenant_id') or self.request.query_params.get('tenant')
        if target_tenant:
             # Ensure user has access: either platform admin or it's their own tenant
             if is_platform_admin or (tenant and str(tenant.id) == str(target_tenant)):
                queryset = queryset.filter(tenant_id=target_tenant)
             else:
                return Project.objects.none()
        
        return queryset

    # AI GENERATED CODE START
    @action(detail=False, methods=['get'], url_path='sync-status')
    def sync_status(self, request):
        """
        For the "outdated data" banner: active sources whose data is not from a successful latest sync.
        ?project_id= limits it to one project. last_successful_sync at the top is the oldest one (null = never).
        """
        projects = self.get_queryset().filter(is_active=True)
        if connection.schema_name != 'public':  # a platform admin inside one company sees that company only
            projects = projects.filter(tenant__schema_name=connection.schema_name)
        project_id = request.query_params.get('project_id', '')
        if project_id.isdecimal():
            projects = projects.filter(id=project_id)
        # consecutive_failures: during a retry the status is in_progress but the data is still old.
        failing = SourceConfiguration.objects.filter(
            Q(last_sync_status='failed') | Q(consecutive_failures__gt=0), project__in=projects, is_active=True
        ).select_related('project').order_by('project__name', 'name')
        times = [s.last_sync_at for s in failing]
        return Response({
            'outdated': bool(times),
            'last_successful_sync': min(times) if times and all(times) else None,
            'sources': [{
                'project_id': s.project_id, 'project_name': s.project.name, 'source_id': s.id, 'source_name': s.name,
                'source_type': s.source_type, 'last_successful_sync': s.last_sync_at,
            } for s in failing],
        })
    # AI GENERATED CODE END

    def perform_create(self, serializer):
        
        request_tenant = serializer.validated_data.get('tenant')
        user_tenant = getattr(self.request.user, 'tenant', None)
        is_platform_admin = getattr(self.request.user, 'is_platform_admin', False)

        # Only platform admins can create projects in a different tenant
        if request_tenant and request_tenant != user_tenant and not is_platform_admin:
            raise ValidationError({'tenant': 'You do not have permission to create projects in this tenant.'})
        
        tenant_to_use = request_tenant or user_tenant
        
        if tenant_to_use and tenant_to_use.schema_name == 'public':
            raise ValidationError({'tenant': 'Cannot create projects in the public tenant.'})
            
        if not tenant_to_use:
            raise ValidationError({'tenant': 'A valid tenant is required to create a project.'})
            
        serializer.save(tenant=tenant_to_use)

    @action(detail=True, methods=['post'])
    def trigger_sync(self, request, pk=None):
        project = self.get_object()
        from .tasks import perform_sync_task
        
        active_sources = project.sources.filter(is_active=True)
        task_ids = []
        
        for source in active_sources:
            task = perform_sync_task.delay(source.id)
            task_ids.append(task.id)
            
        return Response({
            'status': 'success',
            'message': f'Sync triggered for {active_sources.count()} sources in project {project.name}',
            'task_ids': task_ids
        })


class SourceConfigurationViewSet(viewsets.ModelViewSet):
    """
    API endpoint for managing source configurations.
    """
    serializer_class = SourceConfigurationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        user = self.request.user
        tenant = getattr(user, 'tenant', None)
        is_platform_admin = getattr(user, 'is_platform_admin', False)

        if is_platform_admin:
            queryset = SourceConfiguration.objects.all()
        elif tenant:
             queryset = SourceConfiguration.objects.filter(project__tenant=tenant)
        else:
            queryset = SourceConfiguration.objects.none()

        # Filter by project_id
        project_id = self.request.query_params.get('project_id')
        if project_id:
            queryset = queryset.filter(project_id=project_id)
        
        # Optional filter by tenant_id for admins
        target_tenant = self.request.query_params.get('tenant_id') or self.request.query_params.get('tenant')
        if target_tenant:
            if is_platform_admin or (tenant and str(tenant.id) == str(target_tenant)):
                queryset = queryset.filter(project__tenant_id=target_tenant)
            else:
                return SourceConfiguration.objects.none()
        
        return queryset

    @action(detail=True, methods=['post'])
    def test_connection(self, request, pk=None):
        source = self.get_object()
        from etl.factory import ConnectorFactory
        
        # Build config dict from source model
        config = source.config_json or {}
        config.update({
            'base_url': source.base_url,
            'api_token': source.api_key,
            'username': source.username,
        })
        
        connector_class = ConnectorFactory._registry.get(source.source_type)
        if not connector_class:
             return Response({'status': 'failed', 'message': f'Invalid source type: {source.source_type}'}, status=400)
             
        connector = connector_class(config)

        try:
            success = connector.test_connection()
            if success:
                return Response({'status': 'success', 'message': 'Connection successful'})
            else:
                return Response({'status': 'failed', 'message': 'Connection rejected by source'}, status=400)
        except Exception as e:
            # Propagate the actual error message from the connector
            error_message = str(e)
            return Response({'status': 'failed', 'message': error_message}, status=400)

    @action(detail=True, methods=['post'])
    def trigger_sync(self, request, pk=None):
        source = self.get_object()
        from .tasks import perform_sync_task
        
        # Trigger Celery task
        task = perform_sync_task.delay(source.id)
        
        return Response({
            'status': 'success', 
            'message': f'Sync triggered for {source.name}',
            'task_id': task.id
        })

    @action(detail=True, methods=['post'])
    def reset_sync(self, request, pk=None):
        source = self.get_object()
        if source.current_task_id:
            try:
                from celery import current_app
                current_app.control.revoke(source.current_task_id, terminate=True, signal='SIGTERM')
            except Exception as e:
                logger.warning(f"Could not revoke task {source.current_task_id}: {e}")
        source.last_sync_status = 'failed'
        source.last_error_message = 'Manually cancelled by admin.'
        source.current_task_id = None
        source.save()
        return Response({'status': 'success', 'message': f'Sync for {source.name} has been reset.'})

    @action(detail=True, methods=['get'])
    def remote_folders(self, request, pk=None):
        source = self.get_object()
        from etl.factory import ConnectorFactory
        
        config = source.config_json or {}
        config.update({
            'base_url': source.base_url,
            'api_token': source.api_key,
            'username': source.username,
        })
        
        connector_class = ConnectorFactory._registry.get(source.source_type)
        if not connector_class:
            return Response({'status': 'failed', 'message': f'Invalid source type: {source.source_type}'}, status=400)
             
        connector = connector_class(config)
        try:
            folders = connector.fetch_folders()
            return Response({'status': 'success', 'folders': folders})
        except Exception as e:
            return Response({'status': 'failed', 'message': str(e)}, status=400)

    @action(detail=True, methods=['post'])
    def trigger_pr_analysis(self, request, pk=None):
        source = self.get_object()
        if source.source_type not in ['github', 'azure_devops_git']:
            return Response({'status': 'failed', 'message': 'PR analysis is only available for Git sources'}, status=400)
            
        from data.tasks import analyze_pr_ai_usage
        
        # Trigger Celery task
        task = analyze_pr_ai_usage.delay(source.id, schema_name=source.project.tenant.schema_name)
        
        return Response({
            'status': 'success', 
            'message': f'PR diff analysis triggered for {source.name}',
            'task_id': task.id
        })

    @action(detail=True, methods=['get'])
    def pr_analysis_status(self, request, pk=None):
        source = self.get_object()
        from data.models import TaskLog
        from django_tenants.utils import schema_context
        
        # Get the latest task log for PR analysis for this source
        with schema_context(source.project.tenant.schema_name):
            log = TaskLog.objects.filter(
                task_name="analyze_pr_ai_usage",
                target_id=str(source.id)
            ).order_by('-created_at').first()
            
            if not log:
                return Response({
                    'status': 'not_started',
                    'message': 'No analysis task found for this source.'
                })
                
            return Response({
                'status': log.status,
                'message': log.error_message or '',
                'error_message': log.error_message or '',
                'created_at': log.created_at,
                'finished_at': getattr(log, 'finished_at', None)
            })
