#!/usr/bin/env python3
"""
WhatsApp + Telegram file sender with retry logic.
Used as a GitHub Action for Gaya Foods report delivery.
"""

import os
import sys
import time
import requests

# --- Config from environment ---
FILE_PATH = os.environ["INPUT_FILE"]
PHONE = os.environ["INPUT_PHONE"]
CAPTION = os.environ["INPUT_CAPTION"]
TIMELINEAI_TOKEN = os.environ["TIMELINEAI_TOKEN"]
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

TIMELINEAI_BASE = "https://app.timelines.ai/integrations/api"
TELEGRAM_BASE = "https://api.telegram.org/bot"

MAX_RETRIES = 3
RETRY_DELAY = 5  # seconds


def set_output(name, value):
    """Set GitHub Actions output."""
    output_file = os.environ.get("GITHUB_OUTPUT", "")
    if output_file:
        with open(output_file, "a") as f:
            f.write(f"{name}={value}\n")
    print(f"  Output: {name}={value}")


def send_whatsapp(file_path, phone, caption, token):
    """Upload file to TimelineAI and send via WhatsApp. Returns message_uid or raises."""
    headers_upload = {"Authorization": f"Bearer {token}"}
    headers_send = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    # Step 1: Upload file
    print(f"  Uploading {os.path.basename(file_path)}...")
    with open(file_path, "rb") as f:
        resp = requests.post(
            f"{TIMELINEAI_BASE}/files_upload",
            headers=headers_upload,
            files={"file": (os.path.basename(file_path), f)},
            data={"phone": phone},
            timeout=60,
        )
    resp.raise_for_status()
    uid = resp.json().get("data", {}).get("uid", "")
    if not uid:
        raise RuntimeError(f"Upload succeeded but no UID returned: {resp.text}")
    print(f"  File UID: {uid}")

    # Step 2: Send message with attachment
    # IMPORTANT: text must never be empty — TimelineAI rejects empty strings
    safe_caption = caption if caption and caption.strip() else "📎 קובץ מצורף"

    payload = {
        "phone": phone,
        "text": safe_caption,
        "attachment": {"uid": uid},
    }
    resp = requests.post(
        f"{TIMELINEAI_BASE}/messages",
        headers=headers_send,
        json=payload,
        timeout=30,
    )
    resp.raise_for_status()
    message_uid = resp.json().get("data", {}).get("message_uid", "")
    return message_uid


def send_telegram(file_path, chat_id, caption, token):
    """Send file via Telegram Bot API. Returns True or raises."""
    print(f"  Sending to Telegram chat {chat_id}...")
    with open(file_path, "rb") as f:
        resp = requests.post(
            f"{TELEGRAM_BASE}{token}/sendDocument",
            data={"chat_id": chat_id, "caption": caption or "📎 קובץ"},
            files={"document": (os.path.basename(file_path), f)},
            timeout=60,
        )
    resp.raise_for_status()
    return True


def main():
    print(f"📤 Sending: {os.path.basename(FILE_PATH)}")
    print(f"   Phone: {PHONE}")
    print(f"   Caption: {CAPTION[:50]}...")

    if not os.path.exists(FILE_PATH):
        print(f"❌ File not found: {FILE_PATH}")
        set_output("status", "failed")
        sys.exit(1)

    whatsapp_ok = False
    telegram_ok = False
    message_uid = ""

    # --- WhatsApp with retry ---
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"\n🟢 WhatsApp attempt {attempt}/{MAX_RETRIES}...")
            message_uid = send_whatsapp(FILE_PATH, PHONE, CAPTION, TIMELINEAI_TOKEN)
            print(f"  ✅ WhatsApp sent! UID: {message_uid}")
            whatsapp_ok = True
            break
        except Exception as e:
            print(f"  ❌ WhatsApp attempt {attempt} failed: {e}")
            if attempt < MAX_RETRIES:
                print(f"  ⏳ Retrying in {RETRY_DELAY}s...")
                time.sleep(RETRY_DELAY)

    # --- Telegram (always send if configured — dual delivery) ---
    if TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID:
        try:
            print(f"\n🔵 Sending to Telegram...")
            send_telegram(FILE_PATH, TELEGRAM_CHAT_ID, CAPTION, TELEGRAM_BOT_TOKEN)
            print(f"  ✅ Telegram sent!")
            telegram_ok = True
        except Exception as e:
            print(f"  ❌ Telegram failed: {e}")

    # --- Determine final status ---
    if whatsapp_ok and telegram_ok:
        status = "both_sent"
    elif whatsapp_ok:
        status = "whatsapp_sent"
    elif telegram_ok:
        status = "telegram_fallback"
    else:
        status = "failed"

    set_output("status", status)
    set_output("message_uid", message_uid)

    print(f"\n{'✅' if status != 'failed' else '❌'} Final status: {status}")

    if status == "failed":
        sys.exit(1)


if __name__ == "__main__":
    main()
