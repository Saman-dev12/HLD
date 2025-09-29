import os
import asyncio
import tempfile
from pathlib import Path
import shutil
from dotenv import load_dotenv
import re
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser

# Handle relative imports for testing
try:
    from .cloudinary_service import CloudinaryService
    from .error_handling import (
        handle_service_errors, CodeGenerationError, CodeExecutionError,
        safe_get_env_var, RetryMixin, logger
    )
    from .security import InputValidator
except ImportError:
    from cloudinary_service import CloudinaryService
    from error_handling import (
        handle_service_errors, CodeGenerationError, CodeExecutionError,
        safe_get_env_var, RetryMixin, logger
    )
    from security import InputValidator

load_dotenv()

class DiagramGenerationService(RetryMixin):
    def __init__(self):
        try:
            self.api_key = safe_get_env_var("GOOGLE_API_KEY", required=False)
            if self.api_key:
                # Use ChatGoogleGenerativeAI for Gemini models
                self.llm = ChatGoogleGenerativeAI(
                    model="gemini-2.5-flash",
                    temperature=0.7,
                    google_api_key=self.api_key
                )
                self.parser = StrOutputParser()
                logger.info("SUCCESS: Gemini API configured successfully")
            else:
                self.llm = None
                logger.warning("WARNING: GOOGLE_API_KEY not set. Using fallback code only.")

            # Ensure output directory exists  
            self.output_dir = Path("media/diagrams")
            self.output_dir.mkdir(parents=True, exist_ok=True)
            
            # Initialize Cloudinary service
            self.cloudinary_service = CloudinaryService()
            
            # Initialize input validator
            self.validator = InputValidator()
            
            logger.info("SUCCESS: DiagramGenerationService initialized successfully")
            
        except Exception as e:
            logger.error(f"Failed to initialize DiagramGenerationService: {e}")
            raise

    @handle_service_errors("diagram generation")
    async def generate_diagram(self, diagram_id: int, user_prompt: str):
        """Main async pipeline: validate input, generate code, execute, upload to Cloudinary, generate description."""
        try:
            # Validate input
            validated_prompt = self.validator.validate_prompt(user_prompt)
            logger.info(f"📝 Generating diagram {diagram_id} for prompt: {validated_prompt[:100]}...")
            
            # Generate Python code with retry
            python_code = await self.retry_async_operation(
                lambda: self._generate_python_code(validated_prompt),
                max_retries=3
            )
            
            # Validate generated code
            validated_code = self.validator.validate_generated_code(python_code)
            
            # Save code to file for debugging/inspection
            code_path = self.output_dir / f"diagram_{diagram_id}.py"
            code_path.write_text(validated_code, encoding="utf-8")
            logger.info(f"💾 Code saved to: {code_path}")

            # Execute code and generate local image
            local_image_path = await self._execute_python_code(validated_code, diagram_id)
            
            # Upload to Cloudinary with retry
            cloudinary_result = await self.retry_async_operation(
                lambda: self._upload_to_cloudinary_async(local_image_path, str(diagram_id)),
                max_retries=2
            )
            
            # Generate description
            description = await self._generate_description(validated_prompt)
            
            # Determine final image URL (Cloudinary if available, local fallback)
            if cloudinary_result['success']:
                final_image_url = cloudinary_result['cloudinary_url']
                cloudinary_public_id = cloudinary_result['public_id']
                logger.info(f"SUCCESS: Image uploaded to Cloudinary: {final_image_url}")
            else:
                final_image_url = self._get_image_url(local_image_path, diagram_id)
                cloudinary_public_id = None
                logger.warning(f"WARNING: Cloudinary upload failed: {cloudinary_result['error']}")
                logger.info(f"📁 Using local image URL: {final_image_url}")

            result = {
                "code_path": str(code_path),
                "local_image_path": str(local_image_path),
                "image_url": final_image_url,
                "cloudinary_public_id": cloudinary_public_id,
                "cloudinary_success": cloudinary_result['success'],
                "description": description,
                "success": True
            }
            
            logger.info(f"SUCCESS: Diagram {diagram_id} generation completed successfully")
            return result

        except Exception as e:
            logger.error(f"ERROR: Error generating diagram {diagram_id}: {e}")
            raise

    async def _upload_to_cloudinary_async(self, local_image_path: str, diagram_id: str) -> dict:
        """Async wrapper for Cloudinary upload"""
        import asyncio
        
        def upload_sync():
            return self.cloudinary_service.upload_diagram_image(local_image_path, diagram_id)
        
        # Run synchronous Cloudinary upload in thread pool
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(None, upload_sync)

    async def _generate_python_code(self, user_prompt: str) -> str:
        """Ask Gemini for Python code using LangChain, or fallback dummy."""
        if self.llm:
            try:
                # Create a prompt template for code generation
                code_prompt = ChatPromptTemplate.from_messages([
                    ("system", """You are an expert Python programmer specializing in creating professional system architecture diagrams using the 'diagrams' library.

Your task is to generate PRODUCTION-READY Python code that creates comprehensive, detailed, and visually clear system design diagrams.

CODE QUALITY STANDARDS:
- Generate ONLY executable Python code - no markdown fences, no explanations, no comments outside the code
- Code must run without errors on first execution
- Use proper Python syntax and indentation
- Import all necessary modules at the top

VISUAL DESIGN PRINCIPLES:
- Create diagrams that tell a complete story of the system architecture
- Use meaningful, descriptive labels for all components
- Organize components logically using Clusters for grouping related services
- Show clear data flow with directional arrows (>>)
- Include all relevant layers: frontend, backend, data, infrastructure, monitoring, security
- Use appropriate node types that match the technology stack

RETURN FORMAT:
- Return ONLY the Python code
- No markdown code blocks (no ```)
- No explanatory text before or after the code
- Code should be ready to execute as-is"""),
                    ("user", """Generate Python code using the 'diagrams' library to create a detailed system design diagram for: {user_prompt}

CRITICAL REQUIREMENTS:
1. DO NOT use the 'filename' parameter in Diagram() - the system handles file naming
2. Use show=False in the Diagram constructor
3. Create a comprehensive diagram with multiple layers and components
4. Use Clusters to group related components (e.g., "Web Layer", "API Layer", "Data Layer", "Cache Layer", "Security")
5. Include relevant infrastructure components (load balancers, API gateways, message queues, databases, caching, CDN, monitoring)
6. Show clear data flow with arrows (>>)
AVAILABLE IMPORTS (USE EXACT NAMES - CASE SENSITIVE):

AWS COMPUTE:
- from diagrams.aws.compute import EC2, Lambda, ECS, EKS, Fargate, AutoScaling, ElasticBeanstalk

AWS NETWORK:
- from diagrams.aws.network import ELB, ALB, NLB, CloudFront, Route53, APIGateway, VPC, NATGateway, InternetGateway

AWS DATABASE:  
- from diagrams.aws.database import RDS, Dynamodb, ElastiCache, Aurora, DocumentDB, Neptune, Redshift

AWS STORAGE:
- from diagrams.aws.storage import S3, EBS, EFS, Backup, FSx, StorageGateway

AWS INTEGRATION:
- from diagrams.aws.integration import SQS, SNS, EventBridge, StepFunctions, MQ, Appsync

AWS SECURITY:
- from diagrams.aws.security import IAM, Cognito, KMS, WAF, Shield, SecretsManager

ONPREM SERVICES:
- from diagrams.onprem.client import Users, User, Client
- from diagrams.onprem.database import PostgreSQL, MySQL, MongoDB, Redis, Cassandra, InfluxDB
- from diagrams.onprem.inmemory import Redis, Memcached, Hazelcast
- from diagrams.onprem.network import Nginx, Apache, HAProxy, Kong, Consul, Internet

PROGRAMMING:
- from diagrams.programming.framework import React, Django, Flask, FastAPI, Spring, Angular, Vue
- from diagrams.programming.language import Python, Java, JavaScript, Go, NodeJS

IMPORTANT NOTES:
- Use EXACT case-sensitive names as shown above
- WAF is in aws.security, NOT aws.network
- APIGateway is in aws.network
- Some services have multiple variations (e.g., both ElastiCache and Elasticache exist)
- When in doubt, use the simpler form (e.g., Redis instead of complex variants)
- Always use show=False in Diagram constructor
- DO NOT include filename parameter in Diagram constructor (this will be handled automatically)

WARNING: Double-check import locations:
- WAF is in diagrams.aws.security, not diagrams.aws.network
- CertificateManager is diagrams.aws.security.CertificateManager (but may be named ACM)
- Use simpler names when possible (RDS instead of RDSInstance)

EXAMPLE STRUCTURE (adapt to the specific requirements):
- User/Client entry points
- Load balancing layer
- API Gateway/Application layer
- Business logic/Microservices (in clusters)
- Data persistence layer (databases, caching)
- External services/integrations
- Monitoring/observability components

Remember: Always use show=False in Diagram constructor! DO NOT add filename parameter!
                     
Important Instructions:
- Use EXACT case-sensitive import names from the diagrams library
- Test your imports mentally before using them
- Prefer simpler, well-known service names over complex ones
- The code must be complete and executable
- Use proper indentation and Python syntax

Generate the complete Python code now:""")
                ])

                # Create the chain
                chain = code_prompt | self.llm | self.parser

                # Invoke the chain asynchronously
                code_text = await chain.ainvoke({"user_prompt": user_prompt})

                # Clean up any potential markdown fences
                code_text = re.sub(r"^```(?:python)?\s*", "", code_text, flags=re.MULTILINE)
                code_text = re.sub(r"```$", "", code_text, flags=re.MULTILINE)
                code_text = code_text.strip()

                # CRITICAL: Remove any filename parameter if Gemini added it
                # Replace 'Diagram(..., filename="...")' with 'Diagram(...)'
                code_text = re.sub(
                    r'(Diagram\([^)]*?),\s*filename\s*=\s*["\'][^"\']*["\']',
                    r'\1',
                    code_text
                )
                
                # Also handle case where filename is the only parameter after the name
                code_text = re.sub(
                    r'(Diagram\(["\'][^"\']*["\'])\s*,\s*filename\s*=\s*["\'][^"\']*["\']',
                    r'\1',
                    code_text
                )

                print("📝 Gemini generated code (first 300 chars):")
                print(code_text[:300])
                return code_text

            except Exception as e:
                print(f"WARNING: Gemini failed: {e}. Using fallback dummy.")
        
        # Fallback dummy code
        return self._get_fallback_code()

    async def _execute_python_code(self, python_code: str, diagram_id: int) -> str:
        """Execute Python code and return the path to the generated diagram file."""
        import matplotlib
        import sys
        matplotlib.use('Agg')  # Use non-interactive backend
        
        # Create a temp dir to run the script safely
        with tempfile.TemporaryDirectory() as temp_dir:
            # Ensure the generated code creates a diagram with proper filename
            modified_code = self._ensure_diagram_output(python_code, temp_dir)
            
            code_file = Path(temp_dir) / "run_diagram.py"
            code_file.write_text(modified_code, encoding="utf-8")

            print(f"EXECUTING: Executing script for diagram {diagram_id} ...")
            print(f"📄 Generated code:\n{modified_code}")
            print("=" * 50)

            # Set environment variables for proper diagram generation
            env = os.environ.copy()
            env['MPLBACKEND'] = 'Agg'
            env['PYTHONPATH'] = str(temp_dir)

            # Execute the Python code
            proc = await asyncio.create_subprocess_exec(
                sys.executable, str(code_file),
                cwd=temp_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env
            )

            stdout, stderr = await proc.communicate()
            
            # Print execution output for debugging
            if stdout:
                print(f"Script stdout: {stdout.decode().strip()}")
            if stderr:
                print(f"Script stderr: {stderr.decode().strip()}")
            
            if proc.returncode != 0:
                err = stderr.decode().strip()
                raise RuntimeError(f"Script execution failed: {err}")

            # Look for any PNG files generated in the temp directory
            png_files = list(Path(temp_dir).glob("*.png"))
            if not png_files:
                raise FileNotFoundError("No PNG files found after running script")

            # Use the first PNG file found
            source_file = png_files[0]
            
            # Move it to permanent location
            dst = self.output_dir / f"diagram_{diagram_id}.png"
            shutil.copy2(source_file, dst)
            return str(dst)

    def _ensure_diagram_output(self, python_code: str, temp_dir: str) -> str:
        """Ensure the Python code will generate a PNG file in the temp directory."""
        lines = python_code.split('\n')
        modified_lines = []
        diagram_created = False
        
        # Convert Windows path to forward slashes for cross-platform compatibility
        temp_dir_safe = temp_dir.replace('\\', '/')
        
        for line in lines:
            # Look for Diagram() constructor and ensure it has proper filename and show=False
            if 'Diagram(' in line and 'with ' in line:
                # Extract the diagram name from the line
                import re
                name_match = re.search(r'Diagram\(\s*["\']([^"\']+)["\']', line)
                if name_match:
                    diagram_name = name_match.group(1)
                    # Replace the line to ensure proper parameters
                    if 'filename=' not in line:
                        if 'show=' in line:
                            # Replace show parameter and add filename - use safe path
                            line = re.sub(r'show=\w+', f'show=False, filename="{temp_dir_safe}/diagram"', line)
                        else:
                            # Add both parameters - use safe path
                            line = line.replace(')', f', show=False, filename="{temp_dir_safe}/diagram")')
                    diagram_created = True
            
            modified_lines.append(line)
        
        # If no diagram was properly set up, wrap the entire code in a basic diagram
        if not diagram_created:
            wrapped_code = f'''
from diagrams import Diagram
import os
os.chdir(r"{temp_dir}")

with Diagram("Generated Diagram", show=False, filename="diagram"):
{chr(10).join("    " + line for line in modified_lines if line.strip())}
'''
            return wrapped_code
        
        return '\n'.join(modified_lines)

    async def _generate_description(self, user_prompt: str) -> str:
        """Ask Gemini for a short description using LangChain, or fallback text."""
        if self.llm:
            try:
                # Create a prompt template for description
                desc_prompt = ChatPromptTemplate.from_messages([
                    ("system", "You are a technical writer who creates concise descriptions of system architectures."),
                    ("user", "Write a 1-2 sentence description of a system design diagram for: {user_prompt}")
                ])

                # Create the chain
                chain = desc_prompt | self.llm | self.parser

                # Invoke the chain asynchronously
                description = await chain.ainvoke({"user_prompt": user_prompt})
                return description.strip()

            except Exception as e:
                print(f"WARNING: Description via Gemini failed: {e}")

        return f"System design diagram for: {user_prompt}"

    def _get_image_url(self, image_path: str, diagram_id: int) -> str:
        """Generate URL for the image."""
        return f"/media/diagrams/diagram_{diagram_id}.png"

    def _get_fallback_code(self) -> str:
        """Return fallback dummy code with correct import names."""
        return '''
from diagrams import Diagram, Cluster, Edge
from diagrams.aws.compute import EC2, Lambda
from diagrams.aws.network import ELB, CloudFront
from diagrams.aws.database import RDS, ElastiCache
from diagrams.aws.storage import S3
from diagrams.aws.integration import SQS
from diagrams.aws.security import Cognito
from diagrams.onprem.client import Users

with Diagram("E-Commerce Platform Architecture", show=False):
    users = Users("Customers")
    
    with Cluster("CDN & Load Balancing"):
        cdn = CloudFront("CloudFront CDN")
        lb = ELB("Load Balancer")
    
    with Cluster("Application Layer"):
        with Cluster("Web Servers"):
            web1 = EC2("Web-1")
            web2 = EC2("Web-2") 
            web3 = EC2("Web-3")
        
        with Cluster("API Services"):
            api1 = Lambda("API-1")
            api2 = Lambda("API-2")
    
    with Cluster("Data Layer"):
        cache = ElastiCache("Redis Cache")
        db_primary = RDS("Primary DB")
        db_replica = RDS("Read Replica")
        storage = S3("Asset Storage")
    
    queue = SQS("Task Queue")
    auth = Cognito("Authentication")
    
    # User flow
    users >> cdn >> lb >> web1
    users >> cdn >> lb >> web2
    
    # API calls
    web1 >> Edge(label="API calls") >> api1
    web2 >> Edge(label="API calls") >> api2
    
    # Authentication
    web1 >> auth
    web2 >> auth
    api1 >> auth
    api2 >> auth
    
    # Data access patterns
    api1 >> cache >> db_primary
    api2 >> cache >> db_primary
    api1 >> db_replica
    api2 >> db_replica
    api1 >> storage
    api2 >> storage
    
    # Async processing
    api1 >> queue >> Lambda("Worker")
    
    # Database replication
    db_primary >> Edge(label="replicate", style="dashed") >> db_replica
'''.strip()


# Async test
async def test_service():
    service = DiagramGenerationService()
    result = await service.generate_diagram(1, "Design a ecomm app with auth, cache, and database")
    print("\n📊 Result dict:", result)

if __name__ == "__main__":
    asyncio.run(test_service())