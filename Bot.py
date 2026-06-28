import json
import time
import uuid
import base64
import os
import threading
import random
import cloudscraper
import telebot
from telebot.types import Message
from nacl.public import PublicKey, SealedBox

# ================= کلاس رنگ‌های کنسول (برای لاگ Railway) =================
class Colors:
    RESET = '\033[0m'
    BOLD = '\033[1m'
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    CYAN = '\033[96m'

# ================= تنظیمات اصلی =================
BOT_TOKEN = os.environ.get("BOT_TOKEN", "توکن_ربات_شما")
bot = telebot.TeleBot(BOT_TOKEN)

DELAY_MIN = 15
DELAY_MAX = 30

SERVER_PUBLIC_KEY_B64 = "eUhcujcdUs07+XAa6jPweavHMp26he6HCfowMUlaI08="
TOKEN_ENDPOINT_URL = "https://snappfood.ir/oauth2/default/token"
STATUS_ENDPOINT_URL = "https://snappfood.ir/oauth2/default/status"
CLIENT_ID = "snappfood_pwa"
CLIENT_SECRET = "snappfood_pwa_secret"
EXPRESS_SSO_URL = "https://api.snapp.express/mobile/v2/user/snapp-sso"

LAT = "35.677811"
LONG = "51.015175"

PROXY_URL = "http://6f05828d954209c18b50__cr.ir:93cc122d6b59f8d8@gw.dataimpulse.com:823"
PROXIES = {"http": PROXY_URL, "https": PROXY_URL}

try:
    server_public_key_bytes = base64.b64decode(SERVER_PUBLIC_KEY_B64)
    server_public_key = PublicKey(server_public_key_bytes)
except Exception as e:
    print(f"{Colors.RED}🔴 خطای بحرانی کلید: {e}{Colors.RESET}")
    exit(1)

# ================= توابع هسته =================
def get_scraper_session():
    scraper = cloudscraper.create_scraper(
        browser={'browser': 'chrome', 'platform': 'android', 'desktop': False}
    )
    scraper.proxies.update(PROXIES)
    return scraper

def get_device_time():
    return int(time.time())

def get_server_time_diff(session):
    try:
        res = session.get(STATUS_ENDPOINT_URL, timeout=15)
        if res.status_code == 200:
            return int(res.json().get("data", {}).get("time", get_device_time())) - get_device_time()
    except: pass
    return 0

def seal_data_with_sodium(data_dict, public_key_obj):
    json_string = json.dumps(data_dict).encode('utf-8')
    return base64.b64encode(SealedBox(public_key_obj).encrypt(json_string)).decode('utf-8')

def refresh_snappfood_token(current_refresh_token, device_uid):
    with get_scraper_session() as session:
        session.headers.update({
            "x-is-bonyan": "true",
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36",
            "Content-Type": "application/json;charset=UTF-8",
            "Origin": "https://m.snappfood.ir",
        })
        body = {
            "time": get_device_time() + get_server_time_diff(session),
            "device_uid": device_uid,
            "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
            "scopes": ["mobile_v2", "mobile_v1", "webview"], 
            "grant_type": "refresh_token", "refresh_token": current_refresh_token
        }
        try:
            res = session.post(TOKEN_ENDPOINT_URL, json={"data": seal_data_with_sodium(body, server_public_key)}, timeout=25)
            if res.status_code == 200:
                data = res.json().get("data", {})
                return data.get("access_token"), data.get("refresh_token", current_refresh_token)
        except: pass
    return None, None

def check_express_orders(snappfood_access_token, device_uid):
    with get_scraper_session() as session:
        session.headers.update({
            "accept": "application/json, text/plain, */*",
            "origin": "https://snapp.market",
            "user-agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36"
        })
        try:
            sso_res = session.get(EXPRESS_SSO_URL, params={
                "token": snappfood_access_token, "sso_channel": "food", "client": "JEK_PWA",
                "deviceType": "JEK_PWA", "appVersion": "1.393.12", "UDID": device_uid, "lat": LAT, "long": LONG
            }, timeout=20)
            if sso_res.status_code != 200: return "ERROR"
            
            express_token = sso_res.json().get("data", {}).get("oauth2_token", {}).get("access_token")
            if not express_token: return "ERROR"
            
            session.headers.update({"authorization": f"Bearer {express_token}"})
            has_real_purchase = False
            
            for url in [
                "https://api.snapp.express/mobile/v1/order/reorder",
                "https://api.snapp.express/mobile/v4/order/external/reorder",
                "https://api.snapp.express/oms/v1/orders/history"
            ]:
                params = {"client": "JEK_PWA", "deviceType": "JEK_PWA", "appVersion": "1.393.12", "UDID": device_uid, "lat": LAT, "long": LONG, "vendorSuperType": "SUPERMARKET"}
                if "oms" in url: params["active"] = "false"
                else: params.update({"page": "0", "size": "20", "split_page": "0"})

                res = session.get(url, params=params, timeout=15)
                if res.status_code == 200:
                    dt = res.json().get("data", {})
                    orders = dt.get("orders", []) if isinstance(dt, dict) else (dt if isinstance(dt, list) else [])
                    for order in orders:
                        if order.get("isCanceled") is False or order.get("status") in ["DELIVERED", "COMPLETED", "SUCCESS"]:
                            has_real_purchase = True
                            break
                if has_real_purchase: break 
            return has_real_purchase
        except: return "ERROR"

# ================= رابط کاربری تلگرام و کنسول =================
def update_dashboard(chat_id, msg_id, total, current, phone, z_count, p_count, e_count, status_text):
    """تابع ساخت داشبورد زنده تلگرامی"""
    text = (
        f"🚀 **داشبورد زنده پردازش اکانت‌ها**\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📊 **پیشرفت:** [ {current} از {total} ]\n"
        f"📱 **شماره فعلی:** `{phone}`\n\n"
        f"📈 **آمار لحظه‌ای:**\n"
        f"   🎁 اکانت‌های صفر: **{z_count}**\n"
        f"   ⚠️ خرید دار: **{p_count}**\n"
        f"   ❌ خطا/نامعتبر: **{e_count}**\n\n"
        f"🔄 **وضعیت سیستم:**\n"
        f"_{status_text}_"
    )
    try:
        bot.edit_message_text(text, chat_id, msg_id, parse_mode="Markdown")
    except:
        pass # نادیده گرفتن ارور تکراری بودن متن

def process_tokens_thread(chat_id, tokens_list):
    progress_msg = bot.send_message(chat_id, "⏳ در حال راه‌اندازی داشبورد زنده...")
    
    zero_purchase_accounts = []
    generated_links = []
    output_txt = f"zero_links_{chat_id}.txt"
    output_json = f"zero_accounts_{chat_id}.json"
    
    stats_zero = 0
    stats_purchased = 0
    stats_error = 0
    total = len(tokens_list)
    
    print(f"\n{Colors.CYAN}{Colors.BOLD}=== شروع پردازش {total} اکانت ==={Colors.RESET}")

    for index, item in enumerate(tokens_list):
        phone = item.get('phone', 'N/A')
        device_uid = str(uuid.uuid4())
        
        # آپدیت تلگرام (شروع بررسی)
        update_dashboard(chat_id, progress_msg.message_id, total, index+1, phone, stats_zero, stats_purchased, stats_error, "درحال ارتباط با سرورهای اسنپ...")
        print(f"{Colors.BOLD}[{index+1}/{total}] بررسی: {phone}{Colors.RESET}")
            
        new_access_token, new_refresh_token = refresh_snappfood_token(item.get('refresh_token'), device_uid)
        
        if new_access_token:
            has_purchase = check_express_orders(new_access_token, device_uid)
            if has_purchase == False: 
                stats_zero += 1
                magic_link = f"https://snapp.market/?source=jek_pwa-food&food_service_design=new&token={new_access_token}&sso_channel=food"
                generated_links.append(f"{phone} | {magic_link}")
                zero_purchase_accounts.append({
                    "phone": phone, "express_login_link": magic_link, "new_snappfood_refresh_token": new_refresh_token 
                })
                print(f"   {Colors.GREEN}🎁 نتیجه: صفر (لینک ذخیره شد){Colors.RESET}")
            elif has_purchase == True:
                stats_purchased += 1
                print(f"   {Colors.YELLOW}⚠️ نتیجه: دارای سابقه خرید{Colors.RESET}")
            else:
                stats_error += 1
                print(f"   {Colors.RED}❌ نتیجه: خطای دریافت تاریخچه{Colors.RESET}")
        else:
            stats_error += 1
            print(f"   {Colors.RED}❌ نتیجه: توکن منقضی یا مسدود{Colors.RESET}")

        # آپدیت تلگرام (وقفه)
        if index < total - 1:
            sleep_time = random.randint(DELAY_MIN, DELAY_MAX)
            update_dashboard(chat_id, progress_msg.message_id, total, index+1, phone, stats_zero, stats_purchased, stats_error, f"توقف امنیتی برای {sleep_time} ثانیه ⏳")
            time.sleep(sleep_time)

    # پایان کار و ارسال گزارش
    print(f"\n{Colors.CYAN}=== پردازش تمام شد | صفر: {stats_zero} | خریددار: {stats_purchased} | خطا: {stats_error} ==={Colors.RESET}\n")
    
    final_text = (
        f"🎉 **عملیات با موفقیت پایان یافت!**\n\n"
        f"📊 **گزارش نهایی:**\n"
        f"🔹 بررسی شده: {total}\n"
        f"🎁 اکانت صفر: {stats_zero}\n"
        f"⚠️ خرید دار: {stats_purchased}\n"
        f"❌ مسدود/خطا: {stats_error}\n\n"
        f"👇 فایل‌های خروجی شما:"
    )
    bot.edit_message_text(final_text, chat_id, progress_msg.message_id, parse_mode="Markdown")

    if generated_links:
        with open(output_txt, 'w', encoding='utf-8') as f:
            for entry in generated_links: f.write(entry + "\n")
        with open(output_json, 'w', encoding='utf-8') as f:
            json.dump(zero_purchase_accounts, f, ensure_ascii=False, indent=4)
            
        with open(output_txt, 'rb') as f1, open(output_json, 'rb') as f2:
            bot.send_document(chat_id, f1, caption="🔗 فایل لینک‌ها (شماره | لینک)")
            bot.send_document(chat_id, f2, caption="📂 بکاپ توکن‌های جدید")
            
        os.remove(output_txt)
        os.remove(output_json)

@bot.message_handler(commands=['start'])
def send_welcome(message: Message):
    bot.reply_to(message, "سلام! 👋\nفایل `input.json` خود را ارسال کنید تا گزارش زنده را شروع کنم.")

@bot.message_handler(content_types=['document'])
def handle_docs(message: Message):
    try:
        if not message.document.file_name.endswith('.json'):
            bot.reply_to(message, "❌ فرمت فایل باید JSON باشد.")
            return

        file_info = bot.get_file(message.document.file_id)
        data = json.loads(bot.download_file(file_info.file_path).decode('utf-8'))
        tokens_list = [{"refresh_token": i["refresh_token"], "phone": i.get("phone", "N/A")} for i in data if "refresh_token" in i]
        
        if not tokens_list:
            bot.reply_to(message, "❌ فایل فاقد `refresh_token` معتبر است.")
            return
            
        threading.Thread(target=process_tokens_thread, args=(message.chat.id, tokens_list)).start()
    except Exception as e:
        bot.reply_to(message, f"❌ خطا: {str(e)}")

if __name__ == "__main__":
    print(f"{Colors.GREEN}{Colors.BOLD}🤖 ربات با داشبورد زنده روشن شد...{Colors.RESET}")
    bot.infinity_polling()
