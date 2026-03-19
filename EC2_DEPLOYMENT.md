# 🚀 EC2 Deployment Guide

Complete guide to deploy and run the bid.cars scraper on AWS EC2 for weeks/months without issues.

---

## 📋 Table of Contents

1. [Prerequisites](#prerequisites)
2. [EC2 Instance Setup](#ec2-instance-setup)
3. [Server Configuration](#server-configuration)
4. [Database Setup](#database-setup)
5. [Application Deployment](#application-deployment)
6. [Running as systemd Service](#running-as-systemd-service)
7. [Monitoring & Maintenance](#monitoring--maintenance)
8. [Troubleshooting](#troubleshooting)
9. [Cost Estimates](#cost-estimates)

---

## Prerequisites

### Required Services

- ✅ **AWS Account** with EC2 access
- ✅ **Railway Account** (or any PostgreSQL database)
- ✅ **360proxy Account** with credentials
- ✅ **SSH Key Pair** for EC2 access

### Required Credentials

You'll need:
- Railway database connection string
- 360proxy host, port, username, password
- EC2 SSH key (.pem file)

---

## EC2 Instance Setup

### Step 1: Choose Instance Type

**Recommended: t3.medium (Spot Instance)**

| Instance | vCPU | RAM | Storage | Cost/month | Spot Cost/month |
|----------|------|-----|---------|------------|-----------------|
| t3.small | 2 | 2GB | 20GB | $15 | $5 |
| t3.medium | 2 | 4GB | 20GB | $30 | $10 |
| t3.large | 2 | 8GB | 30GB | $60 | $20 |

**Why t3.medium?**
- 4GB RAM handles 200 concurrent workers
- 2 vCPU sufficient (network-bound, not CPU-bound)
- Spot pricing saves 70% ($10/month vs $30/month)
- Free tier eligible if new AWS account

### Step 2: Launch Instance

1. **Go to EC2 Dashboard**
   - Navigate to AWS Console → EC2 → Launch Instance

2. **Configure Instance**
   ```
   Name: bid-cars-scraper
   OS: Ubuntu Server 22.04 LTS (64-bit x86)
   Instance Type: t3.medium
   Key Pair: Create new or select existing
   Storage: 30 GB gp3
   ```

3. **Security Group (Inbound Rules)**
   ```
   SSH (22): Your IP only
   ```

4. **Request Spot Instance (Optional)**
   - Check "Request Spot Instances" for 70% savings
   - Set max price: $0.05/hour
   - Interruption behavior: Stop (not terminate!)

5. **Launch Instance**

### Step 3: Connect to Instance

```bash
# SSH into your EC2
ssh -i /path/to/your-key.pem ubuntu@your-ec2-public-ip

# Example:
ssh -i ~/aws-keys/scraper-key.pem ubuntu@54.123.45.67
```

**Troubleshooting SSH:**
```bash
# If permission error:
chmod 400 your-key.pem

# If connection timeout:
# Check security group allows your IP on port 22
```

---

## Server Configuration

### Step 1: Update System

```bash
# Update package list
sudo apt update && sudo apt upgrade -y

# Install essential packages
sudo apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    git \
    curl \
    htop \
    tmux \
    postgresql-client
```

### Step 2: Configure Swap (Prevents OOM)

```bash
# Create 4GB swap file
sudo fallocate -l 4G /swapfile
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile

# Make permanent
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab

# Verify
free -h
```

### Step 3: Increase File Limits

```bash
# Edit limits
sudo nano /etc/security/limits.conf

# Add these lines:
* soft nofile 65536
* hard nofile 65536

# Verify after reboot
ulimit -n
```

---

## Database Setup

### Step 1: Connect to Railway

```bash
# Get connection string from Railway dashboard
# Format: postgresql://user:pass@host:port/railway

# Test connection
psql "postgresql://user:pass@host.railway.app:port/railway"
```

### Step 2: Fix VARCHAR Lengths

**IMPORTANT: Run this BEFORE deploying the scraper!**

```sql
-- Connect to Railway database
psql "your-railway-connection-string"

-- Increase VARCHAR lengths to prevent "value too long" errors
ALTER TABLE auctions 
ALTER COLUMN status TYPE VARCHAR(100),
ALTER COLUMN secondary_damage TYPE VARCHAR(100),
ALTER COLUMN actual_cash_value TYPE VARCHAR(100),
ALTER COLUMN repair_cost TYPE VARCHAR(100),
ALTER COLUMN body_style TYPE VARCHAR(100),
ALTER COLUMN transmission TYPE VARCHAR(100),
ALTER COLUMN fuel TYPE VARCHAR(100);

-- Verify
\d auctions
```

### Step 3: Verify Tables Exist

```sql
-- Check tables
\dt

-- Should see:
-- auctions
-- car_photos
-- scraper_checkpoint

-- Check checkpoint table
SELECT * FROM scraper_checkpoint;

-- Check current records
SELECT COUNT(*) FROM auctions;
```

---

## Application Deployment

### Step 1: Clone Repository

```bash
# Clone your repo
cd ~
git clone https://github.com/your-username/bid.cars-scraper.git
cd bid.cars-scraper

# Or upload files manually if not using git
```

### Step 2: Create Virtual Environment

```bash
# Create venv
python3 -m venv venv

# Activate venv
source venv/bin/activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt

# Verify installation
python -c "import curl_cffi; print('✓ curl_cffi installed')"
python -c "import asyncpg; print('✓ asyncpg installed')"
```

### Step 3: Configure Production Environment

```bash
# Create production .env file
cp .env.production.template .env.production

# Edit with your credentials
nano .env.production
```

---

### ⚙️ **IMPORTANT: Performance Tuning for 200 Workers**

**Critical Rule:** `SESSION_POOL_SIZE` must scale with `CONCURRENCY`!

| CONCURRENCY | SESSION_POOL_SIZE | Req/IP | Risk Level | Speed |
|-------------|-------------------|--------|------------|-------|
| **200** | **25-30** | ~7-8 | ✅ Safe | 🚀 Very Fast |
| **100** | **15-20** | ~5-7 | ✅ Safe | 🔥 Fast |
| **50** | **10** | ~5 | ✅ Very Safe | ⚡ Moderate |

**Why this matters:**
- Each session in pool = 1 IP address
- Too few sessions = too many requests per IP = rate limiting! 🚫
- Too many sessions = resource exhaustion (curl error 5) 💥
- **Sweet spot:** 7-10 requests per IP maximum

**Example for 200 workers:**
```env
CONCURRENCY=200
SESSION_POOL_SIZE=25      # 200÷25 = 8 req/IP ✅
POOL_REFRESH_INTERVAL=50  # Fresh IPs every second
DELAY_BETWEEN_REQUESTS=0.15
RANDOM_DELAY_MIN=0.05
RANDOM_DELAY_MAX=0.25
```

---

**Your `.env.production` should look like:**

```env
# Database (Railway)
DATABASE_URL=postgresql://user:pass@host.railway.app:port/railway

# Scraping Settings (200 workers)
CONCURRENCY=200
SESSION_POOL_SIZE=25
POOL_REFRESH_INTERVAL=50

# Range
START_ID=1
END_ID=99999999
CONCURRENCY=200
DELAY_BETWEEN_REQUESTS=0.05
REQUEST_TIMEOUT=15
MAX_RETRIES=2
RETRY_DELAY=5

# Proxy (360proxy)
USE_PROXY=true
PROXY_HOST=aus.360s5.com
PROXY_PORT=3600
PROXY_USER=80986603-zone-custom
PROXY_PASS=X20rVXA9

# Resume & Checkpointing
ENABLE_RESUME=true
CHECKPOINT_INTERVAL=1000

# Smart Skipping (skip dead zones with 410s)
ENABLE_SMART_SKIP=true
CONSECUTIVE_410_THRESHOLD=100
SKIP_AHEAD_AMOUNT=10000

# Circuit Breaker (stop if proxies blocked)
ENABLE_403_CIRCUIT_BREAKER=true
CONSECUTIVE_403_THRESHOLD=1000

# Database Connection Pool
DATABASE_MIN_CONNECTIONS=10
DATABASE_MAX_CONNECTIONS=20
```

### Step 4: Test Run (Optional)

```bash
# Test with tmux first
tmux new -s scraper-test

# Inside tmux, run scraper
source venv/bin/activate
python brute_force_scraper.py --env production

# Watch for 5-10 minutes
# Should see:
# - ✓ Database connected
# - ✓ Proxy rotation enabled
# - 📊 Progress logs every 100 IDs
# - Success rate > 90%

# Detach from tmux: Ctrl+B, then D
# Reattach: tmux attach -t scraper-test
# Kill test: tmux kill-session -t scraper-test
```

---

## Running as systemd Service

### Step 1: Create Service File

```bash
# Create systemd service
sudo nano /etc/systemd/system/scraper.service
```

**Paste this configuration:**

```ini
[Unit]
Description=Bid.Cars Brute Force Scraper
After=network.target
Wants=network-online.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/home/ubuntu/bid.cars-scraper
Environment="PATH=/home/ubuntu/bid.cars-scraper/venv/bin"
ExecStart=/home/ubuntu/bid.cars-scraper/venv/bin/python brute_force_scraper.py --env production

# Restart policy
Restart=always
RestartSec=10
StartLimitInterval=0

# Logging
StandardOutput=append:/home/ubuntu/scraper.log
StandardError=append:/home/ubuntu/scraper.log

# Resource limits (optional)
# LimitNOFILE=65536
# MemoryMax=3G

[Install]
WantedBy=multi-user.target
```

### Step 2: Enable and Start Service

```bash
# Reload systemd daemon
sudo systemctl daemon-reload

# Enable service (start on boot)
sudo systemctl enable scraper

# Start service now
sudo systemctl start scraper

# Check status
sudo systemctl status scraper
```

**Expected output:**
```
● scraper.service - Bid.Cars Brute Force Scraper
     Loaded: loaded (/etc/systemd/system/scraper.service; enabled)
     Active: active (running) since Fri 2026-01-10 15:00:00 UTC; 5min ago
   Main PID: 12345 (python)
```

### Step 3: Basic Service Commands

```bash
# Start service
sudo systemctl start scraper

# Stop service
sudo systemctl stop scraper

# Restart service
sudo systemctl restart scraper

# Check status
sudo systemctl status scraper

# View logs
sudo journalctl -u scraper -f

# View last 100 lines
sudo journalctl -u scraper -n 100
```

---

## Monitoring & Maintenance

### Live Log Monitoring

```bash
# View live logs
tail -f /home/ubuntu/scraper.log

# View last 200 lines
tail -n 200 /home/ubuntu/scraper.log

# Search for errors
grep "ERROR" /home/ubuntu/scraper.log | tail -n 50

# Search for warnings
grep "WARNING" /home/ubuntu/scraper.log | tail -n 50

# Search for success stats
grep "📊" /home/ubuntu/scraper.log | tail -n 20

# Search for 403 circuit breaker warnings
grep "403" /home/ubuntu/scraper.log | tail -n 50

# Search for smart skip events
grep "SMART SKIP" /home/ubuntu/scraper.log
```

### Database Progress Check

```bash
# Connect to Railway
psql "your-railway-connection-string"
```

```sql
-- Total records
SELECT COUNT(*) FROM auctions;

-- Records by auction type
SELECT 
    auction,
    CASE auction 
        WHEN '0' THEN 'IAAI'
        WHEN '1' THEN 'CoPart'
    END as type,
    COUNT(*) as total
FROM auctions 
GROUP BY auction;

-- Check checkpoint progress
SELECT 
    prefix,
    CASE prefix 
        WHEN '0' THEN 'IAAI'
        WHEN '1' THEN 'CoPart'
    END as type,
    last_id,
    TO_CHAR(last_id, '999,999,999') as last_id_formatted,
    ROUND((last_id::numeric / 99999999) * 100, 2) as progress_pct,
    99999999 - last_id as ids_remaining,
    updated_at,
    NOW() - updated_at as time_since_update
FROM scraper_checkpoint
ORDER BY prefix;

-- Recent records (last 10)
SELECT 
    lot_id,
    auction,
    vin,
    year,
    make,
    model,
    created_at
FROM auctions 
ORDER BY created_at DESC 
LIMIT 10;

-- Records added in last hour
SELECT COUNT(*) 
FROM auctions 
WHERE created_at > NOW() - INTERVAL '1 hour';

-- Average records per hour (last 24 hours)
SELECT 
    DATE_TRUNC('hour', created_at) as hour,
    COUNT(*) as records
FROM auctions 
WHERE created_at > NOW() - INTERVAL '24 hours'
GROUP BY hour
ORDER BY hour DESC;
```

### System Resource Monitoring

```bash
# CPU, Memory, Network usage
htop

# Disk usage
df -h

# Disk I/O
iostat -x 5

# Network connections
netstat -ant | grep ESTABLISHED | wc -l

# Check if service is running
ps aux | grep python

# Memory usage by process
ps aux --sort=-%mem | head -n 10
```

### Log Rotation Setup

**Prevent logs from filling disk:**

```bash
# Create logrotate config
sudo nano /etc/logrotate.d/scraper
```

**Paste this:**

```
/home/ubuntu/scraper.log {
    daily
    rotate 7
    compress
    delaycompress
    missingok
    notifempty
    create 644 ubuntu ubuntu
    postrotate
        sudo systemctl reload scraper > /dev/null 2>&1 || true
    endscript
}
```

**Test logrotate:**
```bash
sudo logrotate -f /etc/logrotate.d/scraper
ls -lh /home/ubuntu/scraper.log*
```

### Health Check Script

```bash
# Create health check script
nano ~/check_scraper.sh
```

**Paste this:**

```bash
#!/bin/bash

# Check if scraper service is running
if ! systemctl is-active --quiet scraper; then
    echo "[$(date)] Scraper service is DOWN! Restarting..." >> ~/health_check.log
    sudo systemctl restart scraper
    exit 1
fi

# Check if log file is being updated (active scraping)
LOG_FILE="/home/ubuntu/scraper.log"
if [ -f "$LOG_FILE" ]; then
    # Check if log was modified in last 10 minutes
    if [ $(find "$LOG_FILE" -mmin +10) ]; then
        echo "[$(date)] WARNING: Log not updated in 10+ minutes" >> ~/health_check.log
    fi
fi

echo "[$(date)] Health check passed" >> ~/health_check.log
```

**Make executable and schedule:**

```bash
chmod +x ~/check_scraper.sh

# Add to crontab (run every 5 minutes)
crontab -e

# Add this line:
*/5 * * * * /home/ubuntu/check_scraper.sh
```

---

## Troubleshooting

### Issue 1: Service Won't Start

```bash
# Check service logs
sudo journalctl -u scraper -n 50

# Check if port is available
sudo netstat -tulpn | grep python

# Check file permissions
ls -la /home/ubuntu/bid.cars-scraper/

# Verify Python path
which python3
/home/ubuntu/bid.cars-scraper/venv/bin/python --version
```

### Issue 2: Database Connection Errors

```bash
# Test database connection
psql "your-railway-connection-string"

# Check if Railway database is running
# Go to Railway dashboard

# Verify DATABASE_URL in .env.production
cat /home/ubuntu/bid.cars-scraper/.env.production | grep DATABASE_URL
```

### Issue 3: High Memory Usage

```bash
# Check memory
free -h

# If using too much memory, reduce concurrency
nano /home/ubuntu/bid.cars-scraper/.env.production
# Change: CONCURRENCY=100 (instead of 200)

# Restart service
sudo systemctl restart scraper
```

### Issue 4: 403 Circuit Breaker Triggered

**Logs show:**
```
🚨 CRITICAL: 1000 CONSECUTIVE 403 ERRORS
```

**Fix:**

1. **Check 360proxy account**
   - Are you out of bandwidth?
   - Is account active?

2. **Test proxy manually**
   ```bash
   curl -x aus.360s5.com:3600 \
     -U "80986603-zone-custom-sessid-test123-sessTime-10:X20rVXA9" \
     https://ipinfo.io
   ```

3. **Restart scraper after fixing**
   ```bash
   sudo systemctl restart scraper
   ```

The scraper will resume from the last checkpoint!

### Issue 5: Spot Instance Interrupted

**AWS spot instances can be interrupted. Your scraper is safe!**

1. **Check if interrupted**
   ```bash
   # On a new terminal:
   ssh -i your-key.pem ubuntu@your-ec2-ip
   
   # If connection refused, instance was stopped
   ```

2. **Start instance from AWS console**
   - Go to EC2 Dashboard
   - Select your instance
   - Click "Instance State" → "Start"

3. **Verify scraper auto-started**
   ```bash
   ssh -i your-key.pem ubuntu@your-new-ip
   sudo systemctl status scraper
   
   # Should show: active (running)
   ```

The scraper automatically resumes from the last checkpoint! No data loss!

### Issue 6: Disk Full

```bash
# Check disk usage
df -h

# Find large files
du -sh /home/ubuntu/* | sort -h

# If scraper.log is too large:
sudo truncate -s 0 /home/ubuntu/scraper.log

# Or compress old logs:
gzip /home/ubuntu/scraper.log
```

---

## Cost Estimates

### Monthly Costs

| Service | Type | Cost/month |
|---------|------|------------|
| EC2 t3.medium | Spot | $10 |
| EC2 Storage | 30GB gp3 | $2.40 |
| Railway DB | Starter | $5 |
| 360proxy | Your plan | Variable |
| **Total** | | **~$17-20/month** |

### Cost Optimization Tips

1. **Use Spot Instances** - 70% savings
2. **Stop when not needed** - Pay only when running
3. **Use t3.small** if 200 workers too much - $5/month
4. **Compress logs daily** - Save storage

### Runtime Estimates

**At 2,400 lots/hour (current rate):**
- 56M total lots
- ~23,000 hours needed
- ~970 days (32 months)

**With smart skip (assuming 30% dead zones):**
- ~15M skipped
- ~41M actually scraped
- ~17,000 hours
- ~708 days (24 months)

**These are conservative estimates. Actual time may be faster!**

---

## Quick Command Reference

### Service Management
```bash
sudo systemctl start scraper      # Start
sudo systemctl stop scraper       # Stop
sudo systemctl restart scraper    # Restart
sudo systemctl status scraper     # Check status
```

### Log Viewing
```bash
tail -f /home/ubuntu/scraper.log          # Live logs
grep "ERROR" /home/ubuntu/scraper.log     # Errors
grep "📊" /home/ubuntu/scraper.log | tail # Progress
```

### System Monitoring
```bash
htop                    # CPU/Memory
df -h                   # Disk usage
free -h                 # Memory
```

### Database Check
```bash
psql "your-connection-string"
# Then: SELECT COUNT(*) FROM auctions;
```

---

## Support & Next Steps

### After Deployment

1. ✅ Monitor for first hour
2. ✅ Check database is filling up
3. ✅ Verify success rate > 90%
4. ✅ Confirm checkpoint saving
5. ✅ Let it run!

### Important Reminders

- ⚠️ Don't manually update `scraper_checkpoint` table
- ⚠️ Don't delete records from `auctions` while scraping
- ⚠️ Keep Railway database backed up
- ⚠️ Monitor 360proxy bandwidth usage

### Questions?

Check logs first:
```bash
tail -f /home/ubuntu/scraper.log
```

The scraper is designed to be bulletproof:
- ✅ Auto-resumes from checkpoint
- ✅ Handles proxy errors
- ✅ Skips dead zones automatically
- ✅ Stops if critical issues detected
- ✅ Restarts automatically after crashes

**Just let it run and check progress weekly!** 🚀
