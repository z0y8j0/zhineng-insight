$ErrorActionPreference = 'Continue'
$checks = @()
foreach ($item in @(@{Name='前端';Port=5175;Url='http://127.0.0.1:5175/'}, @{Name='后端';Port=8010;Url='http://127.0.0.1:8010/health'}, @{Name='MySQL';Port=3306;Url=$null}, @{Name='Neo4j HTTP';Port=7474;Url=$null}, @{Name='Neo4j Bolt';Port=7687;Url=$null})) {
    $listening = [bool](Get-NetTCPConnection -State Listen -LocalPort $item.Port -ErrorAction SilentlyContinue)
    $httpOk = $false
    if ($listening -and $item.Url) { try { $response = Invoke-WebRequest -UseBasicParsing -Uri $item.Url -TimeoutSec 8; $httpOk = $response.StatusCode -ge 200 -and $response.StatusCode -lt 500 } catch {} }
    $checks += [pscustomobject]@{Service=$item.Name;Port=$item.Port;Listening=$listening;Http=$httpOk}
}
$checks | Format-Table -AutoSize
try { (Invoke-RestMethod -Uri 'http://127.0.0.1:8010/health' -TimeoutSec 8).data | ConvertTo-Json -Compress } catch { Write-Warning '后端健康接口不可用。' }
if (-not ($checks | Where-Object {$_.Service -eq '前端'}).Listening -or -not ($checks | Where-Object {$_.Service -eq '后端'}).Listening) { exit 1 }
