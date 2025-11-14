# delPHI CLI Guide

## Overview

The delPHI CLI provides an easy-to-use command-line interface with an interactive frontend as the default option.

## Usage

### Default: Interactive Frontend

Simply run without any arguments to launch the interactive menu:

```bash
python cli.py
```

This displays:
```
╔═══════════════════════════════════════╗
║     delPHI Oracle - Frontend          ║
╚═══════════════════════════════════════╝

📋 Main Menu:
  1. Start API Server
  2. Reword Content
  3. Aggregate Content
  4. Track Profile
  5. Search Content
  6. View Stats
  0. Exit
```

### Direct Commands

#### Start API Server
```bash
python cli.py server
python cli.py server --host 0.0.0.0 --port 8000
python cli.py server --reload  # Enable auto-reload for development
```

#### Reword Content
```bash
python cli.py reword "Your content here"
python cli.py reword "AI is transforming society" --style explanatory --platform twitter
```

Styles: `explanatory`, `concise`, `engaging`, `professional`, `casual`, `technical`, `narrative`
Platforms: `twitter`, `mastodon`, `linkedin`, `reddit`, `blog`

#### Aggregate Content
```bash
python cli.py aggregate elonmusk naval paulg
python cli.py aggregate elonmusk naval --days 2
```

#### Track Profile
```bash
python cli.py track username
python cli.py track elonmusk
```

#### Search
```bash
python cli.py search "AI ethics from @elonmusk last week"
python cli.py search "crypto sentiment positive"
```

#### View Statistics
```bash
python cli.py stats
```

## Interactive Menus

### 1. Start API Server
Launches the FastAPI server on http://localhost:8000
- API documentation: http://localhost:8000/docs
- Health check: http://localhost:8000/health

### 2. Reword Content
Interactive prompts:
- Enter content to reword
- Select style (explanatory/concise/engaging)
- Select platform (twitter/mastodon)
- Shows reworded thread parts

### 3. Aggregate Content
Interactive prompts:
- Enter accounts (comma-separated)
- Aggregates content from multiple accounts
- Shows status and threads created

### 4. Track Profile
Interactive prompts:
- Enter username
- Takes profile snapshot
- Shows follower counts
- Displays detected changes

### 5. Search Content
Interactive prompts:
- Enter search query
- Parses natural language query
- Shows query type, keywords, accounts, sentiment

### 6. View Stats
Displays system statistics:
- Media items and storage
- RSS feeds and items
- Active triggers and events

## Examples

### Example 1: Quick Reword
```bash
python cli.py reword "Machine learning is revolutionizing healthcare" --style explanatory
```

### Example 2: Aggregate Multiple Accounts
```bash
python cli.py aggregate elonmusk naval paulg --days 2
```

### Example 3: Track Profile Changes
```bash
python cli.py track elonmusk
```

### Example 4: Natural Language Search
```bash
python cli.py search "positive sentiment about AI from @naval last month"
```

### Example 5: Start Server with Auto-Reload
```bash
python cli.py server --reload
```

## Tips

1. **No arguments = Interactive mode**: Just run `python cli.py` for the menu
2. **Tab completion**: Use shell tab completion for commands
3. **Help**: Run `python cli.py --help` for all commands
4. **Command help**: Run `python cli.py COMMAND --help` for specific command help

## Integration with Other Tools

### Cron Jobs
```bash
# Aggregate daily at 9 AM
0 9 * * * cd /path/to/delPHI && python cli.py aggregate account1 account2
```

### Shell Scripts
```bash
#!/bin/bash
# Automated workflow
python cli.py track elonmusk
python cli.py aggregate elonmusk naval
python cli.py stats
```

### Python Scripts
```python
import subprocess

# Run CLI commands from Python
subprocess.run(["python", "cli.py", "reword", "Your text"])
```

## Troubleshooting

### CLI Not Found
```bash
chmod +x cli.py
python cli.py
```

### Import Errors
```bash
pip install -r requirements.txt
```

### API Server Won't Start
```bash
# Check if port is in use
netstat -tulpn | grep 8000

# Use different port
python cli.py server --port 8001
```

## Advanced Usage

### Custom Configuration
Set environment variables:
```bash
export DELPHI_CONFIG=/path/to/config.yaml
python cli.py server
```

### Background Server
```bash
# Run server in background
nohup python cli.py server > server.log 2>&1 &
```

### Docker
```bash
# Run CLI in Docker
docker-compose run delphi-api python cli.py
```

---

**The CLI makes delPHI easy to use for both interactive and automated workflows!**
