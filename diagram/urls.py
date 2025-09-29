from django.urls import path
from . import views
from .health_views import HealthCheckView, ServiceStatusView

urlpatterns = [
    # Health and monitoring endpoints
    path('health/', HealthCheckView.as_view(), name='health-check'),
    path('status/', ServiceStatusView.as_view(), name='service-status'),
    
    # Dashboard - User's diagram posts
    path('', views.DiagramPostListCreateView.as_view(), name='diagram-list-create'),
    path('<uuid:id>/', views.DiagramPostDetailView.as_view(), name='diagram-detail'),
    
    # Edit diagram functionality  
    path('<uuid:diagram_id>/edit/', views.DiagramEditView.as_view(), name='diagram-edit'),
    
    # LangChain integration endpoints
    path('<uuid:diagram_id>/update/', views.DiagramGenerationUpdateView.as_view(), name='diagram-update'),
    path('<uuid:diagram_id>/status/', views.DiagramStatusView.as_view(), name='diagram-status'),
]