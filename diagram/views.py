from django.shortcuts import render, get_object_or_404
from rest_framework import generics, status, filters
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from django.core.exceptions import ValidationError
from django.db import transaction
import logging
import asyncio
from asgiref.sync import sync_to_async, async_to_sync
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

from .serializers import (
    DiagramPostListSerializer, DiagramPostDetailSerializer, DiagramPostCreateSerializer,
    DiagramPostUpdateSerializer, DiagramEditSerializer, DiagramGenerationUpdateSerializer
)
from .models import DiagramPost, DiagramEditHistory
from .langchain_service import DiagramGenerationService
from .security import InputValidator, diagram_rate_limiter
from .async_manager import async_task_manager
from .error_handling import (
    DiagramServiceError, CodeGenerationError, CodeExecutionError, 
    CloudinaryUploadError, create_error_response
)
import os
from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger(__name__)

class DiagramPostListCreateView(generics.ListCreateAPIView):
    """
    Dashboard: List user's diagram posts or create a new one
    GET /api/diagrams/ - List user's diagrams
    POST /api/diagrams/ - Create new diagram
    """
    permission_classes = [IsAuthenticated]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['title', 'description', 'original_prompt']
    ordering_fields = ['created_at', 'updated_at', 'title']
    ordering = ['-updated_at']
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.diagram_service = DiagramGenerationService()
    
    def get_serializer_class(self):
        if self.request.method == 'POST':
            return DiagramPostCreateSerializer
        return DiagramPostListSerializer
    
    def get_queryset(self):
        return DiagramPost.objects.filter(user=self.request.user)
    
    def perform_create(self, serializer):
        """Create diagram post with comprehensive error handling and security"""
        try:
            # Rate limiting check
            user_id = str(self.request.user.id)
            if not diagram_rate_limiter.is_allowed(user_id):
                remaining = diagram_rate_limiter.get_remaining_requests(user_id)
                logger.warning(f"Rate limit exceeded for user {user_id}")
                raise ValidationError(
                    f"Rate limit exceeded. You can create {remaining} more diagrams in the next minute."
                )
            
            # Validate input data
            validator = InputValidator()
            title = validator.validate_title(serializer.validated_data.get('title', ''))
            description = validator.validate_description(serializer.validated_data.get('description', ''))
            prompt = validator.validate_prompt(serializer.validated_data.get('original_prompt', ''))
            
            # Create diagram post with validated data
            with transaction.atomic():
                diagram_post = serializer.save(
                    user=self.request.user,
                    title=title,
                    description=description,
                    original_prompt=prompt
                )
                
            logger.info(f"Created diagram post {diagram_post.id} for user {self.request.user.username}")
            
            # Start background async generation using thread + asyncio
            self._start_background_generation(diagram_post)
            
        except ValidationError as e:
            logger.warning(f"Validation error in diagram creation: {e}")
            raise
        except Exception as e:
            logger.error(f"Unexpected error in diagram creation: {e}")
            raise ValidationError("Failed to create diagram post. Please try again.")
    
    def _start_background_generation(self, diagram_post):
        """Start async diagram generation using the async task manager"""
        task_id = f"diagram_gen_{diagram_post.id}"
        
        try:
            # Use the async task manager to handle the generation
            future = async_task_manager.run_async_task(
                task_id, 
                self._async_diagram_generation, 
                diagram_post
            )
            
            logger.info(f"Started background generation task {task_id} for diagram {diagram_post.id}")
            
        except Exception as e:
            logger.error(f"Failed to start background generation for diagram {diagram_post.id}: {e}")
            # Fallback to sync error handling
            try:
                diagram_post.status = 'error'
                diagram_post.error_message = f"Failed to start generation: {str(e)}"
                diagram_post.save()
            except Exception as save_error:
                logger.error(f"Failed to save error status: {save_error}")
    
    async def _async_diagram_generation(self, diagram_post):
        """Run diagram generation asynchronously"""
        try:
            await self._generate_diagram_async(diagram_post)
        except Exception as e:
            logger.error(f"Async generation failed for {diagram_post.id}: {e}")
            await self._handle_generation_error_async(diagram_post, "Async generation failed", str(e))
    
    async def _generate_diagram_async(self, diagram_post):
        """Generate diagram using proper async flow"""
        try:
            # Update status to generating using sync_to_async
            @sync_to_async
            def update_status_generating():
                diagram_post.status = 'generating'
                diagram_post.save()
            
            await update_status_generating()
            logger.info(f"Starting generation for diagram {diagram_post.id}")
            
            # Generate diagram using async service
            result = await self.diagram_service.generate_diagram(
                str(diagram_post.id), 
                diagram_post.original_prompt
            )
            
            # Update diagram post with results using sync_to_async
            @sync_to_async
            def update_diagram_results():
                with transaction.atomic():
                    diagram_post.generated_code = open(result['code_path']).read()
                    diagram_post.image_url = result['image_url']
                    diagram_post.cloudinary_public_id = result.get('cloudinary_public_id')
                    diagram_post.ai_description = result['description']
                    diagram_post.status = 'completed'
                    diagram_post.error_message = None
                    diagram_post.save()
            
            await update_diagram_results()
            
            logger.info(f"SUCCESS: Successfully generated diagram for {diagram_post.id}")
            if result.get('cloudinary_success'):
                logger.info(f"📎 Cloudinary URL: {result['image_url']}")
            else:
                logger.info(f"📁 Local image fallback: {result['image_url']}")
                
        except CodeGenerationError as e:
            await self._handle_generation_error_async(diagram_post, "AI code generation failed", str(e))
        except CodeExecutionError as e:
            await self._handle_generation_error_async(diagram_post, "Code execution failed", str(e))
        except CloudinaryUploadError as e:
            # Cloudinary failure shouldn't fail the whole process
            logger.warning(f"Cloudinary upload failed for {diagram_post.id}: {e}")
            # Continue with local image
        except Exception as e:
            await self._handle_generation_error_async(diagram_post, "Diagram generation failed", str(e))
    
    async def _handle_generation_error_async(self, diagram_post, error_type, error_message):
        """Handle generation errors asynchronously"""
        @sync_to_async
        def update_error_status():
            diagram_post.status = 'error'
            diagram_post.error_message = f"{error_type}: {error_message}"
            diagram_post.save()
        
        await update_error_status()
        logger.error(f"ERROR: {error_type} for diagram {diagram_post.id}: {error_message}")

    def _handle_generation_error(self, diagram_post, error_type: str, error_message: str):
        """Handle generation errors with proper logging and status updates"""
        try:
            with transaction.atomic():
                diagram_post.status = 'error'
                diagram_post.error_message = f"{error_type}: {error_message}"
                diagram_post.save()
            logger.error(f"ERROR: {error_type} for diagram {diagram_post.id}: {error_message}")
        except Exception as e:
            logger.error(f"Failed to update error status for diagram {diagram_post.id}: {e}")

class DiagramPostDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    Get, update or delete a specific diagram post
    GET /api/diagrams/{id}/ - Get diagram details
    PUT /api/diagrams/{id}/ - Update diagram metadata (title, description, etc.)
    DELETE /api/diagrams/{id}/ - Delete diagram
    """
    permission_classes = [IsAuthenticated]
    lookup_field = 'id'
    
    def get_serializer_class(self):
        if self.request.method in ['PUT', 'PATCH']:
            return DiagramPostUpdateSerializer
        return DiagramPostDetailSerializer
    
    def get_queryset(self):
        return DiagramPost.objects.filter(user=self.request.user)

class DiagramEditView(APIView):
    """
    Edit a diagram with a new prompt
    POST /api/diagrams/{id}/edit/
    Body: {"edit_prompt": "Add Redis caching layer to the architecture"}
    """
    permission_classes = [IsAuthenticated]
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.diagram_service = DiagramGenerationService()
    
    def post(self, request, diagram_id):
        try:
            diagram_post = get_object_or_404(DiagramPost, id=diagram_id, user=request.user)
            
            serializer = DiagramEditSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
            
            edit_prompt = serializer.validated_data['prompt']
            
            # Store edit history
            edit_history = DiagramEditHistory.objects.create(
                diagram_post=diagram_post,
                edit_prompt=edit_prompt,
                previous_image_url=diagram_post.image_url,
                previous_cloudinary_id=diagram_post.cloudinary_public_id
            )
            
            # Update the current prompt to include the edit
            new_prompt = f"{diagram_post.current_prompt}\n\nEDIT REQUEST: {edit_prompt}"
            diagram_post.current_prompt = new_prompt
            diagram_post.status = 'generating'
            diagram_post.save()
            
            # Start background async edit generation  
            self._start_background_edit_generation(diagram_post, edit_history, new_prompt)
            
            return Response({
                'status': 'success',
                'message': 'Diagram edit started',
                'diagram_id': str(diagram_post.id),
                'edit_history_id': edit_history.id
            }, status=status.HTTP_200_OK)
            
        except Exception as e:
            return Response({
                'status': 'error',
                'message': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)
    
    def _start_background_edit_generation(self, diagram_post, edit_history, new_prompt):
        """Start async diagram edit generation using the async task manager"""
        task_id = f"diagram_edit_{diagram_post.id}_{edit_history.id}"
        
        try:
            # Use the async task manager to handle the edit generation
            future = async_task_manager.run_async_task(
                task_id,
                self._async_edit_generation,
                diagram_post, edit_history, new_prompt
            )
            
            logger.info(f"Started background edit generation task {task_id} for diagram {diagram_post.id}")
            
        except Exception as e:
            logger.error(f"Failed to start background edit generation for diagram {diagram_post.id}: {e}")
            # Fallback to sync error handling
            try:
                diagram_post.status = 'error'
                diagram_post.error_message = f"Failed to start edit generation: {str(e)}"
                diagram_post.save()
            except Exception as save_error:
                logger.error(f"Failed to save edit error status: {save_error}")
    
    async def _async_edit_generation(self, diagram_post, edit_history, new_prompt):
        """Run diagram edit generation asynchronously"""
        try:
            # Update status to generating using sync_to_async
            @sync_to_async
            def update_status_generating():
                diagram_post.status = 'generating'
                diagram_post.save()
            
            await update_status_generating()
            logger.info(f"Starting edit generation for diagram {diagram_post.id}")
            
            # Generate diagram using async service
            result = await self.diagram_service.generate_diagram(
                str(diagram_post.id), 
                new_prompt
            )
            
            # Update diagram post with results using sync_to_async
            @sync_to_async
            def update_edit_results():
                with transaction.atomic():
                    diagram_post.generated_code = open(result['code_path']).read()
                    diagram_post.image_url = result['image_url']
                    diagram_post.cloudinary_public_id = result.get('cloudinary_public_id')
                    diagram_post.ai_description = result['description']
                    diagram_post.status = 'completed'
                    diagram_post.error_message = None
                    diagram_post.save()
                    
                    # Update edit history
                    edit_history.new_image_url = result['image_url']
                    edit_history.new_cloudinary_id = result.get('cloudinary_public_id')
                    edit_history.save()
            
            await update_edit_results()
            
            logger.info(f"SUCCESS: Successfully edited diagram for {diagram_post.id}")
            if result.get('cloudinary_success'):
                logger.info(f"📎 Cloudinary URL: {result['image_url']}")
            else:
                logger.info(f"📁 Local image fallback: {result['image_url']}")
                
        except Exception as e:
            # Handle errors using sync_to_async
            @sync_to_async  
            def update_error_status():
                diagram_post.status = 'error'
                diagram_post.error_message = f"Edit generation failed: {str(e)}"
                diagram_post.save()
            
            await update_error_status()
            logger.error(f"ERROR: Error editing diagram for {diagram_post.id}: {e}")

class DiagramGenerationUpdateView(APIView):
    """
    Endpoint for LangChain to update diagram generation results
    POST /api/diagrams/{id}/update/
    """
    permission_classes = [IsAuthenticated]

    def post(self, request, diagram_id):
        try:
            diagram_post = get_object_or_404(DiagramPost, id=diagram_id)
            
            # Verify the user owns this diagram
            if diagram_post.user != request.user:
                return Response({'error': 'Not authorized'}, status=status.HTTP_403_FORBIDDEN)
            
            serializer = DiagramGenerationUpdateSerializer(diagram_post, data=request.data, partial=True)
            if serializer.is_valid():
                diagram_post = serializer.save()
                
                # If this was an edit, update the edit history
                edit_history_id = request.data.get('edit_history_id')
                if edit_history_id:
                    try:
                        edit_history = DiagramEditHistory.objects.get(id=edit_history_id)
                        edit_history.new_image_url = diagram_post.image_url
                        edit_history.new_cloudinary_id = diagram_post.cloudinary_public_id
                        edit_history.save()
                    except DiagramEditHistory.DoesNotExist:
                        pass
                
                return Response({
                    'status': 'success',
                    'diagram_id': str(diagram_post.id),
                    'diagram_status': diagram_post.status
                }, status=status.HTTP_200_OK)
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
                
        except Exception as e:
            return Response({
                'status': 'error',
                'message': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)

class DiagramStatusView(APIView):
    """
    Check diagram generation status
    GET /api/diagrams/{id}/status/
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request, diagram_id):
        try:
            diagram_post = get_object_or_404(DiagramPost, id=diagram_id, user=request.user)
            
            return Response({
                'diagram_id': str(diagram_post.id),
                'status': diagram_post.status,
                'has_image': bool(diagram_post.image_url),
                'has_code': bool(diagram_post.generated_code),
                'image_url': diagram_post.image_url,
                'ai_description': diagram_post.ai_description,
                'error_message': diagram_post.error_message,
                'updated_at': diagram_post.updated_at
            })
        except Exception as e:
            return Response({
                'status': 'error',
                'message': str(e)
            }, status=status.HTTP_400_BAD_REQUEST)

 