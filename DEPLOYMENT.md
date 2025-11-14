# delPHI Deployment Guide

## Quick Start with Docker

### 1. Build and Run

```bash
# Build the image
docker-compose build

# Start services
docker-compose up -d

# Check logs
docker-compose logs -f delphi-api
```

### 2. Access the API

- API: http://localhost:8000
- API Docs: http://localhost:8000/docs
- Health Check: http://localhost:8000/health

### 3. Stop Services

```bash
docker-compose down
```

## Manual Installation

### Prerequisites

- Python 3.11+
- Redis (optional, for caching)

### Setup

```bash
# Clone repository
git clone <repository-url>
cd delPHI

# Run setup script
chmod +x scripts/setup.sh
./scripts/setup.sh

# Or manual setup
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_sm
```

### Configuration

1. Copy example config:
```bash
cp config.yaml.example config.yaml
```

2. Edit `config.yaml` with your API keys:
```yaml
api_keys:
  openai: "sk-your-key"
  twitter_bearer: "your-token"
  mastodon_access_token: "your-token"
```

### Run

```bash
# Start API server
python scripts/run_server.py

# Or with uvicorn directly
uvicorn src.api.main:app --host 0.0.0.0 --port 8000
```

## Production Deployment

### Environment Variables

```bash
export DELPHI_CONFIG=/path/to/config.yaml
export DELPHI_LOG_LEVEL=INFO
export REDIS_URL=redis://localhost:6379/0
```

### Systemd Service

Create `/etc/systemd/system/delphi.service`:

```ini
[Unit]
Description=delPHI Oracle API
After=network.target redis.service

[Service]
Type=simple
User=delphi
WorkingDirectory=/opt/delphi
Environment="PATH=/opt/delphi/venv/bin"
ExecStart=/opt/delphi/venv/bin/python scripts/run_server.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable delphi
sudo systemctl start delphi
sudo systemctl status delphi
```

### Nginx Reverse Proxy

```nginx
server {
    listen 80;
    server_name delphi.example.com;

    location / {
        proxy_pass http://localhost:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

### SSL with Let's Encrypt

```bash
sudo certbot --nginx -d delphi.example.com
```

## Scheduled Tasks

### Cron Jobs

Edit crontab: `crontab -e`

```bash
# Aggregate content every 2 days at 9 AM
0 9 */2 * * cd /opt/delphi && /opt/delphi/venv/bin/python -c "import asyncio; from src.synthesis.aggregator import scheduled_aggregation; asyncio.run(scheduled_aggregation(['account1', 'account2']))"

# Track profiles daily at midnight
0 0 * * * cd /opt/delphi && /opt/delphi/venv/bin/python -c "import asyncio; from src.processing.diff_tracker import scheduled_profile_tracking; asyncio.run(scheduled_profile_tracking(['account1']))"

# Watch RSS feeds every hour
0 * * * * cd /opt/delphi && /opt/delphi/venv/bin/python -c "import asyncio; from src.ingestion.rss_watcher import scheduled_rss_watch; asyncio.run(scheduled_rss_watch())"
```

## Monitoring

### Health Checks

```bash
# API health
curl http://localhost:8000/health

# System stats
curl http://localhost:8000/stats
```

### Logs

```bash
# Docker logs
docker-compose logs -f delphi-api

# File logs
tail -f logs/delphi.log
```

### Metrics

Access Prometheus metrics at: http://localhost:8000/metrics

## Backup

### Database Backup

```bash
# Backup SQLite database
cp data/delphi.db data/delphi.db.backup.$(date +%Y%m%d)

# Automated daily backup
0 2 * * * cp /opt/delphi/data/delphi.db /opt/delphi/backups/delphi.db.$(date +\%Y\%m\%d)
```

### Configuration Backup

```bash
# Backup config
cp config.yaml config.yaml.backup
```

## Scaling

### Horizontal Scaling

Run multiple API instances behind a load balancer:

```yaml
# docker-compose.scale.yml
services:
  delphi-api:
    deploy:
      replicas: 3
```

```bash
docker-compose -f docker-compose.yml -f docker-compose.scale.yml up -d
```

### Database Optimization

For high load, consider:
- PostgreSQL instead of SQLite
- Redis cluster for caching
- Separate read replicas

## Troubleshooting

### API Not Starting

```bash
# Check logs
docker-compose logs delphi-api

# Check port availability
netstat -tulpn | grep 8000

# Verify config
python -c "from src.core.config import config; print(config)"
```

### Database Locked

```bash
# Stop all processes
docker-compose down

# Remove lock
rm data/delphi.db-journal

# Restart
docker-compose up -d
```

### Memory Issues

```bash
# Increase Docker memory limit
docker-compose down
# Edit docker-compose.yml, add:
#   mem_limit: 2g
docker-compose up -d
```

### Redis Connection Failed

```bash
# Check Redis status
docker-compose ps redis

# Restart Redis
docker-compose restart redis
```

## Security

### API Authentication

Add to `config.yaml`:
```yaml
api:
  require_auth: true
  api_keys:
    - "your-secret-key-1"
    - "your-secret-key-2"
```

### Firewall Rules

```bash
# Allow only necessary ports
sudo ufw allow 22/tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

### Rate Limiting

Configure in `config.yaml`:
```yaml
api:
  rate_limit:
    enabled: true
    requests_per_minute: 60
```

## Updates

### Update Application

```bash
# Pull latest code
git pull

# Rebuild Docker image
docker-compose build

# Restart services
docker-compose down
docker-compose up -d
```

### Update Dependencies

```bash
# Update requirements
pip install --upgrade -r requirements.txt

# Or with Docker
docker-compose build --no-cache
```

## Support

For issues:
1. Check logs: `docker-compose logs -f`
2. Review documentation
3. Open GitHub issue
4. Check community discussions

## Performance Tuning

### Database

```yaml
# config.yaml
storage:
  sqlite:
    cache_size: 10000
    journal_mode: WAL
```

### Redis

```yaml
redis:
  max_connections: 50
  socket_timeout: 5
```

### API

```yaml
api:
  workers: 4
  timeout: 30
  max_requests: 1000
```

---

**Deployment Status**: Production Ready ✅
