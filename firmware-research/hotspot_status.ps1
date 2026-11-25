# Read-only Windows hotspot capability/client inventory. Never prints passwords.
$ErrorActionPreference = 'Stop'
$null = [Windows.Networking.Connectivity.NetworkInformation,Windows.Networking.Connectivity,ContentType=WindowsRuntime]
$null = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager,Windows.Networking.NetworkOperators,ContentType=WindowsRuntime]
$profile = [Windows.Networking.Connectivity.NetworkInformation]::GetInternetConnectionProfile()
if ($null -eq $profile) { throw 'No active Internet connection profile.' }
$manager = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::CreateFromConnectionProfile($profile)
$config = $manager.GetCurrentAccessPointConfiguration()
[ordered]@{
    utc = [DateTime]::UtcNow.ToString('o')
    capability = [Windows.Networking.NetworkOperators.NetworkOperatorTetheringManager]::GetTetheringCapabilityFromConnectionProfile($profile).ToString()
    state = $manager.TetheringOperationalState.ToString()
    clientCount = $manager.ClientCount
    band = $config.Band.ToString()
    twoPointFourSupported = $config.IsBandSupported([Windows.Networking.NetworkOperators.TetheringWiFiBand]::TwoPointFourGigahertz)
    sessionConfigurationSupported = [Windows.Foundation.Metadata.ApiInformation,Windows.Foundation,ContentType=WindowsRuntime]::IsTypePresent('Windows.Networking.NetworkOperators.NetworkOperatorTetheringSessionAccessPointConfiguration')
    clients = @($manager.GetTetheringClients() | ForEach-Object {
        @{ mac = $_.MacAddress; hosts = @($_.HostNames | ForEach-Object { $_.CanonicalName }) }
    })
} | ConvertTo-Json -Depth 5
