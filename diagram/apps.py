from django.apps import AppConfig
import logging

logger = logging.getLogger(__name__)

class DiagramConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'diagram'
    
    def ready(self):
        """Called when the app is ready"""
        logger.info("Diagram app is ready")
        
        # Register shutdown handler for async cleanup
        import atexit
        from .async_manager import async_task_manager
        
        def cleanup_async_tasks():
            logger.info("Shutting down async task manager...")
            async_task_manager.shutdown()
        
        atexit.register(cleanup_async_tasks)
