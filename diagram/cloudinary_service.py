import os
import cloudinary
import cloudinary.uploader
import cloudinary.api
from dotenv import load_dotenv
from pathlib import Path

load_dotenv()

class CloudinaryService:
    """Service for uploading images to Cloudinary CDN"""
    
    def __init__(self):
        # Configure Cloudinary with environment variables
        cloudinary.config(
            cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
            api_key=os.getenv("CLOUDINARY_API_KEY"),
            api_secret=os.getenv("CLOUDINARY_API_SECRET"),
            secure=True
        )
        
        # Verify configuration
        if not all([
            os.getenv("CLOUDINARY_CLOUD_NAME"),
            os.getenv("CLOUDINARY_API_KEY"),
            os.getenv("CLOUDINARY_API_SECRET")
        ]):
            print("WARNING: Cloudinary credentials not configured. Images will only be stored locally.")
            self.configured = False
        else:
            self.configured = True
            print("SUCCESS: Cloudinary configured successfully")
    
    def upload_diagram_image(self, local_image_path: str, diagram_id: str) -> dict:
        """
        Upload a diagram image to Cloudinary
        
        Args:
            local_image_path: Path to the local PNG file
            diagram_id: Unique identifier for the diagram
            
        Returns:
            dict: Contains 'success', 'cloudinary_url', 'public_id', and optional 'error'
        """
        if not self.configured:
            return {
                'success': False,
                'error': 'Cloudinary not configured',
                'cloudinary_url': None,
                'public_id': None
            }
        
        try:
            # Ensure the file exists
            if not Path(local_image_path).exists():
                return {
                    'success': False,
                    'error': f'Local file not found: {local_image_path}',
                    'cloudinary_url': None,
                    'public_id': None
                }
            
            # Upload to Cloudinary with organized folder structure
            public_id = f"system-diagrams/diagram_{diagram_id}"
            
            upload_result = cloudinary.uploader.upload(
                local_image_path,
                public_id=public_id,
                folder="system-diagrams",
                resource_type="image",
                format="png",
                transformation=[
                    {'quality': "auto:good"},
                    {'fetch_format': "auto"}
                ],
                tags=["system-diagram", "ai-generated"],
                context={
                    "diagram_id": diagram_id,
                    "generated_by": "langchain-diagrams-service"
                }
            )
            
            print(f"SUCCESS: Successfully uploaded diagram {diagram_id} to Cloudinary")
            print(f"📎 Cloudinary URL: {upload_result['secure_url']}")
            
            return {
                'success': True,
                'cloudinary_url': upload_result['secure_url'],
                'public_id': upload_result['public_id'],
                'error': None
            }
            
        except Exception as e:
            print(f"ERROR: Failed to upload diagram {diagram_id} to Cloudinary: {e}")
            return {
                'success': False,
                'error': str(e),
                'cloudinary_url': None,
                'public_id': None
            }
    
    def delete_diagram_image(self, public_id: str) -> dict:
        """
        Delete a diagram image from Cloudinary
        
        Args:
            public_id: Cloudinary public ID of the image
            
        Returns:
            dict: Contains 'success' and optional 'error'
        """
        if not self.configured:
            return {'success': False, 'error': 'Cloudinary not configured'}
        
        try:
            result = cloudinary.uploader.destroy(public_id)
            
            if result.get('result') == 'ok':
                print(f"SUCCESS: Successfully deleted image {public_id} from Cloudinary")
                return {'success': True, 'error': None}
            else:
                return {'success': False, 'error': f'Deletion failed: {result}'}
                
        except Exception as e:
            print(f"ERROR: Failed to delete image {public_id} from Cloudinary: {e}")
            return {'success': False, 'error': str(e)}
    
    def get_image_info(self, public_id: str) -> dict:
        """Get information about an uploaded image"""
        if not self.configured:
            return {'success': False, 'error': 'Cloudinary not configured'}
        
        try:
            result = cloudinary.api.resource(public_id)
            return {
                'success': True,
                'info': {
                    'url': result['secure_url'],
                    'public_id': result['public_id'],
                    'format': result['format'],
                    'width': result['width'],
                    'height': result['height'],
                    'bytes': result['bytes'],
                    'created_at': result['created_at']
                },
                'error': None
            }
        except Exception as e:
            return {'success': False, 'error': str(e), 'info': None}


# Test function
async def test_cloudinary_service():
    """Test the Cloudinary service with a sample upload"""
    service = CloudinaryService()
    
    # You can test with any existing PNG file
    test_image_path = "media/diagrams/diagram_1.png"
    
    if Path(test_image_path).exists():
        result = service.upload_diagram_image(test_image_path, "test-diagram-123")
        print(f"Test upload result: {result}")
        
        if result['success']:
            # Test getting info
            info = service.get_image_info(result['public_id'])
            print(f"Image info: {info}")
    else:
        print(f"Test image not found: {test_image_path}")

if __name__ == "__main__":
    import asyncio
    asyncio.run(test_cloudinary_service())