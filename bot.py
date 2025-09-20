import aiohttp
import asyncio
import logging
import qrcode
import html
import json
import os
import re
from datetime import datetime
from aiogram import Bot, Dispatcher, types
from dotenv import load_dotenv
from bs4 import BeautifulSoup
from io import BytesIO

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()
TOKEN = os.getenv('TOKEN')
CHANNEL = os.getenv('CHANNEL')

if not all([TOKEN, CHANNEL]):
    logger.error("Отсутствуют необходимые переменные")
    exit(1)

bot = Bot(token=TOKEN)
dp = Dispatcher()

def load_bridges():
    try:
        with open('bridges.json', 'r') as f:
            data = json.load(f)
            if "obfs4_batch" not in data:
                data["obfs4_batch"] = []
            return data
    except (FileNotFoundError, json.JSONDecodeError):
        default_data = {
            "vanilla": {"sent": [], "unsent": []},
            "obfs4": {"sent": [], "unsent": []},
            "webtunnel": {"sent": [], "unsent": []},
            "obfs4_batch": []
        }
        with open('bridges.json', 'w') as f:
            json.dump(default_data, f, indent=2)
        return default_data
    except Exception as e:
        logger.error(f"Ошибка загрузки базы мостов: {e}")
        return {
            "vanilla": {"sent": [], "unsent": []},
            "obfs4": {"sent": [], "unsent": []},
            "webtunnel": {"sent": [], "unsent": []},
            "obfs4_batch": []
        }

def save_bridges(data):
    try:
        for bridge_type in ["vanilla", "obfs4", "webtunnel"]:
            if len(data[bridge_type]["sent"]) > 100:
                data[bridge_type]["sent"] = data[bridge_type]["sent"][-100:]
        with open('bridges.json', 'w') as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        logger.error(f"Ошибка сохранения базы мостов: {e}")

async def fetch_bridges(url):
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        async with aiohttp.ClientSession() as session:
            async with session.get(url, headers=headers, timeout=30) as response:
                return await response.text()
    except Exception as e:
        logger.error(f"Ошибка получения данных с {url}: {e}")
        return ""

def parse_bridges(html_content, bridge_type):
    bridges = []
    try:
        soup = BeautifulSoup(html_content, 'html.parser')
        bridge_lines_div = soup.find('div', id='bridgelines')
        if bridge_lines_div:
            text_content = bridge_lines_div.get_text(separator='\n')
            lines = text_content.split('\n')
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                if bridge_type == "vanilla":
                    if re.match(r'^\d+\.\d+\.\d+\.\d+:\d+\s+[A-F0-9]{40}$', line):
                        bridges.append(line)
                elif bridge_type == "obfs4":
                    if line.startswith('obfs4 '):
                        bridges.append(line)
                elif bridge_type == "webtunnel":
                    if line.startswith('webtunnel '):
                        bridges.append(line)
        else:
            logger.warning("Блок bridgelines не найден в HTML")
    except Exception as e:
        logger.error(f"Ошибка парсинга HTML: {e}")
        lines = html_content.split('\n')
        for line in lines:
            line = html.unescape(line.strip())
            line = re.sub(r'<br\s*/?>', '', line)
            if bridge_type == "vanilla" and line.startswith("bridge "):
                bridges.append(line.replace("bridge ", "", 1))
            elif bridge_type != "vanilla" and line.startswith(bridge_type + " "):
                bridges.append(line)
    return bridges

def generate_qr_code(bridges_text: str) -> BytesIO:
    try:
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_L,
            box_size=10,
            border=4
        )
        qr.add_data(bridges_text)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        img_buffer = BytesIO()
        img.save(img_buffer)
        img_buffer.seek(0)
        return img_buffer
    except Exception as e:
        logger.error(f"Ошибка генерации QR-кода: {e}")
        return None

async def send_bridges_with_qr(bridge_type, bridges_text):
    try:
        date_str = datetime.now().strftime("%d-%m-%Y")
        message_text = f"{date_str}\n{bridge_type.capitalize()}\n\n```Bridges\n{bridges_text}\n```"
        qr_buffer = generate_qr_code(bridges_text)
        if not qr_buffer:
            logger.error(f"Не удалось сгенерировать QR-код для {bridge_type} мостов")
            await bot.send_message(CHANNEL, message_text, parse_mode='Markdown')
        else:
            await bot.send_photo(
                CHANNEL,
                photo=types.BufferedInputFile(qr_buffer.read(), filename="bridges_qr.png"),
                caption=message_text,
                parse_mode='Markdown'
            )
            qr_buffer.close()
        logger.info(f"Отправлены {bridge_type} мосты с QR-кодом")
    except Exception as e:
        logger.error(f"Ошибка отправки мостов с QR-кодом: {e}")

async def send_bridges_without_qr(bridge_type, bridges_text):
    try:
        date_str = datetime.now().strftime("%d-%m-%Y")
        message_text = f"{date_str}\n{bridge_type.capitalize()}\n\n```Bridges\n{bridges_text}\n```"
        await bot.send_message(CHANNEL, message_text, parse_mode='Markdown')
        logger.info(f"Отправлены {bridge_type} мосты без QR-кода")
    except Exception as e:
        logger.error(f"Ошибка отправки мостов без QR-кода: {e}")

async def check_and_send_bridges(bridge_type, url):
    try:
        html_content = await fetch_bridges(url)
        if not html_content:
            logger.error(f"Пустой ответ от {url}")
            return
        current_bridges = parse_bridges(html_content, bridge_type)
        logger.info(f"Найдено {len(current_bridges)} {bridge_type} мостов")
        if not current_bridges:
            logger.warning(f"{bridge_type} мосты не найдены")
            return
        bridges_data = load_bridges()
        unsent_bridges = bridges_data[bridge_type]["unsent"]
        sent_bridges = bridges_data[bridge_type]["sent"]
        new_bridges = [bridge for bridge in current_bridges if
                       bridge not in unsent_bridges and bridge not in sent_bridges]
        if new_bridges:
            unsent_bridges.extend(new_bridges)
            bridges_data[bridge_type]["unsent"] = unsent_bridges
            save_bridges(bridges_data)
            logger.info(f"Добавлено {len(new_bridges)} новых {bridge_type} мостов")
        unsent_count = len(unsent_bridges)
        if unsent_count >= 2:
            bridges_to_send = unsent_bridges[:2]
            bridges_text = "\n\n".join(bridges_to_send)
            await send_bridges_with_qr(bridge_type, bridges_text)
            sent_bridges.extend(bridges_to_send)
            bridges_data[bridge_type]["sent"] = sent_bridges
            bridges_data[bridge_type]["unsent"] = unsent_bridges[2:]
            if bridge_type == "obfs4":
                bridges_data["obfs4_batch"].extend(bridges_to_send)
                if len(bridges_data["obfs4_batch"]) >= 6:
                    batch_to_send = bridges_data["obfs4_batch"][:6]
                    batch_text = "\n\n".join(batch_to_send)
                    await send_bridges_without_qr("obfs4", batch_text)
                    bridges_data["obfs4_batch"] = bridges_data["obfs4_batch"][6:]
            save_bridges(bridges_data)
            logger.info(f"Отправлено 2 {bridge_type} моста с QR-кодом")
    except Exception as e:
        logger.error(f"Ошибка проверки или отправки {bridge_type} мостов: {e}")

async def scheduled_task():
    while True:
        try:
            logger.info("Запуск проверки новых мостов...")
            await check_and_send_bridges("vanilla", "https://bridges.torproject.org/bridges?transport=vanilla")
            await asyncio.sleep(5)
            await check_and_send_bridges("obfs4", "https://bridges.torproject.org/bridges?transport=obfs4")
            await asyncio.sleep(5)
            await check_and_send_bridges("webtunnel", "https://bridges.torproject.org/bridges?transport=webtunnel")
        except Exception as e:
            logger.error(f"Ошибка в scheduled task: {e}")
        await asyncio.sleep(60)

async def main():
    logger.info("Бот запущен")
    try:
        await scheduled_task()
    except asyncio.CancelledError:
        pass
    except Exception as e:
        logger.error(f"Критическая ошибка: {e}")
    finally:
        await bot.close()
        logger.info("Бот остановлен")

if __name__ == "__main__":
    asyncio.run(main())