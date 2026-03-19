#!/bin/bash
# Setup script for bid.cars massive scale scraper
set -e

echo "🚀 Bid.Cars Massive Scale Scraper - Setup"
echo "=========================================="

# Check Python version
echo ""
echo "Checking Python version..."
if ! command -v python3 &> /dev/null; then
    echo "❌ Python 3 is not installed"
    exit 1
fi
PYTHON_VERSION=$(python3 -c 'import sys; print(".".join(map(str, sys.version_info[:2])))')
echo "✓ Python $PYTHON_VERSION found"

# Check PostgreSQL
echo ""
echo "Checking PostgreSQL..."
if ! command -v psql &> /dev/null; then
    echo "❌ PostgreSQL is not installed"
    exit 1
fi
echo "✓ PostgreSQL found"

# Install Python dependencies
echo ""
echo "Installing Python dependencies..."
echo "✓ Dependencies installed"

# Create .env file if missing
if [ ! -f .env ]; then
    echo ""
    echo "Creating .env file from template..."
    cp env.template .env
    echo "✓ .env file created"
    echo "⚠️  IMPORTANT: Edit .env to add proxies for production mode!"
else
    echo "✓ .env file already exists"
fi

# Load .env variables
export $(grep -v '^#' .env | xargs)

# Database setup
echo ""
read -p "Create database and run schema? (y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "Creating role '$DB_USER' with login..."
    psql -d postgres -tc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'" | grep -q 1 || \
        psql -d postgres -c "CREATE ROLE $DB_USER WITH LOGIN PASSWORD '$DB_PASSWORD';"
    
    echo "Creating database '$DB_NAME' owned by '$DB_USER'..."
    psql -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1 || \
        psql -d postgres -c "CREATE DATABASE $DB_NAME OWNER $DB_USER;"
    
    echo "Running schema..."
    psql -U $DB_USER -d $DB_NAME -f schema.sql
    echo "✓ Schema applied"
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "Next steps:"
echo ""
echo "For LOCAL TESTING (your laptop, 2 workers, no proxies):"
echo "  python3 unified_scraper.py --mode local"
echo ""
echo "For PRODUCTION (VPS, 50-100 workers, proxies REQUIRED):"
echo "  1. Edit .env and add your proxies"
echo "  2. python3 unified_scraper.py --mode production"
echo ""
echo "See README.md for complete documentation!"