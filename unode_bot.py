#!/usr/bin/env python3
"""
UD Node Inc bot (udnode.com)
"""

import asyncio
import random
import string
import logging
import os
from datetime import datetime, timedelta
from io import BytesIO

from playwright.async_api import async_playwright
from telegram import Bot, Update, InputMediaPhoto
from telegram.ext import (
    Application,
    MessageHandler,
    ChatMemberHandler,
    filters,
    ContextTypes,
)
from telegram.error import TelegramError

# ─────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────
BOT_TOKEN             = os.environ.get("UDNODE_BOT_TOKEN", "9180449953:AAFrvlXNWW1yO_IYO39mi9yS7y4sciOfIGA")
POST_INTERVAL_MINUTES = int(os.environ.get("POST_INTERVAL_MINUTES", "30"))
# ─────────────────────────────────────────────────────────────────

logging.basicConfig(format="%(asctime)s [%(levelname)s] %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

known_channels: set[int] = set()
last_message_ids: dict[int, list[int]] = {}  # Maps channel_id → list of last message_ids

# ─── Name pools (grouped by ethnicity so first + last names stay consistent) ───
NAME_GROUPS = {
    "igbo": {
        "first": [
            "CHUKWUEMEKA","ADAEZE","TOCHUKWU","AMAKA","CHIDINMA","EMEKA","IFEANYI",
            "KINGSLEY","NGOZI","OBIORA","UCHE","CHIDI","IFEOMA","KELECHI","CHIAMAKA",
            "OBINNA","EKENE","CHINYERE","CHINAGOROM","ONYEKA","NNAMDI","CHIKA",
        ],
        "last": [
            "OKAFOR","NWOSU","EZE","NWACHUKWU","OKONKWO","CHUKWU","DIKE","MADUKA",
            "NNAMDI","CHUKWUDI","ODINAKA","NNAETOO","KANU","OBI",
        ],
    },
    "yoruba": {
        "first": [
            "OLUWASEUN","BABATUNDE","FUNMI","GBENGA","JUMOKE","SOLA","TEMITOPE",
            "WUNMI","YETUNDE","ADEWALE","BUKOLA","DAMILOLA","FOLAKE","TUNDE",
            "ABIODUN","OLAMIDE","TAIWO","KEHINDE",
        ],
        "last": [
            "ADEYEMI","BALOGUN","LAWAL","QUADRI","RAJI","FADAHUNSI","IDOWU","LEKE",
            "ABIODUN","BABATOLA","DARAMOLA","ADELEKE","OGUNDIMU","SHITTU",
        ],
    },
    "hausa": {
        "first": [
            "HALIMA","ZAINAB","HAUWA","IBRAHIM","USMAN","MUSA","ALIYU","AMINU",
            "FATIMA","ABUBAKAR","SADIQ","BASHIR","MARYAM","YUSUF",
        ],
        "last": [
            "IBRAHIM","MUSA","USMAN","GARBA","HARUNA","BELLO","SANI","ABUBAKAR",
            "ALIYU","DANJUMA","LAWAL","MOHAMMED",
        ],
    },
    "general": {
        # Christian / Niger-Delta / pan-Nigerian names that pair broadly
        "first": [
            "MICHAEL","PATIENCE","QUEEN","RAPHAEL","DAVID","BLESSING","DIVINE",
            "ELISHA","FLORENCE","GRACE","HENRY","JOSEPH","GODWIN","PAUL","JOY",
            "VICTOR","LILIAN","DAMIETE",
        ],
        "last": [
            "JOHNSON","PETERS","SMITH","VINCENT","WILLIAMS","JAMES","PIUS",
            "AKPAN","EFFIONG","IMEH","EKWERRE","IDA-EREFA","BRIGGS","OSEI","EBOIGBE",
        ],
    },
}

def random_name() -> str:
    group = random.choice(list(NAME_GROUPS.values()))
    first = random.choice(group["first"]).upper()
    last = random.choice(group["last"]).upper()
    return f"{first} {last}"

def random_amount() -> int:
    pool = [
        random.randint(200_000,   999_999),
        random.randint(1_000_000, 2_999_999),
        random.randint(3_000_000, 5_000_000),
    ]
    return round(random.choice(pool) / 1_000) * 1_000

def fmt_ngn(amount: int) -> str:
    return f"{amount:,.2f}"

def fmt_ngn_full(amount: int) -> str:
    return f"{amount:,.2f} NGN"

def fmt_caption(amount: int) -> str:
    return f"{amount:,}"

def rand_ref_S() -> str:
    return "S" + "".join(random.choices(string.digits, k=8))

def rand_ref_hex(n=42) -> str:
    return "".join(random.choices("0123456789abcdef", k=n))

def rand_digits(n) -> str:
    return "".join(random.choices(string.digits, k=n))

def rand_session_id() -> str:
    return "000017" + rand_digits(24)

def transaction_time(post_time: datetime) -> datetime:
    return post_time - timedelta(minutes=random.randint(30, 60))

def fmt_date_dmy(dt: datetime) -> str:
    return dt.strftime("%d/%m/%Y")

def fmt_date_long(dt: datetime) -> str:
    days   = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    h = dt.hour % 12 or 12
    ampm = "am" if dt.hour < 12 else "pm"
    return f"{days[dt.weekday()]}, {months[dt.month-1]} {dt.day}, {dt.year}, {h}:{dt.strftime('%M')} {ampm}"

def fmt_date_short(dt: datetime) -> str:
    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    h = dt.hour % 12 or 12
    ampm = "PM" if dt.hour >= 12 else "AM"
    return f"{months[dt.month-1]} {dt.day}, {dt.year} {h}:{dt.strftime('%M')} {ampm}"

def fmt_date_uba(dt: datetime) -> str:
    days   = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    return f"{days[dt.weekday()]} {months[dt.month-1]} {dt.day:02d} {dt.year}"

def fmt_time_hms(dt: datetime) -> str:
    return dt.strftime("%H:%M:%S")

def fmt_time_hm(dt: datetime) -> str:
    return dt.strftime("%H:%M")

def fmt_gtbank_dt(dt: datetime) -> str:
    return f"{dt.day} {['January','February','March','April','May','June','July','August','September','October','November','December'][dt.month-1]} {dt.year} at {fmt_time_hm(dt)}"

def rand_at_ref() -> str:
    chars = string.ascii_letters + string.digits
    return "AT" + rand_digits(2) + "_TRF2MPT" + "".join(random.choices(chars, k=8))

def number_to_words(n: int) -> str:
    if n == 0: return "Zero"
    ones = ["","One","Two","Three","Four","Five","Six","Seven","Eight","Nine",
            "Ten","Eleven","Twelve","Thirteen","Fourteen","Fifteen","Sixteen",
            "Seventeen","Eighteen","Nineteen"]
    tens_w = ["","","Twenty","Thirty","Forty","Fifty","Sixty","Seventy","Eighty","Ninety"]
    def below1000(x):
        if x == 0: return ""
        elif x < 20: return ones[x]
        elif x < 100: return tens_w[x//10] + (" " + ones[x%10] if x%10 else "")
        else: return ones[x//100] + " Hundred" + (" " + below1000(x%100) if x%100 else "")
    parts, labels, i = [], ["","Thousand","Million","Billion"], 0
    while n > 0:
        if n % 1000: parts.append(below1000(n%1000) + (" " + labels[i] if labels[i] else ""))
        n //= 1000; i += 1
    return " ".join(reversed(parts))

def mask_account(acc: str) -> str:
    """Mask middle digits: 0812345678 → 081****678"""
    acc = str(acc).strip()
    if len(acc) <= 6:
        return acc[:2] + "****"
    return acc[:3] + "****" + acc[-3:]


def mask_account_sup(acc: str) -> str:
    """Mask middle digits with superscript asterisks for Assets MFB style:
       0812345678 → 081<sup class='asterisk'>*</sup>...678"""
    acc = str(acc).strip()
    stars = '<sup class="asterisk">*</sup>' * 3
    if len(acc) <= 6:
        return acc[:2] + stars
    return acc[:4] + stars + acc[-3:]


# ══════════════════════════════════════════════════════     ═════════
# SHARED CONSTANTS
# ════════════════════════════════════════════════════════════════
TAILWIND   = '<script src="https://cdn.tailwindcss.com"></script>'
INTER_FONT = '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">'


SENDER_BANK = "Moniepoint MFB"


OPAY_BANKS = {
    "Wema Bank PLC": "https://s3-symbol-logo.tradingview.com/wema-bank-plc--600.png",
    "PAYSTACK-TITAN": "https://i.ibb.co/fLkMFXr/paystack-logo-modified.png",
}


# ════════════════════════════════════════════════════════════════
# TEMPLATE BUILDERS
# ════════════════════════════════════════════════════════════════

# ── UBA Classic (UBA 1) ───────────────────────────────────────────────────────
def tpl_uba1(receiver: str, amount: int, tx: datetime) -> str:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Transaction Details</title>
{TAILWIND}
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
*{{font-size:14px}}
body{{font-family:'Inter',sans-serif;background:white;margin:0;padding:0}}
.border-thin{{border-bottom-width:1px!important;border-color:#000!important}}
.section-title{{font-size:16px;font-weight:600}}
</style></head>
<body class="bg-white">
<div style="width:100%;line-height:0">
  <img src="https://i.ibb.co/MkMxhN90/photo-2025-10-05-12-11-43.jpg"
       style="width:100%;height:auto;display:block;max-width:100%"
       onerror="this.style.display='none'">
</div>
<div class="max-w-4xl p-4" style="position:relative">
  <img src="https://i.ibb.co/1f3RKwzD/trba.png"
       alt=""
       style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);width:85%;max-width:520px;height:auto;opacity:0.15;z-index:0;pointer-events:none"
       onerror="this.style.display='none'">
  <div style="position:relative;z-index:1">
    <h1 class="section-title mb-2">Transaction Details:-</h1>
    <div class="border-thin mb-4"></div>
    <div class="space-y-3 mb-6">
      <div><span class="font-semibold">Date:</span> {fmt_date_uba(tx)}</div>
      <div><span class="font-semibold">Time:</span> {fmt_time_hms(tx)}</div>
      <div><span class="font-semibold">Reference:</span> {rand_ref_S()}</div>
      <div><span class="font-semibold">Amount:</span> {fmt_ngn_full(amount)}</div>
      <div><span class="font-semibold">Status:</span> SUCCESSFUL</div>
      <div><span class="font-semibold">Type:</span> Credit</div>
    </div>
    <h2 class="section-title mb-2">Accounts Details:-</h2>
    <div class="border-thin mb-4"></div>
    <div><span class="font-semibold">Narration:</span> TNF-UD Node Inc/Transfer/ To {receiver}</div>
  </div>
</div>
</body></html>"""


# ── UBA Modern (UBA 2) ────────────────────────────────────────────────────────
def tpl_uba2(receiver: str, amount: int, tx: datetime) -> str:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Transaction Details</title>
{TAILWIND}
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&display=swap" rel="stylesheet">
<style>
*{{font-size:14px}}html,body{{height:100%;margin:0;padding:0}}
body{{font-family:'Inter',sans-serif}}
.border-thin{{border-bottom-width:1px!important;border-color:#000!important}}
.section-title{{font-size:16px;font-weight:600}}
</style></head>
<body class="min-h-screen bg-gradient-to-b from-[#fbfbfb] to-[#f8f8fa]">
<div style="width:100%;line-height:0">
  <img src="https://i.ibb.co/n8P6m7J2/topp.jpg"
       style="width:100%;height:auto;display:block;max-width:100%"
       onerror="this.style.display='none'">
</div>
<div class="max-w-4xl p-4 mx-auto">
  <h1 class="section-title mb-2">Transaction Details:-</h1>
  <div class="border-thin mb-4"></div>
  <div class="space-y-3 mb-6">
    <div><span class="font-semibold">Date:</span> {fmt_date_uba(tx)}</div>
    <div><span class="font-semibold">Time:</span> {fmt_time_hms(tx)}</div>
    <div><span class="font-semibold">Reference:</span> {rand_ref_S()}</div>
    <div><span class="font-semibold">Amount:</span> {fmt_ngn_full(amount)}</div>
    <div><span class="font-semibold">Status:</span> SUCCESSFUL</div>
    <div><span class="font-semibold">Type:</span> Credit</div>
  </div>
  <h2 class="section-title mb-2">Accounts Details:-</h2>
  <div class="border-thin mb-4"></div>
  <div><span class="font-semibold">Narration:</span> TNF-UD Node Inc/Transfer/ To {receiver}</div>
</div>
<div style="width:100%;line-height:0">
  <img src="https://i.ibb.co/Pvmp72tz/photo-2025-10-05-21-15-20.jpg"
       style="width:100%;height:auto;display:block;max-width:100%"
       onerror="this.style.display='none'">
</div>
</body></html>"""


# ── Roqqu ─────────────────────────────────────────────────────────────────────
def tpl_roqqu(receiver: str, amount: int, tx: datetime) -> str:
    usdt   = round(amount / 1600, 2)
    tx_id  = random.randint(10_000_000, 99_999_999)
    months = ["January","February","March","April","May","June","July","August","September","October","November","December"]
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>Roqqu Transaction Receipt</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&display=swap" rel="stylesheet">
<style>
*{{margin:0;padding:0;box-sizing:border-box;font-size:10px}}
body{{font-family:'Inter',sans-serif;background:#fff;min-height:100vh}}
.container{{max-width:400px;margin:0 auto;padding:32px 20px 0}}
.amount-label{{color:#454545;margin-bottom:3px;font-weight:500;font-size:8px}}
.amount-value{{color:#333;font-weight:900;letter-spacing:0.5px;line-height:1.2;font-size:14px}}
.section-title{{color:#000;font-weight:700;margin-bottom:5px}}
.detail-row{{display:flex;justify-content:space-between;align-items:flex-start;padding:12px 0}}
.detail-label{{color:#666;flex-shrink:0;margin-right:16px}}
.detail-value{{color:#333;text-align:right;flex:1;word-break:break-word}}
</style></head>
<body>
<img src="https://hebbkx1anhila5yf.public.blob.vercel-storage.com/roqqu-header-w-100.jpg-gNB09nGLs4Hxbn9VtsgOHxOUq8nclB.jpeg"
     alt="Roqqu Header" style="width:100%;height:auto;display:block" onerror="this.style.display='none'">
<div class="container">
  <div style="margin-bottom:32px">
    <div class="amount-label">USDT Received</div>
    <div class="amount-value">{usdt} USDT</div>
  </div>
  <h2 class="section-title">Transaction Details</h2>
  <div style="background:#FAFAFA;padding:5px;border-radius:6px">
    <div class="detail-row"><span class="detail-label">ID</span><span class="detail-value">{tx_id}</span></div>
    <div class="detail-row"><span class="detail-label">Amount</span><span class="detail-value">{usdt} USDT</span></div>
    <div class="detail-row"><span class="detail-label">Type</span><span class="detail-value">USDT Received</span></div>
    <div class="detail-row"><span class="detail-label">Description</span><span class="detail-value">Received {usdt}3200 USDT from transfer</span></div>
    <div class="detail-row"><span class="detail-label">Transaction date</span><span class="detail-value">{months[tx.month-1]} {tx.day}, {tx.year}</span></div>
  </div>
  <img src="https://hebbkx1anhila5yf.public.blob.vercel-storage.com/roqqu-footer-w-100.jpg-7boq5JInokxi7bRQmcdVOHw19dEjxy.jpeg"
       alt="Roqqu Footer" style="width:100%;height:auto;display:block;margin-top:32px" onerror="this.style.display='none'">
</div>
</body></html>"""


# ── Roqqu App (mobile app receipt, light/dark) ────────────────────────────────
# CSS copied verbatim from the original Roqqu generator (receipt styles only).
ROQQU_APP_CSS = """
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body { font-family: "Open Sans", sans-serif; background: #f5f5f5; min-height: 100vh; -webkit-font-smoothing: antialiased; }
        .container { max-width: calc(600px); margin: 0 auto; min-height: 100vh; }
        .receipt-view { display: none; background: #f5f5f5; min-height: 100vh; }
        .receipt-view.show { display: block; }

        .light-receipt { background: #fff; }
        .light-receipt .receipt-header { display: flex; align-items: center; padding: 16px 20px; background: #fff; }
        .light-receipt .back-btn { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; background: none; border: none; cursor: pointer; }
        .light-receipt .back-btn svg { width: 20px; height: 20px; color: #1a1a1a; }
        .light-receipt .header-title { flex: 1; text-align: center; font-size: 17px; font-weight: 600; color: #1a1a1a; margin-right: 32px; }
        .light-receipt .receipt-content { padding: 20px; background: #fff; }
        .light-receipt .crypto-logo-section { text-align: center; margin-bottom: 16px; }
        .light-receipt .crypto-logo { width: calc(80px); height: calc(80px); border-radius: 50%; margin: 0 auto; background: #e1e0e0; object-fit: contain; padding: 8px; display: block; }
        .light-receipt .amount-display { text-align: center; margin-bottom: 6px; }
        .light-receipt .amount-value { font-size: 28px; font-weight: 900; color: #1a1a1a; }
        .light-receipt .date-display { text-align: center; font-size: 14px; color: #888; margin-bottom: 24px; }
        .light-receipt .share-buttons-container { width: 100%; max-width: 1700px; margin: 0 auto; }
        .light-receipt .share-buttons-img { width: 100%; height: auto; transform: scale(1.1); margin-bottom: 10PX; border-radius: 16px; display: block; }
        .light-receipt .description-card { background: #f5f5f5; margin-left: -3px; margin-right: -3px; border-radius: 16px; padding: 18px 20px; margin-bottom: 16px; }
        .light-receipt .description-label { font-size: 13px; color: #888; margin-bottom: 6px; }
        .light-receipt .description-value { font-size: 13px; font-weight: 500; color: #1a1a1a; }
        .light-receipt .details-card { background: #f5f5f5; margin-left: -3px; margin-right: -3px; border-radius: 16px; padding: 6px 0; }
        .light-receipt .detail-row { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid #f0eeee; }
        .light-receipt .detail-row:last-child { border-bottom: none; }
        .light-receipt .detail-label { font-size: 14px; color: #888; }
        .light-receipt .detail-value { font-size: 14px; font-weight: 600; color: #1a1a1a; text-align: right; }

        .dark-receipt { background: #0a0b0d; }
        .dark-receipt .receipt-header { display: flex; align-items: center; padding: 16px 20px; background: #0a0b0d; }
        .dark-receipt .back-btn { width: 32px; height: 32px; display: flex; align-items: center; justify-content: center; background: none; border: none; cursor: pointer; }
        .dark-receipt .back-btn svg { width: 20px; height: 20px; color: #fff; }
        .dark-receipt .header-title { flex: 1; text-align: center; font-size: 17px; font-weight: 600; color: #fff; margin-right: 32px; }
        .dark-receipt .receipt-content { padding: 20px; background: #0a0b0d; }
        .dark-receipt .crypto-logo-section { text-align: center; margin-bottom: 16px; }
        .dark-receipt .crypto-logo { width: calc(80px); height: calc(80px); border-radius: 50%; margin: 0 auto; background: #373A3F; object-fit: contain; padding: 8px; display: block; }
        .dark-receipt .amount-display { text-align: center; margin-bottom: 6px; }
        .dark-receipt .amount-value { font-size: 28px; font-weight: 800; color: #fff; }
        .dark-receipt .date-display { text-align: center; font-size: 14px; color: #888; margin-bottom: 24px; }
        .dark-receipt .share-buttons-container { width: 100%; max-width: 1700px; margin: 0 auto; }
        .dark-receipt .share-buttons-img { width: 100%; height: auto; transform: scale(1.1); margin-bottom: 10PX; border-radius: 16px; display: block; }
        .dark-receipt .description-card { background: #14151a; border-radius: 16px; margin-left: -3PX; margin-right: -3PX; padding: 18px 20px; margin-bottom: 16px; }
        .dark-receipt .description-label { font-size: 13px; color: #888; margin-bottom: 6px; }
        .dark-receipt .description-value { font-size: 13px; font-weight: 500; color: #fff; }
        .dark-receipt .details-card { background: #14151a; margin-left: -3PX; margin-right: -3PX; border-radius: 16px; padding: 6px 0; }
        .dark-receipt .detail-row { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px; border-bottom: 1px solid #131313; }
        .dark-receipt .detail-row:last-child { border-bottom: none; }
        .dark-receipt .detail-label { font-size: 14px; color: #888; }
        .dark-receipt .detail-value { font-size: 14px; font-weight: 400; color: #fff; text-align: right; }
"""

ROQQU_SHARE_IMG = {
    "light": "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/Roqqu%20Light%20Sahre%20button-VOruesCeRGuzRqzOwlkoicSZXm85UY.jpg",
    "dark":  "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/Roqqu%20Dark%20Share%20button-TMptDnr04cv3dZtAzQSmCm6eWfi7tg.jpg",
}


def fmt_roqqu_date(tx: datetime) -> str:
    """Matches the original JS formatDate: 'April 12, 2026 10:40 PM'."""
    months = ["January","February","March","April","May","June","July","August","September","October","November","December"]
    h = tx.hour % 12 or 12
    ampm = "PM" if tx.hour >= 12 else "AM"
    return f"{months[tx.month-1]} {tx.day}, {tx.year} {h}:{tx.minute:02d} {ampm}"


def tpl_roqqu_app(receiver: str, amount: int, tx: datetime, theme: str = "light") -> str:
    usdt        = round(amount / 1600, 2)
    usdt_str    = f"{usdt:g}"
    usdt_6dp    = f"{usdt:.6f}"
    tx_id       = "101" + "".join(random.choices("0123456789", k=6))
    date_str    = fmt_roqqu_date(tx)
    back_color  = "#1a1a1a" if theme == "light" else "#fff"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Roqqu Receipt</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Open+Sans:ital,wght@0,300..800;1,300..800&display=swap" rel="stylesheet">
    <script type="module" src="https://unpkg.com/ionicons@7.1.0/dist/ionicons/ionicons.esm.js"></script>
    <script nomodule src="https://unpkg.com/ionicons@7.1.0/dist/ionicons/ionicons.js"></script>
    <style>{ROQQU_APP_CSS}</style>
</head>
<body>
    <div class="container">
        <div class="receipt-view {theme}-receipt show">
            <div class="receipt-header">
                <button class="back-btn">
                    <ion-icon name="chevron-back-outline" style="font-size: 24px; color: {back_color};"></ion-icon>
                </button>
                <span class="header-title">Transaction detail</span>
            </div>

            <div class="receipt-content">
                <div class="crypto-logo-section">
                    <img class="crypto-logo" src="https://www.coinmetro.com/_next/static/media/USDT.e5b6b9e8.svg" alt="Crypto">
                </div>

                <div class="amount-display">
                    <span class="amount-value">{usdt_str} USDT</span>
                </div>

                <div class="date-display">{date_str}</div>

                <div class="share-buttons-container">
                    <img src="{ROQQU_SHARE_IMG[theme]}" alt="Share Buttons" class="share-buttons-img">
                </div>

                <div class="description-card">
                    <div class="description-label">Description</div>
                    <div class="description-value">Received {usdt_6dp} USDT from transfer</div>
                </div>

                <div class="details-card">
                    <div class="detail-row">
                        <span class="detail-label">ID</span>
                        <span class="detail-value">{tx_id}</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Amount</span>
                        <span class="detail-value">{usdt_str} USDT</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Type</span>
                        <span class="detail-value">USDT Received</span>
                    </div>
                    <div class="detail-row">
                        <span class="detail-label">Transaction date</span>
                        <span class="detail-value">{date_str}</span>
                    </div>
                </div>
            </div>
        </div>
    </div>
</body>
</html>"""


def tpl_roqqu_app_any(receiver: str, amount: int, tx: datetime) -> str:
    """Roqqu App counts as one template; the light/dark theme is picked 50/50 here."""
    theme = random.choice(["light", "dark"])
    logger.info(f"🎨 Roqqu App theme: {theme.title()}")
    return tpl_roqqu_app(receiver, amount, tx, theme=theme)


# ── Binance ───────────────────────────────────────────────────────────────────
BINANCE_NETWORK = "TRON (TRC20)"
BINANCE_ACCOUNTS = ["Funding Account", "Spot Account"]
_HEX = "0123456789abcdef"
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def binance_address(network: str) -> str:
    if "TRC20" in network or "TRON" in network:
        return "T" + "".join(random.choices(_B58, k=33))
    if "Solana" in network:
        return "".join(random.choices(_B58, k=44))
    if "Bitcoin" in network:
        return "bc1q" + "".join(random.choices(_HEX, k=38))
    return "0x" + "".join(random.choices(_HEX, k=40))


def tpl_binance(receiver: str, amount: int, tx: datetime, theme: str = "dark") -> str:
    body_bg  = "#fff" if theme == "light" else "#0B0E11"
    usdt     = round(amount / 1600, 2)
    network  = BINANCE_NETWORK
    account  = random.choice(BINANCE_ACCOUNTS)
    address  = binance_address(network)
    tx_hash  = "".join(random.choices(_HEX, k=64))
    time_str = tx.strftime("%Y-%m-%d %H:%M:%S")
    copy_svg = ('<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Binance - Deposit Details</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap" rel="stylesheet">
    <script>
        tailwind.config = {{
            theme: {{
                extend: {{
                    fontFamily: {{ 'sans': ['Inter', 'sans-serif'] }},
                    colors: {{
                        binbg: '#0B0E11',
                        bincard: '#1E2329',
                        bingray: '#848E9C',
                        bingreen: '#0ECB81',
                        binyellow: '#FCD535',
                        binborder: '#2B3139',
                    }}
                }}
            }}
        }}
    </script>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; -webkit-font-smoothing: antialiased; }}
        body {{ font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; background-color: {body_bg}; }}
        ::-webkit-scrollbar {{ width: 0; }}
        body.dark .receipt-bg {{ background-color: #0B0E11; }}
        body.dark .receipt-title {{ color: #fff; }}
        body.dark .receipt-qty-label {{ color: #848E9C; }}
        body.dark .receipt-qty-val {{ color: #fff; }}
        body.dark .receipt-label {{ color: #848E9C; }}
        body.dark .receipt-value {{ color: #fff; }}
        body.dark .receipt-btn-border {{ border-color: #2B3139; color: #fff; }}
        body.dark .receipt-back svg {{ stroke: #fff; }}
        body.dark .receipt-copy svg {{ stroke: #848E9C; }}
        body.dark .succeeded-pill {{ background-color: #0B0E11; }}
        body.light .receipt-bg {{ background-color: #fff; }}
        body.light .receipt-title {{ color: #1E2329; }}
        body.light .receipt-qty-label {{ color: #848E9C; }}
        body.light .receipt-qty-val {{ color: #1E2329; }}
        body.light .receipt-label {{ color: #848E9C; }}
        body.light .receipt-value {{ color: #1E2329; }}
        body.light .receipt-btn-border {{ border-color: #EAECEF; color: #1E2329; }}
        body.light .receipt-back svg {{ stroke: #1E2329; }}
        body.light .receipt-copy svg {{ stroke: #AEB4BC; }}
        body.light .succeeded-pill {{ background-color: #FFF; }}
        .receipt-view {{ display: flex; }}
    </style>
</head>
<body class="{theme}">
    <div class="receipt-view receipt-bg" style="max-width: 430px; margin: 0 auto; min-height: 100vh; flex-direction: column;">

        <!-- Top Bar -->
        <div class="flex items-center px-5 receipt-bg" style="padding-top: 16px; padding-bottom: 14px;">
            <button class="mr-4 receipt-back">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/>
                </svg>
            </button>
            <span class="receipt-title font-semibold text-base flex-1 text-center" style="margin-right: 24px;">Deposit Details</span>
        </div>

        <!-- Quantity Section -->
        <div class="flex flex-col items-center receipt-bg" style="padding: 28px 24px 32px;">
            <p class="receipt-qty-label text-sm mb-2">Quantity</p>
            <p class="receipt-qty-val font-bold mb-3" style="font-size: 28px; letter-spacing: -0.5px;">{usdt} USDT</p>
            <div class="succeeded-pill inline-flex items-center gap-1.5 px-3 py-1.5" style="border-radius: 20px;">
                <svg width="18" height="18" viewBox="0 0 18 18" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <circle cx="9" cy="9" r="8" fill="rgba(14,203,129,0.15)" stroke="#0ECB81" stroke-width="1.5"/>
                    <path d="M5.5 9.2L7.8 11.5L12.5 6.5" stroke="#0ECB81" stroke-width="1" stroke-linecap="round" stroke-linejoin="round"/>
                </svg>
                <span style="color: #0ECB81; font-size: 13px; font-weight: 600; letter-spacing: 0.01em;">Succeeded</span>
            </div>
        </div>

        <!-- Details Section -->
        <div class="px-6" style="padding-top: 16px;">
            <div class="flex justify-between items-center" style="padding: 16px 0;">
                <span class="receipt-label text-sm">Deposit Account</span>
                <span class="receipt-value text-sm font-medium text-right">{account}</span>
            </div>
            <div class="flex justify-between items-center" style="padding: 16px 0;">
                <span class="receipt-label text-sm">Chain Type</span>
                <span class="receipt-value text-sm font-medium text-right">{network}</span>
            </div>
            <div class="flex justify-between items-center" style="padding: 16px 0;">
                <span class="receipt-label text-sm">Time</span>
                <span class="receipt-value text-sm font-medium text-right">{time_str}</span>
            </div>
            <div class="flex justify-between items-start" style="padding: 16px 0;">
                <span class="receipt-label text-sm flex-shrink-0" style="margin-right: 20px;">Deposit Address</span>
                <div class="flex items-start gap-1.5">
                    <span class="receipt-value text-sm font-medium text-right break-all" style="line-height: 1.65; max-width: 220px; filter: blur(4px); user-select: none;">{address}</span>
                    <button class="receipt-copy flex-shrink-0 mt-0.5">{copy_svg}</button>
                </div>
            </div>
            <div class="flex justify-between items-start" style="padding: 16px 0;">
                <span class="receipt-label text-sm flex-shrink-0" style="margin-right: 20px;">Transaction Hash</span>
                <div class="flex items-start gap-1.5">
                    <span class="receipt-value text-sm font-medium text-right break-all" style="line-height: 1.65; max-width: 220px; filter: blur(4px); user-select: none;">{tx_hash}</span>
                    <button class="receipt-copy flex-shrink-0 mt-0.5">{copy_svg}</button>
                </div>
            </div>
        </div>

        <div class="flex-1"></div>

        <div class="px-6" style="padding-bottom: 44px;">
            <button class="receipt-btn-border w-full py-3.5 rounded-full font-semibold text-sm" style="background: transparent; border-width: 1.5px; border-style: solid;">
                View in Blockchain Explorer
            </button>
        </div>
    </div>
</body>
</html>"""


def tpl_binance_light(receiver: str, amount: int, tx: datetime) -> str:
    return tpl_binance(receiver, amount, tx, theme="light")



# ── Kuda ──────────────────────────────────────────────────────────────────────
def tpl_kuda(receiver: str, amount: int, tx: datetime, kuda_acct: str = "9720396770") -> str:
    months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    paid_date = f"{months[tx.month-1]} {tx.day}, {tx.year}"
    h = tx.hour % 12 or 12
    ampm = "PM" if tx.hour >= 12 else "AM"
    paid_time = f"{h}:{tx.strftime('%M')} {ampm}"
    seg = [8, 4, 4, 4, 12]
    tx_ref = "ITR-" + "-".join("".join(random.choices("0123456789abcdef", k=n)) for n in seg)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Lato:ital,wght@0,100;0,300;0,400;0,700;0,900;1,100;1,300;1,400;1,700;1,900&display=swap" rel="stylesheet">
    <title>Kuda</title>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            font-family: "Lato", sans-serif;
            background-color: #FFFFFF;
        }}

        .container {{
            max-width: 400px;
            margin: 0 auto;
            background: white;
            min-height: 100vh;
        }}

        .header img {{
            width: 100%;
            display: block;
        }}

        .details {{
            padding: 10px;
        }}

        .amount-section {{
            text-align: center;
            margin-bottom: 0px;
        }}

        .detail-row {{
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            padding: 8px 0;
            border-bottom: 1.3px solid #CACACA;
        }}

        .detail-label {{
            color: #AAAAAA;
            font-size: 10px;
            flex: 1;
        }}

        .detail-value {{
            text-align: right;
            flex: 1;
            font-size: 10px;
            color: #000;
            font-weight: 450;
        }}

        .detail-value .sub-text {{
            color: #999;
            font-size: 10px;
            display: block;
            margin-top: 2px;
        }}

        .sub-text {{
            font-weight: normal;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <img src="https://i.ibb.co/mCzs4NRm/Kuda-Header.jpg" alt="" srcset="" width="100%">
        </div>

        <div class="details">
            <div class="amount-section">
                <div class="amount-label" style="font-size: 10px; font-weight: 600;">Transaction Amount</div>
                <div class="amount" style="font-size: 14px; font-weight: 1000;">₦{fmt_ngn(amount)}</div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Beneficiary Details</div>
                <div class="detail-value">
                    <span>{receiver}</span>
                    <span class="sub-text">Kuda | <span>{mask_account(kuda_acct)}</span></span>
                </div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Sender Details</div>
                <div class="detail-value">
                    <span>UD Node Inc</span>
                    <span class="sub-text">Kuda | <span>{mask_account("10121")}</span></span>
                </div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Paid On</div>
                <div class="detail-value">
                    <span>{paid_date}</span>
                    <span class="sub-text">{paid_time}</span>
                </div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Fees</div>
                <div class="detail-value">₦0.00</div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Description</div>
                <div class="detail-value">Transfer from UD Node Inc</div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Transaction Reference</div>
                <div class="detail-value">{tx_ref}</div>
            </div>

            <div class="detail-row">
                <div class="detail-label">Payment Type</div>
                <div class="detail-value">Local Funds Transfer</div>
            </div>
        </div>

        <div class="footer">
            <img src="https://i.ibb.co/rRTcWN4g/photo-5877306125311479666-w.jpg" alt="" srcset="" width="100%">
        </div>
    </div>
</body>
</html>"""


# ── FairMoney ─────────────────────────────────────────────────────────────────
FAIRMONEY_SENDER_BANKS = ["PAYSTACK-TITAN", "Moniepoint", "OPAY", "Palmpay", "Wema Bank"]


def tpl_fairmoney(receiver: str, amount: int, tx: datetime, fm_acct: str = "2001499853") -> str:
    months = ["January","February","March","April","May","June","July",
              "August","September","October","November","December"]
    h = tx.hour % 12 or 12
    ampm = "PM" if tx.hour >= 12 else "AM"
    date_time = f"{tx.day} {months[tx.month-1]} {tx.year}, {h}:{tx.strftime('%M')} {ampm}"
    transaction_id = "940" + str(random.randint(100000, 999999))
    sender_name = "UD Node Inc"
    sender_bank = random.choice(FAIRMONEY_SENDER_BANKS)
    sender_acct = rand_digits(10)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>FairMoney Receipt</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <script type="module" src="https://unpkg.com/ionicons@7.1.0/dist/ionicons/ionicons.esm.js"></script>
    <script nomodule src="https://unpkg.com/ionicons@7.1.0/dist/ionicons/ionicons.js"></script>
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        body {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background: #f5f5f5;
            min-height: 100vh;
            -webkit-font-smoothing: antialiased;
        }}

        .container {{
            width: calc(100%);
            max-width: calc(420px);
            margin: 0 auto;
        }}

        /* ==================== RECEIPT STYLES ==================== */
        .receipt-view {{
            display: block;
            background: #fff;
            min-height: 100vh;
        }}

        .receipt-header {{
            display: flex;
            align-items: center;
            padding: 16px 20px;
            background: #fff;
        }}

        .back-btn {{
            width: 40px;
            height: 40px;
            border: none;
            background: transparent;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
        }}

        .back-btn ion-icon {{
            font-size: 24px;
            color: #1a1a1a;
        }}

        .receipt-content {{
            padding: 0 20px;
            margin-bottom: 0;
        }}

        /* Main Card */
        .main-card {{
            width: calc(100% - 0px);
            background: #fff;
            border-radius: 16px;
            border: 1px solid #e8e8e8;
            padding: 20px;
            margin-bottom: 0;
        }}

        .card-top {{
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 4px;
        }}

        .amount {{
            font-size: 19px;
            font-weight: 700;
            color: #1a1a1a;
            margin-bottom: 5PX;
        }}

        .bank-icon {{
            width: 50px;
            height: 50px;
            background: #f5f5f5;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
        }}

        .bank-icon img {{
            width: 28px;
            height: 28px;
            color: #666;
        }}

        .from-name {{
            font-size: 16px;
            font-weight: 700;
            color: #1a1a1a;
            margin-bottom: 4px;
        }}

        .date-time {{
            font-size: 13px;
            color: #888;
            margin-bottom: 16px;
        }}

        .status-badge {{
            display: inline-flex;
            align-items: center;
            gap: 6px;
            color: #3bb54a;
            font-size: 14px;
            font-weight: 600;
            margin-bottom: 5px;
        }}

        .status-badge svg {{
            width: 15px;
            height: 15px;
        }}

        .divider {{
            height: 1px;
            background: #e8e8e8;
            margin: 16px 0;
        }}

        .section-title {{
            font-size: 14px;
            font-weight: 600;
            color: #333;
            margin-bottom: 16px;
        }}

        .detail-row {{
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 14px;
        }}

        .detail-row:last-child {{
            margin-bottom: 0;
        }}

        .detail-label {{
            font-size: 14px;
            color: #666;
        }}

        .detail-value {{
            font-size: 14px;
            color: #1a1a1a;
            font-weight: 500;
            text-align: right;
            display: flex;
            align-items: center;
            gap: 8px;
        }}

        .copy-icon {{
            width: 15px;
            height: 15px;
            color: #3bb54a;
            cursor: pointer;
        }}

        .notes-section {{
            margin-top: 16px;
        }}

        .notes-title {{
            font-size: 14px;
            font-weight: 600;
            color: #333;
            margin-bottom: 8px;
        }}

        .notes-text {{
            font-size: 14px;
            color: #666;
        }}

        /* Bottom Image */
        .bottom-image-container {{
            width: calc(100% - 0px);
            margin: 0;
            padding: 0 4px;
            height: auto;
            transform: translateY(-50px);
        }}

        .bottom-image {{
            width: calc(100% - 0px);
            display: block;
            margin: 0;
            padding: 0;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div id="receiptView" class="receipt-view">
            <div class="receipt-header">
                <button class="back-btn">
                    <ion-icon name="arrow-back-outline"></ion-icon>
                </button>
            </div>

            <div class="receipt-content">
                <div class="main-card">
                    <div class="card-top">
                        <div>
                            <div class="amount">+N{amount:,}</div>
                            <div class="from-name">From {sender_name}</div>
                            <div class="date-time">{date_time}</div>
                        </div>
                        <div class="bank-icon">
                            <img src="https://i.postimg.cc/pLrvtnrx/bank.jpg">
                        </div>
                    </div>

                    <div class="status-badge">
                        <span>Transaction successful</span>
                        <svg viewBox="0 0 24 24" fill="#3bb54a">
                            <circle cx="12" cy="12" r="10"/>
                            <path d="M9 12l2 2 4-4" stroke="#fff" stroke-width="2" fill="none"/>
                        </svg>
                    </div>

                    <div class="divider"></div>

                    <div class="section-title">Transaction details</div>

                    <div class="detail-row">
                        <span class="detail-label">Transaction ID</span>
                        <span class="detail-value">
                            <svg class="copy-icon" viewBox="0 0 24 24" fill="none" stroke="#3bb54a" stroke-width="2">
                                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                            </svg>
                            <span>{transaction_id}</span>
                        </span>
                    </div>

                    <div class="detail-row">
                        <span class="detail-label">Transaction type</span>
                        <span class="detail-value">Incoming Transfer</span>
                    </div>

                    <div class="detail-row">
                        <span class="detail-label">From</span>
                        <span class="detail-value">{sender_name}</span>
                    </div>

                    <div class="detail-row">
                        <span class="detail-label">Sender's bank</span>
                        <span class="detail-value">{sender_bank}&nbsp;&bull; <span style="filter: blur(4px); display: inline-block; white-space: nowrap; user-select: none;">{sender_acct}</span></span>
                    </div>

                    <div class="detail-row">
                        <span class="detail-label">To</span>
                        <span class="detail-value">{receiver.upper()}</span>
                    </div>

                    <div class="detail-row">
                        <span class="detail-label">Recipient Bank</span>
                        <span class="detail-value">FairMoney Bank&nbsp;&bull; <span style="filter: blur(4px); display: inline-block; white-space: nowrap; user-select: none;">{fm_acct}</span></span>
                    </div>

                    <div class="divider"></div>

                    <div class="notes-section">
                        <div class="notes-title">Notes</div>
                        <div class="notes-text">Transfer from {sender_name}</div>
                    </div>

                    <div class="divider"></div>
                </div>
            </div>

            <div class="bottom-image-container">
                <img src="https://i.postimg.cc/MKvmNp5q/FM-BOTTOM.jpg" alt="FairMoney Bottom" class="bottom-image">
            </div>
        </div>
    </div>
</body>
</html>"""



# ── UD Node Inc Withdrawal Page (paired with each bank receipt) ──────────────────
# Bank details shown on the withdrawal page, matched to the receipt being posted.
UDNODE_BANKS = {
    "UBA Classic": ("United Bank for Africa", None),
    "UBA Modern":  ("United Bank for Africa", None),
    "Kuda":        ("Kuda Microfinance Bank", None),
    "Sparkle":     ("Sparkle", None),
    "Sparkle App": ("Sparkle", None),
    "Access Bank": ("Access Bank", None),
    "FairMoney":   ("FairMoney Microfinance Bank", None),
    "Sterling Bank": ("Sterling Bank", None),
    "ALAT":        ("Wema Bank", None),
    "Moniepoint":  ("Moniepoint Microfinance Bank", None),
    "OPay":        ("Opay", None),
    "Zenith Bank": ("Zenith Bank Plc", None),
}

# NGN value of 1 DAI, applied to the gross amount (gross / rate = DAI).
DAI_RATE = 1445

# NGN value of 1 USDC on the UD Node withdrawal page (naira / rate = USDC).
USDC_RATE = 1500


# ── High-conversion caption variants (shuffle-rotated each post) ──────────────
# The alert headline + credited line stay fixed; the hook and CTA rotate via a
# shuffle-bag so no line repeats until its whole pool is exhausted.
CAPTION_ALERTS = [
    "<b>UD NODE JUST CREDITED A USER 💰</b>",
    "🚨 <b>Credit Alert!</b>",
    "💸 <b>Payment Confirmed!</b>",
    "✅ <b>Withdrawal Successful!</b>",
    "🔔 <b>New Credit Alert!</b>",
    "⚡ <b>Instant Payout!</b>",
    "💰 <b>Cash Out Successful!</b>",
    "🎉 <b>Another Happy Earner!</b>",
    "📥 <b>Funds Received!</b>",
]

CAPTION_HOOKS = [
    "Don't hold back any longer — what are you waiting for? 💰",
    "Your next payout could be loading right now. 🚀",
    "Thousands are cashing out daily — don't get left behind. 💵",
    "The earlier you start, the more you earn. ⏳",
    "Real people. Real payouts. Real fast. ���",
    "Stop watching others win — your turn is now. 🏆",
    "Financial freedom is one click away. 🔓",
    "Why wait for payday when you can get paid today? 💳",
    "This could be your alert tomorrow. Start now. 📈",
    "No stories, no delays — just instant payouts. ⚡",
    "Small start today, big payout tomorrow. 🌱",
    "Join the winners already smiling to the bank. 😎",
    "Opportunities like this don't wait. Neither should you. ���",
    "Your money should work as hard as you do. 💪",
]

CAPTION_CTAS = [
    "Go to <a href='https://udnode.com'>udnode.com</a> and get started today.",
    "Start earning now 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Join thousands cashing out 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Claim your spot today 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Don't miss out — visit <a href='https://udnode.com'>udnode.com</a> now.",
    "Get started in minutes 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Your journey starts here 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Take the first step 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Sign up free today 👉 <a href='https://udnode.com'>udnode.com</a>",
    "Be the next success story 👉 <a href='https://udnode.com'>udnode.com</a>",
]


class _ShuffleBag:
    """Yields items in random order with no repeats until the pool is exhausted,
    then reshuffles. Avoids repeating the last item across a reshuffle."""
    def __init__(self, items: list[str]):
        self._items = list(items)
        self._bag: list[str] = []
        self._last: str | None = None

    def draw(self) -> str:
        if not self._bag:
            self._bag = list(self._items)
            random.shuffle(self._bag)
            # Avoid back-to-back repeat when a new bag starts with the last item.
            if len(self._bag) > 1 and self._bag[-1] == self._last:
                self._bag[0], self._bag[-1] = self._bag[-1], self._bag[0]
        item = self._bag.pop()
        self._last = item
        return item


_ALERT_BAG = _ShuffleBag(CAPTION_ALERTS)
_HOOK_BAG  = _ShuffleBag(CAPTION_HOOKS)
_CTA_BAG   = _ShuffleBag(CAPTION_CTAS)


def build_caption(credited_line: str) -> str:
    """Assemble a high-conversion caption around a fixed credited line,
    rotating the alert, hook, and CTA via shuffle-bags (no repeats until
    each pool is exhausted)."""
    alert = _ALERT_BAG.draw()
    hook  = _HOOK_BAG.draw()
    cta   = _CTA_BAG.draw()
    return (
        f"{alert}\n\n"
        f"<b>{credited_line}</b>\n\n"
        f"<blockquote>{hook}</blockquote>\n\n"
        f"<b>{cta}</b>"
    )


def udnode_details_for(tpl_name: str, receiver: str, acct: str = "") -> tuple[str, str, str]:
    """Return (bank_name, account_number, account_name) matching the receipt."""
    bank, _ = UDNODE_BANKS.get(tpl_name, ("United Bank for Africa", None))
    # If no account was passed (None), generate a random one
    if not acct:
        acct = rand_digits(10)
    return bank, acct, receiver


# UD Node logo (embedded so the rendered page needs no local file).
USDC_NODE_LOGO_B64 = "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"


def tpl_udnode(amount: int, tx: datetime, bank_name: str,
                 account_number: str, account_name: str) -> str:
    """
    UD Node 'Transaction Details' (withdrawal) page, paired with a bank receipt.
    The USD amount is derived from the receipt's naira amount via USDC_RATE.
    """
    usd_str   = f"{amount / USDC_RATE:,.2f}"
    reference = "WDR-" + str(random.randint(1, 99_999)).zfill(6)
    notif_count = random.randint(1, 8)
    months    = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"]
    hour12    = tx.hour % 12 or 12
    ampm      = "AM" if tx.hour < 12 else "PM"
    date_str  = f"{months[tx.month-1]} {tx.day}, {tx.year} &middot; {hour12}:{tx.minute:02d} {ampm}"
    acct_name = " ".join(w.capitalize() for w in account_name.split())
    username = "".join(c for c in account_name.lower() if c.isalnum() or c == "_") or "user"
    if tx.hour < 12:
        greeting = "Good morning"
    elif tx.hour < 18:
        greeting = "Good afternoon"
    else:
        greeting = "Good evening"
    from html import escape

    theme = random.choice(("light", "dark"))
    page_class = "bg-page dark" if theme == "dark" else "bg-page"
    theme_color = "#070d1c" if theme == "dark" else "#f5f7fc"
    if theme == "dark":
        xmas_css = r"""/* Christmas layer (static HTML/CSS version of udnode-xmas) */
:root{--ud-xmas-red:#d8343f;--ud-xmas-green:#1f9d62;--ud-xmas-gold:#f5b731;--ud-xmas-ice:#dbe7ff}
.ud-xmas-lights{position:fixed;top:env(safe-area-inset-top,0);left:0;right:0;height:18px;z-index:58;pointer-events:none;overflow:hidden}
.ud-xmas-lights svg{display:block;height:18px;overflow:visible}
.ud-xmas-lights .wire{fill:none;stroke:rgba(219,231,255,.35);stroke-width:1.1}
.ud-xmas-lights .cap{fill:rgba(219,231,255,.45)}
.ud-xmas-lights .bulb{transform-box:fill-box;transform-origin:center;animation:ud-xmas-twinkle 2.8s ease-in-out infinite}
.ud-xmas-lights .bulb.r{fill:var(--ud-xmas-red)}.ud-xmas-lights .bulb.g{fill:var(--ud-xmas-gold)}.ud-xmas-lights .bulb.e{fill:var(--ud-xmas-green)}.ud-xmas-lights .bulb.b{fill:#5d8cf5}
@keyframes ud-xmas-twinkle{0%,100%{opacity:1;filter:drop-shadow(0 0 3px currentColor)}50%{opacity:.45;filter:none}}
.ud-xmas .ud-identity{position:relative}
.ud-xmas-hat{position:absolute;top:-11px;left:14px;width:34px;height:30px;transform:rotate(16deg);pointer-events:none;filter:drop-shadow(0 2px 2px rgba(11,29,72,.25));z-index:2}
.ud-xmas-snow{position:fixed;inset:0;z-index:50;pointer-events:none;overflow:hidden}
.ud-xmas-snow span{position:absolute;left:0;right:0;top:-100%;height:200%;background-repeat:repeat;animation:ud-xmas-fall linear infinite}
.ud-xmas-snow .s1{background-image:radial-gradient(circle at 147px 168px, rgba(242,246,255,0.75) 1px, transparent 1.6px),radial-gradient(circle at 73px 133px, rgba(242,246,255,0.75) 1.2px, transparent 1.7999999999999998px),radial-gradient(circle at 24px 264px, rgba(242,246,255,0.75) 1.3px, transparent 1.9px),radial-gradient(circle at 123px 85px, rgba(242,246,255,0.75) 1.4px, transparent 2px),radial-gradient(circle at 197px 23px, rgba(242,246,255,0.75) 1.2px, transparent 1.7999999999999998px),radial-gradient(circle at 71px 202px, rgba(242,246,255,0.75) 1px, transparent 1.6px),radial-gradient(circle at 168px 146px, rgba(242,246,255,0.75) 1px, transparent 1.6px),radial-gradient(circle at 15px 282px, rgba(242,246,255,0.75) 1.5px, transparent 2.1px),radial-gradient(circle at 36px 133px, rgba(242,246,255,0.75) 1.5px, transparent 2.1px);background-size:300px 300px;animation-duration:22s}
.ud-xmas-snow .s2{background-image:radial-gradient(circle at 79px 176px, rgba(242,246,255,0.85) 2px, transparent 2.6px),radial-gradient(circle at 282px 118px, rgba(242,246,255,0.85) 1.7px, transparent 2.3px),radial-gradient(circle at 414px 187px, rgba(242,246,255,0.85) 1.8px, transparent 2.4px),radial-gradient(circle at 230px 139px, rgba(242,246,255,0.85) 1.7px, transparent 2.3px),radial-gradient(circle at 325px 148px, rgba(242,246,255,0.85) 1.8px, transparent 2.4px),radial-gradient(circle at 33px 389px, rgba(242,246,255,0.85) 1.8px, transparent 2.4px);background-size:420px 420px;animation-duration:15s;opacity:.9}
.ud-xmas-snow .s3{background-image:radial-gradient(circle at 495px 264px, rgba(242,246,255,0.9) 2.6px, transparent 3.2px),radial-gradient(circle at 338px 225px, rgba(242,246,255,0.9) 2.9px, transparent 3.5px),radial-gradient(circle at 366px 76px, rgba(242,246,255,0.9) 2.6px, transparent 3.2px),radial-gradient(circle at 252px 51px, rgba(242,246,255,0.9) 2.4px, transparent 3px);background-size:560px 560px;animation-duration:10s;opacity:.8}
@keyframes ud-xmas-fall{from{transform:translateY(0)}to{transform:translateY(50%)}}
@media (prefers-reduced-motion:reduce){.ud-xmas-lights .bulb,.ud-xmas-snow span{animation:none}}"""
    else:
        xmas_css = r"""/* Christmas layer (static HTML/CSS version of udnode-xmas) */
:root{--ud-xmas-red:#d8343f;--ud-xmas-green:#1f9d62;--ud-xmas-gold:#f5b731;--ud-xmas-ice:#dbe7ff}
.ud-xmas-lights{position:fixed;top:env(safe-area-inset-top,0);left:0;right:0;height:18px;z-index:58;pointer-events:none;overflow:hidden}
.ud-xmas-lights svg{display:block;height:18px;overflow:visible}
.ud-xmas-lights .wire{fill:none;stroke:rgba(11,29,72,.28);stroke-width:1.1}
.ud-xmas-lights .cap{fill:rgba(11,29,72,.4)}
.ud-xmas-lights .bulb{transform-box:fill-box;transform-origin:center;animation:ud-xmas-twinkle 2.8s ease-in-out infinite}
.ud-xmas-lights .bulb.r{fill:var(--ud-xmas-red)}.ud-xmas-lights .bulb.g{fill:var(--ud-xmas-gold)}.ud-xmas-lights .bulb.e{fill:var(--ud-xmas-green)}.ud-xmas-lights .bulb.b{fill:#5d8cf5}
@keyframes ud-xmas-twinkle{0%,100%{opacity:1;filter:drop-shadow(0 0 3px currentColor)}50%{opacity:.45;filter:none}}
.ud-xmas .ud-identity{position:relative}
.ud-xmas-hat{position:absolute;top:-11px;left:14px;width:34px;height:30px;transform:rotate(16deg);pointer-events:none;filter:drop-shadow(0 2px 2px rgba(11,29,72,.25));z-index:2}
.ud-xmas-snow{position:fixed;inset:0;z-index:50;pointer-events:none;overflow:hidden}
.ud-xmas-snow span{position:absolute;left:0;right:0;top:-100%;height:200%;background-repeat:repeat;animation:ud-xmas-fall linear infinite}
.ud-xmas-snow .s1{background-image:radial-gradient(circle at 147px 168px, rgba(93,140,245,0.38) 1px, transparent 1.6px),radial-gradient(circle at 73px 133px, rgba(93,140,245,0.38) 1.2px, transparent 1.7999999999999998px),radial-gradient(circle at 24px 264px, rgba(93,140,245,0.38) 1.3px, transparent 1.9px),radial-gradient(circle at 123px 85px, rgba(93,140,245,0.38) 1.4px, transparent 2px),radial-gradient(circle at 197px 23px, rgba(93,140,245,0.38) 1.2px, transparent 1.7999999999999998px),radial-gradient(circle at 71px 202px, rgba(93,140,245,0.38) 1px, transparent 1.6px),radial-gradient(circle at 168px 146px, rgba(93,140,245,0.38) 1px, transparent 1.6px),radial-gradient(circle at 15px 282px, rgba(93,140,245,0.38) 1.5px, transparent 2.1px),radial-gradient(circle at 36px 133px, rgba(93,140,245,0.38) 1.5px, transparent 2.1px);background-size:300px 300px;animation-duration:22s}
.ud-xmas-snow .s2{background-image:radial-gradient(circle at 79px 176px, rgba(93,140,245,0.42) 2px, transparent 2.6px),radial-gradient(circle at 282px 118px, rgba(93,140,245,0.42) 1.7px, transparent 2.3px),radial-gradient(circle at 414px 187px, rgba(93,140,245,0.42) 1.8px, transparent 2.4px),radial-gradient(circle at 230px 139px, rgba(93,140,245,0.42) 1.7px, transparent 2.3px),radial-gradient(circle at 325px 148px, rgba(93,140,245,0.42) 1.8px, transparent 2.4px),radial-gradient(circle at 33px 389px, rgba(93,140,245,0.42) 1.8px, transparent 2.4px);background-size:420px 420px;animation-duration:15s;opacity:.9}
.ud-xmas-snow .s3{background-image:radial-gradient(circle at 495px 264px, rgba(93,140,245,0.45) 2.6px, transparent 3.2px),radial-gradient(circle at 338px 225px, rgba(93,140,245,0.45) 2.9px, transparent 3.5px),radial-gradient(circle at 366px 76px, rgba(93,140,245,0.45) 2.6px, transparent 3.2px),radial-gradient(circle at 252px 51px, rgba(93,140,245,0.45) 2.4px, transparent 3px);background-size:560px 560px;animation-duration:10s;opacity:.8}
@keyframes ud-xmas-fall{from{transform:translateY(0)}to{transform:translateY(50%)}}
@media (prefers-reduced-motion:reduce){.ud-xmas-lights .bulb,.ud-xmas-snow span{animation:none}}"""
    xmas_hat = r"""<svg class="ud-xmas-hat" viewBox="0 0 34 30" aria-hidden="true"><path d="M4 22 C6 12 13 4 22 3 C27 3 30 7 31 12 C27 9 24 10 22 13 C20 17 20 20 21 22 Z" fill="#d8343f"/><path d="M8 13 C12 8 17 5 22 4" stroke="rgba(255,255,255,.28)" stroke-width="1.6" fill="none" stroke-linecap="round"/><rect x="2" y="20" width="22" height="7" rx="3.5" fill="#f2f6ff"/><circle cx="30.5" cy="13" r="3.4" fill="#f2f6ff"/></svg>"""
    xmas_decor = r"""<div class="ud-xmas-lights" aria-hidden="true"><svg width="2200" height="18" viewBox="0 0 2200 18"><path class="wire" d="M0 2 Q22 10 44 2 Q66 10 88 2 Q110 10 132 2 Q154 10 176 2 Q198 10 220 2 Q242 10 264 2 Q286 10 308 2 Q330 10 352 2 Q374 10 396 2 Q418 10 440 2 Q462 10 484 2 Q506 10 528 2 Q550 10 572 2 Q594 10 616 2 Q638 10 660 2 Q682 10 704 2 Q726 10 748 2 Q770 10 792 2 Q814 10 836 2 Q858 10 880 2 Q902 10 924 2 Q946 10 968 2 Q990 10 1012 2 Q1034 10 1056 2 Q1078 10 1100 2 Q1122 10 1144 2 Q1166 10 1188 2 Q1210 10 1232 2 Q1254 10 1276 2 Q1298 10 1320 2 Q1342 10 1364 2 Q1386 10 1408 2 Q1430 10 1452 2 Q1474 10 1496 2 Q1518 10 1540 2 Q1562 10 1584 2 Q1606 10 1628 2 Q1650 10 1672 2 Q1694 10 1716 2 Q1738 10 1760 2 Q1782 10 1804 2 Q1826 10 1848 2 Q1870 10 1892 2 Q1914 10 1936 2 Q1958 10 1980 2 Q2002 10 2024 2 Q2046 10 2068 2 Q2090 10 2112 2 Q2134 10 2156 2 Q2178 10 2200 2 Q2222 10 2244 2"/><rect class="cap" x="20.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="22" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.00s"/><rect class="cap" x="64.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="66" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.37s"/><rect class="cap" x="108.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="110" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.74s"/><rect class="cap" x="152.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="154" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.11s"/><rect class="cap" x="196.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="198" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.48s"/><rect class="cap" x="240.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="242" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.85s"/><rect class="cap" x="284.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="286" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.22s"/><rect class="cap" x="328.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="330" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.59s"/><rect class="cap" x="372.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="374" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.16s"/><rect class="cap" x="416.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="418" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.53s"/><rect class="cap" x="460.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="462" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.90s"/><rect class="cap" x="504.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="506" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.27s"/><rect class="cap" x="548.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="550" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.64s"/><rect class="cap" x="592.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="594" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.01s"/><rect class="cap" x="636.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="638" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.38s"/><rect class="cap" x="680.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="682" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.75s"/><rect class="cap" x="724.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="726" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.32s"/><rect class="cap" x="768.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="770" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.69s"/><rect class="cap" x="812.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="814" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.06s"/><rect class="cap" x="856.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="858" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.43s"/><rect class="cap" x="900.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="902" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.80s"/><rect class="cap" x="944.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="946" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.17s"/><rect class="cap" x="988.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="990" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.54s"/><rect class="cap" x="1032.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1034" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.11s"/><rect class="cap" x="1076.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1078" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.48s"/><rect class="cap" x="1120.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="1122" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.85s"/><rect class="cap" x="1164.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="1166" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.22s"/><rect class="cap" x="1208.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1210" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.59s"/><rect class="cap" x="1252.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1254" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.96s"/><rect class="cap" x="1296.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="1298" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.33s"/><rect class="cap" x="1340.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="1342" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.70s"/><rect class="cap" x="1384.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1386" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.27s"/><rect class="cap" x="1428.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1430" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.64s"/><rect class="cap" x="1472.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="1474" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.01s"/><rect class="cap" x="1516.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="1518" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.38s"/><rect class="cap" x="1560.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1562" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.75s"/><rect class="cap" x="1604.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1606" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.12s"/><rect class="cap" x="1648.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="1650" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.49s"/><rect class="cap" x="1692.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="1694" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.06s"/><rect class="cap" x="1736.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1738" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.43s"/><rect class="cap" x="1780.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1782" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.80s"/><rect class="cap" x="1824.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="1826" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.17s"/><rect class="cap" x="1868.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="1870" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.54s"/><rect class="cap" x="1912.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="1914" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.91s"/><rect class="cap" x="1956.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="1958" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.28s"/><rect class="cap" x="2000.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="2002" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-2.65s"/><rect class="cap" x="2044.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="2046" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.22s"/><rect class="cap" x="2088.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb b" cx="2090" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.59s"/><rect class="cap" x="2132.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb r" cx="2134" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-0.96s"/><rect class="cap" x="2176.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb g" cx="2178" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.33s"/><rect class="cap" x="2220.4" y="5" width="3.2" height="2.4" rx=".6"/><ellipse class="bulb e" cx="2222" cy="10.6" rx="2.6" ry="3.6" style="animation-delay:-1.70s"/></svg></div><div class="ud-xmas-snow" aria-hidden="true"><span class="s1"></span><span class="s2"></span><span class="s3"></span></div>"""
    return rf"""<!DOCTYPE html>
<html lang="en" class="{page_class} ud-xmas">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
    <meta name="theme-color" content="{theme_color}">
    <meta name="color-scheme" content="{theme}">
    <style>html.dark {{ background-color: #070d1c; color-scheme: dark; }}</style>
    <meta name="description" content="UD Node: hash, spin and grow your USDC rewards in one clear, secure wallet.">
    <title>Transaction Details - UD Node</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <style>
:root {{
  --ud-blue: #2463e8;
  --ud-fill: #2463e8;
  --ud-blue-strong: #1748c0;
  --ud-blue-soft: #e8efff;
  --ud-blue-tint: #f2f6ff;
  --ud-navy: #0b1d48;
  --ud-navy-2: #12296a;
  --ud-mint: #19b37a;
  --ud-amber: #f5b53d;
  --ud-red: #c9302f;
  --ud-bg: #f5f7fc;
  --ud-surface: #ffffff;
  --ud-surface-2: #f1f4fa;
  --ud-field: #f2f4f8;
  --ud-line: #e4e9f2;
  --ud-text: #0d1630;
  --ud-muted: #5b677e;
  --ud-faint: #7d879c;
  --ud-on-blue: #ffffff;
  --ud-art-bg: #ffffff;
  --ud-radius-s: 12px;
  --ud-radius: 20px;
  --ud-radius-l: 28px;
  --ud-shadow: 0 1px 2px rgba(13, 22, 48, .04), 0 8px 24px -12px rgba(13, 22, 48, .12);
  --ud-shadow-lift: 0 2px 4px rgba(13, 22, 48, .05), 0 22px 40px -18px rgba(23, 72, 192, .35);
  --ud-ease: cubic-bezier(.22, 1, .36, 1);
  --ud-pattern: url("data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20width%3D%22240%22%20height%3D%22240%22%20viewBox%3D%220%200%20240%20240%22%20fill%3D%22none%22%3E%20%3Cg%20stroke%3D%22%23ffffff%22%20stroke-opacity%3D%22.14%22%20stroke-width%3D%2210%22%20stroke-linecap%3D%22round%22%3E%20%3Cpath%20d%3D%22M-240%2070C-200%2070-160%2030-120%2030S-40%2070%200%2070%2080%2030%20120%2030%20200%2070%20240%2070%20320%2030%20360%2030%20440%2070%20480%2070%22%2F%3E%20%3Cpath%20d%3D%22M-240%20150C-200%20150-160%20195-120%20195S-40%20150%200%20150%2080%20195%20120%20195%20200%20150%20240%20150%20320%20195%20360%20195%20440%20150%20480%20150%22%2F%3E%20%3Cpath%20d%3D%22M70-240C70-200%2030-160%2030-120S70-40%2070%200%2030%2080%2030%20120%2070%20200%2070%20240%2030%20320%2030%20360%2070%20440%2070%20480%22%2F%3E%20%3Cpath%20d%3D%22M170-240C170-200%20210-160%20210-120S170-40%20170%200%20210%2080%20210%20120%20170%20200%20170%20240%20210%20320%20210%20360%20170%20440%20170%20480%22%2F%3E%20%3C%2Fg%3E%20%3Cg%20fill%3D%22%23ffffff%22%20fill-opacity%3D%22.22%22%3E%20%3Ccircle%20cx%3D%22120%22%20cy%3D%2230%22%20r%3D%228%22%2F%3E%20%3Ccircle%20cx%3D%2230%22%20cy%3D%22120%22%20r%3D%227%22%2F%3E%20%3Ccircle%20cx%3D%22210%22%20cy%3D%22120%22%20r%3D%229%22%2F%3E%20%3Ccircle%20cx%3D%22120%22%20cy%3D%22195%22%20r%3D%227%22%2F%3E%20%3Ccircle%20cx%3D%2251%22%20cy%3D%2256%22%20r%3D%225%22%2F%3E%20%3Ccircle%20cx%3D%22190%22%20cy%3D%22168%22%20r%3D%225%22%2F%3E%20%3C%2Fg%3E%20%3C%2Fsvg%3E");
  --ud-font: 'Plus Jakarta Sans', ui-sans-serif, system-ui, sans-serif;
  color-scheme: light;
}}
html {{ background: var(--ud-bg); -webkit-tap-highlight-color: transparent; }}
body, body * {{ font-family: var(--ud-font) !important; }}
body {{
  background: var(--ud-bg) !important;
  color: var(--ud-text);
  font-size: 15px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}}
::selection {{ background: var(--ud-fill); color: #fff; }}
:focus-visible {{ outline: 2.5px solid var(--ud-blue); outline-offset: 2px; border-radius: 10px; }}
img {{ -webkit-user-drag: none; }}
.ud-app {{ max-width: 560px; margin: 0 auto; padding: 0 18px 140px; }}
.ud-topbar {{
  position: sticky; top: 0; z-index: 40;
  background: color-mix(in srgb, var(--ud-bg) 86%, transparent);
  backdrop-filter: saturate(1.6) blur(16px);
  -webkit-backdrop-filter: saturate(1.6) blur(16px);
}}
.ud-topbar-inner {{ max-width: 560px; margin: 0 auto; padding: 14px 18px; display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
.ud-identity {{ display: flex; align-items: center; gap: 12px; min-width: 0; color: inherit; text-decoration: none; }}
.ud-identity-name {{ font-weight: 700; color: var(--ud-blue); font-size: 16px; line-height: 1.2; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ud-identity-sub {{ color: var(--ud-muted); font-size: 13px; line-height: 1.3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.ud-top-actions {{ display: flex; align-items: center; gap: 8px; flex-shrink: 0; }}
.ud-icon-btn {{
  position: relative; width: 44px; height: 44px; border-radius: 16px;
  display: inline-flex; align-items: center; justify-content: center;
  background: var(--ud-surface); color: var(--ud-text);
  border: 1px solid var(--ud-line); box-shadow: var(--ud-shadow);
  transition: transform .25s var(--ud-ease), background .2s, color .2s;
  cursor: pointer;
}}
.ud-icon-btn:hover {{ color: var(--ud-blue); }}
.ud-icon-btn:active {{ transform: scale(.92); }}
.ud-icon-btn svg {{ width: 20px; height: 20px; }}
.ud-dot-badge {{
  position: absolute; top: -4px; right: -4px; min-width: 20px; height: 20px; padding: 0 5px;
  border-radius: 999px; background: var(--ud-red); color: #fff; font-size: 11px; font-weight: 700;
  display: flex; align-items: center; justify-content: center; border: 2px solid var(--ud-bg);
}}
.ud-avatar {{
  width: 48px; height: 48px; flex-shrink: 0; overflow: hidden;
  border-radius: 42% 58% 55% 45% / 52% 44% 56% 48%;
  background: var(--ud-blue-soft); display: flex; align-items: center; justify-content: center;
}}
.ud-avatar img {{ width: 118%; height: 118%; object-fit: cover; object-position: center 22%; mix-blend-mode: multiply; }}
@media (max-width: 374px) {{
  .ud-topbar-inner {{ padding: 12px 14px; gap: 8px; }}
  .ud-identity {{ gap: 9px; }}
  .ud-avatar {{ width: 40px; height: 40px; }}
  .ud-identity-name {{ font-size: 15px; }}
  .ud-identity-sub {{ font-size: 12px; }}
  .ud-top-actions {{ gap: 6px; }}
  .ud-icon-btn {{ width: 40px; height: 40px; border-radius: 14px; }}
  .ud-icon-btn svg {{ width: 18px; height: 18px; }}
}}
.ud-btn {{
  position: relative; overflow: hidden; isolation: isolate;
  display: inline-flex; align-items: center; justify-content: center; gap: 10px;
  text-align: center; line-height: 1.25; vertical-align: middle; box-sizing: border-box;
  min-height: 60px; padding: 0 24px; border-radius: 22px; border: 0; cursor: pointer;
  background: var(--ud-fill); color: #fff; font-weight: 700; font-size: 16px; text-decoration: none;
  box-shadow: 0 14px 28px -14px color-mix(in srgb, var(--ud-blue) 80%, transparent), inset 0 -3px 0 rgba(0, 0, 0, .14);
  transition: transform .25s var(--ud-ease), box-shadow .25s, background .2s, opacity .2s;
}}
.ud-btn:hover {{ background: var(--ud-blue-strong); }}
.ud-btn:active {{ transform: scale(.975); }}
.ud-btn.sm {{ min-height: 44px; border-radius: 14px; font-size: 14px; padding: 0 16px; }}
a, button, [role="button"], label {{ -webkit-tap-highlight-color: transparent; }}
a {{ text-decoration: none; -webkit-touch-callout: none; }}
a:active, a:focus, a:visited {{ text-decoration: none; }}
a:focus:not(:focus-visible), button:focus:not(:focus-visible) {{ outline: none; box-shadow: none; }}
.ud-nav-wrap {{ position: fixed; left: 0; right: 0; bottom: 0; z-index: 60; padding: 0 14px calc(14px + env(safe-area-inset-bottom)); pointer-events: none; }}
.ud-nav {{
  pointer-events: auto; position: relative; max-width: 520px; margin: 0 auto; height: 74px; border-radius: 30px;
  background-color: color-mix(in srgb, var(--ud-navy) 84%, transparent); background-image: linear-gradient(180deg, rgba(255,255,255,.1), rgba(255,255,255,0) 46%), var(--ud-pattern); background-size: auto, 180px;
  backdrop-filter: blur(22px) saturate(180%); -webkit-backdrop-filter: blur(22px) saturate(180%);
  border: 1px solid rgba(255, 255, 255, .12);
  display: grid; grid-template-columns: 1fr 1fr 96px 1fr 1fr; align-items: center;
  box-shadow: 0 24px 44px -18px rgba(11, 29, 72, .7), inset 0 1px 0 rgba(255, 255, 255, .22), inset 0 -1px 0 rgba(0, 0, 0, .2);
  animation: ud-rise .7s var(--ud-ease) both;
}}
.ud-nav a {{ position: relative; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; color: rgba(255, 255, 255, .55); text-decoration: none; font-size: 10.5px; font-weight: 700; letter-spacing: -.005em; white-space: nowrap; transition: color .2s; }}
.ud-nav a svg, .ud-nav a i {{ width: 24px; height: 24px; font-size: 19px; transition: transform .35s var(--ud-ease); }}
.ud-nav a:hover {{ color: rgba(255, 255, 255, .85); }}
.ud-nav .ud-nav-hash {{
  position: absolute; left: 50%; top: -30px; transform: translateX(-50%);
  width: 84px; height: 84px; border-radius: 999px; background: var(--ud-fill); color: #fff;
  border: 6px solid var(--ud-bg); display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0;
  box-shadow: 0 16px 30px -10px color-mix(in srgb, var(--ud-blue) 90%, transparent); font-size: 11px;
  transition: transform .35s var(--ud-ease);
}}
.ud-nav .ud-nav-hash::before {{
  content: ''; position: absolute; inset: -12px; border-radius: 999px; z-index: -1;
  background: radial-gradient(closest-side, color-mix(in srgb, var(--ud-blue) 35%, transparent), transparent);
  animation: ud-pulse 2.6s ease-in-out infinite;
}}
.ud-nav .ud-nav-hash svg {{ width: 30px; height: 30px; }}
.ud-nav .ud-nav-hash:hover {{ transform: translateX(-50%) translateY(-3px) scale(1.04); color: #fff; }}
.ud-nav .ud-nav-hash:active {{ transform: translateX(-50%) scale(.92); }}
.ud-nav .ud-nav-hash span {{ display: block !important; margin-top: -1px; }}
.ud-nav-spacer {{ pointer-events: none; }}
@keyframes ud-rise {{ from {{ opacity: 0; transform: translateY(40px); }} to {{ opacity: 1; transform: none; }} }}
@keyframes ud-pulse {{ 0%, 100% {{ opacity: .5; transform: scale(.9); }} 50% {{ opacity: 1; transform: scale(1.08); }} }}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ animation-duration: .01ms !important; animation-iteration-count: 1 !important; transition-duration: .01ms !important; }}
}}
.ud-shell .text-gray-900, .ud-shell .text-gray-800, .ud-shell .text-slate-900, .ud-shell .text-slate-800, .ud-shell .text-black {{ color: var(--ud-text) !important; }}
.ud-shell button:active {{ transform: scale(.97); }}
.ud-nav a:not(.ud-nav-hash):active svg {{ transform: scale(.88); }}
@media print {{
  .ud-topbar, .ud-nav-wrap, .ud-skel-screen, .ud-progress, .ud-toast-wrap, .ud-side {{ display: none !important; }}
  body {{ background: #fff !important; }}
  .ud-app {{ padding: 0; }}
}}
:root {{ --ud-mint-text: #0b7a52; --ud-socket-gap: 6px; }}
.ud-inbox .swipe-container:has(.swiping) .delete-bg,
.ud-inbox .swipe-container:has(.swipe-item[style*="translateX(-"]) .delete-bg {{ opacity: 1; }}
.ud-pvault-back {{ display: block; margin-bottom: 16px; padding: 14px; border-radius: 18px; text-align: center; font-size: 14px; font-weight: 700; color: var(--ud-muted); background: var(--ud-surface-2); }}
.ud-tx-back {{ display: inline-flex; align-items: center; gap: 4px; margin-bottom: 12px; font-size: 14px; font-weight: 700; color: var(--ud-muted); }}
.ud-tx-back svg {{ width: 18px; height: 18px; }}
.ud-tx-head {{ position: relative; margin-bottom: 0; padding: 18px 20px 26px; border-radius: 28px 28px 0 0; background: var(--ud-surface); border: 1px solid var(--ud-line); border-bottom: 0; }}
.ud-tx-head::after {{ content: ''; position: absolute; left: 18px; right: 18px; bottom: 0; border-bottom: 2px dashed var(--ud-line); }}
.ud-tx-top {{ display: flex; align-items: center; gap: 10px; }}
.ud-tx-glyph {{ display: grid; place-items: center; width: 38px; height: 38px; border-radius: 12px; background: var(--ud-surface-2); color: var(--ud-blue); }}
.ud-tx-glyph svg {{ width: 20px; height: 20px; }}
.ud-tx-kind {{ flex: 1; font-size: 14px; font-weight: 700; color: var(--ud-muted); }}
.ud-tx-status {{ padding: 4px 10px; border-radius: 99px; font-size: 12px; font-weight: 800; }}
.ud-tx-amount {{ margin-top: 14px; font-size: 38px; font-weight: 800; letter-spacing: -.03em; line-height: 1.1; font-variant-numeric: tabular-nums; }}
.ud-tx-note {{ margin-top: 12px; padding: 10px 12px; border-radius: 14px; font-size: 13px; line-height: 1.5; }}
.ud-tx-note.is-pending {{ background: color-mix(in srgb, var(--ud-amber) 18%, transparent); color: var(--ud-text); }}
.ud-tx-head + .ud-tx-sheet {{ margin-top: 0; border-radius: 0 0 28px 28px; border-top: 0; }}
.ud-tx-sheet {{ margin: 12px 0 16px; padding: 8px 20px 14px; border-radius: 28px; background: var(--ud-surface); border: 1px solid var(--ud-line); }}
.ud-tx-sheet h2 {{ padding-top: 12px; font-size: 11px; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; color: var(--ud-blue); }}
.ud-tx-row {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 0; }}
.ud-tx-row + .ud-tx-row {{ border-top: 1px solid var(--ud-line); }}
.ud-tx-row dt {{ flex: none; font-size: 13px; color: var(--ud-muted); }}
.ud-tx-row dd {{ display: flex; align-items: center; justify-content: flex-end; gap: 6px; min-width: 0; }}
.ud-tx-row dd span {{ font-size: 14px; font-weight: 700; color: var(--ud-text); text-align: right; word-break: break-all; }}
.ud-tx-row dd span.is-mono {{ font-family: ui-monospace, monospace; font-size: 13px; }}
.ud-tx-copy {{ flex: none; display: grid; place-items: center; width: 30px; height: 30px; border: 0; border-radius: 10px; background: var(--ud-surface-2); color: var(--ud-blue); cursor: pointer; }}
.ud-tx-copy svg {{ width: 15px; height: 15px; }}
.ud-tx-text {{ padding: 8px 0 4px; font-size: 14px; line-height: 1.55; color: var(--ud-text); white-space: pre-line; word-break: break-word; }}
:where(.ud-land) :where(ul, ol, dl, dd, figure, blockquote, h1, h2, h3, p) {{ margin: 0; padding: 0; list-style: none; }}
:where(.ud-land) :where(a) {{ text-decoration: none; }}
:where(.ud-land) :where(button) {{ border: 0; cursor: pointer; font: inherit; }}

html.dark {{
  --ud-blue: #4d84ff;
  --ud-fill: #2a62e4;
  --ud-blue-strong: #2f6bf0;
  --ud-blue-soft: #172a57;
  --ud-blue-tint: #111f40;
  --ud-navy: #0a1a42;
  --ud-navy-2: #10276a;
  --ud-bg: #070d1c;
  --ud-surface: #0f172b;
  --ud-surface-2: #152039;
  --ud-field: #18233d;
  --ud-line: #23304d;
  --ud-text: #eef2fb;
  --ud-muted: #9aa6bf;
  --ud-faint: #7f8ba5;
  --ud-art-bg: #e9efff;
  --ud-red: #ff7a7c;
  --ud-shadow: 0 1px 2px rgba(0, 0, 0, .3), 0 10px 30px -14px rgba(0, 0, 0, .6);
  --ud-shadow-lift: 0 2px 4px rgba(0, 0, 0, .3), 0 24px 44px -18px rgba(0, 0, 0, .7);
  color-scheme: dark;
}}
html.dark .ud-avatar {{ background: var(--ud-art-bg); }}
html:not(.dark) .ud-shell .text-red-600 {{ color: #b91c1c !important; }}
html.dark .ud-shell .bg-green-100 {{ background-color: color-mix(in srgb, var(--ud-mint) 14%, var(--ud-surface)) !important; }}
html.dark .ud-shell .text-green-700 {{ color: #4ade9b !important; }}
html.dark .ud-shell .text-red-600 {{ color: #ff8a8e !important; }}
html.dark {{ --ud-mint-text: #45d6a0; }}
</style>
<style>
        /* Stand-ins for the Tailwind reset and utilities that transaction.php gets from the Tailwind CDN script */
        *, ::before, ::after {{ box-sizing: border-box; border: 0 solid #e5e7eb; }}
        html {{ line-height: 1.5; -webkit-text-size-adjust: 100%; tab-size: 4; font-family: 'Plus Jakarta Sans', sans-serif; }}
        body {{ margin: 0; line-height: inherit; }}
        h1, h2, h3, p, dl, dd, figure {{ margin: 0; }}
        h1, h2, h3 {{ font-size: inherit; font-weight: inherit; }}
        a {{ color: inherit; text-decoration: inherit; }}
        button {{ font-family: inherit; font-size: 100%; line-height: inherit; color: inherit; margin: 0; padding: 0; background-color: transparent; background-image: none; text-transform: none; -webkit-appearance: button; cursor: pointer; }}
        img, svg {{ display: block; vertical-align: middle; }}
        img {{ max-width: 100%; height: auto; }}

        .bg-page {{ background-color: #f5f7fc; }}
        .hidden {{ display: none; }}
        .flex {{ display: flex; }}
        .flex-col {{ flex-direction: column; }}
        .min-w-0 {{ min-width: 0; }}
        .py-2 {{ padding-top: .5rem; padding-bottom: .5rem; }}
        .w-4 {{ width: 1rem; }}
        .h-4 {{ height: 1rem; }}
        .text-gray-800 {{ color: #1f2937; }}
        .bg-yellow-100 {{ background-color: #fef9c3; }}
        .text-yellow-700 {{ color: #a16207; }}
        .text-green-600 {{ color: #16a34a; }}
        .text-green-700 {{ color: #15803d; }}
        .bg-green-100 {{ background-color: #dcfce7; }}
.text-red-600 {{ color: #b91c1c; }}
        .sr-only {{ position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border-width: 0; }}
        .sr-only:focus {{ position: fixed; top: .75rem; left: .75rem; z-index: 140; width: auto; height: auto; margin: 0; overflow: visible; clip: auto; white-space: normal; }}
    {xmas_css}
</style>
</head>
<body class="ud-shell is-customer-shell">
    <a href="#ud-main" class="sr-only ud-btn sm">Skip to content</a>

    <header class="ud-topbar">
        <div class="ud-topbar-inner">
            <a href="dashboard.php" class="ud-identity" aria-label="Home">
                <span class="ud-avatar"><img src="data:image/png;base64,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" alt=""></span>
                <span class="min-w-0 flex flex-col">
                    <span class="ud-identity-name" style="filter: blur(4px); user-select: none">@{username}</span>
                    <span class="ud-identity-sub">{greeting}</span>
                </span>
            {xmas_hat}</a>
            <div class="ud-top-actions">
                <button type="button" class="ud-icon-btn" aria-label="Appearance settings"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg></button>
                <a href="support.php" class="ud-icon-btn" aria-label="Support"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/><path d="M8 12h.01M12 12h.01M16 12h.01"/></svg></a>
                <a href="notifications.php" class="ud-icon-btn" aria-label="Notifications, {notif_count} unread">
                    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0"/></svg>
                    <span class="ud-dot-badge" aria-hidden="true">{notif_count}</span>
                </a>
            </div>
        </div>
    </header>

    <div class="ud-app">
    <main id="ud-main" class="py-2 customer-shell">

        <a href="transactions.php" class="ud-tx-back">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 18l-6-6 6-6"/></svg>
            Transactions
        </a>

        <section class="ud-tx-head" aria-label="Transaction summary">
            <div class="ud-tx-top">
                <span class="ud-tx-glyph" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0 0 4h14a2 2 0 0 1 2 2v3h-4a2 2 0 0 0 0 4h4v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5"/></svg></span>
                <span class="ud-tx-kind">Withdrawal</span>
                <span class="ud-tx-status bg-green-100 text-green-700">Approved</span>
            </div>
            <p class="ud-tx-amount text-red-600">-${usd_str}</p>
        </section>

        <section class="ud-tx-sheet">
            <h2>Transaction</h2>
            <dl>
                <div class="ud-tx-row">
                    <dt>Reference</dt>
                    <dd>
                        <span class="is-mono">{reference}</span>
                        <button type="button" class="ud-tx-copy" aria-label="Copy reference"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg></button>
                    </dd>
                </div>
                <div class="ud-tx-row">
                    <dt>Date</dt>
                    <dd><span>{date_str}</span></dd>
                </div>
                <div class="ud-tx-row">
                    <dt>Method</dt>
                    <dd><span>Bank Transfer</span></dd>
                </div>
            </dl>

            <h2>Payment details</h2>
            <dl>
                <div class="ud-tx-row">
                    <dt>Bank Name</dt>
                    <dd><span>{escape(bank_name)}</span></dd>
                </div>
                <div class="ud-tx-row">
                    <dt>Account Name</dt>
                    <dd><span>{escape(acct_name)}</span></dd>
                </div>
                <div class="ud-tx-row">
                    <dt>Account Number</dt>
                    <dd>
                        <span class="is-mono" style="filter: blur(4px); display: inline-block">{escape(account_number)}</span>
                        <button type="button" class="ud-tx-copy" aria-label="Copy account number"><svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"/></svg></button>
                    </dd>
                </div>
            </dl>
        </section>

        <a href="support.php" class="ud-pvault-back">Need help with this transaction?</a>

    </main>
    </div>

    <div class="ud-nav-wrap">
        <nav class="ud-nav" aria-label="Primary">
            <a href="dashboard.php"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z"/></svg><span>Home</span></a>
            <a href="spin.php"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 13a8 8 0 1 0 16 0a8 8 0 1 0-16 0M10.5 13a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0-3 0M6.3 7.3l4.6 4.6M17.7 7.3l-4.6 4.6M6.3 18.7l4.6-4.6M17.7 18.7l-4.6-4.6M10 2h4l-2 3z"/></svg><span>Spin</span></a>
            <span class="ud-nav-spacer" aria-hidden="true"></span>
            <a href="withdraw.php"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0 0 4h14a2 2 0 0 1 2 2v3h-4a2 2 0 0 0 0 4h4v3a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5"/></svg><span>Withdraw</span></a>
            <a href="profile.php"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></svg><span>Profile</span></a>
            <a href="hash.php" class="ud-nav-hash"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16zM3.3 7 12 12l8.7-5M12 22V12"/></svg><span>Hash</span></a>
        </nav>
    </div>
{xmas_decor}
</body>
</html>"""


# ── Sparkle ───────────────────────────────────────────────────────────────────
def tpl_sparkle(receiver: str, amount: int, tx: datetime) -> str:
    months = ["January","February","March","April","May","June","July","August","September","October","November","December"]
    days   = ["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"]
    day_name = days[tx.weekday()]
    date_str = f"{day_name}, {str(tx.day).zfill(2)} {months[tx.month-1]}, {tx.year}. {str(tx.hour).zfill(2)}:{str(tx.minute).zfill(2)} {'pm' if tx.hour >= 12 else 'am'}"
    session_id = "".join(random.choices("0123456789", k=30))
    comment_num = "F2MPTb3nfs" + "".join(random.choices("0123456789", k=20))
    sender_name = "UD Node Inc"
    sender_acct = mask_account(rand_digits(10))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Quicksand:wght@300..700&family=Inter:wght@300..700&display=swap" rel="stylesheet">
    <title>Sparkle</title>
    <style>
        * {{
            font-size: 14px;
            background-color: #F9F9F9;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
        }}
        span {{
            float: right;
            color: #737373;
            font-weight: 700;
        }}
        .details p {{
            color: #797979;
            font-weight: 400;
        }}
        hr {{
            border: none;
            height: 1px;
            background-color: #E9E9E9;
            margin: 8px 0;
        }}
        .container {{
            margin: 5px;
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="head-logo">
            <img src="https://i.ibb.co/4ZYs3tdn/header-logo.jpg" alt="" srcset="" width="100%">
        </div>

        <div class="details">
            <p>Session Id <span>{session_id}</span></p>
            <hr>
            <p>Type <span>Deposit</span></p>
            <hr>
            <p>Date and Time <span>{date_str}</span></p>
            <hr>
            <p>Sender <span>{sender_name} - {sender_acct}</span></p>
            <hr>
            <p>Recipient <span>{receiver}</span></p>
            <hr>
            <p>Amount <span>₦ {fmt_ngn(amount)}</span></p>
            <hr>
            <p>Status <span>Successful</span></p>
            <hr>
            <p>Comment 
                <span>{receiver.upper()} Trf for Customer/AT68_TR</span>
                <span>{comment_num}</span>
            </p>
        </div>
    </div>
</body>
</html>"""


# ── Access Bank ───────────────────────────────────────────────────────────────
def tpl_access_bank(receiver: str, amount: int, tx: datetime) -> str:
    months = ["January","February","March","April","May","June","July","August","September","October","November","December"]
    date_str = f"{months[tx.month-1]} {tx.day}, {tx.year}"
    reference = "".join(random.choices("0123456789", k=30))
    narration = f"UD Node Inc to {receiver.upper()}:{reference}"
    theme = random.choice(["orange", "green", "blue"])
    
    # Theme colors
    colors = {
        "orange": {"header": "#f7941d", "accent": "#f7941d", "icon": "https://i.postimg.cc/XqgVPQkH/ACCESSICON.jpg", "bottom": "https://i.postimg.cc/HxxjbG0p/ACCESSB-UTTOM.jpg"},
        "green": {"header": "#97b517", "accent": "#97b517", "icon": "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/Green%20Icon-NLJgYEjjReT5r1vNzfe7T6UwF3U2LW.jpg", "bottom": "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/Green%20Bottom-SQlB4sxXWK6OILsYyl5uW1cdF67eEa.jpg"},
        "blue": {"header": "#3b5998", "accent": "#3b5998", "icon": "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/Blue%20Icon-NALvbaR35w5Uv1f9R0kXiUpFgiqrJ5.jpg", "bottom": "https://i.ibb.co/G3p0bphM/aef36c1e-2af9-45bd-ab6e-a2e593924348.jpg"},
    }
    c = colors[theme]
    
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <link href="https://fonts.googleapis.com/css2?family=Nunito+Sans:wght@300;400;500;600;700;800;900&display=swap" rel="stylesheet">
    <title>Access Bank</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: 'Nunito Sans', sans-serif; background: #f5f5f5; }}
        .divider {{ height: 1px; background-color: #e5e5e5; }}
        .header-top {{ background-color: {c['header']}; padding: 12px 24px; display: flex; align-items: center; }}
        .header-top svg {{ width: 24px; height: 24px; stroke: white; }}
    </style>
</head>
<body>
<div style="max-width: 430px; margin: 0 auto; height: 100vh; overflow: hidden; display: flex; flex-direction: column; background: white;">
    <!-- MAIN HEADER (with back arrow) -->
    <div style="background-color: {c['header']}; padding: 40px 24px 28px 24px; flex-shrink: 0; text-align: center; position: relative;">
        <button style="position: absolute; left: 20px; top: 40px; background: none; border: none; cursor: pointer; padding: 0;">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="white" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/>
            </svg>
        </button>
        <p style="color: white; font-size: 16px; font-weight: 600; margin-bottom: 22px;">{date_str}</p>
        <div style="margin-bottom: 10px;">
            <img src="{c['icon']}" alt="Transaction Icon" style="width: 80px; height: 80px; border-radius: 16px; object-fit: cover; display: inline-block;">
        </div>
        <p style="color: rgba(255,255,255,0.75); font-size: 13px; font-weight: 500; margin-bottom: 6px;">Others</p>
        <p style="color: white; font-size: 20px; letter-spacing: 0.9px; font-weight: 600;">₦{fmt_ngn(amount)}</p>
    </div>
    <div style="height: 5px; background-color: #f2f3ef; flex-shrink: 0;"></div>
    <!-- TRANSACTION DETAILS -->
    <div style="background-color: #ffffff; padding: 0 24px; flex-shrink: 0;">
        <div style="display: flex; justify-content: space-between; align-items: center; padding: 18px 0;">
            <span style="font-size: 14px; color: #444; font-weight: 400;">To</span>
            <span style="font-size: 14px; color: {c['accent']}; font-weight: 700;">{receiver.upper()}</span>
        </div>
        <div class="divider"></div>
        <div style="display: flex; justify-content: space-between; align-items: flex-start; padding: 18px 0;">
            <span style="font-size: 14px; color: #444; font-weight: 400; margin-right: 20px;">Narration</span>
            <span style="font-size: 14px; color: {c['accent']}; font-weight: 700; text-align: right; line-height: 1.55; max-width: 65%; word-wrap: break-word;">{narration}</span>
        </div>
        <div class="divider"></div>
        <div style="display: flex; justify-content: space-between; align-items: flex-start; padding: 18px 0; margin-bottom: 12px;">
            <span style="font-size: 14px; color: #444; font-weight: 400; margin-right: 20px;">Reference</span>
            <span style="font-size: 14px; color: {c['accent']}; font-weight: 700; text-align: right; line-height: 1.55; max-width: 65%; word-wrap: break-word;">{reference}</span>
        </div>
    </div>
    <!-- BOTTOM IMAGE -->
    <div style="flex: 1; min-height: 0; overflow: hidden; display: flex; flex-direction: column; flex-shrink: 0;">
        <img src="{c['bottom']}" alt="Access Bank Bottom" style="width: 100%; height: 100%; display: block; object-fit: fill;">
    </div>
</div>
</body>
</html>"""


# ════════════════════════════════════════════════════════════════
# TEMPLATE REGISTRY  (6 templates)
# ════════════════════════════════════════════════════════════════
def tpl_binance_any(receiver: str, amount: int, tx) -> str:
    """Binance counts as one template; the light/dark theme is picked 50/50 here."""
    theme_fn = random.choice([tpl_binance, tpl_binance_light])
    logger.info(f"🎨 Binance theme: {'Light' if theme_fn is tpl_binance_light else 'Dark'}")
    return theme_fn(receiver, amount, tx)


# ── Sparkle App (light / dark) ────────────────────────────────────────────────
SPARKLE_APP_LOGO = "https://hebbkx1anhila5yf.public.blob.vercel-storage.com/ChatGPT%20Image%20May%2024%2C%202026%2C%2006_56_56%20AM-4HBNYsbWFZiYnsdv0KDmkwpWW9Mqju.png"

SPARKLE_APP_CSS = """
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: "Bricolage Grotesque", sans-serif;
            background: #f5f5f5;
            min-height: 100vh;
            -webkit-font-smoothing: antialiased;
        }
        .container { max-width: calc(480px); margin: 0 auto; min-height: 100vh; }
        .receipt-view { display: block; min-height: 100vh; }

        .light-receipt { background: #ffffff; }
        .light-receipt .receipt-header { display: flex; justify-content: space-between; align-items: center; padding: 15px 30px; }
        .light-receipt .receipt-title { font-size: 15px; font-weight: 500; color: #1a1a1a; }
        .light-receipt .sparkle-logo { height: 90px; }
        .light-receipt .amount-section { text-align: center; padding: 10px 20px 30px; }
        .light-receipt .amount { font-size: 40px; font-weight: 700; color: #1a1a1a; margin-bottom: 8px; letter-spacing: -1px; }
        .light-receipt .status { font-size: 14px; color: #81c522; font-weight: 500; }
        .light-receipt .details-section { padding: 10px 35px 40px; }
        .light-receipt .detail-row { display: flex; justify-content: space-between; align-items: flex-start; padding: 22px 0; border-bottom: 1px solid #e5e5e5; }
        .light-receipt .detail-row:last-child { border-bottom: none; }
        .light-receipt .detail-label { font-size: 14px; color: #9ca3af; font-weight: 400; }
        .light-receipt .detail-value { font-size: 14px; color: #1a1a1a; font-weight: 500; text-align: right; max-width: 60%; word-break: break-all; }
        .light-receipt .footer { padding: 10px 30px; }
        .light-receipt .footer-text { font-size: 13px; color: #1a1a1a; font-weight: 500; }

        .dark-receipt { background: #121212; }
        .dark-receipt .receipt-header { display: flex; justify-content: space-between; align-items: center; padding: 20px 30px; }
        .dark-receipt .receipt-title { font-size: 15px; font-weight: 500; color: #ffffff; }
        .dark-receipt .sparkle-logo { height: 90px; }
        .dark-receipt .amount-section { text-align: center; padding: 10px 20px 30px; }
        .dark-receipt .amount { font-size: 40px; font-weight: 700; color: #ffffff; margin-bottom: 8px; letter-spacing: -1px; }
        .dark-receipt .status { font-size: 14px; color: #81c522; font-weight: 500; }
        .dark-receipt .details-section { padding: 10px 35px 30px; }
        .dark-receipt .detail-row { display: flex; justify-content: space-between; align-items: flex-start; padding: 22px 0; border-bottom: 1px solid #2a2a2a; }
        .dark-receipt .detail-row:last-child { border-bottom: none; }
        .dark-receipt .detail-label { font-size: 14px; color: #6b7280; font-weight: 400; }
        .dark-receipt .detail-value { font-size: 14px; color: #ffffff; font-weight: 500; text-align: right; max-width: 60%; word-break: break-all; }
        .dark-receipt .footer { padding: 30px 24px; }
        .dark-receipt .footer-text { font-size: 13px; color: #ffffff; font-weight: 500; }

        @media (max-width: 480px) {
            .container { max-width: 100%; }
            .light-receipt .amount, .dark-receipt .amount { font-size: 36px; }
            .light-receipt .receipt-header, .dark-receipt .receipt-header { padding: 15px 20px; }
            .light-receipt .details-section, .dark-receipt .details-section { padding: 10px 20px 30px; }
            .light-receipt .footer, .dark-receipt .footer { padding: 20px; }
            .light-receipt .sparkle-logo, .dark-receipt .sparkle-logo { height: 70px; }
        }
        @media (max-width: 360px) {
            .light-receipt .amount, .dark-receipt .amount { font-size: 32px; }
            .light-receipt .detail-value, .dark-receipt .detail-value { font-size: 13px; max-width: 55%; }
            .light-receipt .detail-label, .dark-receipt .detail-label { font-size: 13px; }
        }
"""


def fmt_sparkle_app_date(tx: datetime) -> str:
    """Matches the original: 'Mon, May 11 2026 2:35:56 pm'."""
    hour12 = tx.hour % 12 or 12
    ampm = "am" if tx.hour < 12 else "pm"
    return f"{tx.strftime('%a, %b')} {tx.day} {tx.year} {hour12}:{tx.strftime('%M:%S')} {ampm}"


def tpl_sparkle_app(receiver: str, amount: int, tx: datetime, theme: str = "light") -> str:
    theme_class = "dark-receipt" if theme == "dark" else "light-receipt"
    sender = "UD Node Inc"
    account = random.choice(["91", "90", "80", "81", "70"]) + rand_digits(8)
    session_id = "100004" + tx.strftime("%y%m%d%H%M%S") + rand_digits(11)
    amount_str = f"&#8358;{amount:,.2f}"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
    <title>Sparkle Receipt</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,200..800&family=Dongle&family=Itim&family=M+PLUS+1p&family=MuseoModerno:ital,wght@0,100..900;1,100..900&family=Poppins:ital,wght@0,100;0,200;0,300;0,400;0,500;0,600;0,700;0,800;0,900;1,100;1,200;1,300;1,400;1,500;1,600;1,700;1,800;1,900&family=Rubik:ital,wght@0,300..900;1,300..900&display=swap" rel="stylesheet">
    <style>{SPARKLE_APP_CSS}</style>
</head>
<body>
    <div class="container">
        <div class="receipt-view {theme_class}">
            <div class="receipt-header">
                <span class="receipt-title">Receipt</span>
                <img src="{SPARKLE_APP_LOGO}" alt="Sparkle" class="sparkle-logo">
            </div>

            <div class="amount-section">
                <div class="amount">{amount_str}</div>
                <div class="status">Success</div>
            </div>

            <div class="details-section">
                <div class="detail-row">
                    <span class="detail-label">Sender</span>
                    <span class="detail-value">{sender}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Recipient</span>
                    <span class="detail-value">{receiver}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Account number</span>
                    <span class="detail-value"><span style="filter: blur(4px); display: inline-block; white-space: nowrap; user-select: none;">{account}</span></span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Receiving bank</span>
                    <span class="detail-value">Sparkle</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Transaction date</span>
                    <span class="detail-value">{fmt_sparkle_app_date(tx)}</span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Session ID</span>
                    <span class="detail-value"><span style="filter: blur(4px); display: inline-block; user-select: none;">{session_id}</span></span>
                </div>
                <div class="detail-row">
                    <span class="detail-label">Comment</span>
                    <span class="detail-value">Transfer from {sender}</span>
                </div>
            </div>

            <div class="footer">
                <span class="footer-text">Freedom trust tribe</span>
            </div>
        </div>
    </div>
</body>
</html>"""


def tpl_sparkle_app_any(receiver: str, amount: int, tx: datetime) -> str:
    """Sparkle App counts as one template; the light/dark theme is picked 50/50 here."""
    theme = random.choice(["light", "dark"])
    logger.info(f"🎨 Sparkle App theme: {theme.title()}")
    return tpl_sparkle_app(receiver, amount, tx, theme=theme)


def tpl_sterling(receiver: str, amount: int, tx: datetime) -> str:
    date_str = f"{str(tx.day).zfill(2)}/{str(tx.month).zfill(2)}/{tx.year}"
    reference = rand_ref_hex(42)
    banknip = rand_digits(16)
    payref = "".join(random.choices("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", k=12))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Transaction History</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;900&display=swap" rel="stylesheet">
    <style>
    * {{
        font-size: 14px;
    }}
        body {{
            font-family: 'Inter', sans-serif;
        }}
        .narration-container {{
            max-height: 120px;
            overflow-y: auto;
        }}
        .narration-container::-webkit-scrollbar {{
            width: 6px;
        }}
        .narration-container::-webkit-scrollbar-track {{
            background: #f1f1f1;
            border-radius: 10px;
        }}
        .narration-container::-webkit-scrollbar-thumb {{
            background: #c1c1c1;
            border-radius: 10px;
        }}
    </style>
</head>
<body class="bg-gray-50 min-h-screen">
    <div class="mx-auto bg-white min-h-screen shadow-lg">
        <!-- Header -->
        <div class="flex items-center justify-center relative p-4 bg-white">
            <button class="absolute left-4 p-2 rounded-full">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M19 12H5M12 19L5 12L12 5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
                </svg>
            </button>
            <h1 class="text-lg font-bold text-gray-900">Transaction History</h1>
        </div>

        <!-- Transaction Details -->
        <div class="px-6 py-6 space-y-6">
            <div class="pb-2 border-b border-gray-200">
                <div class="text-gray-900 font-semibold text-sm mb-1">Transaction Amount</div>
                <div class="text-gray-800 text-base font-medium">NGN {fmt_ngn(amount)}</div>
            </div>

            <div class="pb-2 border-b border-gray-200">
                <div class="text-gray-900 font-semibold text-sm mb-1">Sender Name</div>
                <div class="text-gray-800 text-base">UD Node Inc</div>
            </div>

            <div class="pb-2 border-b border-gray-200">
                <div class="text-gray-900 font-semibold text-sm mb-1">Transaction Date</div>
                <div class="text-gray-800 text-base">{date_str}</div>
            </div>

            <div class="pb-2 border-b border-gray-200">
                <div class="text-gray-900 font-semibold text-sm mb-1">Reference</div>
                <div class="text-gray-800 text-base break-all">{reference}</div>
            </div>

            <div class="pb-2 border-b border-gray-200">
                <div class="text-gray-900 font-semibold text-sm mb-1">Narration</div>
                <div class="narration-container">
                    <div class="text-gray-800 text-base leading-relaxed">BANKNIP From {banknip} 11006 PAYREF: {payref} SENDER: UD Node Inc REMARK: Transfer to {receiver}</div>
                </div>
            </div>
        </div>
    </div>
</body>
</html>"""


def tpl_alat(receiver: str, amount: int, tx: datetime) -> str:
    date_str = tx.strftime("%d %b %Y")
    words = f"{number_to_words(amount)} Naira Only"
    remark = f"NIP:UD NODE INC-TRF TO {receiver.upper()}"[:50]
    reference = f"000007{tx.strftime('%y%m%d%H%M%S')}{rand_digits(12)}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Transaction Details</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Poppins:ital,wght@0,100;0,200;0,300;0,400;0,500;0,600;0,700;0,800;0,900;1,100;1,200;1,300;1,400;1,500;1,600;1,700;1,800;1,900&display=swap" rel="stylesheet">
    <style>
        * {{
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }}

        * {{
            font-family: 'Poppins', sans-serif;
        }}

        body {{
            background-color: white;
            min-height: 100vh;
            padding: 0;
            font-size: 14px;
        }}

        .container {{
            width: 100%;
            max-width: 375px;
            margin: 0 auto;
            background: white;
            cursor: pointer;
        }}

        .header {{
            display: flex;
            align-items: center;
            padding: 16px;
            gap: 12px;
        }}

        .logo {{
            width: 40px;
            height: 40px;
            border-radius: 50%;
            overflow: hidden;
        }}

        .logo img {{
            width: 100%;
            height: 100%;
            object-fit: cover;
        }}

        .header-title {{
            font-size: 18px;
            font-weight: 600;
            color: #8B0000;
            margin-left: 25px;
        }}

        .date-section {{
            background: #f3e8ec;
            padding: 20px 16px;
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            font-size: 13px;
            gap: 12px;
        }}

        .date-label {{
            color: #8B0000;
            flex-shrink: 0;
            width: 40%;
        }}

        .date-value {{
            flex: 1;
            color: #333;
            font-weight: 400;
            outline: none;
            padding: 2px 4px;
            border-radius: 4px;
            transition: all 0.2s;
            text-align: left;
        }}

        .details-section {{
            padding: 16px;
        }}

        .detail-row {{
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 18px;
            font-size: 13px;
            gap: 12px;
        }}

        .detail-label {{
            color: #8B0000;
            flex-shrink: 0;
            width: 40%;
        }}

        .detail-value {{
            flex: 1;
            color: #333;
            font-weight: 400;
            min-height: 18px;
            outline: none;
            padding: 2px 4px;
            border-radius: 4px;
            transition: all 0.2s;
            word-wrap: break-word;
            text-align: left;
        }}

        #referenceNumber {{
            word-break: break-all;
            overflow-wrap: break-word;
            white-space: normal;
        }}

        .actions {{
            padding: 16px;
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 16px;
        }}

        .error-button {{
            width: 100%;
            padding: 16px;
            border: 1.4px solid #8B0000;
            background: transparent;
            color: #8B0000;
            border-radius: 8px;
            font-size: 14px;
            font-family: 'Inter', sans-serif;
            cursor: pointer;
            transition: all 0.2s;
        }}

        .done-link {{
            color: #8B0000;
            text-decoration: none;
            font-size: 14px;
            cursor: pointer;
            font-family: 'Inter', sans-serif;
        }}

        @media (max-width: 320px) {{
            .header-title {{
                font-size: 16px;
            }}

            .date-section, .detail-row {{
                flex-direction: column;
                gap: 4px;
            }}

            .date-label, .detail-label {{
                width: 100%;
            }}

            .date-value, .detail-value {{
                width: 100%;
            }}
        }}
    </style>
</head>
<body>
    <div class="container" id="container">
        <!-- Header -->
        <div class="header">
            <div class="logo">
                <img src="https://i.ibb.co/tPxPVGSV/channels4-profile-1.jpg" alt="ALAT Logo">
            </div>
            <h1 class="header-title">Transaction Details</h1>
        </div>

        <!-- Transaction Date Section -->
        <div class="date-section">
            <span class="date-label">Transaction Date:</span>
            <div class="date-value" id="transactionDate">{date_str}</div>
        </div>

        <!-- Transaction Details -->
        <div class="details-section">
            <div class="detail-row">
                <span class="detail-label">Transaction Amount:</span>
                <div class="detail-value" id="transactionAmount">₦{fmt_ngn(amount)}</div>
            </div>

            <div class="detail-row">
                <span class="detail-label">Amount in words:</span>
                <div class="detail-value" id="amountInWords">{words}</div>
            </div>

            <div class="detail-row">
                <span class="detail-label">Transaction Remark:</span>
                <div class="detail-value" id="transactionRemark">{remark}</div>
            </div>

            <div class="detail-row">
                <span class="detail-label">Reference Number:</span>
                <div class="detail-value" id="referenceNumber">{reference}</div>
            </div>
        </div>

        <!-- Action Buttons -->
        <div class="actions">
            <button class="error-button">Report an Error</button>
            <a href="#" class="done-link">Done</a>
        </div>
    </div>
</body>
</html>"""


MONIEPOINT_CSS = """
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            font-family: 'Inter', sans-serif;
        }

        body {
            background: linear-gradient(180deg, #000e28 0%, #000e28 100%);
            color: white;
            min-height: 100vh;
            max-width: 400px;
            margin: 0 auto;
            position: relative;
            padding-bottom: 60px;
        }

        .header {
            display: flex;
            align-items: center;
            padding: 20px;
            margin-bottom: 20px;
        }

        .back-btn {
            background: none;
            border: none;
            color: white;
            font-size: 30px;
            cursor: pointer;
            margin-right: 30px;
        }

        .header-title {
            font-size: 14px;
            font-weight: 500;
            flex: 1;
            text-align: center;
            margin-right: 38px;
        }

        .main-card {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 16px;
            margin: 0 20px 20px;
            padding: 14px;
            border: 2px dotted rgba(79, 78, 78, 0.3);
            position: relative;
        }

        .credit-label {
            display: inline-flex;
            align-items: center;
            background: rgba(34, 197, 94, 0.2);
            color: #22c55e;
            padding: 2px 8px;
            border-radius: 6px;
            font-size: 9px;
            font-weight: 600;
            text-transform: uppercase;
            margin-bottom: 16px;
        }

        .credit-arrow {
            margin-right: 6px;
            font-size: 14px;
        }

        .amount-row {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 8px;
        }

        .amount {
            font-size: 22px;
            font-weight: 700;
            color: white;
        }

        .transaction-date {
            color: rgba(255, 255, 255, 0.7);
            font-size: 11px;
            margin-bottom: 0;
        }

        .transfer-tag {
            background: rgba(234, 179, 8, 0.2);
            color: #fad06f;
            padding: 6px 8px;
            border-radius: 6px;
            font-size: 9px;
            font-weight: 600;
            text-transform: uppercase;
        }

        .action-buttons {
            display: flex;
            gap: 12px;
            margin: 0 20px 30px;
        }

        .action-btn {
            flex: 1;
            background: rgba(255, 255, 255, 0.05);
            border: none;
            border-radius: 12px;
            color: white;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 8px;
            font-size: 12px;
            font-weight: 500;
            cursor: pointer;
            transition: all 0.2s;
        }

        .action-btn img {
            width: 100%;
            height: 100%;
            object-fit: cover;
            border-radius: 12px;
        }

        .details-section {
            margin: 0 20px 40px;
        }

        .details-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            padding: 16px 0;
            cursor: pointer;
        }

        .details-title {
            font-size: 16px;
            font-weight: 500;
            color: rgba(255, 255, 255, 0.8);
        }

        .expand-icon {
            transition: transform 0.3s;
            fill: #ffd061;
        }

        .details-content {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 12px;
            padding: 16px;
            margin-bottom: 20px;
        }

        .detail-row {
            padding: 14px 0;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1);
        }

        .detail-row:last-child {
            border-bottom: none;
        }

        .detail-label {
            color: rgba(255, 255, 255, 0.7);
            font-size: 13px;
            margin-bottom: 6px;
        }

        .detail-value {
            color: white;
            font-size: 14px;
            font-weight: 500;
            word-break: break-all;
        }

        .transfer-type-tag {
            display: inline-block;
            background: rgba(234, 179, 8, 0.2);
            color: #ffd061;
            padding: 4px 8px;
            border-radius: 6px;
            font-size: 12px;
            font-weight: 600;
        }

        .home-indicator {
            position: fixed;
            bottom: 8px;
            left: 50%;
            transform: translateX(-50%);
            width: 134px;
            height: 5px;
            background: rgba(255, 255, 255, 0.3);
            border-radius: 3px;
        }

        @media (max-height: 700px) {
            .details-section {
                margin-bottom: 30px;
            }

            .details-content {
                margin-bottom: 15px;
            }

            body {
                padding-bottom: 50px;
            }
        }

        @media (max-height: 600px) {
            .details-section {
                margin-bottom: 25px;
            }

            .details-content {
                margin-bottom: 10px;
            }

            body {
                padding-bottom: 45px;
            }
        }
"""


def fmt_moniepoint_date(tx: datetime) -> str:
    day = tx.day
    suffix = "th" if 3 < day < 21 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{tx.strftime('%A')}, {tx.strftime('%B')} {day}{suffix}, {tx.year}"


def tpl_moniepoint(receiver: str, amount: int, tx: datetime) -> str:
    date_str = fmt_moniepoint_date(tx)
    hour12 = tx.hour % 12 or 12
    time_str = f"{hour12}:{tx.minute:02d} {'AM' if tx.hour < 12 else 'PM'}"
    reference = f"MIT|CRP|{rand_digits(30)}|{rand_digits(20)}_CREDIT_{random.randint(0, 9)}"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Moniepoint Transaction Receipt</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <style>{MONIEPOINT_CSS}</style>
</head>
<body>
    <div class="receipt-container">
        <!-- Header -->
        <div class="header">
            <button class="back-btn">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
                    <path d="M15 18L9 12L15 6" stroke="white" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"></path>
                </svg>
            </button>
            <div class="header-title">Transaction Details</div>
        </div>

        <!-- Main Card -->
        <div class="main-card">
            <div class="credit-label">
                <span class="credit-arrow">↓</span>
                CREDIT
            </div>
            <div class="amount-row">
                <div class="amount">₦{fmt_ngn(amount)}</div>
                <div class="transfer-tag">TRANSFER</div>
            </div>
            <div class="transaction-date">{date_str} | {time_str}</div>
        </div>

        <!-- Action Buttons -->
        <div class="action-buttons">
            <button class="action-btn" style="padding-left: 8px;">
                <img src="https://i.postimg.cc/VkWWzBCX/dowload.jpg" alt="Share" crossorigin="anonymous">
            </button>
            <button class="action-btn">
                <img src="https://i.postimg.cc/dVPykkYn/share.jpg" alt="Download" crossorigin="anonymous">
            </button>
        </div>

        <!-- Details Section -->
        <div class="details-section">
            <div class="details-header">
                <div class="details-title">Other Details</div>
                <svg class="expand-icon" width="16" height="16" viewBox="0 0 16 16" style="transform: rotate(180deg);">
                    <path fill-rule="evenodd" d="M1.646 4.646a.5.5 0 01.708 0L8 10.293l5.646-5.647a.5.5 0 01.708.708l-6 6a.5.5 0 01-.708 0l-6-6a.5.5 0 010-.708z"></path>
                </svg>
            </div>

            <div class="details-content">
                <div class="detail-row">
                    <div class="detail-label">Transaction Type</div>
                    <div class="detail-value">
                        <span class="transfer-type-tag">Transfer</span>
                    </div>
                </div>

                <div class="detail-row">
                    <div class="detail-label">Transaction Date</div>
                    <div class="detail-value">{date_str}</div>
                </div>

                <div class="detail-row">
                    <div class="detail-label">Source</div>
                    <div class="detail-value">UD Node Inc</div>
                </div>

                <div class="detail-row">
                    <div class="detail-label">Source Institution</div>
                    <div class="detail-value">Moniepoint MFB</div>
                </div>

                <div class="detail-row">
                    <div class="detail-label">Transaction Reference</div>
                    <div class="detail-value">{reference}</div>
                </div>
            </div>
        </div>
    </div>

    <!-- Home Indicator -->
    <div class="home-indicator"></div>
</body>
</html>"""


OPAY_CSS = """
    * {
      margin: 0;
      padding: 0;
      box-sizing: border-box;
    }

    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
      background-color: var(--bg-primary);
      color: var(--text-primary);
    }

    [data-theme="light"] {
      --bg-primary: #f5f5f5;
      --bg-secondary: #ffffff;
      --bg-card: #ffffff;
      --text-primary: #333333;
      --text-secondary: #888888;
      --border-color: #f0f0f0;
      --accent: #00b389;
      --accent-hover: #009975;
    }

    [data-theme="dark"] {
      --bg-primary: #1a1a1a;
      --bg-secondary: #2b2b2b;
      --bg-card: #2b2b2b;
      --text-primary: #ffffff;
      --text-secondary: #a0a0a0;
      --border-color: #3a3a3a;
      --accent: #00b389;
      --accent-hover: #009975;
    }

    .opay-container {
      min-height: 100vh;
      max-width: 600px;
      margin: 0 auto;
      background-color: var(--bg-primary);
    }

    .header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      background-color: var(--bg-secondary);
      padding: 10px;
      border-bottom: 1px solid var(--border-color);
    }

    .back-button {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 16px;
      font-weight: 500;
      cursor: pointer;
      color: var(--text-primary);
    }

    .support-icon {
      width: 48px;
      height: 48px;
      border-radius: 50%;
      overflow: hidden;
      cursor: pointer;
    }

    .support-icon img {
      width: 100%;
      height: 100%;
      object-fit: cover;
    }

    .content {
      padding: 10px;
      padding-bottom: 80px;
    }

    .receipt-card {
      background-color: var(--bg-card);
      border-radius: 12px;
      padding: 18px;
      margin: 10px;
    }

    .main-card {
      padding-top: 40px;
      margin-top: 25px;
      position: relative;
    }

    .bank-logo {
      width: 50px;
      height: 50px;
      position: absolute;
      top: -20px;
      left: 50%;
      transform: translateX(-50%);
      border-radius: 50%;
      overflow: hidden;
      cursor: pointer;
      background: white;
      display: flex;
      align-items: center;
      justify-content: center;
    }

    .bank-logo img {
      width: 100%;
      height: 100%;
      object-fit: contain;
    }

    .transaction-main {
      text-align: center;
    }

    .transfer-from {
      font-size: 14px;
      margin-bottom: 12px;
      font-weight: 600;
      color: var(--text-primary);
    }

    .amount {
      font-size: 28px;
      font-weight: 700;
      margin-bottom: 12px;
      color: var(--text-primary);
    }

    .status {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      color: var(--accent);
      font-weight: 500;
    }

    .details-title {
      font-size: 16px;
      font-weight: 600;
      margin-bottom: 16px;
      color: var(--text-primary);
    }

    .detail-row {
      display: flex;
      justify-content: space-between;
      margin-bottom: 14px;
      font-size: 14px;
      gap: 16px;
    }

    .detail-label {
      color: var(--text-secondary);
      flex-shrink: 0;
    }

    .detail-value {
      text-align: right;
      font-weight: 500;
      color: var(--text-primary);
      display: flex;
      align-items: center;
      gap: 4px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }

    .share-button {
      position: fixed;
      bottom: 15px;
      left: 50%;
      transform: translateX(-50%);
      width: calc(99% - 60px);
      max-width: 560px;
      background-color: var(--accent);
      color: white;
      border: none;
      border-radius: 50px;
      padding: 20px;
      font-size: 16px;
      font-weight: 700;
      cursor: pointer;
      z-index: 100;
    }

    .copy-icon {
      cursor: pointer;
      color: var(--text-secondary);
      width: 16px;
      height: 16px;
    }

    .arrow-left {
      width: 20px;
      height: 20px;
    }

    .chevron-right {
      width: 16px;
      height: 16px;
      color: var(--text-secondary);
    }

    .more-actions-card {
      background-color: var(--bg-card);
      border-radius: 12px;
      margin: 10px;
      margin-bottom: 16px;
      overflow: hidden;
      padding: 0;
    }

    .more-actions-image {
      position: relative;
      right: 5%;
      width: 110%;
      height: auto;
      display: block;
    }
"""

OPAY_SENDER_BANKS = [
    ("Wema Bank PLC",  "https://s3-symbol-logo.tradingview.com/wema-bank-plc--600.png"),
    ("PAYSTACK-TITAN", "https://i.ibb.co/fLkMFXr/paystack-logo-modified.png"),
]

OPAY_THEME_ASSETS = {
    "light": ("https://hebbkx1anhila5yf.public.blob.vercel-storage.com/supporticon.jpg-BCuk3oRE5B07QPx3cONHOcHLyif9Oz.jpeg",
              "https://i.postimg.cc/BZTf0VKX/new-light.jpg"),
    "dark":  ("https://i.postimg.cc/Z5YP2Xhy/darl-re-icon.jpg",
              "https://i.postimg.cc/PfFfDRt2/more-action-2.jpg"),
}


def fmt_opay_date(tx: datetime) -> str:
    day = tx.day
    suffix = "th" if 3 < day < 21 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
    return f"{tx.strftime('%b')} {day}{suffix}, {tx.year} {tx.strftime('%H:%M:%S')}"


def tpl_opay(receiver: str, amount: int, tx: datetime, theme: str = "light") -> str:
    sender_name = "UD NODE INC"
    bank_name, bank_logo = random.choice(OPAY_SENDER_BANKS)
    support_icon, more_actions = OPAY_THEME_ASSETS[theme]
    transaction_no = "25100206010050" + rand_digits(12)
    session_id = "000017250419001303" + rand_digits(12)
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="{theme}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>OPay Receipt</title>
  <style>{OPAY_CSS}</style>
</head>
<body>
  <div class="opay-container">
    <div class="header">
      <div class="back-button">
        <svg class="arrow-left" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M19 12H5M12 19l-7-7 7-7"></path>
        </svg>
        Transaction Details
      </div>
      <div class="support-icon">
        <img src="{support_icon}" alt="Support">
      </div>
    </div>

    <div class="content">
      <div>
        <div class="receipt-card main-card">
          <div class="bank-logo">
            <img src="{bank_logo}" alt="Bank Logo">
          </div>

          <div class="transaction-main">
            <div class="transfer-from">Transfer from {sender_name}</div>
            <div class="amount">₦{fmt_ngn(amount)}</div>
            <div class="status">
              <svg width="17" height="17" viewBox="0 0 20 20" fill="none">
                <path d="M10 0C4.48 0 0 4.48 0 10C0 15.52 4.48 20 10 20C15.52 20 20 15.52 20 10C20 4.48 15.52 0 10 0ZM8 15L3 10L4.41 8.59L8 12.17L15.59 4.58L17 6L8 15Z" fill="currentColor"></path>
              </svg>
              Successful
            </div>
          </div>
        </div>

        <div class="receipt-card">
          <div class="details-title">Transaction Details</div>

          <div class="detail-row">
            <div class="detail-label">Credited to</div>
            <div class="detail-value">
              Available Balance
              <svg class="chevron-right" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <path d="M9 18l6-6-6-6"></path>
              </svg>
            </div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Sender Details</div>
            <div class="detail-value">
              {sender_name}<br>{bank_name} | 042****101
            </div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Remark</div>
            <div class="detail-value">Transfer to {receiver}</div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Transaction Type</div>
            <div class="detail-value">Bank Deposit</div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Transaction No.</div>
            <div class="detail-value">
              <span style="filter: blur(4px); display: inline-block; user-select: none;">{transaction_no}</span>
              <svg class="copy-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
              </svg>
            </div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Transaction Date</div>
            <div class="detail-value">{fmt_opay_date(tx)}</div>
          </div>

          <div class="detail-row">
            <div class="detail-label">Session ID</div>
            <div class="detail-value">
              <span style="filter: blur(4px); display: inline-block; user-select: none;">{session_id}</span>
              <svg class="copy-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
              </svg>
            </div>
          </div>
        </div>

        <div class="more-actions-card">
          <img src="{more_actions}" alt="More Actions" class="more-actions-image">
        </div>

        <button class="share-button">Share Receipt</button>
      </div>
    </div>
  </div>
</body>
</html>"""


def tpl_opay_any(receiver: str, amount: int, tx: datetime) -> str:
    """OPay counts as one template; the light/dark theme is picked 50/50 here."""
    theme = random.choice(["light", "dark"])
    logger.info(f"🎨 OPay theme: {theme.title()}")
    return tpl_opay(receiver, amount, tx, theme=theme)


ZENITH_CSS = """
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
            font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', 'Roboto', 'Helvetica Neue', Arial, sans-serif;
        }

        body {
            background: #f5f5f5;
            color: #333;
            min-height: 100vh;
            max-width: 400px;
            margin: 0 auto;
            position: relative;
        }

        .receipt-container {
            display: block;
            background: #F5F5F5;
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            bottom: 0;
            z-index: 1000;
            overflow-y: auto;
            padding: 20px;
        }

        .back-button {
            background: none;
            border: none;
            font-size: 23px;
            cursor: pointer;
            padding: 10px;
            margin-bottom: 20px;
            color: #333;
            display: flex;
            align-items: center;
            justify-content: center;
            width: 40px;
            height: 40px;
        }

        .success-section {
            text-align: center;
            margin-bottom: 30px;
        }

        .success-icon {
            width: 65px;
            height: 65px;
            background: #61d08f;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            margin: 0 auto 20px;
        }

        .success-icon i {
            font-size: 40px;
            font-weight: 900;
            color: white;
        }

        .success-title {
            font-size: 24px;
            font-weight: 700;
            color: #000;
            letter-spacing: -0.5px;
        }

        .receipt-card {
            background: white;
            border-radius: 16px;
            padding: 24px;
            margin-bottom: 20px;
            position: relative;
            overflow: hidden;
            box-shadow: 0 2px 8px rgba(0, 0, 0, 0.1);
        }

        .watermark {
            position: absolute;
            top: 73%;
            left: 60%;
            transform: translate(-50%, -50%);
            opacity: 0.07;
            width: 350px;
            height: 350px;
            pointer-events: none;
        }

        .receipt-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            margin-bottom: 24px;
            position: relative;
            z-index: 1;
        }

        .receipt-header-title {
            font-size: 18px;
            font-weight: 600;
            color: #000;
            letter-spacing: -0.3px;
        }

        .zenith-logo {
            width: 60px;
            height: 60px;
            object-fit: contain;
        }

        .receipt-row {
            display: flex;
            justify-content: space-between;
            align-items: flex-start;
            margin-bottom: 20px;
            position: relative;
            z-index: 1;
        }

        .receipt-label {
            color: #666;
            font-size: 17px;
            font-weight: 600;
            flex-shrink: 0;
            letter-spacing: -0.1px;
        }

        .receipt-value {
            color: #000;
            font-size: 18px;
            font-weight: 900;
            text-align: right;
            word-break: break-word;
            margin-left: 16px;
            letter-spacing: -0.2px;
        }

        .receipt-value.amount {
            font-size: 20px;
            font-weight: 550;
        }

        .receipt-value.account-info {
            font-size: 13px;
        }

        .receipt-value.small {
            font-size: 17px;
        }

        .dotted-line {
            border-bottom: 1px dashed #E0E0E0;
            margin: 20px 0;
            position: relative;
            z-index: 1;
        }

        .transaction-id-section {
            margin-top: 24px;
            position: relative;
            z-index: 1;
        }

        .receipt-buttons {
            display: flex;
            gap: 16px;
            align-items: center;
        }

        .share-btn {
            flex: 1;
            background: white;
            border: 2px solid #E0E0E0;
            border-radius: 12px;
            padding: 14px;
            color: #333;
            font-size: 18px;
            font-weight: 500;
            cursor: pointer;
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 12px;
            letter-spacing: -0.2px;
        }

        .download-btn {
            width: 56px;
            height: 56px;
            background: white;
            border: 2px solid #E0E0E0;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            cursor: pointer;
        }

        .download-btn svg {
            width: 24px;
            height: 24px;
        }
"""

ZENITH_SENDER_BANKS = ["Opay", "Moniepoint MFB", "PalmPay", "Kuda MFB"]


def tpl_zenith(receiver: str, amount: int, tx: datetime) -> str:
    sender_name = "UD NODE INC"
    sender_bank = random.choice(ZENITH_SENDER_BANKS)
    sender_acct = f"{random.choice(['7', '8', '9'])}{rand_digits(3)}****{rand_digits(2)}"
    to_account = "0" + rand_digits(9)
    txn_id = f"2221{rand_digits(17)}<br>{rand_digits(12)}"
    date_str = f"{tx.strftime('%d-%m-%Y')}<br>{tx.strftime('%H:%M:%S')}"
    logo = "https://i.postimg.cc/g2c3CGsd/zenith-logo.webp"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Zenith Bank Receipt</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=SF+Pro+Display:wght@300;400;500;600;700&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css">
    <style>{ZENITH_CSS}</style>
</head>
<body>
    <div class="receipt-container">
        <button class="back-button">
            <i class="fa-solid fa-arrow-left"></i>
        </button>

        <div class="success-section">
            <div class="success-icon">
                <i class="fa-solid fa-check"></i>
            </div>
            <div class="success-title">Payment Successful</div>
        </div>

        <div class="receipt-card">
            <img src="{logo}" alt="Zenith Logo" class="watermark">

            <div class="receipt-header">
                <div class="receipt-header-title">Transaction Receipt</div>
                <img src="{logo}" alt="Zenith Logo" class="zenith-logo">
            </div>

            <div class="receipt-row">
                <div class="receipt-label">Amount</div>
                <div class="receipt-value amount">₦ {fmt_ngn(amount)}</div>
            </div>

            <div class="receipt-row">
                <div class="receipt-label">From</div>
                <div class="receipt-value">
                    <div>{sender_name}</div>
                    <div class="account-info">{sender_acct} ({sender_bank})</div>
                </div>
            </div>

            <div class="receipt-row">
                <div class="receipt-label">To</div>
                <div class="receipt-value"><span style="filter: blur(4px); display: inline-block; white-space: nowrap; user-select: none;">{to_account}</span></div>
            </div>

            <div class="receipt-row">
                <div class="receipt-label">Transaction Type</div>
                <div class="receipt-value">NIP/Direct Credit</div>
            </div>

            <div class="receipt-row">
                <div class="receipt-label">Date</div>
                <div class="receipt-value">{date_str}</div>
            </div>

            <div class="receipt-row">
                <div class="receipt-label">Description</div>
                <div class="receipt-value">Transfer from {sender_name} to {receiver}</div>
            </div>

            <div class="dotted-line"></div>

            <div class="transaction-id-section">
                <div class="receipt-row">
                    <div class="receipt-label">Transaction ID</div>
                    <div class="receipt-value small"><span style="filter: blur(4px); display: inline-block; user-select: none;">{txn_id}</span></div>
                </div>
            </div>
        </div>

        <div class="receipt-buttons">
            <button class="share-btn">
                Share Receipt
                <i class="fa-solid fa-share-nodes"></i>
            </button>
            <button class="download-btn">
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                    <polyline points="7 10 12 15 17 10"></polyline>
                    <line x1="12" y1="15" x2="12" y2="3"></line>
                </svg>
            </button>
        </div>
    </div>
</body>
</html>"""


TEMPLATES = [
    ("UBA Classic",       tpl_uba1),
    ("UBA Modern",        tpl_uba2),
    ("Roqqu",             tpl_roqqu),
    ("Roqqu App",         tpl_roqqu_app_any),
    # ("Kuda",              tpl_kuda),
    ("Sparkle",           tpl_sparkle),
    ("Sparkle App",       tpl_sparkle_app_any),
    ("Access Bank",       tpl_access_bank),
    ("Binance",           tpl_binance_any),
    ("FairMoney",         tpl_fairmoney),
    ("Sterling Bank",     tpl_sterling),
    ("ALAT",              tpl_alat),
    ("Moniepoint",        tpl_moniepoint),
    ("OPay",              tpl_opay_any),
    ("Zenith Bank",       tpl_zenith),
]

# Crypto templates: no UD Node Inc bank-withdrawal page, USDT caption without a name.
CRYPTO_TEMPLATES = {"Roqqu", "Roqqu App", "Binance"}


# ══════════════════════════════════════════���══════���══════════════
# PLAYWRIGHT RENDERER
# ════════════════════════════════════════════════════════════════
def get_chromium_path():
    for p in ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"]:
        if os.path.exists(p):
            return p
    return None


async def html_to_image(html: str) -> BytesIO:
    """
    Render HTML → PNG.
    Viewport: 390 px (iPhone 14 logical), device_scale_factor=3 → 1170 px wide output.
    Waits for networkidle + 3 s extra + JS img promise for CDN images.
    """
    kwargs = {
        "args": [
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
        ]
    }
    cp = get_chromium_path()
    if cp:
        kwargs["executable_path"] = cp

    async with async_playwright() as p:
        browser = await p.chromium.launch(**kwargs)
        context = await browser.new_context(
            viewport={"width": 390, "height": 844},
            device_scale_factor=3,
        )
        page = await context.new_page()

        # Load page; allow 30 s for CDN resources
        await page.set_content(
    html,
    wait_until="domcontentloaded",
    timeout=60_000
)

        # Extra pause for slower CDN hosts (ibb.co, vercel blob, postimg…)
        await asyncio.sleep(3)

        # Wait for every <img> to finish loading
        await page.evaluate("""() => {
            return Promise.all(
                Array.from(document.images)
                    .filter(img => !img.complete)
                    .map(img => new Promise(resolve => {
                        img.onload = resolve;
                        img.onerror = resolve;
                    }))
            );
        }""")

        # Expand viewport to full page height then screenshot
        height = await page.evaluate("document.documentElement.scrollHeight")
        await page.set_viewport_size({"width": 390, "height": max(height, 100)})
        data = await page.screenshot(full_page=True)
        await browser.close()

    buf = BytesIO(data)
    buf.name = "receipt.png"
    return buf


# ═══════════════����════════════════════════════════════════════════
# CHANNEL AUTO-DISCOVERY
# ════════════════════════════════════════════════════════════════
def register_channel(chat_id: int, title: str = ""):
    if chat_id not in known_channels:
        known_channels.add(chat_id)
        logger.info(f"✅ Registered channel: {chat_id}" + (f" ({title})" if title else ""))


async def on_channel_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.channel_post:
        register_channel(update.channel_post.chat.id, update.channel_post.chat.title or "")


async def on_my_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.my_chat_member:
        return
    chat   = update.my_chat_member.chat
    member = update.my_chat_member.new_chat_member
    if chat.type == "channel":
        if member.status in ("administrator", "creator"):
            register_channel(chat.id, chat.title or "")
        elif member.status in ("left", "kicked", "restricted", "member"):
            known_channels.discard(chat.id)
            logger.info(f"🗑  Removed channel (lost admin): {chat.id}")


async def scan_history(bot: Bot):
    try:
        updates = await bot.get_updates(limit=100, timeout=0)
        for u in updates:
            if u.channel_post:
                register_channel(u.channel_post.chat.id, u.channel_post.chat.title or "")
            if u.my_chat_member:
                chat   = u.my_chat_member.chat
                member = u.my_chat_member.new_chat_member
                if chat.type == "channel" and member.status in ("administrator", "creator"):
                    register_channel(chat.id, chat.title or "")
        logger.info(f"📋 History scan done — {len(known_channels)} channel(s) found")
    except Exception as e:
        logger.warning(f"History scan failed: {e}")


# ══════════════════��══════════════════════════════════════════  ══
# POSTER
# ══════════════════════════════════════════���═════════════════════
def find_template(name: str):
    """Look up a template by name, ignoring case and spaces (e.g. 'opay', 'roqqu app')."""
    key = name.replace(" ", "").lower()
    for tpl in TEMPLATES:
        if tpl[0].replace(" ", "").lower() == key:
            return tpl
    return None


async def post_to_all_channels(bot: Bot, forced_template=None):
    if not known_channels:
        logger.warning("⚠️  No channels found. Make the bot admin in a channel and send a message there.")
        return

    now      = datetime.now()
    tx_time  = transaction_time(now)
    amount   = random_amount()
    receiver = random_name()

    tpl_name, tpl_fn = forced_template or random.choice(TEMPLATES)
    logger.info(f"🎲 Template: {tpl_name} | ₦{amount:,} → {receiver}")

    # Shared recipient account for receipts that show it, so the UD Node Inc
    # withdrawal page matches the receipt (randomized each posting)
    kuda_acct = rand_digits(10) if tpl_name in ("Kuda", "FairMoney") else ""

    # Render the receipt image
    if tpl_name in ("Kuda", "FairMoney"):
        html  = tpl_fn(receiver, amount, tx_time, kuda_acct)
    else:
        html  = tpl_fn(receiver, amount, tx_time)
    image = await html_to_image(html)

    # Build the paired UD Node Inc withdrawal page (skip for Roqqu / crypto)
    udnode_image = None
    if tpl_name not in CRYPTO_TEMPLATES:
        bank_name, account_number, account_name = udnode_details_for(tpl_name, receiver, kuda_acct)
        udnode_html  = tpl_udnode(amount, tx_time, bank_name, account_number, account_name)
        udnode_image = await html_to_image(udnode_html)

    if tpl_name in CRYPTO_TEMPLATES:
        usdt = round(amount / 1600, 2)
        caption = build_caption(f"UD Node Inc has successfully credited a user with {usdt} USDT just now.")
    else:
        caption = build_caption(f"UD Node Inc has successfully credited {receiver} with {fmt_caption(amount)}.00 just now.")

    for cid in list(known_channels):
        try:
            # Delete previous message(s) if any exist
            if cid in last_message_ids:
                for mid in last_message_ids[cid]:
                    try:
                        await bot.delete_message(chat_id=cid, message_id=mid)
                        logger.info(f"🗑  Deleted previous message {mid} from {cid}")
                    except TelegramError as e:
                        logger.warning(f"⚠️  Could not delete message {mid} from {cid}: {e}")

            if udnode_image is not None:
                # Post the UD Node Inc withdrawal page + receipt together as one album
                udnode_image.seek(0)
                image.seek(0)
                media = [
                    InputMediaPhoto(media=udnode_image, caption=caption, parse_mode="HTML"),
                    InputMediaPhoto(media=image),
                ]
                messages = await bot.send_media_group(chat_id=cid, media=media)
                last_message_ids[cid] = [m.message_id for m in messages]
                logger.info(f"📤 Sent album {last_message_ids[cid]} to {cid}")
            else:
                # Roqqu: receipt only, no paired page
                image.seek(0)
                message = await bot.send_photo(chat_id=cid, photo=image, caption=caption, parse_mode="HTML")
                last_message_ids[cid] = [message.message_id]
                logger.info(f"📤 Sent message {message.message_id} to {cid}")
        except TelegramError as e:
            logger.error(f"❌ Failed to send to {cid}: {e}")


# ════════════════════════════════════════════════════════════════
# SCHEDULER
# ═══════════════════════  ════  ═══════════════════════════════════
async def scheduler(bot: Bot):
    logger.info(f"    Posting every {POST_INTERVAL_MINUTES} minute(s)")
    while True:
        await post_to_all_channels(bot)
        await asyncio.sleep(POST_INTERVAL_MINUTES * 60)


# ══════════���═════════════════════════════════════════════════════
# MAIN
# ════════════════  ═══════════════════════════════════════════════
async def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(MessageHandler(filters.ChatType.CHANNEL, on_channel_post))
    app.add_handler(ChatMemberHandler(on_my_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))

    bot = app.bot
    me  = await bot.get_me()
    logger.info(f"🤖 Started as @{me.username} | {len(TEMPLATES)} templates loaded")

    await scan_history(bot)
    await app.initialize()
    await app.start()
    await app.updater.start_polling(
        allowed_updates=["channel_post", "my_chat_member"],
        drop_pending_updates=False,
    )
    await scheduler(bot)


async def post_once(template_name: str):
    """Post a single receipt using the named template, then exit."""
    tpl = find_template(template_name)
    if tpl is None:
        names = ", ".join(t[0] for t in TEMPLATES)
        print(f"Unknown template '{template_name}'. Available: {names}")
        return

    app = Application.builder().token(BOT_TOKEN).build()
    await app.initialize()
    try:
        await scan_history(app.bot)
        await post_to_all_channels(app.bot, forced_template=tpl)
    finally:
        await app.shutdown()


if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args and args[0] == "--list":
        for t in TEMPLATES:
            print(t[0])
    elif args and args[0] == "--once":
        if len(args) < 2:
            print('Usage: python udnode_bot.py --once "Template Name"')
        else:
            asyncio.run(post_once(" ".join(args[1:])))
    else:
        asyncio.run(main())
