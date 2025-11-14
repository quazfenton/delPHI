#!/bin/bash
# delPHI Setup Script

echo "Setting up delPHI Oracle..."

# Create directories
mkdir -p data logs media exports graphs

# Create virtual environment if it doesn't exist
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Optional dependencies
read -p "Install optional dependencies (PDF, Parquet, Playwright)? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    pip install PyPDF2 pandas pyarrow playwright
    playwright install chromium
fi

# Initialize database
echo "Initializing database..."
python3 -c "
from src.storage.sqlite_manager import sqlite_manager
from src.processing.media_collector import media_collector
from src.ingestion.rss_watcher import rss_watcher
from src.processing.diff_tracker import diff_tracker
from src.agents.trigger_engine import trigger_engine
print('Database initialized')
"

echo "Setup complete! Run 'python scripts/run_server.py' to start the API server."
