#!/usr/bin/env python3
import sys
import json
import urllib.request
import urllib.error
import subprocess
import time
import os
import base64
import logging

# --- ЛОГУВАННЯ ---
logging.basicConfig(
    filename="/tmp/call_alert.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

# --- КОНФІГУРАЦІЯ ---
ELEVENLABS_API_KEY  = "sk_8f23884c9cc50d5f8b6fb86c55fba1883c6cd8dc1c17e30c"
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"
ELEVENLABS_MODEL    = "eleven_multilingual_v2"

ARI_HOST = "freepbx-server"
ARI_PORT = 8088
ARI_USER = "admin"
ARI_PASS = "password123"

# Шлях до звуків — змонтований в обох контейнерах
SOUNDS_DIR = "/var/lib/asterisk/sounds/en/custom"


def generate_tts(text: str) -> str:
    """
    1. Завантажує MP3 з ElevenLabs
    2. Конвертує через ffmpeg у WAV 8000Hz (формат який підтримує Asterisk)
    Повертає ім'я файлу БЕЗ розширення або 'FALLBACK'.
    """
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    payload = json.dumps({
        "text": text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {"stability": 0.5, "similarity_boost": 0.8}
        # output_format не вказуємо — отримуємо MP3 за замовчуванням
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "xi-api-key": ELEVENLABS_API_KEY,
            "Content-Type": "application/json"
        }
    )

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            mp3_data = resp.read()

        os.makedirs(SOUNDS_DIR, exist_ok=True)
        filename = f"alert_{int(time.time())}"
        mp3_path = os.path.join(SOUNDS_DIR, f"{filename}.mp3")
        wav_path = os.path.join(SOUNDS_DIR, f"{filename}.wav")

        # Зберігаємо MP3
        with open(mp3_path, "wb") as f:
            f.write(mp3_data)
        logging.info(f"MP3 збережено: {mp3_path}")

        # Конвертуємо MP3 → WAV 8000Hz через ffmpeg
        result = subprocess.run([
            "ffmpeg", "-i", mp3_path,
            "-ar", "8000",
            "-ac", "1",
            "-acodec", "pcm_s16le",
            "-af", "volume=2.0,highpass=f=200,lowpass=f=3000",
            wav_path, "-y"
        ], capture_output=True, text=True)

        if result.returncode == 0:
            logging.info(f"WAV збережено: {wav_path}")
            # Видаляємо MP3 щоб не захаращувати
            os.remove(mp3_path)
            return filename
        else:
            logging.error(f"ffmpeg помилка: {result.stderr}")

    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        logging.error(f"ElevenLabs HTTP {e.code}: {body}")
    except Exception as e:
        logging.error(f"TTS exception: {e}")

    return "FALLBACK"


def trigger_call(extension: str, sound_file: str) -> None:
    """
    Ініціює дзвінок через Asterisk ARI.
    ALERT_SOUND передається як змінна каналу — dialplan її зчитує.
    """
    url = f"http://{ARI_HOST}:{ARI_PORT}/ari/channels"
    creds = base64.b64encode(f"{ARI_USER}:{ARI_PASS}".encode()).decode()

    payload = json.dumps({
        "endpoint":  f"PJSIP/{extension}",
        "extension": "s",
        "context":   "zabbix-alert-context",
        "priority":  1,
        "variables": {
            "ALERT_SOUND": sound_file
        }
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type":  "application/json",
            "Authorization": f"Basic {creds}"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode(errors="replace")
            logging.info(f"ARI {resp.status}: {body}")
            print(f"ARI {resp.status}: OK")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        logging.error(f"ARI HTTP {e.code}: {body}")
        print(f"ARI ERROR {e.code}: {body}")
    except Exception as e:
        logging.error(f"ARI exception: {e}")
        print(f"ARI EXCEPTION: {e}")


def main():
    if len(sys.argv) < 3:
        logging.error("Використання: call_alert.py <extension> '<json>'")
        sys.exit(1)

    target      = sys.argv[1]
    message_raw = sys.argv[2]

    try:
        data = json.loads(message_raw)
    except json.JSONDecodeError:
        data = {"service": message_raw, "severity": "Невідомо", "description": ""}

    service     = data.get("service",     "Система")
    severity    = data.get("severity",    "Критично")
    description = data.get("description", "")

    text = (
        f"Увага! Сервіс {service} не відповідає. "
        f"Рівень серйозності: {severity}. "
        f"{description} "
        "Будь ласка, перевірте систему."
    ).strip()

    logging.info(f"Генерую TTS для: {target} | {service} | {severity}")
    sound = generate_tts(text)
    trigger_call(target, sound)


if __name__ == "__main__":
    main()