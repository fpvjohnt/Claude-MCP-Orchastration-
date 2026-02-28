import logging
import traceback
import os
import subprocess
import tempfile
from datetime import datetime
from logging.handlers import RotatingFileHandler
from fastmcp import FastMCP

# Configure logging
LOG_DIR = os.path.expanduser("~/mcp-servers/r-mcp/logs")
LOG_FILE = os.path.join(LOG_DIR, "r_mcp.log")
LOG_LEVEL = "INFO"
LOG_MAX_BYTES = 10 * 1024 * 1024  # 10MB
LOG_BACKUP_COUNT = 3

def setup_logging():
    """Configure logging"""
    os.makedirs(LOG_DIR, exist_ok=True)
    
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    
    logging.basicConfig(
        level=getattr(logging, LOG_LEVEL, logging.INFO),
        handlers=[
            file_handler,
            logging.StreamHandler()
        ]
    )

setup_logging()
logger = logging.getLogger(__name__)

# Create MCP server
mcp = FastMCP("r-mcp")

def execute_r_code(code: str, timeout: int = 30) -> dict:
    """Execute R code and return results
    
    Args:
        code: R code string to execute
        timeout: Maximum execution time in seconds
        
    Returns:
        dict with status, output/error, and execution info
    """
    try:
        # Create temporary file for R script
        with tempfile.NamedTemporaryFile(mode='w', suffix='.R', delete=False) as f:
            f.write(code)
            script_path = f.name
        
        logger.info(f"Executing R script at {script_path}")
        
        # Execute R script
        result = subprocess.run(
            ['Rscript', script_path],
            capture_output=True,
            text=True,
            timeout=timeout
        )
        
        # Clean up temporary file
        os.unlink(script_path)
        
        if result.returncode == 0:
            logger.info("R code executed successfully")
            return {
                'status': 'SUCCESS',
                'output': result.stdout,
                'stderr': result.stderr if result.stderr else None,
                'execution_time': 'N/A'
            }
        else:
            logger.error(f"R code execution failed with return code {result.returncode}")
            return {
                'status': 'ERROR',
                'message': 'R script execution failed',
                'error': result.stderr,
                'stdout': result.stdout,
                'return_code': result.returncode
            }
            
    except subprocess.TimeoutExpired:
        logger.error(f"R code execution timeout after {timeout} seconds")
        os.unlink(script_path)
        return {
            'status': 'ERROR',
            'message': f'Execution timeout after {timeout} seconds',
            'error': 'Script execution exceeded time limit'
        }
    except Exception as e:
        logger.error(f"R code execution error: {str(e)}")
        return {
            'status': 'ERROR',
            'message': 'Unexpected error during execution',
            'error': str(e),
            'traceback': traceback.format_exc()
        }

def check_r_packages() -> dict:
    """Check installed R packages"""
    try:
        result = subprocess.run(
            ['Rscript', '-e', 'installed.packages()[, c("Package", "Version")]'],
            capture_output=True,
            text=True,
            timeout=10
        )
        
        if result.returncode == 0:
            return {
                'status': 'SUCCESS',
                'output': result.stdout
            }
        else:
            return {
                'status': 'ERROR',
                'error': result.stderr
            }
    except Exception as e:
        return {
            'status': 'ERROR',
            'error': str(e)
        }

def install_r_package(package_name: str) -> dict:
    """Install an R package from CRAN"""
    try:
        cmd = f'install.packages("{package_name}", repos="https://cloud.r-project.org")'
        result = subprocess.run(
            ['Rscript', '-e', cmd],
            capture_output=True,
            text=True,
            timeout=120
        )
        
        if result.returncode == 0:
            return {
                'status': 'SUCCESS',
                'message': f'Package {package_name} installed successfully',
                'output': result.stdout
            }
        else:
            return {
                'status': 'ERROR',
                'message': f'Failed to install package {package_name}',
                'error': result.stderr
            }
    except Exception as e:
        return {
            'status': 'ERROR',
            'error': str(e)
        }

@mcp.tool()
def execute_r_code_tool(code: str, timeout: int = 30) -> dict:
    """Execute R code and return results. Supports data analysis, statistical modeling, visualization, and more.
    
    Args:
        code: R code to execute
        timeout: Maximum execution time in seconds (default: 30)
    """
    return execute_r_code(code, timeout)

@mcp.tool()
def list_r_packages() -> dict:
    """List all installed R packages with their versions"""
    return check_r_packages()

@mcp.tool()
def install_r_package_tool(package_name: str) -> dict:
    """Install an R package from CRAN
    
    Args:
        package_name: Name of the R package to install
    """
    return install_r_package(package_name)

@mcp.tool()
def check_r_version() -> dict:
    """Check the installed R version"""
    try:
        result = subprocess.run(
            ['R', '--version'],
            capture_output=True,
            text=True,
            timeout=5
        )
        return {
            'status': 'SUCCESS',
            'version': result.stdout
        }
    except Exception as e:
        return {
            'status': 'ERROR',
            'error': str(e)
        }

def main():
    """Run the MCP server"""
    try:
        logger.info("Starting R MCP server")
        mcp.run()
    except Exception as e:
        logger.error(f"Server failed to start: {str(e)}")
        logger.debug(traceback.format_exc())
        raise

if __name__ == "__main__":
    main()
