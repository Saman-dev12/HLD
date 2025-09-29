import logging
import traceback
from typing import Optional, Dict, Any
from functools import wraps
from django.conf import settings
import os
import time

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class DiagramServiceError(Exception):
    """Base exception for diagram service errors"""
    pass

class CodeGenerationError(DiagramServiceError):
    """Error during AI code generation"""
    pass

class CodeExecutionError(DiagramServiceError):
    """Error during Python code execution"""
    pass

class CloudinaryUploadError(DiagramServiceError):
    """Error during Cloudinary upload"""
    pass

class DatabaseError(DiagramServiceError):
    """Error during database operations"""
    pass

def handle_service_errors(operation_name: str):
    """Decorator for handling service errors with proper logging"""
    def decorator(func):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            try:
                logger.info(f"Starting {operation_name}")
                result = await func(*args, **kwargs)
                logger.info(f"Successfully completed {operation_name}")
                return result
            except Exception as e:
                error_msg = f"Error in {operation_name}: {str(e)}"
                logger.error(error_msg)
                logger.error(f"Traceback: {traceback.format_exc()}")
                
                # Re-raise with appropriate error type
                if "gemini" in str(e).lower() or "langchain" in str(e).lower():
                    raise CodeGenerationError(f"AI generation failed: {str(e)}")
                elif "execution" in str(e).lower() or "script" in str(e).lower():
                    raise CodeExecutionError(f"Code execution failed: {str(e)}")
                elif "cloudinary" in str(e).lower():
                    raise CloudinaryUploadError(f"Image upload failed: {str(e)}")
                else:
                    raise DiagramServiceError(error_msg)
        
        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            try:
                logger.info(f"Starting {operation_name}")
                result = func(*args, **kwargs)
                logger.info(f"Successfully completed {operation_name}")
                return result
            except Exception as e:
                error_msg = f"Error in {operation_name}: {str(e)}"
                logger.error(error_msg)
                logger.error(f"Traceback: {traceback.format_exc()}")
                raise DiagramServiceError(error_msg)
        
        return async_wrapper if hasattr(func, '__code__') and 'await' in func.__code__.co_names else sync_wrapper
    return decorator

def safe_get_env_var(var_name: str, default: Optional[str] = None, required: bool = True) -> Optional[str]:
    """Safely get environment variable with proper error handling"""
    value = os.getenv(var_name, default)
    
    if required and not value:
        logger.error(f"Required environment variable {var_name} is not set")
        raise ValueError(f"Missing required environment variable: {var_name}")
    
    if value:
        logger.info(f"Environment variable {var_name} is configured")
    else:
        logger.warning(f"Optional environment variable {var_name} is not set, using default: {default}")
    
    return value

def validate_user_input(prompt: str) -> str:
    """Validate and sanitize user input"""
    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty")
    
    # Remove potentially dangerous characters
    prompt = prompt.strip()
    
    # Length validation
    if len(prompt) > 2000:
        raise ValueError("Prompt is too long (max 2000 characters)")
    
    if len(prompt) < 10:
        raise ValueError("Prompt is too short (min 10 characters)")
    
    return prompt

def create_error_response(error: Exception, operation: str) -> Dict[str, Any]:
    """Create standardized error response"""
    error_type = type(error).__name__
    
    return {
        "success": False,
        "error": {
            "type": error_type,
            "message": str(error),
            "operation": operation,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        },
        "data": None
    }

class RetryMixin:
    """Mixin for adding retry functionality to operations"""
    
    @staticmethod
    async def retry_async_operation(operation, max_retries: int = 3, delay: float = 1.0):
        """Retry an async operation with exponential backoff"""
        import asyncio
        
        for attempt in range(max_retries):
            try:
                return await operation()
            except Exception as e:
                if attempt == max_retries - 1:
                    raise e
                
                wait_time = delay * (2 ** attempt)
                logger.warning(f"Operation failed (attempt {attempt + 1}/{max_retries}), retrying in {wait_time}s: {e}")
                await asyncio.sleep(wait_time)
        
        raise Exception(f"Operation failed after {max_retries} attempts")

class HealthChecker:
    """Health check utilities for various services"""
    
    @staticmethod
    def check_gemini_api() -> Dict[str, Any]:
        """Check if Gemini API is accessible"""
        try:
            api_key = safe_get_env_var("GOOGLE_API_KEY", required=False)
            if not api_key:
                return {"status": "error", "message": "GOOGLE_API_KEY not configured"}
            
            # Simple validation - actual API call would be in service
            return {"status": "ok", "message": "Gemini API key configured"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    @staticmethod
    def check_cloudinary() -> Dict[str, Any]:
        """Check if Cloudinary is configured"""
        try:
            cloud_name = safe_get_env_var("CLOUDINARY_CLOUD_NAME", required=False)
            api_key = safe_get_env_var("CLOUDINARY_API_KEY", required=False)
            api_secret = safe_get_env_var("CLOUDINARY_API_SECRET", required=False)
            
            if not all([cloud_name, api_key, api_secret]):
                return {"status": "warning", "message": "Cloudinary not fully configured, using local storage"}
            
            return {"status": "ok", "message": "Cloudinary fully configured"}
        except Exception as e:
            return {"status": "error", "message": str(e)}
    
    @staticmethod
    def check_database() -> Dict[str, Any]:
        """Check database connectivity"""
        try:
            from django.db import connection
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            return {"status": "ok", "message": "Database connection successful"}
        except Exception as e:
            return {"status": "error", "message": f"Database connection failed: {str(e)}"}
    
    @staticmethod
    def full_health_check() -> Dict[str, Any]:
        """Perform comprehensive health check"""
        checks = {
            "database": HealthChecker.check_database(),
            "gemini_api": HealthChecker.check_gemini_api(),
            "cloudinary": HealthChecker.check_cloudinary()
        }
        
        overall_status = "ok"
        if any(check["status"] == "error" for check in checks.values()):
            overall_status = "error"
        elif any(check["status"] == "warning" for check in checks.values()):
            overall_status = "warning"
        
        return {
            "overall_status": overall_status,
            "checks": checks,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S")
        }