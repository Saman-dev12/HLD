from django.contrib import admin
from .models import DiagramPost, DiagramEditHistory

@admin.register(DiagramPost)
class DiagramPostAdmin(admin.ModelAdmin):
    list_display = ['title', 'user', 'status', 'has_image', 'created_at']
    list_filter = ['status', 'created_at', 'user']
    search_fields = ['title', 'description', 'user__username']
    readonly_fields = ['id', 'slug', 'created_at', 'updated_at']
    prepopulated_fields = {'slug': ('title',)}
    
    fieldsets = (
        ('Basic Info', {
            'fields': ('title', 'slug', 'user', 'description')
        }),
        ('Prompts', {
            'fields': ('original_prompt', 'current_prompt')
        }),
        ('Generated Content', {
            'fields': ('generated_code', 'image_url', 'ai_description'),
            'classes': ('collapse',)
        }),
        ('Status', {
            'fields': ('status', 'error_message')
        }),
        ('Timestamps', {
            'fields': ('created_at', 'updated_at'),
            'classes': ('collapse',)
        })
    )
    
    def has_image(self, obj):
        return bool(obj.image_url)
    has_image.boolean = True
    has_image.short_description = 'Has Image'

@admin.register(DiagramEditHistory)
class DiagramEditHistoryAdmin(admin.ModelAdmin):
    list_display = ['diagram_post', 'edit_prompt_preview', 'has_previous_image', 'has_new_image', 'created_at']
    list_filter = ['created_at', 'diagram_post__user']
    search_fields = ['edit_prompt', 'diagram_post__title']
    readonly_fields = ['created_at']
    
    def edit_prompt_preview(self, obj):
        return obj.edit_prompt[:100] + '...' if len(obj.edit_prompt) > 100 else obj.edit_prompt
    edit_prompt_preview.short_description = 'Edit Prompt'
    
    def has_previous_image(self, obj):
        return bool(obj.previous_image_url)
    has_previous_image.boolean = True
    has_previous_image.short_description = 'Previous Image'
    
    def has_new_image(self, obj):
        return bool(obj.new_image_url)
    has_new_image.boolean = True
    has_new_image.short_description = 'New Image'
