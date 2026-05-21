import os
import re
import csv
import time
import requests
from flask import Flask, request, abort
from linebot.v3 import WebhookHandler
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    ReplyMessageRequest,
    TextMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent

app = Flask(__name__)

configuration = Configuration(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"])
handler = WebhookHandler(os.environ["LINE_CHANNEL_SECRET"])

# ── Google Sheets 設定 ────────────────────────────────────────────
# 將您的 Google Sheet 發布為 CSV 後，把網址貼在這裡
SHEET_CSV_URL = os.environ.get("SHEET_CSV_URL", "")

# 快取：每 5 分鐘重新讀取一次
_faq_cache = []
_cache_time = 0
CACHE_TTL = 300  # 秒


def load_faq() -> list[dict]:
    """從 Google Sheets CSV 載入問答資料，並快取 5 分鐘"""
    global _faq_cache, _cache_time
    now = time.time()
    if _faq_cache and (now - _cache_time) < CACHE_TTL:
        return _faq_cache

    if not SHEET_CSV_URL:
        return []

    try:
        resp = requests.get(SHEET_CSV_URL, timeout=10)
        resp.encoding = "utf-8"
        lines = resp.text.splitlines()
        reader = csv.DictReader(lines)
        rows = []
        for row in reader:
            keywords = row.get("關鍵字", "").strip()
            answer = row.get("答案", "").strip()
            if keywords and answer:
                rows.append({"keywords": keywords, "answer": answer})
        _faq_cache = rows
        _cache_time = now
        print(f"[FAQ] 載入 {len(rows)} 筆問答資料")
    except Exception as e:
        print(f"[FAQ] 載入失敗：{e}")

    return _faq_cache


def match_faq(text: str) -> str | None:
    """比對使用者訊息與關鍵字，回傳對應答案"""
    faq = load_faq()
    for item in faq:
        # 關鍵字欄位支援逗號分隔多個關鍵字
        keywords = [k.strip() for k in item["keywords"].split(",") if k.strip()]
        pattern = "|".join(re.escape(k) for k in keywords)
        if pattern and re.search(pattern, text):
            return item["answer"]
    return None


DEFAULT_REPLY = (
    "您好！此問題目前資料庫中沒有對應答案，\n"
    "請直接聯絡相關部門或主管，謝謝！"
)


@app.route("/callback", methods=["POST"])
def callback():
    signature = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler.handle(body, signature)
    except InvalidSignatureError:
        abort(400)
    return "OK"


@handler.add(MessageEvent, message=TextMessageContent)
def handle_message(event: MessageEvent):
    user_text = event.message.text.strip()
    reply_text = match_faq(user_text) or DEFAULT_REPLY

    with ApiClient(configuration) as api_client:
        line_bot_api = MessagingApi(api_client)
        line_bot_api.reply_message(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[TextMessage(text=reply_text)],
            )
        )


@app.route("/", methods=["GET"])
def health():
    return "LINE Bot is running!", 200


@app.route("/reload", methods=["GET"])
def reload_faq():
    """手動強制重新載入 FAQ（管理用）"""
    global _cache_time
    _cache_time = 0
    faq = load_faq()
    return f"已重新載入 {len(faq)} 筆資料", 200


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
