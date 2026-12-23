[CmdletBinding()]
param(
    [ValidateSet('Start', 'Stop', 'Restart', 'Status', 'Urls', 'Diagnose')]
    [string]$Action = 'Status'
)

$ErrorActionPreference = 'Stop'
$script:RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$script:ComposeFile = Join-Path $script:RepoRoot 'compose.yaml'

function Invoke-StackCompose {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$ComposeArguments)

    $dockerArguments = @(
        'compose',
        '--project-directory', $script:RepoRoot,
        '-f', $script:ComposeFile
    ) + $ComposeArguments
    & docker @dockerArguments
    if ($LASTEXITCODE -ne 0) {
        throw "Docker Compose failed (exit code $LASTEXITCODE). Check that Docker Desktop is running."
    }
}

function Read-LocalSetting {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$DefaultValue
    )

    $envFile = Join-Path $script:RepoRoot '.env'
    if (Test-Path -LiteralPath $envFile) {
        foreach ($line in Get-Content -LiteralPath $envFile) {
            if ($line -match ('^\s*' + [regex]::Escape($Name) + '\s*=\s*(.*?)\s*$')) {
                return $Matches[1].Trim().Trim('"').Trim("'")
            }
        }
    }
    return $DefaultValue
}

function Get-LanIpv4Addresses {
    $items = @()
    try {
        $configurations = Get-NetIPConfiguration -ErrorAction Stop |
            Where-Object { $_.NetAdapter.Status -eq 'Up' }
        foreach ($configuration in $configurations) {
            foreach ($address in @($configuration.IPv4Address)) {
                $ip = $address.IPAddress
                if ($ip -and $ip -notmatch '^(127\.|169\.254\.)') {
                    $items += [PSCustomObject]@{
                        Adapter = $configuration.InterfaceAlias
                        Address = $ip
                    }
                }
            }
        }
    }
    catch {
        Write-Warning 'Could not read Windows network adapters.'
    }
    return $items
}

function Show-ServiceUrls {
    $sitePort = Read-LocalSetting 'DEMO_PORT' '18080'
    $siteBind = Read-LocalSetting 'DEMO_BIND_IP' '0.0.0.0'
    $httpPort = Read-LocalSetting 'PORTAINER_HTTP_PORT' '19443'
    $httpsPort = Read-LocalSetting 'PORTAINER_HTTPS_PORT' '19444'
    $portainerBind = Read-LocalSetting 'PORTAINER_BIND_IP' '0.0.0.0'

    Write-Host 'Local endpoints'
    Write-Host "  Site:           http://localhost:$sitePort/"
    Write-Host "  Portainer HTTP: http://localhost:$httpPort/"
    Write-Host "  Portainer HTTPS: https://localhost:$httpsPort/"

    $addresses = @(Get-LanIpv4Addresses)
    if ($addresses.Count -eq 0) {
        Write-Host 'No non-loopback IPv4 addresses found.'
        return
    }

    Write-Host ''
    Write-Host 'Addresses for other devices on the same reachable LAN:'
    foreach ($item in $addresses) {
        Write-Host "  $($item.Adapter): $($item.Address)"
        if ($siteBind -eq '0.0.0.0' -or $siteBind -eq $item.Address) {
            Write-Host "    Site:           http://$($item.Address):$sitePort/"
        }
        else {
            Write-Host "    Site:           not published on this adapter (DEMO_BIND_IP=$siteBind)"
        }
        if ($portainerBind -eq '0.0.0.0' -or $portainerBind -eq $item.Address) {
            Write-Host "    Portainer HTTP: http://$($item.Address):$httpPort/"
            Write-Host "    Portainer HTTPS: https://$($item.Address):$httpsPort/"
        }
        else {
            Write-Host "    Portainer:      not published on this adapter (PORTAINER_BIND_IP=$portainerBind)"
        }
    }
    Write-Host 'A Wi-Fi change may assign a different IPv4 address. Run this command again to display it.'
}

function Test-HttpEndpoint {
    param([Parameter(Mandatory = $true)][string]$Url)

    try {
        $response = Invoke-WebRequest -Uri $Url -TimeoutSec 8 -UseBasicParsing
        Write-Host "HTTP $($response.StatusCode)  $Url"
    }
    catch {
        $statusCode = $null
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
            $statusCode = [int]$_.Exception.Response.StatusCode
        }
        if ($statusCode) {
            Write-Host "HTTP $statusCode  $Url"
        }
        else {
            Write-Warning "Unavailable: $Url ($($_.Exception.Message))"
        }
    }
}

function Show-EndpointStatus {
    $sitePort = Read-LocalSetting 'DEMO_PORT' '18080'
    $httpPort = Read-LocalSetting 'PORTAINER_HTTP_PORT' '19443'
    $httpsPort = Read-LocalSetting 'PORTAINER_HTTPS_PORT' '19444'
    Test-HttpEndpoint "http://127.0.0.1:$sitePort/"
    Test-HttpEndpoint "http://127.0.0.1:$httpPort/"
    $httpsOpen = Test-NetConnection -ComputerName '127.0.0.1' -Port ([int]$httpsPort) -InformationLevel Quiet -WarningAction SilentlyContinue
    if ($httpsOpen) {
        Write-Host "TCP open    https://localhost:$httpsPort/ (Portainer uses a generated certificate)"
    }
    else {
        Write-Warning "HTTPS port $httpsPort is not reachable on localhost."
    }
}

try {
    switch ($Action) {
        'Start' {
            Invoke-StackCompose config --quiet
            Invoke-StackCompose up --build -d --wait --wait-timeout 240
            Invoke-StackCompose ps
            Show-ServiceUrls
            Show-EndpointStatus
        }
        'Stop' {
            Invoke-StackCompose stop
            Write-Host 'Containers stopped. Named volumes were left intact.'
        }
        'Restart' {
            Invoke-StackCompose restart
            Invoke-StackCompose up -d --wait --wait-timeout 240
            Invoke-StackCompose ps
            Show-ServiceUrls
            Show-EndpointStatus
        }
        'Status' {
            Invoke-StackCompose ps
            Show-EndpointStatus
        }
        'Urls' {
            Show-ServiceUrls
        }
        'Diagnose' {
            & docker version --format 'Docker server: {{.Server.Version}}'
            if ($LASTEXITCODE -ne 0) {
                throw 'Docker is not reachable. Start Docker Desktop and retry.'
            }
            Invoke-StackCompose ps
            Show-ServiceUrls
            Show-EndpointStatus
        }
    }
}
catch {
    Write-Error $_
    exit 1
}
