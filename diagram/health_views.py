from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from .error_handling import HealthChecker
import logging

logger = logging.getLogger(__name__)

class HealthCheckView(APIView):
    """Health check endpoint for monitoring system status"""
    permission_classes = []
    
    def get(self, request):
        """Perform comprehensive health check"""
        try:
            health_status = HealthChecker.full_health_check()
            
            # Determine HTTP status code based on health
            if health_status["overall_status"] == "ok":
                http_status = status.HTTP_200_OK
            elif health_status["overall_status"] == "warning":
                http_status = status.HTTP_200_OK  # Still OK, just warnings
            else:
                http_status = status.HTTP_503_SERVICE_UNAVAILABLE
            
            return Response(health_status, status=http_status)
            
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return Response({
                "overall_status": "error",
                "error": str(e),
                "checks": {}
            }, status=status.HTTP_503_SERVICE_UNAVAILABLE)

class ServiceStatusView(APIView):
    """Detailed service status for authenticated users"""
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        """Get detailed service status including user-specific info"""
        try:
            from .models import DiagramPost
            from .security import diagram_rate_limiter
            
            user_id = str(request.user.id)
            
            # Get user statistics
            user_diagrams = DiagramPost.objects.filter(user=request.user)
            total_diagrams = user_diagrams.count()
            completed_diagrams = user_diagrams.filter(status='completed').count()
            error_diagrams = user_diagrams.filter(status='error').count()
            generating_diagrams = user_diagrams.filter(status='generating').count()
            
            # Get rate limit info
            remaining_requests = diagram_rate_limiter.get_remaining_requests(user_id)
            
            # Get system health
            health_status = HealthChecker.full_health_check()
            
            return Response({
                "user_stats": {
                    "total_diagrams": total_diagrams,
                    "completed_diagrams": completed_diagrams,
                    "error_diagrams": error_diagrams,
                    "generating_diagrams": generating_diagrams,
                    "success_rate": round((completed_diagrams / max(total_diagrams, 1)) * 100, 1)
                },
                "rate_limits": {
                    "remaining_requests": remaining_requests,
                    "window_seconds": diagram_rate_limiter.time_window,
                    "max_requests": diagram_rate_limiter.max_requests
                },
                "system_health": health_status
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            logger.error(f"Service status check failed: {e}")
            return Response({
                "error": "Failed to get service status",
                "details": str(e)
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)