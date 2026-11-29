#!/bin/bash
# Azure Deployment Script for Resonance News
# Usage: ./deploy-azure.sh [environment] [resource-group] [location]
# Example: ./deploy-azure.sh dev resonance-rg eastus2

set -euo pipefail

ENVIRONMENT="${1:-dev}"
RESOURCE_GROUP="${2:-resonance-rg}"
LOCATION="${3:-eastus2}"
APP_NAME="resonance"
CONTAINER_REGISTRY="${APP_NAME}cr${ENVIRONMENT}"
SUBSCRIPTION_ID="${AZURE_SUBSCRIPTION_ID:-}"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

log_info() { echo -e "${BLUE}[INFO]${NC} $1"; }
log_success() { echo -e "${GREEN}[SUCCESS]${NC} $1"; }
log_warning() { echo -e "${YELLOW}[WARNING]${NC} $1"; }
log_error() { echo -e "${RED}[ERROR]${NC} $1"; }

# Check prerequisites
check_prerequisites() {
    log_info "Checking prerequisites..."
    
    if ! command -v az &> /dev/null; then
        log_error "Azure CLI not found. Install: https://docs.microsoft.com/cli/azure/install-azure-cli"
        exit 1
    fi
    
    if ! command -v docker &> /dev/null; then
        log_error "Docker not found. Install: https://docs.docker.com/get-docker/"
        exit 1
    fi
    
    # Check if logged in
    if ! az account show &> /dev/null; then
        log_error "Not logged into Azure. Run: az login"
        exit 1
    fi
    
    if [[ -n "$SUBSCRIPTION_ID" ]]; then
        az account set --subscription "$SUBSCRIPTION_ID"
    fi
    
    log_success "Prerequisites check passed"
}

# Create resource group
create_resource_group() {
    log_info "Creating resource group: $RESOURCE_GROUP in $LOCATION"
    az group create --name "$RESOURCE_GROUP" --location "$LOCATION" --output none
    log_success "Resource group ready"
}

# Deploy infrastructure
deploy_infrastructure() {
    log_info "Deploying infrastructure with Bicep..."
    
    az deployment group create \
        --resource-group "$RESOURCE_GROUP" \
        --template-file infra/main.bicep \
        --parameters environment="$ENVIRONMENT" \
        --output none
    
    log_success "Infrastructure deployed"
}

# Get deployment outputs
get_outputs() {
    log_info "Getting deployment outputs..."
    
    BACKEND_URL=$(az deployment group show \
        --resource-group "$RESOURCE_GROUP" \
        --name main \
        --query properties.outputs.backendUrl.value -o tsv)
    
    FRONTEND_URL=$(az deployment group show \
        --resource-group "$RESOURCE_GROUP" \
        --name main \
        --query properties.outputs.frontendUrl.value -o tsv)
    
    REGISTRY_LOGIN_SERVER=$(az deployment group show \
        --resource-group "$RESOURCE_GROUP" \
        --name main \
        --query properties.outputs.containerRegistryLoginServer.value -o tsv)
    
    log_info "Backend URL: $BACKEND_URL"
    log_info "Frontend URL: $FRONTEND_URL"
    log_info "Registry: $REGISTRY_LOGIN_SERVER"
}

# Build and push Docker images
build_and_push_images() {
    log_info "Building and pushing Docker images..."
    
    # Login to ACR
    az acr login --name "$CONTAINER_REGISTRY" --output none
    
    # Build backend
    log_info "Building backend image..."
    docker build -t "$REGISTRY_LOGIN_SERVER/${APP_NAME}-backend:latest" ./backend
    docker push "$REGISTRY_LOGIN_SERVER/${APP_NAME}-backend:latest"
    
    # Build frontend
    log_info "Building frontend image..."
    docker build -t "$REGISTRY_LOGIN_SERVER/${APP_NAME}-frontend:latest" -f Dockerfile.frontend .
    docker push "$REGISTRY_LOGIN_SERVER/${APP_NAME}-frontend:latest"
    
    log_success "Images pushed to registry"
}

# Set secrets in Container Apps
set_secrets() {
    log_info "Setting application secrets..."
    
    # Get Redis connection string
    REDIS_KEY=$(az redis list-keys --name "${APP_NAME}-redis-${ENVIRONMENT}" --resource-group "$RESOURCE_GROUP" --query primaryKey -o tsv)
    REDIS_HOST=$(az redis show --name "${APP_NAME}-redis-${ENVIRONMENT}" --resource-group "$RESOURCE_GROUP" --query hostName -o tsv)
    REDIS_CONNECTION="redis://:${REDIS_KEY}@${REDIS_HOST}:6380/0?ssl=true"
    
    # Set secrets on backend container app
    az containerapp secret set \
        --name "${APP_NAME}-backend-${ENVIRONMENT}" \
        --resource-group "$RESOURCE_GROUP" \
        --secrets \
            redis-connection="$REDIS_CONNECTION" \
            jwt-secret="${APP_NAME}-jwt-${ENVIRONMENT}-$(openssl rand -hex 16)" \
            openrouter-api-key="${OPENROUTER_API_KEY:-}" \
            newsapi-key="${NEWSAPI_KEY:-}" \
            guardian-api-key="${GUARDIAN_API_KEY:-}" \
            mediastack-api-key="${MEDIASTACK_API_KEY:-}" \
            nytimes-api-key="${NYTIMES_API_KEY:-}" \
            sanity-project-id="${SANITY_PROJECT_ID:-}" \
            sanity-api-token="${SANITY_API_TOKEN:-}" \
            supabase-url="${SUPABASE_URL:-}" \
            supabase-anon-key="${SUPABASE_ANON_KEY:-}" \
        --output none
    
    log_success "Secrets configured"
}

# Main deployment flow
main() {
    log_info "Starting Azure deployment for Resonance News"
    log_info "Environment: $ENVIRONMENT"
    log_info "Resource Group: $RESOURCE_GROUP"
    log_info "Location: $LOCATION"
    
    check_prerequisites
    create_resource_group
    deploy_infrastructure
    get_outputs
    build_and_push_images
    set_secrets
    
    log_success "Deployment complete!"
    log_info "Frontend: $FRONTEND_URL"
    log_info "Backend API: $BACKEND_URL"
    log_info "API Health: ${BACKEND_URL}/health"
}

main "$@"