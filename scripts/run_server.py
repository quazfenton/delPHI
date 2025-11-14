#!/usr/bin/env python3
"""
delPHI Server Runner
Starts the FastAPI server with proper configuration
"""

import sys
import os
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import uvicorn
from src.core.config import config
from src.core.logging import logger

def main():
    """Run the delPHI API server"""
    
    host = config.get('api', {}).get('host', '0.0.0.0')
    port = config.get('api', {}).get('port', 8000)
    reload = config.get('api', {}).get('reload', False)
    
    logger.info("Starting delPHI Oracle API", host=host, port=port)
    
    uvicorn.run(
        "src.api.main:app",
        host=host,
        port=port,
        reload=reload,
        log_level="info"
    )

if __name__ == "__main__":
    main()
