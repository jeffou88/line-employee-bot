import os
import re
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
import anthropic

app = Flask(__name__)

configuration = Configuration(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN"])
handler = WebhookHandler(os.environ["LINE_CHANNEL_SECRET"])
claude = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# ── 關鍵字對照表，直接修改這裡新增常見問答 ──────────────────────────
FAQ = {
    # 薪資 / 人資
    r"薪水|薪資|發薪": "薪資每月 5 日發放，若遇假日則提前至最近工作日。如有疑問請聯絡人資部（分機 101）。",
    r"請假|休假|特休": "請假流程：登入 HR 系統 → 選擇假別 → 填寫時段 → 主管審核。特休天數可在系統首頁查詢。",
    r"加班|加班費": "加班須事前填寫加班申請單，並經主管核准。加班費依勞基法計算，每月 25 日統一入帳。",

    # 公司規定
    r"上班時間|幾點上班|幾點下班": "正常上班時間為 09:00～18:00，午休 12:00～13:00。彈性上班族請依個人核定時段為主。",
    r"國定假日|公假|補班": "國定假日依政府公告，補班資訊會提前在公司群組公告，請留意通知。",

    # IT
    r"wifi|wi-fi|網路密碼|無線網路": "辦公室 Wi-Fi：\n  網路名稱：CompanyOffice\n  密碼：請向 IT 部門索取（分機 201）",
    r"印表機|列印|打印": "印表機位於 3 樓茶水間，驅動程式安裝包請至內部共享資料夾 \\\\fileserver\\IT\\Printer 下載。",
    r"電腦壞|當機|藍屏|系統問題": "請立即聯繫 IT 支援：分機 201 或 it-support@company.com，描述問題並提供設備編號。",

    # 行政
    r"停車|停車位|車位": "員工停車位需事先申請，請填寫停車申請表交至行政部（分機 301）。訪客停車請至 B2 訪客區。",
    r"快遞|包裹|收件": "公司收件地址：[請填寫公司地址]。包裹到達後行政部會以 LINE 通知本人領取。",
}

SYSTEM_PROMPT = """你是公司內部的 HR 助理機器人，專門回答員工的工作相關問題。
回答請簡潔、友善，使用繁體中文。
如果問題超出你的知識範圍或需要個人資料查詢，請建議員工直接聯繫相關部門。
不要回答與工作無關的問題，例如政治、宗教等敏感話題。"""


def match_faq(text: str) -> str | None:
    for pattern, answer in FAQ.items():
        if re.search(pattern, text):
            return answer
    return None


def ask_claude(user_message: str) -> str:
    response = claude.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=512,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_message}],
    )
    return response.content[0].text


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

    # 1. 先比對 FAQ 關鍵字
    reply_text = match_faq(user_text)

    # 2. 沒有命中才呼叫 Claude AI
    if reply_text is None:
        try:
            reply_text = ask_claude(user_text)
        except Exception:
            reply_text = "抱歉，目前 AI 服務暫時無法使用，請稍後再試或直接聯繫相關部門。"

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


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
