#!/usr/bin/env python3
"""
test_tts.py — локальний тест ElevenLabs TTS + ARI дзвінок.
Запуск:
    python3 test_tts.py
    python3 test_tts.py --signal target-app
    python3 test_tts.py '{"service":"nginx","severity":"Critical","description":"down"}'
"""
import requests
import sys
import os
import time
import logging
import wave
import json
from requests.auth import HTTPBasicAuth

# --- КОНФІГУРАЦІЯ ---
ELEVENLABS_API_KEY  = "sk_8f23884c9cc50d5f8b6fb86c55fba1883c6cd8dc1c17e30c"
ELEVENLABS_VOICE_ID = "VR6AewLTigWG4xSOukaG"   # Arnold
ELEVENLABS_MODEL    = "eleven_multilingual_v2"

ARI_URL  = "http://freepbx-server:8088/ari/channels"
ARI_USER = "admin"
ARI_PASS = "password123"

SOUNDS_DIR = "/var/lib/asterisk/sounds/en/custom"

SIGNAL_URL = "http://signal-gateway:8080/v2/send"
SIGNAL_TO  = "+380XXXXXXXXX"

logging.basicConfig(
    filename="/tmp/call_alert.log",
    level=logging.INFO,
    format="%(asctime)s %(message)s"
)


def generate_tts(data_dict: dict) -> str:
    """
    Генерує озвучення на основі словника JSON.
    Повертає ім'я файлу БЕЗ розширення або 'FALLBACK'.
    """
    service = data_dict.get("service", "Система")
    full_text = (
        f"Увага! Інцидент: {service}. "
        f"Рівень: {data_dict.get('severity', 'не визначено')}. "
        f"Опис: {data_dict.get('description', 'без подробиць')}. "
        "Для підтвердження натисніть один. "
        "Для перезавантаження — два. "
        "Для логів у Сігнал — натисніть чотири."
    )

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {
        "xi-api-key":   ELEVENLABS_API_KEY,
        "Content-Type": "application/json"
    }
    payload = {
        "text":     full_text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.8},
        "output_format": "pcm_16000"   # сирий PCM → обгортаємо у WAV
    }

    try:
        logging.info(f"Запит TTS для сервісу: {service}")
        response = requests.post(url, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            filename = f"alert_{int(time.time())}"
            path = os.path.join(SOUNDS_DIR, f"{filename}.wav")
            os.makedirs(SOUNDS_DIR, exist_ok=True)

            # Конвертуємо сирий PCM у WAV
            with wave.open(path, "wb") as wav_file:
                wav_file.setnchannels(1)    # моно
                wav_file.setsampwidth(2)    # 16-bit
                wav_file.setframerate(16000)
                wav_file.writeframes(response.content)

            logging.info(f"Збережено WAV: {path}")
            print(f"OK: WAV збережено → {path}")
            return filename   # без .wav

        else:
            logging.error(f"ElevenLabs помилка {response.status_code}: {response.text}")
            print(f"ERROR ElevenLabs {response.status_code}: {response.text}")

    except Exception as e:
        logging.error(f"TTS Exception: {e}")
        print(f"TTS EXCEPTION: {e}")

    return "FALLBACK"


def send_to_signal(service: str) -> None:
    """Збір логів та відправка у Signal"""
    try:
        logs = os.popen(f"docker logs {service} --tail 20 2>&1").read()
        report = f"📋 ЗВІТ ПО СЕРВІСУ: {service}\n\nОСТАННІ ЛОГИ:\n{logs}"
        requests.post(
            SIGNAL_URL,
            json={"message": report, "number": SIGNAL_TO, "recipients": [SIGNAL_TO]},
            timeout=10
        )
        logging.info(f"Logs sent to Signal for {service}")
        print(f"OK: Логи надіслано у Signal для {service}")
    except Exception as e:
        logging.error(f"Signal Error: {e}")
        print(f"SIGNAL ERROR: {e}")


def trigger_call(extension: str, sound_file: str, service_name: str) -> None:
    """Виклик через ARI"""
    payload = {
        "endpoint":  f"PJSIP/{extension}",
        "extension": "s",
        "context":   "zabbix-alert-context",
        "priority":  1,
        "variables": {
            "ALERT_SOUND":   sound_file,
            "SERVICE_NAME":  service_name
        }
    }
    try:
        res = requests.post(
            ARI_URL,
            json=payload,
            auth=HTTPBasicAuth(ARI_USER, ARI_PASS),
            timeout=10
        )
        logging.info(f"ARI response: {res.status_code} {res.text}")
        print(f"ARI {res.status_code}: {res.text}")
    except Exception as e:
        logging.error(f"ARI Error: {e}")
        print(f"ARI ERROR: {e}")


if __name__ == "__main__":

    # --- Режим: --signal <service> ---
    if len(sys.argv) > 2 and sys.argv[1] == "--signal":
        send_to_signal(sys.argv[2])
        sys.exit(0)

    # --- Режим: JSON аргумент ---
    if len(sys.argv) > 1 and sys.argv[1].startswith("{"):
        try:
            data = json.loads(sys.argv[1])
            sound = generate_tts(data)
            trigger_call("101", sound, data.get("service", "Система"))
        except json.JSONDecodeError as e:
            logging.error(f"JSON Parse Error: {e}")
            print(f"JSON ERROR: {e}")
        sys.exit(0)

    # --- Режим за замовчуванням: тест без аргументів ---
    print("Запуск тестового TTS (без Zabbix)...")
    test_data = {
        "service":     "Target-App",
        "severity":    "Critical",
        "description": "Сервіс не відповідає на HTTP запити"
    }
    sound = generate_tts(test_data)

    if sound != "FALLBACK":
        print(f"Тест успішний. Файл: {SOUNDS_DIR}/{sound}.wav")
        print("Тепер можна зробити тестовий дзвінок:")
        print(f"  trigger_call('101', '{sound}', 'Target-App')")
    else:
        print("TTS не вдався — перевір API ключ та з'єднання.")
