from rest_framework import serializers
from .models import DiagramPost, DiagramEditHistory
from django.contrib.auth.models import User

class DiagramPostListSerializer(serializers.ModelSerializer):
    """Serializer for listing diagram posts in dashboard"""
    prompt = serializers.CharField(source='current_prompt', read_only=True)
    edit_history = serializers.SerializerMethodField()
    
    class Meta:
        model = DiagramPost
        fields = ['id', 'title', 'description', 'prompt', 'image_url', 'cloudinary_public_id', 
                 'created_at', 'updated_at', 'user', 'edit_history']
        read_only_fields = ['id', 'created_at', 'updated_at', 'cloudinary_public_id']
    
    def get_edit_history(self, obj):
        return DiagramEditHistorySerializer(obj.edit_history.all()[:5], many=True).data

class DiagramPostDetailSerializer(serializers.ModelSerializer):
    """Detailed serializer for individual diagram post"""
    edit_history = serializers.SerializerMethodField()
    prompt = serializers.CharField(source='current_prompt', read_only=True)
    
    class Meta:
        model = DiagramPost
        fields = ['id', 'title', 'description', 'prompt', 'image_url', 'cloudinary_public_id',
                 'generated_code', 'ai_description', 'status', 'error_message',
                 'created_at', 'updated_at', 'user', 'edit_history']
        read_only_fields = ['id', 'created_at', 'updated_at', 'cloudinary_public_id', 'edit_history']
    
    def get_edit_history(self, obj):
        return DiagramEditHistorySerializer(obj.edit_history.all(), many=True).data
class DiagramPostCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating new diagram posts"""
    prompt = serializers.CharField(source='original_prompt')
    
    class Meta:
        model = DiagramPost
        fields = ['title', 'description', 'prompt']
        
    def create(self, validated_data):
        # Remove user from validated_data if it exists to avoid conflicts
        user = validated_data.pop('user', None) or self.context['request'].user
        
        # Set current_prompt to be the same as original_prompt initially
        validated_data['current_prompt'] = validated_data.get('original_prompt', '')
        
        diagram_post = DiagramPost.objects.create(
            user=user,
            status='generating',  # Start generation immediately
            **validated_data
        )
        return diagram_post

class DiagramPostUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating diagram post metadata (not the diagram itself)"""
    class Meta:
        model = DiagramPost
        fields = ['title', 'description']

class DiagramEditHistorySerializer(serializers.ModelSerializer):
    prompt = serializers.CharField(source='edit_prompt', read_only=True)
    image_url = serializers.URLField(source='new_image_url', read_only=True)
    cloudinary_public_id = serializers.CharField(source='new_cloudinary_id', read_only=True)
    
    class Meta:
        model = DiagramEditHistory
        fields = ['id', 'prompt', 'image_url', 'cloudinary_public_id', 'created_at']
        read_only_fields = ['created_at']

class DiagramEditSerializer(serializers.Serializer):
    """Serializer for editing a diagram with a new prompt"""
    prompt = serializers.CharField(
        min_length=10,
        max_length=2000,
        help_text="Describe what you want to add, remove, or change in the diagram"
    )

class DiagramGenerationUpdateSerializer(serializers.ModelSerializer):
    """Serializer for LangChain to update diagram generation results"""
    class Meta:
        model = DiagramPost
        fields = ['generated_code', 'image_url', 'cloudinary_public_id', 'ai_description', 'status', 'error_message']
