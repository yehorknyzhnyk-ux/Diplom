#!/usr/bin/env python3
"""
Скрипт голосового оповіщення: Zabbix → ElevenLabs TTS → FreePBX ARI
=====================================================================
Повний ланцюжок:
  1. Zabbix виявляє проблему і викликає цей скрипт
  2. Скрипт надсилає текст до ElevenLabs API → отримує .wav файл
  3. .wav зберігається в спільну теку /sounds (доступна Asterisk)
  4. Скрипт робить POST до FreePBX ARI → Asterisk дзвонить на номер
  5. При піднятті трубки Asterisk відтворює згенерований .wav

Виклик з Zabbix:
    python3 call_alert.py <номер> <текст_повідомлення>
    python3 call_alert.py 101 "Сервіс nginx не відповідає"

Логи: /tmp/call_alert.log
"""

import requests
import sys
import logging
import os
import time
from requests.auth import HTTPBasicAuth

# ============================================================
# КОНФІГУРАЦІЯ
# ============================================================

# --- ElevenLabs TTS ---
ELEVENLABS_API_KEY = "sk_8f23884c9cc50d5f8b6fb86c55fba1883c6cd8dc1c17e30c"   # Замінити на свій ключ з elevenlabs.io
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"    # "Adam" — нейтральний голос, добре читає кирилицю
# Інші голоси які добре читають українську:
#   "EXAVITQu4vr4xnSDxMaL" — Bella (жіночий)
#   "VR6AewLTigWG4xSOukaG" — Arnold (чоловічий, впевнений)
ELEVENLABS_MODEL = "eleven_multilingual_v2"       # Обов'язково multilingual для української мови

# --- FreePBX ARI ---
ARI_URL = "http://freepbx-server:8088/ari/channels"
ARI_USER = "admin"
ARI_PASS = "password123"

# --- Файлова система ---
# Спільна тека між zabbix-server і freepbx контейнерами
SOUNDS_DIR = "/var/lib/asterisk/sounds/custom"

# ============================================================
# ЛОГУВАННЯ
# ============================================================

logging.basicConfig(
    filename="/tmp/call_alert.log",
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


# ============================================================
# КРОК 1: ГЕНЕРАЦІЯ ГОЛОСУ (ElevenLabs API)
# ============================================================

def generate_tts(text: str, filename: str) -> str | None:
    """
    Надсилає текст до ElevenLabs API і зберігає аудіо як .wav файл.

    ElevenLabs підтримує українську через модель eleven_multilingual_v2.
    API повертає аудіо у форматі mp3, конвертуємо в wav для Asterisk.

    Повертає шлях до файлу або None при помилці.
    """
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"

    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
    }

    payload = {
        "text": text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {
            "stability": 0.5,         # 0.0–1.0: нижче = більш виразно, вище = стабільніше
            "similarity_boost": 0.75, # Схожість до оригінального голосу
            "style": 0.0,
            "use_speaker_boost": True
        },
        # MP3 44100 Hz — зберігаємо напряму без конвертації
        "output_format": "mp3_44100_128"
    }

    logging.info(f"Requesting TTS from ElevenLabs: '{text[:60]}...'")

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            os.makedirs(SOUNDS_DIR, exist_ok=True)
            mp3_path = os.path.join(SOUNDS_DIR, filename.replace(".wav", ".mp3"))
            with open(mp3_path, "wb") as f:
                f.write(response.content)
            logging.info(f"TTS audio saved: {mp3_path}")
            return mp3_path

        elif response.status_code == 401:
            logging.error("ElevenLabs: невірний API ключ")
            return None

        elif response.status_code == 429:
            logging.error("ElevenLabs: перевищено ліміт запитів (безкоштовний план)")
            return None

        else:
            logging.error(f"ElevenLabs error {response.status_code}: {response.text}")
            return None

    except requests.exceptions.Timeout:
        logging.error("ElevenLabs API timeout (30s)")
        return None
    except Exception as e:
        logging.error(f"TTS generation failed: {e}")
        return None


def _write_wav(filepath: str, pcm_data: bytes, sample_rate: int = 16000) -> None:
    """
    Записує PCM дані у валідний WAV файл.
    Asterisk вимагає WAV: 8000 або 16000 Hz, 16-bit, моно.
    """
    import struct

    num_channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = len(pcm_data)
    chunk_size = 36 + data_size

    with open(filepath, "wb") as f:
        # RIFF заголовок
        f.write(b"RIFF")
        f.write(struct.pack("<I", chunk_size))
        f.write(b"WAVE")
        # fmt chunk
        f.write(b"fmt ")
        f.write(struct.pack("<I", 16))           # Розмір chunk
        f.write(struct.pack("<H", 1))            # PCM формат
        f.write(struct.pack("<H", num_channels))
        f.write(struct.pack("<I", sample_rate))
        f.write(struct.pack("<I", byte_rate))
        f.write(struct.pack("<H", block_align))
        f.write(struct.pack("<H", bits_per_sample))
        # data chunk
        f.write(b"data")
        f.write(struct.pack("<I", data_size))
        f.write(pcm_data)


# ============================================================
# КРОК 2: ІНІЦІЮВАННЯ ДЗВІНКА (FreePBX ARI)
# ============================================================

def trigger_voice_call(extension: str, sound_filename: str) -> None:
    """
    Створює вихідний дзвінок через Asterisk REST Interface.
    Asterisk при відповіді відтворить наш .wav файл.

    sound_filename — назва файлу БЕЗ розширення (Asterisk додає сам).
    Наприклад: "alert_1234" → відтворить /sounds/custom/alert_1234.wav
    """
    payload = {
        "endpoint": f"PJSIP/{extension}",
        "extension": "s",
        "context": "zabbix-alert-context",
        "priority": 1,
        "callerId": "Zabbix Monitor",
        "variables": {
            "ALERT_SOUND": sound_filename   # Передається в dialplan
        },
    }

    logging.info(f"Initiating ARI call → extension={extension}, sound={sound_filename}")

    try:
        response = requests.post(
            ARI_URL,
            json=payload,
            auth=HTTPBasicAuth(ARI_USER, ARI_PASS),
            headers={"Content-Type": "application/json"},
            timeout=10,
        )

        if response.status_code == 200:
            channel_id = response.json().get("id", "unknown")
            logging.info(f"Call created. Channel ID: {channel_id}")
            print(f"[OK] Дзвінок ініційовано на {extension}. Channel: {channel_id}")

        elif response.status_code == 401:
            logging.error("ARI: невірний логін/пароль")
            print("[ERROR] Помилка авторизації ARI — перевір ARI_USER та ARI_PASS")

        elif response.status_code == 404:
            logging.error(f"ARI: номер PJSIP/{extension} не знайдено у FreePBX")
            print(f"[ERROR] Номер {extension} не зареєстровано у FreePBX")

        else:
            logging.error(f"ARI error {response.status_code}: {response.text}")
            print(f"[ERROR] ARI повернув {response.status_code}: {response.text}")

    except requests.exceptions.ConnectionError:
        logging.error(f"Не вдалося підключитися до FreePBX ARI: {ARI_URL}")
        print(f"[ERROR] FreePBX недоступний за адресою {ARI_URL}")

    except requests.exceptions.Timeout:
        logging.error("Таймаут підключення до FreePBX (10s)")
        print("[ERROR] Таймаут підключення до FreePBX")

    except Exception as e:
        logging.error(f"Несподівана помилка: {e}")
        print(f"[ERROR] {e}")


# ============================================================
# ГОЛОВНА ФУНКЦІЯ
# ============================================================

def main(extension: str, alert_message: str) -> None:
    """
    Повний ланцюжок: текст → TTS → дзвінок.
    """
    # Унікальне ім'я файлу щоб паралельні тривоги не перезаписували одна одну
    timestamp = int(time.time())
    sound_filename = f"alert_{timestamp}"

    logging.info(f"=== Нова тривога === extension={extension}")
    logging.info(f"Повідомлення: {alert_message}")

    # Крок 1: Генерація голосу
    wav_path = generate_tts(alert_message, f"{sound_filename}.wav")

    if wav_path is None:
        # Якщо TTS не спрацював — дзвонимо з резервним текстом через Flite
        logging.warning("TTS failed, falling back to Flite dialplan")
        sound_filename = "FALLBACK"   # Спеціальний прапор для dialplan

    # Крок 2: Ініціювання дзвінка
    trigger_voice_call(extension, sound_filename)


# ============================================================
# ТОЧКА ВХОДУ
# ============================================================

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Використання: call_alert.py <extension> <message>")
        print("Приклад:      call_alert.py 101 'Сервіс nginx не відповідає'")
        logging.error("Недостатньо аргументів")
        sys.exit(1)

    target_extension = sys.argv[1]
    alert_message = sys.argv[2]

    main(target_extension, alert_message)
