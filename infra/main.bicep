@description('Location for all resources')
param location string = resourceGroup().location

@description('Environment name (dev, staging, prod)')
param environment string = 'dev'

@description('Application name prefix')
param appName string = 'resonance'

@description('Container registry SKU')
param containerRegistrySku string = 'Basic'

@description('Redis SKU')
param redisSku string = 'Basic'
@description('Redis capacity')
param redisCapacity string = 'C0'

@description('Container Apps Environment name')
param containerAppsEnvironmentName string = '${appName}-env-${environment}'

@description('Log Analytics Workspace name')
param logAnalyticsWorkspaceName string = '${appName}-logs-${environment}'

@description('Application Insights name')
param applicationInsightsName string = '${appName}-insights-${environment}'

@description('Container Registry name')
param containerRegistryName string = '${uniqueString(resourceGroup().id, appName)}cr'

@description('Redis name')
param redisName string = '${appName}-redis-${environment}'

@description('Frontend container image')
param frontendImage string = '${containerRegistryName}.azurecr.io/${appName}-frontend:latest'

@description('Backend container image')
param backendImage string = '${containerRegistryName}.azurecr.io/${appName}-backend:latest'

// Resource names
var containerAppsEnvironmentResourceId = resourceId('Microsoft.App/managedEnvironments', containerAppsEnvironmentName)
var logAnalyticsWorkspaceResourceId = resourceId('Microsoft.OperationalInsights/workspaces', logAnalyticsWorkspaceName)
var applicationInsightsResourceId = resourceId('Microsoft.Insights/components', applicationInsightsName)
var containerRegistryResourceId = resourceId('Microsoft.ContainerRegistry/registries', containerRegistryName)
var redisResourceId = resourceId('Microsoft.Cache/redis', redisName)

// Log Analytics Workspace
resource logAnalyticsWorkspace 'Microsoft.OperationalInsights/workspaces@2022-10-01' = {
  name: logAnalyticsWorkspaceName
  location: location
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: 30
  }
}

// Application Insights
resource applicationInsights 'Microsoft.Insights/components@2020-02-02' = {
  name: applicationInsightsName
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logAnalyticsWorkspaceResourceId
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

// Container Apps Environment
resource containerAppsEnvironment 'Microsoft.App/managedEnvironments@2023-05-01' = {
  name: containerAppsEnvironmentName
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logAnalyticsWorkspace.properties.customerId
        sharedKey: listKeys(logAnalyticsWorkspaceResourceId, '2022-10-01').primarySharedKey
      }
    }
    daprAIConnectionString: applicationInsights.properties.ConnectionString
    zoneRedundant: false
  }
}

// Container Registry
resource containerRegistry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: containerRegistryName
  location: location
  sku: {
    name: containerRegistrySku
  }
  properties: {
    adminUserEnabled: true
    publicNetworkAccess: 'Enabled'
  }
}

// Redis Cache
resource redis 'Microsoft.Cache/redis@2023-07-01' = {
  name: redisName
  location: location
  sku: {
    name: redisSku
    family: 'C'
    capacity: int(redisCapacity)
  }
  properties: {
    enableNonSslPort: false
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
    redisConfiguration: {
      maxmemory-policy: 'allkeys-lru'
    }
  }
}

// Container App - Backend
resource backendContainerApp 'Microsoft.App/containerApps@2023-05-01' = {
  name: '${appName}-backend-${environment}'
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    managedEnvironmentId: containerAppsEnvironmentResourceId
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
        traffic: [
          {
            weight: 100
            latestRevision: true
          }
        ]
      }
      registries: [
        {
          server: '${containerRegistryName}.azurecr.io'
          identity: 'system'
        }
      ]
      secrets: [
        {
          name: 'jwt-secret'
          value: '${appName}-jwt-${environment}-${uniqueString(resourceGroup().id)}'
        }
        {
          name: 'openrouter-api-key'
        }
        {
          name: 'newsapi-key'
        }
        {
          name: 'guardian-api-key'
        }
        {
          name: 'mediastack-api-key'
        }
        {
          name: 'nytimes-api-key'
        }
        {
          name: 'sanity-project-id'
        }
        {
          name: 'sanity-api-token'
        }
        {
          name: 'supabase-url'
        }
        {
          name: 'supabase-anon-key'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'backend'
          image: backendImage
          resources: {
            cpu: 0.5
            memory: '1Gi'
          }
          env: [
            {
              name: 'HOST'
              value: '0.0.0.0'
            }
            {
              name: 'PORT'
              value: '8000'
            }
            {
              name: 'DEBUG'
              value: 'false'
            }
            {
              name: 'ENVIRONMENT'
              value: environment
            }
            {
              name: 'CORS_ORIGINS'
              value: 'https://${appName}-frontend-${environment}.azurecontainerapps.io,http://localhost:5173'
            }
            {
              name: 'REDIS_URL'
              secretRef: 'redis-connection'
            }
            {
              name: 'CACHE_TTL_SECONDS'
              value: '180'
            }
            {
              name: 'JWT_SECRET'
              secretRef: 'jwt-secret'
            }
            {
              name: 'JWT_ALGORITHM'
              value: 'HS256'
            }
            {
              name: 'JWT_EXPIRY_HOURS'
              value: '24'
            }
            {
              name: 'OPENROUTER_API_KEY'
              secretRef: 'openrouter-api-key'
            }
            {
              name: 'OPENROUTER_API_URL'
              value: 'https://openrouter.ai/api/v1/chat/completions'
            }
            {
              name: 'DEFAULT_MODEL'
              value: 'anthropic/claude-3.5-haiku'
            }
            {
              name: 'NEWSAPI_KEY'
              secretRef: 'newsapi-key'
            }
            {
              name: 'GUARDIAN_API_KEY'
              secretRef: 'guardian-api-key'
            }
            {
              name: 'MEDIASTACK_API_KEY'
              secretRef: 'mediastack-api-key'
            }
            {
              name: 'NYTIMES_API_KEY'
              secretRef: 'nytimes-api-key'
            }
            {
              name: 'SANITY_PROJECT_ID'
              secretRef: 'sanity-project-id'
            }
            {
              name: 'SANITY_API_TOKEN'
              secretRef: 'sanity-api-token'
            }
            {
              name: 'SUPABASE_URL'
              secretRef: 'supabase-url'
            }
            {
              name: 'SUPABASE_ANON_KEY'
              secretRef: 'supabase-anon-key'
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 30
              periodSeconds: 10
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/health'
                port: 8000
              }
              initialDelaySeconds: 5
              periodSeconds: 5
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 10
        rules: [
          {
            name: 'http-scaling'
            http: {
              metadata: {
                concurrentRequests: '50'
              }
            }
          }
        ]
      }
    }
  }
}

// Container App - Frontend
resource frontendContainerApp 'Microsoft.App/containerApps@2023-05-01' = {
  name: '${appName}-frontend-${environment}'
  location: location
  properties: {
    managedEnvironmentId: containerAppsEnvironmentResourceId
    configuration: {
      ingress: {
        external: true
        targetPort: 3000
        transport: 'http'
        allowInsecure: false
        traffic: [
          {
            weight: 100
            latestRevision: true
          }
        ]
      }
      registries: [
        {
          server: '${containerRegistryName}.azurecr.io'
          identity: 'system'
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'frontend'
          image: frontendImage
          resources: {
            cpu: 0.25
            memory: '512Mi'
          }
          env: [
            {
              name: 'VITE_API_URL'
              value: 'https://${appName}-backend-${environment}.azurecontainerapps.io'
            }
          ]
          probes: [
            {
              type: 'Liveness'
              httpGet: {
                path: '/'
                port: 3000
              }
              initialDelaySeconds: 30
              periodSeconds: 10
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/'
                port: 3000
              }
              initialDelaySeconds: 5
              periodSeconds: 5
            }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
        rules: [
          {
            name: 'http-scaling'
            http: {
              metadata: {
                concurrentRequests: '100'
              }
            }
          }
        ]
      }
    }
  }
}

// Redis connection string secret (set after deployment)
resource redisConnectionSecret 'Microsoft.App/managedEnvironments/secrets@2023-05-01' = {
  name: 'redis-connection'
  parent: containerAppsEnvironment
  properties: {
    value: 'redis://:${listKeys(redisResourceId, '2023-07-01').primaryKey}@${redis.properties.hostName}:6380/0?ssl=true'
  }
}

output backendUrl string = 'https://${backendContainerApp.properties.configuration.ingress.fqdn}'
output frontendUrl string = 'https://${frontendContainerApp.properties.configuration.ingress.fqdn}'
output containerRegistryLoginServer string = containerRegistry.properties.loginServer
output redisHostName string = redis.properties.hostName