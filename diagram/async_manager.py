"""
Async task manager for handling diagram generation in separate threads
"""
import asyncio
import threading
import logging
from typing import Callable, Any
from django.conf import settings
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

class AsyncTaskManager:
    """Manages async tasks in background threads for Django sync views"""
    
    def __init__(self):
        self.executor = ThreadPoolExecutor(
            max_workers=getattr(settings, 'ASYNC_GENERATION_THREADS', 3),
            thread_name_prefix='diagram_gen'
        )
        self._active_tasks = {}
    
    def run_async_task(self, task_id: str, async_func: Callable, *args, **kwargs):
        """Run an async function in a background thread with proper event loop"""
        
        def run_in_thread():
            try:
                # Create new event loop for this thread
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                
                logger.info(f"Starting async task {task_id} in thread {threading.current_thread().name}")
                
                # Run the async function
                result = loop.run_until_complete(async_func(*args, **kwargs))
                
                logger.info(f"Completed async task {task_id}")
                return result
                
            except Exception as e:
                logger.error(f"Error in async task {task_id}: {str(e)}", exc_info=True)
                raise
            finally:
                try:
                    # Clean up the event loop
                    loop.close()
                except Exception as e:
                    logger.warning(f"Error closing event loop for task {task_id}: {e}")
                
                # Remove from active tasks
                self._active_tasks.pop(task_id, None)
        
        # Submit to thread pool
        future = self.executor.submit(run_in_thread)
        self._active_tasks[task_id] = future
        
        logger.info(f"Submitted async task {task_id} to executor")
        return future
    
    def get_task_status(self, task_id: str):
        """Get status of a running task"""
        future = self._active_tasks.get(task_id)
        if not future:
            return 'not_found'
        
        if future.done():
            if future.exception():
                return 'error'
            return 'completed'
        return 'running'
    
    def cancel_task(self, task_id: str):
        """Cancel a running task"""
        future = self._active_tasks.get(task_id)
        if future and not future.done():
            future.cancel()
            logger.info(f"Cancelled async task {task_id}")
            return True
        return False
    
    def shutdown(self):
        """Shutdown the executor gracefully"""
        logger.info("Shutting down AsyncTaskManager")
        self.executor.shutdown(wait=True)

# Global instance
async_task_manager = AsyncTaskManager()