#!/bin/bash
set -e

# Colors for output
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "Django Ninja Stack Verification"
echo "=========================================="
echo ""

# Function to check if a container is healthy
check_container() {
    local container_name=$1
    echo -n "Checking $container_name... "
    
    if docker ps --filter "name=$container_name" --filter "status=running" --format "{{.Names}}" | grep -q "$container_name"; then
        local health=$(docker inspect --format='{{.State.Health.Status}}' "$container_name" 2>/dev/null || echo "none")
        if [ "$health" = "healthy" ] || [ "$health" = "none" ]; then
            echo -e "${GREEN}✓ Running${NC}"
            return 0
        else
            echo -e "${RED}✗ Unhealthy (status: $health)${NC}"
            return 1
        fi
    else
        echo -e "${RED}✗ Not running${NC}"
        return 1
    fi
}

# Function to check HTTP endpoint
check_http() {
    local url=$1
    local description=$2
    local expected_codes=${3:-200}
    
    echo -n "Checking $description ($url)... "
    
    response=$(curl -s -o /dev/null -w "%{http_code}" "$url" 2>/dev/null || echo "000")
    
    if echo "$expected_codes" | grep -q "$response"; then
        echo -e "${GREEN}✓ $response${NC}"
        return 0
    else
        echo -e "${RED}✗ Got $response, expected $expected_codes${NC}"
        return 1
    fi
}

# Function to check migrations
check_migrations() {
    echo -n "Checking migrations... "
    
    container_name=$(docker ps --filter "name=django-ninja-api" --format "{{.Names}}" | head -n1)
    
    if [ -z "$container_name" ]; then
        echo -e "${RED}✗ django-ninja-api container not found${NC}"
        return 1
    fi
    
    unapplied=$(docker exec "$container_name" python manage.py showmigrations 2>/dev/null | grep -c "[ ]" || echo "0")
    
    if [ "$unapplied" -eq "0" ]; then
        echo -e "${GREEN}✓ All migrations applied${NC}"
        return 0
    else
        echo -e "${RED}✗ $unapplied unapplied migrations${NC}"
        docker exec "$container_name" python manage.py showmigrations | grep "[ ]"
        return 1
    fi
}

# Function to check Typesense
check_typesense() {
    echo -n "Checking Typesense health... "
    
    container_name=$(docker ps --filter "name=typesense" --format "{{.Names}}" | head -n1)
    
    if [ -z "$container_name" ]; then
        echo -e "${RED}✗ typesense container not found${NC}"
        return 1
    fi
    
    # Try to reach Typesense health endpoint from inside the container
    health=$(docker exec "$container_name" wget -q -O- http://localhost:8108/health 2>/dev/null || echo "")
    
    if echo "$health" | grep -q "ok"; then
        echo -e "${GREEN}✓ Healthy${NC}"
        return 0
    else
        echo -e "${RED}✗ Not responding${NC}"
        return 1
    fi
}

# Detect API port from environment or use default
API_PORT=${DJANGO_API_PORT:-8005}
WEB_PORT=${DJANGO_WEB_PORT:-9005}

echo "1. Container Health Checks"
echo "-------------------------------------------"
CONTAINERS_OK=true
check_container "django-ninja-db" || CONTAINERS_OK=false
check_container "django-ninja-api" || CONTAINERS_OK=false

# Check gateway container (may be named differently depending on profile)
if docker ps --filter "name=django-ninja-gateway" --format "{{.Names}}" | grep -q "gateway"; then
    check_container "django-ninja-gateway" || CONTAINERS_OK=false
fi

# Check Typesense if in the stack
if docker ps --filter "name=typesense" --format "{{.Names}}" | grep -q "typesense"; then
    check_container "typesense" || CONTAINERS_OK=false
fi

echo ""
echo "2. Database Migrations"
echo "-------------------------------------------"
check_migrations || CONTAINERS_OK=false

echo ""
echo "3. HTTP Endpoint Checks"
echo "-------------------------------------------"
check_http "http://localhost:${API_PORT}/api/health" "API health endpoint" "200" || CONTAINERS_OK=false
check_http "http://localhost:${API_PORT}/admin/" "Django admin" "200 302" || CONTAINERS_OK=false
check_http "http://localhost:${API_PORT}/static/admin/css/base.css" "Static admin asset" "200" || CONTAINERS_OK=false

# Check web gateway if available
if docker ps --filter "name=django-ninja-gateway" --format "{{.Names}}" | grep -q "gateway"; then
    check_http "http://localhost:${WEB_PORT}/" "Site root" "200" || CONTAINERS_OK=false
fi

echo ""
echo "4. Typesense Health"
echo "-------------------------------------------"
if docker ps --filter "name=typesense" --format "{{.Names}}" | grep -q "typesense"; then
    check_typesense || CONTAINERS_OK=false
else
    echo -e "${YELLOW}⊘ Typesense not in current profile${NC}"
fi

echo ""
echo "=========================================="
if [ "$CONTAINERS_OK" = true ]; then
    echo -e "${GREEN}✓ All checks passed${NC}"
    exit 0
else
    echo -e "${RED}✗ Some checks failed${NC}"
    exit 1
fi
