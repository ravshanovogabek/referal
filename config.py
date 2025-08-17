import os

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = list(map(int, os.getenv("ADMIN_IDS", "").split(",")))

REF_BONUS_COUNT = int(os.getenv("REF_BONUS_COUNT", 5))
BONUS_TEXT = os.getenv("BONUS_TEXT", "🎉 Tabriklaymiz! Siz {count} ta odam taklif qildingiz va bonus oldingiz!")
BASE_URL = os.getenv("BASE_URL")
