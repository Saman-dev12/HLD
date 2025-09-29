"""
Test async diagram generation system
"""
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from diagram.models import DiagramPost
from diagram.async_manager import async_task_manager
import asyncio
import time

User = get_user_model()

class Command(BaseCommand):
    help = 'Test the async diagram generation system'

    def add_arguments(self, parser):
        parser.add_argument('--user-id', type=int, help='User ID to test with')
        parser.add_argument('--test-prompt', type=str, default='Simple AWS architecture with EC2 and RDS')

    def handle(self, *args, **options):
        user_id = options.get('user_id')
        test_prompt = options.get('test_prompt')
        
        if not user_id:
            try:
                user = User.objects.first()
                if not user:
                    self.stdout.write(self.style.ERROR('No users found. Create a user first.'))
                    return
                user_id = user.id
            except Exception as e:
                self.stdout.write(self.style.ERROR(f'Error getting user: {e}'))
                return
        
        try:
            user = User.objects.get(id=user_id)
        except User.DoesNotExist:
            self.stdout.write(self.style.ERROR(f'User with ID {user_id} not found'))
            return

        self.stdout.write(f'Testing async generation for user: {user.username}')
        self.stdout.write(f'Test prompt: {test_prompt}')
        
        # Create a test diagram post
        try:
            diagram_post = DiagramPost.objects.create(
                user=user,
                title='Async Test Diagram',
                description='Testing async generation system',
                original_prompt=test_prompt,
                status='pending'
            )
            
            self.stdout.write(f'Created test diagram: {diagram_post.id}')
            
            # Test the async task manager
            async def test_task():
                await asyncio.sleep(2)  # Simulate work
                return f"Async test completed for diagram {diagram_post.id}"
            
            task_id = f"test_task_{diagram_post.id}"
            future = async_task_manager.run_async_task(task_id, test_task)
            
            # Wait for completion
            start_time = time.time()
            while not future.done() and (time.time() - start_time) < 10:
                time.sleep(0.5)
                status = async_task_manager.get_task_status(task_id)
                self.stdout.write(f'Task status: {status}')
            
            if future.done():
                if future.exception():
                    self.stdout.write(self.style.ERROR(f'Task failed: {future.exception()}'))
                else:
                    result = future.result()
                    self.stdout.write(self.style.SUCCESS(f'Task completed: {result}'))
            else:
                self.stdout.write(self.style.WARNING('Task timed out'))
                async_task_manager.cancel_task(task_id)
            
            # Clean up test diagram
            diagram_post.delete()
            self.stdout.write('Cleaned up test diagram')
            
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Test failed: {e}'))
            import traceback
            traceback.print_exc()