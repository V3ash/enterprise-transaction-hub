targetScope = 'resourceGroup'

@description('Azure region for the disposable interview demo.')
param location string = resourceGroup().location

@description('Immutable query API image reference, including its sha256 digest.')
@minLength(1)
param apiImage string

@description('Container Registry created by foundation.bicep.')
param containerRegistryName string

@description('Container Apps environment created by foundation.bicep.')
param containerAppsEnvironmentName string

@description('User-assigned identity with AcrPull created by foundation.bicep.')
param imagePullIdentityName string

@description('ISO date after which the demo should be removed.')
param expiresOn string

@description('Short project name used in resource names.')
param projectName string = 'txhub-demo'

@description('Additional governance tags supplied by the deployment pipeline.')
param tags object = {}

var commonTags = union({
  application: 'enterprise-transaction-hub'
  environment: 'demo'
  'data-classification': 'synthetic'
  'managed-by': 'bicep'
  purpose: 'interview-demo'
  'expires-on': expiresOn
}, tags)

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: containerRegistryName
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: containerAppsEnvironmentName
}

resource imagePullIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: imagePullIdentityName
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-${projectName}'
  location: location
  tags: commonTags
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${imagePullIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        allowInsecure: false
        external: true
        targetPort: 8080
        traffic: [
          {
            latestRevision: true
            weight: 100
          }
        ]
        transport: 'auto'
      }
      registries: [
        {
          identity: imagePullIdentity.id
          server: registry.properties.loginServer
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'query-api'
          image: apiImage
          env: [
            {
              name: 'QUERY_API_ENVIRONMENT'
              value: 'development'
            }
            {
              name: 'QUERY_API_DATABASE_URL'
              value: 'sqlite:////app/data/query-api.db'
            }
            {
              name: 'QUERY_API_AUTO_CREATE_SCHEMA'
              value: 'true'
            }
            {
              name: 'QUERY_API_SEED_DEMO_DATA'
              value: 'true'
            }
            {
              name: 'QUERY_API_AUTH_MODE'
              value: 'development'
            }
            {
              name: 'QUERY_API_DOCS_ENABLED'
              value: 'true'
            }
            {
              name: 'QUERY_API_ENABLE_HSTS'
              value: 'true'
            }
            {
              name: 'QUERY_API_LOG_LEVEL'
              value: 'INFO'
            }
          ]
          probes: [
            {
              type: 'Liveness'
              failureThreshold: 3
              httpGet: {
                path: '/health/live'
                port: 8080
                scheme: 'HTTP'
              }
              initialDelaySeconds: 10
              periodSeconds: 30
              timeoutSeconds: 5
            }
            {
              type: 'Readiness'
              failureThreshold: 6
              httpGet: {
                path: '/health/ready'
                port: 8080
                scheme: 'HTTP'
              }
              initialDelaySeconds: 5
              periodSeconds: 10
              successThreshold: 1
              timeoutSeconds: 5
            }
          ]
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
        }
      ]
      scale: {
        maxReplicas: 1
        minReplicas: 0
        rules: [
          {
            name: 'http-concurrency'
            http: {
              metadata: {
                concurrentRequests: '20'
              }
            }
          }
        ]
      }
    }
  }
}

output apiFqdn string = api.properties.configuration.ingress.fqdn
output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output swaggerUrl string = 'https://${api.properties.configuration.ingress.fqdn}/docs'
output deployedImage string = apiImage
