from django.core.management.base import BaseCommand
from diagram.langchain_service import DiagramGenerationService
import asyncio

class Command(BaseCommand):
    help = 'Test the LangChain diagram generation service'

    def add_arguments(self, parser):
        parser.add_argument(
            '--prompt',
            type=str,
            default='Create a simple web application architecture with a database',
            help='The prompt to generate a diagram for'
        )

    def handle(self, *args, **options):
        prompt = options['prompt']
        
        self.stdout.write(f"Testing LangChain service with prompt: {prompt}")
        
        async def test_generation():
            service = DiagramGenerationService()
            try:
                result = await service.generate_diagram("test", prompt)
                self.stdout.write(
                    self.style.SUCCESS(f'SUCCESS: Successfully generated diagram!')
                )
                self.stdout.write(f"Code saved to: {result['code_path']}")
                self.stdout.write(f"Image saved to: {result['image_path']}")
                self.stdout.write(f"Description: {result['description']}")
                return True
            except Exception as e:
                self.stdout.write(
                    self.style.ERROR(f'ERROR: Error: {e}')
                )
                return False
        
        # Run the async function
        success = asyncio.run(test_generation())
        
        if success:
            self.stdout.write(
                self.style.SUCCESS('🎉 LangChain service test completed successfully!')
            )
        else:
            self.stdout.write(
                self.style.ERROR('💥 LangChain service test failed!')
            )