# Система голосового оповіщення
## Zabbix + FreePBX + ElevenLabs TTS (українська мова)

---

## Структура проекту

```
diploma_project/
├── docker-compose.yml              # Вся інфраструктура одною командою
├── extensions_custom.conf          # Dialplan для Asterisk
├── monitor.sh                      # Bash-скрипт моніторингу (для cron)
├── run_alert.ps1                   # PowerShell скрипт для ручного тесту
├── README.md                       # Ця інструкція
├── sounds/                         # WAV файли від ElevenLabs (монтується в обидва контейнери)
└── zabbix_scripts/
    ├── call_alert.py               # Головний скрипт: TTS + дзвінок
    └── test_tts.py                 # Тест ElevenLabs без Zabbix
```

---

## Сервіси та порти

| Сервіс        | Адреса                      | Логін / Пароль      |
|---------------|-----------------------------|---------------------|
| FreePBX Web   | http://localhost:8081        | admin / admin       |
| Zabbix Web    | http://localhost:8080        | Admin / zabbix      |
| Grafana       | http://localhost:3000        | admin / admin       |
| FreePBX ARI   | http://localhost:8088/ari    | admin / password123 |
| Target App    | http://localhost:8181        | —                   |

---

## Крок 1: Отримати API ключ ElevenLabs

1. Зареєструватися на **https://elevenlabs.io** (безкоштовно, 10 000 символів/місяць)
2. Перейти: Profile → API Key → Copy
3. Вставити ключ у два файли:
   - `zabbix_scripts/call_alert.py` → рядок `ELEVENLABS_API_KEY = "..."`
   - `zabbix_scripts/test_tts.py`   → рядок `ELEVENLABS_API_KEY = "..."`

### Перевірка TTS (без Docker, локально)
```bash
pip install requests
python3 zabbix_scripts/test_tts.py
# Відкрити згенерований WAV і послухати — це буде звучати при дзвінку
```

---

## Крок 2: Запустити контейнери

```bash
cd diploma_project
docker-compose up -d

# Перевірити статус (всі мають бути Up)
docker-compose ps
```

---

## Крок 3: Налаштувати FreePBX (http://localhost:8081)

### 3.1 Створити внутрішній номер 101
- `Applications → Extensions → Add Extension → PJSIP`
- User Extension: `101`
- Display Name: `Test Phone`
- Записати Secret (пароль) — він потрібен для SIP-клієнта

### 3.2 Налаштувати ARI користувача
- `Admin → User Management → Add User`
- Username: `admin`, Password: `password123`
- Права: ARI (Asterisk REST Interface)

### 3.3 Застосувати Dialplan
```bash
docker cp extensions_custom.conf freepbx-server:/etc/asterisk/extensions_custom.conf
docker exec freepbx-server asterisk -rx "dialplan reload"

# Перевірка
docker exec freepbx-server asterisk -rx "dialplan show zabbix-alert-context"
```

### 3.4 Встановити Flite (резервний TTS)
```bash
docker exec -it freepbx-server bash
apt-get update && apt-get install -y flite
exit
```

---

## Крок 4: Налаштувати Zabbix (http://localhost:8080)
**Логін:** Admin | **Пароль:** zabbix

### 4.1 Media Type
`Alerts → Media types → Create media type`
- Name: `Voice Call`
- Type: `Script`
- Script name: `call_alert.py`
- Script parameters (строго по порядку):
  1. `{ALERT.SENDTO}`
  2. `{ALERT.MESSAGE}`

### 4.2 Зробити скрипт виконуваним
```bash
docker exec zabbix-server chmod +x /usr/lib/zabbix/alertscripts/call_alert.py
```

### 4.3 Налаштувати користувача
`Users → Admin → Media → Add`
- Type: `Voice Call`
- Send to: `101`

### 4.4 Хост і Item
`Configuration → Hosts → Create host`
- Host name: `Target-App`
- Interface: Agent, IP `127.0.0.1`

`Items → Create item`:
- Key: `net.tcp.service[http,,8181]`
- Type: `Simple check`
- Update interval: `30s`

### 4.5 Тригер
`Triggers → Create trigger`:
- Expression: `last(/Target-App/net.tcp.service[http,,8181])=0`
- Severity: `High`

### 4.6 Action
`Alerts → Actions → Trigger actions → Create action`:
- Condition: `Trigger severity >= High`
- Operation: `Send message → Admin → Voice Call`
- Default message:
```json
{"service":"{HOST.NAME}","severity":"{TRIGGER.SEVERITY}","description":"{TRIGGER.NAME}"}
```

---

## Крок 5: Налаштувати Grafana (http://localhost:3000)

1. Увійти: admin / admin
2. `Configuration → Plugins` → знайти **Zabbix** → Enable
3. `Configuration → Data Sources → Add → Zabbix`
   - URL: `http://zabbix-web:8080`
   - Username: `Admin`, Password: `zabbix`
4. Імпортувати готовий дашборд: ID `7`

---

## Крок 6: Автоматичний моніторинг через cron (опційно)

```bash
# Додати до crontab для перевірки кожну хвилину
crontab -e
# Додати рядок:
* * * * * /path/to/diploma_project/monitor.sh >> /tmp/monitor.log 2>&1
```

---

## Сценарій демонстрації на захисті

```bash
# 1. Показати всі запущені контейнери
docker-compose ps

# 2. Відкрити SIP-клієнт (MicroSIP або Zoiper)
#    Налаштувати: сервер localhost:5060, номер 101, пароль з FreePBX

# 3. "Зронити" сервіс
docker stop target-app

# 4. Почекати 30–60 секунд
#    У Zabbix: Monitoring → Problems → з'явиться червоний рядок
#    У Grafana: графік покаже падіння до нуля

# 5. На ноутбуці задзвонить SIP-клієнт
#    Підняти трубку → почути синтезований голос українською

# 6. Відновити сервіс
docker start target-app
#    Zabbix автоматично закриє проблему (RESOLVED)
```

---

## Відлагодження

```bash
# Логи скрипта оповіщення
docker exec zabbix-server cat /tmp/call_alert.log

# Ручний тест дзвінка без Zabbix
docker exec zabbix-server python3 /usr/lib/zabbix/alertscripts/call_alert.py \
  101 '{"service":"Target-App","severity":"Critical","description":"Тест"}'

# Активні дзвінки в Asterisk
docker exec freepbx-server asterisk -rx "core show channels"

# Логи всіх контейнерів
docker-compose logs -f

# Логи тільки Zabbix сервера
docker-compose logs -f zabbix-server
```

---

## Як працює ElevenLabs TTS в системі

```
Zabbix виявляє проблему
        ↓
call_alert.py отримує JSON ("service", "severity", "description")
        ↓
POST https://api.elevenlabs.io/v1/text-to-speech/
  model: eleven_multilingual_v2  ← підтримує українську
  output_format: pcm_16000       ← сирий PCM аудіо
        ↓
Скрипт обгортає PCM у WAV (wave модуль)
Зберігає: sounds/alert_1234567890.wav
        ↓
POST http://freepbx-server:8088/ari/channels  ← дзвінок на номер 101
  variables: {ALERT_SOUND: "alert_1234567890"}
        ↓
Asterisk дзвонить на 101, при відповіді виконує dialplan:
  Playback(custom/alert_1234567890)  ← відтворює WAV
        ↓
Абонент чує природній голос українською
```
