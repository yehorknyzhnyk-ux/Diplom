#!/bin/bash
# monitor.sh — перевіряє чи запущений target-app і сповіщає через FreePBX
# Рекомендується запускати через cron кожні хвилину:
#   * * * * * /path/to/monitor.sh >> /tmp/monitor.log 2>&1

CONTAINER_NAME="target-app"
SCRIPT_PATH="/usr/lib/zabbix/alertscripts/call_alert.py"
EXTENSION="101"

# Перевіряємо статус контейнера
STATUS=$(docker inspect -f '{{.State.Running}}' "$CONTAINER_NAME" 2>/dev/null)

if [ "$STATUS" != "true" ]; then
    echo "$(date): $CONTAINER_NAME не запущений — надсилаю оповіщення"

    # Формуємо JSON повідомлення для call_alert.py
    JSON=$(printf '{"service":"%s","severity":"Critical","description":"Container %s is DOWN"}' \
        "$CONTAINER_NAME" "$CONTAINER_NAME")

    python3 "$SCRIPT_PATH" "$EXTENSION" "$JSON"
else
    echo "$(date): $CONTAINER_NAME працює нормально"
fi
