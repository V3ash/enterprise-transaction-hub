targetScope = 'resourceGroup'

@description('Azure region for the disposable interview demo.')
param location string = resourceGroup().location

@description('Short project name used in resource names.')
param projectName string = 'txhub-demo'

@description('ISO date after which the demo should be removed.')
param expiresOn string

@description('Additional governance tags supplied by the deployment pipeline.')
param tags object = {}

var compactProjectName = toLower(replace(projectName, '-', ''))
var registryName = take(
  'cr${compactProjectName}${uniqueString(subscription().subscriptionId, resourceGroup().id)}',
  50
)
var commonTags = union({
  application: 'enterprise-transaction-hub'
  environment: 'demo'
  'data-classification': 'synthetic'
  'managed-by': 'bicep'
  purpose: 'interview-demo'
  'expires-on': expiresOn
}, tags)
var acrPullRoleDefinitionId = subscriptionResourceId(
  'Microsoft.Authorization/roleDefinitions',
  '7f951dda-4ed3-4680-a7ca-43fe172d538d'
)

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${projectName}'
  location: location
  tags: commonTags
  properties: {
    retentionInDays: 30
    sku: {
      name: 'PerGB2018'
    }
    features: {
      enableLogAccessUsingOnlyResourcePermissions: true
    }
    workspaceCapping: {
      dailyQuotaGb: json('0.1')
    }
  }
}

resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: registryName
  location: location
  tags: commonTags
  sku: {
    name: 'Basic'
  }
  properties: {
    adminUserEnabled: false
    dataEndpointEnabled: false
    networkRuleBypassOptions: 'AzureServices'
    publicNetworkAccess: 'Enabled'
    zoneRedundancy: 'Disabled'
  }
}

resource imagePullIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-${projectName}-pull'
  location: location
  tags: commonTags
}

resource acrPullRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(registry.id, imagePullIdentity.id, acrPullRoleDefinitionId)
  scope: registry
  properties: {
    principalId: imagePullIdentity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: acrPullRoleDefinitionId
  }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${projectName}'
  location: location
  tags: commonTags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
    zoneRedundant: false
  }
}

output containerRegistryName string = registry.name
output containerRegistryLoginServer string = registry.properties.loginServer
output containerAppsEnvironmentName string = environment.name
output imagePullIdentityName string = imagePullIdentity.name
