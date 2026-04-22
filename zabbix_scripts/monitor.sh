#!/bin/bash
CONTAINER_NAME="target-app"
# Перевіряємо статус конкретно цього контейнера
STATUS=$(docker inspect -f '{{.State.Running}}' $CONTAINER_NAME 2>/dev/null)

if [ "$STATUS" != "true" ]; then
    # Скрипт викликає сповіщення через FreePBX, коли target-app падає
    python3 /usr/local/bin/call_alert.py '{"service":"Target-App", "severity":"Critical", "description":"Container target-app is DOWN"}'
fi