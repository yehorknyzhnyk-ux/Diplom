# run_alert.ps1 — запускає call_alert.py всередині контейнера
# Використання:
#   .\run_alert.ps1 '{"service":"nginx","severity":"Critical","description":"down"}'

param(
    [Parameter(Mandatory=$true)]
    [string]$JsonPayload
)

$Extension = "101"

docker exec freepbx-server python3 /usr/lib/zabbix/alertscripts/call_alert.py $Extension $JsonPayload
