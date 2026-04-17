#!/usr/bin/env python3
"""
Тест ElevenLabs TTS — запускай локально щоб перевірити ключ і голос
до того як підключати до Zabbix.

Використання:
    python3 test_tts.py
    python3 test_tts.py "Свій текст для перевірки"

Що робить:
    1. Надсилає текст до ElevenLabs API
    2. Зберігає .wav файл у поточну теку
    3. Виводить інформацію про результат
"""

import requests
import sys
import os
import struct

# ============================================================
# КОНФІГУРАЦІЯ — вставте свій ключ
# ============================================================
ELEVENLABS_API_KEY = "sk_8f23884c9cc50d5f8b6fb86c55fba1883c6cd8dc1c17e30c"
ELEVENLABS_VOICE_ID = "pNInz6obpgDQGcFmaJgB"   # Adam — добре читає кирилицю
ELEVENLABS_MODEL = "eleven_multilingual_v2"      # Обов'язково для української


def test_elevenlabs(text: str, output_file: str = "test_alert.wav") -> bool:
    """Генерує тестовий WAV файл і зберігає локально."""

    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"

    headers = {
        "xi-api-key": ELEVENLABS_API_KEY,
        "Content-Type": "application/json",
    }

    payload = {
        "text": text,
        "model_id": ELEVENLABS_MODEL,
        "voice_settings": {
            "stability": 0.5,
            "similarity_boost": 0.75,
            "use_speaker_boost": True
        },
        # MP3 44100 Hz — зберігаємо напряму, без конвертації
        "output_format": "mp3_44100_128"
    }

    print(f"Надсилаємо запит до ElevenLabs...")
    print(f"Текст: '{text}'")
    print(f"Голос ID: {ELEVENLABS_VOICE_ID}")
    print(f"Модель: {ELEVENLABS_MODEL}")
    print()

    try:
        response = requests.post(url, headers=headers, json=payload, timeout=30)

        if response.status_code == 200:
            # Зберігаємо MP3 напряму — без жодної конвертації
            mp3_file = output_file.replace(".wav", ".mp3")
            with open(mp3_file, "wb") as f:
                f.write(response.content)
            size_kb = os.path.getsize(mp3_file) / 1024
            print(f"[OK] Аудіо збережено: {mp3_file} ({size_kb:.1f} KB)")
            print(f"[OK] Відтворіть файл щоб перевірити якість голосу")
            print()
            print("Якщо голос звучить добре — скопіюйте API ключ в call_alert.py")
            return True

        elif response.status_code == 401:
            print("[ERROR] Невірний API ключ!")
            print("Отримайте ключ на: https://elevenlabs.io → Profile → API Key")
            return False

        elif response.status_code == 422:
            error = response.json()
            print(f"[ERROR] Помилка запиту: {error.get('detail', response.text)}")
            return False

        elif response.status_code == 429:
            print("[ERROR] Перевищено ліміт!")
            print("Безкоштовний план ElevenLabs: 10,000 символів на місяць")
            print("Перевірте залишок на: https://elevenlabs.io → Profile → Usage")
            return False

        else:
            print(f"[ERROR] Помилка {response.status_code}: {response.text}")
            return False

    except requests.exceptions.ConnectionError:
        print("[ERROR] Немає підключення до інтернету або ElevenLabs недоступний")
        return False
    except requests.exceptions.Timeout:
        print("[ERROR] Таймаут (30с) — спробуйте пізніше")
        return False


def check_remaining_quota() -> None:
    """Перевіряє залишок безкоштовних символів."""
    url = "https://api.elevenlabs.io/v1/user/subscription"
    headers = {"xi-api-key": ELEVENLABS_API_KEY}

    try:
        r = requests.get(url, headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json()
            used = data.get("character_count", 0)
            limit = data.get("character_limit", 10000)
            remaining = limit - used
            print(f"Ліміт символів: {used}/{limit} використано, залишилось: {remaining}")
        else:
            print(f"Не вдалося перевірити ліміт: {r.status_code}")
    except Exception as e:
        print(f"Помилка перевірки ліміту: {e}")


def _write_wav(filepath: str, pcm_data: bytes, sample_rate: int = 16000) -> None:
    num_channels = 1
    bits_per_sample = 16
    byte_rate = sample_rate * num_channels * bits_per_sample // 8
    block_align = num_channels * bits_per_sample // 8
    data_size = len(pcm_data)
    chunk_size = 36 + data_size

    with open(filepath, "wb") as f:
        f.write(b"RIFF")
        f.write(struct.pack("<I", chunk_size))
        f.write(b"WAVE")
        f.write(b"fmt ")
        f.write(struct.pack("<I", 16))
        f.write(struct.pack("<H", 1))
        f.write(struct.pack("<H", num_channels))
        f.write(struct.pack("<I", sample_rate))
        f.write(struct.pack("<I", byte_rate))
        f.write(struct.pack("<H", block_align))
        f.write(struct.pack("<H", bits_per_sample))
        f.write(b"data")
        f.write(struct.pack("<I", data_size))
        f.write(pcm_data)


if __name__ == "__main__":
    test_text = sys.argv[1] if len(sys.argv) > 1 else \
        "Увага! Система моніторингу Zabbix виявила критичну проблему. Сервіс недоступний. Будь ласка, перевірте стан системи."

    print("=" * 55)
    print("   Тест ElevenLabs TTS — Українська мова")
    print("=" * 55)
    print()

    check_remaining_quota()
    print()

    test_elevenlabs(test_text)
