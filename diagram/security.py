import re
import html
from typing import List, Dict, Any
from django.core.exceptions import ValidationError
from django.utils.text import slugify

class InputValidator:
    """Comprehensive input validation for diagram generation"""
    
    # Dangerous patterns that should be blocked
    DANGEROUS_PATTERNS = [
        r'import\s+os',
        r'import\s+subprocess',
        r'import\s+sys',
        r'exec\s*\(',
        r'eval\s*\(',
        r'__import__',
        r'open\s*\(',
        r'file\s*\(',
        r'input\s*\(',
        r'raw_input\s*\(',
        r'compile\s*\(',
        r'execfile\s*\(',
        r'reload\s*\(',
        r'\.system\s*\(',
        r'\.popen\s*\(',
        r'\.call\s*\(',
        r'\.run\s*\(',
    ]
    
    # Allowed diagram imports
    ALLOWED_IMPORTS = [
        'diagrams',
        'diagrams.aws',
        'diagrams.azure', 
        'diagrams.gcp',
        'diagrams.onprem',
        'diagrams.programming',
        'diagrams.generic',
        'diagrams.k8s',
        'diagrams.oci',
        'diagrams.outscale',
        'diagrams.alibabacloud',
        'diagrams.digitalocean',
        'diagrams.elastic',
        'diagrams.firebase',
        'diagrams.ibm',
        'diagrams.openstack',
        'diagrams.saas'
    ]
    
    @classmethod
    def validate_prompt(cls, prompt: str) -> str:
        """Validate and sanitize user prompt"""
        if not prompt or not isinstance(prompt, str):
            raise ValidationError("Prompt must be a non-empty string")
        
        # Basic sanitization
        prompt = prompt.strip()
        prompt = html.escape(prompt)  # Escape HTML entities
        
        # Length validation
        if len(prompt) < 10:
            raise ValidationError("Prompt must be at least 10 characters long")
        
        if len(prompt) > 2000:
            raise ValidationError("Prompt cannot exceed 2000 characters")
        
        # Check for suspicious content
        cls._check_for_malicious_content(prompt)
        
        return prompt
    
    @classmethod
    def validate_title(cls, title: str) -> str:
        """Validate diagram title"""
        if not title or not isinstance(title, str):
            raise ValidationError("Title must be a non-empty string")
        
        title = title.strip()
        
        if len(title) < 3:
            raise ValidationError("Title must be at least 3 characters long")
        
        if len(title) > 200:
            raise ValidationError("Title cannot exceed 200 characters")
        
        # Remove special characters for safety
        title = re.sub(r'[<>"\']', '', title)
        
        return title
    
    @classmethod
    def validate_description(cls, description: str) -> str:
        """Validate diagram description"""
        if not description:
            return ""
        
        if not isinstance(description, str):
            raise ValidationError("Description must be a string")
        
        description = description.strip()
        
        if len(description) > 1000:
            raise ValidationError("Description cannot exceed 1000 characters")
        
        # Basic HTML escaping
        description = html.escape(description)
        
        return description
    
    @classmethod
    def validate_generated_code(cls, code: str) -> str:
        """Validate AI-generated Python code for security"""
        if not code or not isinstance(code, str):
            raise ValidationError("Generated code is invalid")
        
        # Check for dangerous patterns
        for pattern in cls.DANGEROUS_PATTERNS:
            if re.search(pattern, code, re.IGNORECASE):
                raise ValidationError(f"Generated code contains potentially dangerous pattern: {pattern}")
        
        # Check imports are only from allowed modules
        import_lines = re.findall(r'^from\s+(\S+)\s+import|^import\s+(\S+)', code, re.MULTILINE)
        for line in import_lines:
            module = line[0] or line[1]
            base_module = module.split('.')[0]
            
            if base_module not in cls.ALLOWED_IMPORTS:
                raise ValidationError(f"Generated code contains disallowed import: {module}")
        
        # Ensure it contains proper Diagram usage
        if 'Diagram(' not in code:
            raise ValidationError("Generated code must contain a Diagram declaration")
        
        return code
    
    @classmethod
    def _check_for_malicious_content(cls, text: str):
        """Check for potentially malicious content in user input"""
        # Check for script injection attempts
        script_patterns = [
            r'<script.*?>',
            r'javascript:',
            r'vbscript:',
            r'onload\s*=',
            r'onerror\s*=',
            r'onclick\s*=',
        ]
        
        for pattern in script_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                raise ValidationError("Input contains potentially malicious content")
        
        # Check for SQL injection attempts
        sql_patterns = [
            r'union\s+select',
            r'drop\s+table',
            r'delete\s+from',
            r'insert\s+into',
            r'update\s+.*set',
            r'--\s*$',
            r'/\*.*\*/',
        ]
        
        for pattern in sql_patterns:
            if re.search(pattern, text, re.IGNORECASE):
                raise ValidationError("Input contains potentially malicious SQL patterns")

class SecureSlugGenerator:
    """Generate secure, unique slugs for diagram posts"""
    
    @staticmethod
    def generate_unique_slug(title: str, model_class, max_length: int = 50) -> str:
        """Generate a unique slug from title"""
        base_slug = slugify(title)[:max_length]
        
        if not base_slug:
            base_slug = "diagram"
        
        # Ensure uniqueness
        slug = base_slug
        counter = 1
        
        while model_class.objects.filter(slug=slug).exists():
            suffix = f"-{counter}"
            max_base_length = max_length - len(suffix)
            slug = f"{base_slug[:max_base_length]}{suffix}"
            counter += 1
            
            # Prevent infinite loop
            if counter > 1000:
                import uuid
                slug = f"{base_slug[:40]}-{str(uuid.uuid4())[:8]}"
                break
        
        return slug

class RateLimiter:
    """Simple rate limiting for API endpoints"""
    
    def __init__(self, max_requests: int = 10, time_window: int = 60):
        self.max_requests = max_requests
        self.time_window = time_window
        self.requests = {}
    
    def is_allowed(self, user_id: str) -> bool:
        """Check if user is within rate limits"""
        import time
        
        current_time = time.time()
        
        # Clean old entries
        if user_id in self.requests:
            self.requests[user_id] = [
                req_time for req_time in self.requests[user_id]
                if current_time - req_time < self.time_window
            ]
        else:
            self.requests[user_id] = []
        
        # Check rate limit
        if len(self.requests[user_id]) >= self.max_requests:
            return False
        
        # Add current request
        self.requests[user_id].append(current_time)
        return True
    
    def get_remaining_requests(self, user_id: str) -> int:
        """Get number of remaining requests for user"""
        import time
        
        current_time = time.time()
        
        if user_id not in self.requests:
            return self.max_requests
        
        # Clean old entries
        self.requests[user_id] = [
            req_time for req_time in self.requests[user_id]
            if current_time - req_time < self.time_window
        ]
        
        return max(0, self.max_requests - len(self.requests[user_id]))

# Global rate limiter instance
diagram_rate_limiter = RateLimiter(max_requests=5, time_window=60)  # 5 requests per minute