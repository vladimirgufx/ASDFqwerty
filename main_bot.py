from telethon import TelegramClient
from telethon.tl.functions.messages import GetBotCallbackAnswerRequest
import asyncio
import time
from datetime import datetime, timedelta, timezone
import sys
import os
import re
import random
from config import *

# ==================== КОНФИГУРАЦИЯ ====================
DEBUG_MODE = False
clients = []
account_data = {}
info_cache = {}
balance_cache = {}


# ==================== ФУНКЦИИ ВРЕМЕНИ НОВОУРАЛЬСКА ====================
def get_novouralsk_time():
    """Текущее время в Новоуральске (UTC+5)"""
    utc_time = datetime.now(timezone.utc)
    novouralsk_offset = timedelta(hours=5)
    return utc_time + novouralsk_offset


def format_novouralsk_time(dt=None):
    """Форматирует время для вывода"""
    if dt is None:
        dt = get_novouralsk_time()
    return dt.strftime('%H:%M:%S')


async def wait_until_novouralsk_time(target_hour, target_minute=0):
    """Ждёт до указанного времени в Новоуральске"""
    while True:
        now = get_novouralsk_time()
        target_today = now.replace(hour=target_hour, minute=target_minute, second=0, microsecond=0)

        if now >= target_today:
            target_today += timedelta(days=1)

        wait_seconds = (target_today - now).total_seconds()

        if wait_seconds > 3600:
            print(f"⏳ До {target_hour:02d}:{target_minute:02d} Новоуральск: {wait_seconds / 3600:.1f} часов")
        elif wait_seconds > 60:
            print(f"⏳ До {target_hour:02d}:{target_minute:02d} Новоуральск: {wait_seconds / 60:.0f} минут")
        else:
            print(f"⏳ До {target_hour:02d}:{target_minute:02d} Новоуральск: {wait_seconds:.0f} секунд")

        await asyncio.sleep(min(wait_seconds, 3600))

        if wait_seconds <= 3600:
            await asyncio.sleep(wait_seconds)
            print(f"\n✅ {format_novouralsk_time()} - ВРЕМЯ НАСТУПИЛО")
            return True


# ==================== ФУНКЦИИ ПАРСИНГА ====================
def parse_time_remaining(text):
    """Парсит время '0ч 4м 03с' -> секунды"""
    text = text.lower()

    match = re.search(r'(\d+)\s*ч\s*(\d+)\s*м\s*(\d+)\s*с', text)
    if match:
        h, m, s = map(int, match.groups())
        return h * 3600 + m * 60 + s

    match = re.search(r'(\d+)\s*м\s*(\d+)\s*с', text)
    if match:
        m, s = map(int, match.groups())
        return m * 60 + s

    if any(word in text for word in ['начислено', '+1000', 'доступен']):
        return 0

    return 0


def parse_balance(text):
    """Парсит **число** из текста"""
    matches = re.findall(r'\*\*(\d+)\*\*', text)
    for match in matches:
        num = int(match)
        if num >= 1000:
            return num
    return 0


# ==================== ОСНОВНЫЕ ФУНКЦИИ ====================
async def get_account_info(client, phone, force=False):
    """Получает информацию об аккаунте"""
    now = datetime.now()

    if not force and phone in info_cache:
        cache_time, cached_info = info_cache[phone]
        if (now - cache_time).total_seconds() < 30:
            return cached_info

    try:
        # Баланс из /profile
        if force or phone not in balance_cache or (now - balance_cache[phone]['time']).total_seconds() > 300:
            async with client.conversation(BOT_USERNAME, timeout=10) as conv:
                await conv.send_message('/profile')
                response = await conv.get_response()
                balance = parse_balance(response.text)
                balance_cache[phone] = {'balance': balance, 'time': now}

        balance = balance_cache[phone]['balance']

        # Таймер из /bonus
        async with client.conversation(BOT_USERNAME, timeout=10) as conv:
            await conv.send_message('/bonus')
            response = await conv.get_response()

            time_remaining = parse_time_remaining(response.text)

            info = {
                'balance': balance,
                'next_bonus_in': time_remaining,
                'bonus_available': time_remaining == 0,
                'bonus_response': response,
                'last_update': now
            }

            info_cache[phone] = (now, info)
            return info

    except Exception as e:
        print(f"❌ Ошибка информации {phone[-8:]}: {e}")
        return None


async def claim_bonus(client, bonus_response):
    """Нажимает кнопку получения бонуса"""
    try:
        if hasattr(bonus_response, 'reply_markup') and bonus_response.reply_markup:
            for row in bonus_response.reply_markup.rows:
                for button in row.buttons:
                    if any(word in button.text.lower() for word in ['получить', 'claim']):
                        await client(GetBotCallbackAnswerRequest(
                            peer=BOT_USERNAME,
                            msg_id=bonus_response.id,
                            data=button.data
                        ))
                        return True

        if 'начислено' in bonus_response.text.lower():
            return True

        return False

    except Exception as e:
        print(f"❌ Ошибка получения бонуса: {e}")
        return False


async def process_account(phone, data):
    """Обрабатывает один аккаунт"""
    try:
        phone_short = phone[-8:]
        client = data['client']

        info = await get_account_info(client, phone)
        if not info:
            return False

        data['info'] = info

        if info['next_bonus_in'] > 0:
            mins = info['next_bonus_in'] // 60
            secs = info['next_bonus_in'] % 60
            print(f"📱 {phone_short}: {info['balance']:>6} монет | ⏳ {mins:2d}м {secs:02d}с")
            return False
        else:
            print(f"📱 {phone_short}: {info['balance']:>6} монет | 🎁 Получаю...")

            success = await claim_bonus(client, info['bonus_response'])

            if success:
                print(f"  ✅ Бонус получен")
                if phone in info_cache:
                    del info_cache[phone]
                if phone in balance_cache:
                    del balance_cache[phone]
                return True
            else:
                print(f"  ❌ Не удалось")
                return False

    except Exception as e:
        print(f"❌ Ошибка {phone[-8:]}: {e}")
        return False


# ==================== НАКРУТКА ПОДПИСЧИКОВ ====================
async def boost_subscribers(client, amount=None):
    """Нажимает точную последовательность для накрутки подписчиков"""
    try:
        async with client.conversation(BOT_USERNAME, timeout=15) as conv:
            print(f"\n🎯 Запускаю накрутку подписчиков")

            await conv.send_message('/start')
            main_menu = await conv.get_response()

            # Находим "🔥 Накрутка"
            boost_button = None
            for row in main_menu.reply_markup.rows:
                for button in row.buttons:
                    if 'накрутка' in button.text.lower():
                        boost_button = button
                        print(f"  ✅ Нажимаю: '{button.text}'")
                        break
                if boost_button:
                    break

            if not boost_button:
                print("❌ Не найдена кнопка '🔥 Накрутка'")
                return False

            await client(GetBotCallbackAnswerRequest(
                peer=BOT_USERNAME,
                msg_id=main_menu.id,
                data=boost_button.data
            ))
            await asyncio.sleep(1)

            # Получаем меню накрутки
            try:
                boost_menu = await conv.get_response()
            except:
                messages = await client.get_messages(BOT_USERNAME, limit=2)
                boost_menu = messages[0] if messages else None

            if not boost_menu:
                print("❌ Не получил меню накрутки")
                return False

            # Находим "Подписчики"
            subs_button = None
            for row in boost_menu.reply_markup.rows:
                for button in row.buttons:
                    if 'подписчик' in button.text.lower():
                        subs_button = button
                        print(f"  ✅ Нажимаю: '{button.text}'")
                        break
                if subs_button:
                    break

            if not subs_button:
                print("❌ Не найдена кнопка 'Подписчики'")
                return False

            await client(GetBotCallbackAnswerRequest(
                peer=BOT_USERNAME,
                msg_id=boost_menu.id,
                data=subs_button.data
            ))
            await asyncio.sleep(1)

            # Определяем количество
            if amount is None:
                amount = random.randint(20, 35)

            await conv.send_message(str(amount))
            print(f"  📊 Отправляю количество: {amount}")

            await asyncio.sleep(2)
            await conv.send_message(TARGET_CHANNEL)
            print(f"  📎 Отправляю ссылку: {TARGET_CHANNEL}")

            # Подтверждение
            await asyncio.sleep(2)
            try:
                confirm_msg = await conv.get_response(timeout=5)
                if hasattr(confirm_msg, 'reply_markup'):
                    for row in confirm_msg.reply_markup.rows:
                        for button in row.buttons:
                            if 'подтверд' in button.text.lower() or 'заказ' in button.text.lower():
                                await client(GetBotCallbackAnswerRequest(
                                    peer=BOT_USERNAME,
                                    msg_id=confirm_msg.id,
                                    data=button.data
                                ))
                                print(f"  ✅ Подтверждаю: '{button.text}'")
                                break
            except:
                pass

            print(f"  🎉 Заказ на {amount} подписчиков создан!")
            return True

    except Exception as e:
        print(f"❌ Ошибка накрутки подписчиков: {e}")
        return False


async def boost_any(client, boost_type='Подписчики'):
    """Универсальная накрутка любого типа"""
    try:
        async with client.conversation(BOT_USERNAME, timeout=15) as conv:
            print(f"\n🎯 Запускаю накрутку: {boost_type}")

            await conv.send_message('/start')
            main_menu = await conv.get_response()

            # Нажимаем "🔥 Накрутка"
            boost_button = None
            for row in main_menu.reply_markup.rows:
                for button in row.buttons:
                    if 'накрутка' in button.text.lower():
                        boost_button = button
                        print(f"  🔘 Главное меню: '{button.text}'")
                        break
                if boost_button:
                    break

            if not boost_button:
                print("❌ Не найдена кнопка накрутки")
                return False

            await client(GetBotCallbackAnswerRequest(
                peer=BOT_USERNAME,
                msg_id=main_menu.id,
                data=boost_button.data
            ))
            await asyncio.sleep(1)

            # Получаем меню накрутки
            try:
                boost_menu = await conv.get_response()
            except:
                messages = await client.get_messages(BOT_USERNAME, limit=2)
                boost_menu = messages[0] if messages else None

            if not boost_menu:
                print("❌ Не получил меню накрутки")
                return False

            # Ищем нужную кнопку
            target_button = None
            for row in boost_menu.reply_markup.rows:
                for button in row.buttons:
                    if boost_type.lower() in button.text.lower():
                        target_button = button
                        break

                if target_button:
                    break

            if not target_button:
                print(f"❌ Не найдена кнопка '{boost_type}'")
                return False

            print(f"  ✅ Нажимаю: '{target_button.text}'")
            await client(GetBotCallbackAnswerRequest(
                peer=BOT_USERNAME,
                msg_id=boost_menu.id,
                data=target_button.data
            ))
            await asyncio.sleep(1)

            # Определяем количество
            amount_ranges = {
                'просмотр': (50, 100),
                'реакци': (30, 60),
                'реакци на историю': (20, 40),
                'голос': (10, 25),
                'подписчик': (20, 35)
            }

            amount = 30
            for key, (min_a, max_a) in amount_ranges.items():
                if key in boost_type.lower():
                    amount = random.randint(min_a, max_a)
                    break

            await conv.send_message(str(amount))
            print(f"  📊 Количество: {amount}")

            await asyncio.sleep(2)
            await conv.send_message(TARGET_CHANNEL)
            print(f"  📎 Ссылка: {TARGET_CHANNEL}")

            # Подтверждение
            await asyncio.sleep(2)
            try:
                confirm_msg = await conv.get_response(timeout=5)
                if hasattr(confirm_msg, 'reply_markup'):
                    for row in confirm_msg.reply_markup.rows:
                        for button in row.buttons:
                            if any(word in button.text.lower() for word in ['подтверд', 'заказ', 'создать']):
                                await client(GetBotCallbackAnswerRequest(
                                    peer=BOT_USERNAME,
                                    msg_id=confirm_msg.id,
                                    data=button.data
                                ))
                                print(f"  ✅ Подтверждено")
                                break
            except:
                pass

            print(f"  🎉 {boost_type} x{amount} запущено!")
            return True

    except Exception as e:
        print(f"❌ Ошибка {boost_type}: {e}")
        return False


# ==================== ПОКУПКА ПОДПИСЧИКОВ ЗА МОНЕТЫ ====================
async def buy_subscribers_for_coins(client, balance):
    """Покупает подписчиков на все монеты через меню бота"""
    try:
        async with client.conversation(BOT_USERNAME, timeout=15) as conv:
            print(f"  🛒 Покупаю подписчиков на {balance} монет...")

            await conv.send_message('/start')
            menu = await conv.get_response()

            # Ищем кнопку покупки за монеты
            button_found = False
            for row in menu.reply_markup.rows:
                for button in row.buttons:
                    if any(word in button.text.lower() for word in ['купить', 'пополнить', 'монет']):
                        await client(GetBotCallbackAnswerRequest(
                            peer=BOT_USERNAME,
                            msg_id=menu.id,
                            data=button.data
                        ))
                        button_found = True
                        break
                if button_found:
                    break

            if not button_found:
                return False

            await asyncio.sleep(1)
            quantity_msg = await conv.get_response()

            max_subs = balance // SUBS_PRICE
            if max_subs < 1:
                return False

            await conv.send_message(str(max_subs))
            print(f"  📊 {max_subs} подписчиков за {max_subs * SUBS_PRICE} монет")

            await asyncio.sleep(1)
            await conv.send_message(TARGET_CHANNEL)

            print(f"  ✅ Успешно")
            return True

    except Exception as e:
        print(f"❌ Ошибка покупки: {e}")
        return False


# ==================== УПРАВЛЕНИЕ АККАУНТАМИ ====================
async def setup_clients():
    """Настройка клиентов"""
    print("\n" + "=" * 60)
    print("НАСТРОЙКА АККАУНТОВ")
    print("=" * 60)

    for phone in PHONE_NUMBERS:
        try:
            session_file = f'sessions/{phone}'
            if not os.path.exists(session_file + '.session'):
                print(f"❌ Нет сессии: {phone[-8:]}")
                continue

            client = TelegramClient(session_file, API_ID, API_HASH)
            await client.connect()

            if not await client.is_user_authorized():
                print(f"❌ Не авторизован: {phone[-8:]}")
                await client.disconnect()
                continue

            account_data[phone] = {'client': client}
            print(f"✅ {phone[-8:]} готов")
            clients.append(client)

        except Exception as e:
            print(f"❌ {phone[-8:]}: {e}")

    print(f"\n📊 Готово: {len(clients)}/{len(PHONE_NUMBERS)}")


# ==================== РАБОЧИЕ ПРОЦЕССЫ ====================
async def bonus_worker():
    """Сбор бонусов"""
    print(f"\n🚀 Сбор бонусов запущен")
    print(f"   Текущее время в Новоуральске: {format_novouralsk_time()}\n")

    while True:
        try:
            print(f"\n[{format_novouralsk_time()}] Проверка бонусов")
            print("-" * 40)

            for phone, data in account_data.items():
                await process_account(phone, data)
                await asyncio.sleep(1)

            # Определяем время до следующей проверки
            wait_times = []
            for phone, data in account_data.items():
                if 'info' in data:
                    t = data['info']['next_bonus_in']
                    if t > 0:
                        wait_times.append(t)

            if wait_times:
                min_wait = min(wait_times)
                wait_seconds = max(10, min_wait)

                if wait_seconds > 60:
                    next_check = get_novouralsk_time() + timedelta(seconds=wait_seconds)
                    print(f"\n⏰ Жду {wait_seconds // 60} минут {wait_seconds % 60} секунд...")
                    print(f"   Следующая проверка в: {format_novouralsk_time(next_check)}")
                else:
                    next_check = get_novouralsk_time() + timedelta(seconds=wait_seconds)
                    print(f"\n⏰ Жду {wait_seconds} секунд...")
                    print(f"   Следующая проверка в: {format_novouralsk_time(next_check)}")

                await asyncio.sleep(wait_seconds)
            else:
                print(f"\n⏰ Все бонусы доступны, жду 1 минуту...")
                await asyncio.sleep(60)

        except Exception as e:
            print(f"❌ Ошибка в bonus_worker: {e}")
            await asyncio.sleep(60)


async def daily_spend_worker():
    """Ежедневная трата монет в 00:05 по Новоуральску"""
    print(f"\n💰 Ежедневная покупка за монеты активирована (00:05 Новоуральск)")
    print(f"   Текущее время в Новоуральске: {format_novouralsk_time()}\n")

    while True:
        try:
            # Ждём до 00:05 по Новоуральску
            await wait_until_novouralsk_time(0, 5)

            print(f"\n{'=' * 60}")
            print(f"🛒 {format_novouralsk_time()} - ПОКУПКА ПОДПИСЧИКОВ ЗА МОНЕТЫ")
            print(f"{'=' * 60}")

            # Обновляем балансы
            print("\n🔄 Обновляю балансы...")
            for phone, data in account_data.items():
                info = await get_account_info(data['client'], phone, force=True)
                if info:
                    data['info'] = info

            total_spent = 0
            successful_purchases = 0

            for phone, data in account_data.items():
                if 'info' in data:
                    balance = data['info']['balance']
                    phone_short = phone[-8:]

                    if balance >= MIN_BALANCE_FOR_PURCHASE:
                        print(f"\n📱 {phone_short}: {balance} монет")
                        success = await buy_subscribers_for_coins(data['client'], balance)

                        if success:
                            total_spent += balance
                            successful_purchases += 1

                            await asyncio.sleep(5)
                            fresh_info = await get_account_info(data['client'], phone, force=True)
                            if fresh_info:
                                data['info'] = fresh_info
                                print(f"  💳 Новый баланс: {fresh_info['balance']} монет")
                        else:
                            print(f"  ❌ Не удалось купить")
                    else:
                        print(f"\n📱 {phone_short}: {balance} монет (мало для покупки)")

            print(f"\n{'=' * 60}")
            print(f"✅ ПОКУПКА ЗАВЕРШЕНА")
            print(f"   Успешных покупок: {successful_purchases}/{len(account_data)}")
            print(f"   Потрачено: {total_spent} монет")
            print(f"   Время в Новоуральске: {format_novouralsk_time()}")
            print(f"{'=' * 60}\n")

            await asyncio.sleep(60)

        except Exception as e:
            print(f"❌ Ошибка в daily_spend_worker: {e}")
            await asyncio.sleep(3600)


async def daily_boost_scheduler():
    """Ежедневная накрутка в 00:00 по Новоуральску"""
    print(f"\n📅 Ежедневная накрутка активирована (00:00 Новоуральск)")
    print(f"   Текущее время в Новоуральске: {format_novouralsk_time()}\n")

    while True:
        try:
            # Ждём до 00:00 по Новоуральску
            await wait_until_novouralsk_time(0, 0)

            print(f"\n{'=' * 60}")
            print(f"🎯 {format_novouralsk_time()} - ЕЖЕДНЕВНАЯ НАКРУТКА")
            print(f"{'=' * 60}")

            accounts = list(account_data.items())
            boost_types = ['Подписчики', 'Просмотры', 'Реакции', 'Реакции на Историю', 'Голоса в опрос']

            successful_boosts = 0

            for i, boost_type in enumerate(boost_types):
                if i < len(accounts):
                    phone, data = accounts[i]
                    phone_short = phone[-8:]

                    print(f"\n👤 Аккаунт {phone_short} -> {boost_type}")

                    if boost_type == 'Подписчики':
                        success = await boost_subscribers(data['client'])
                    else:
                        success = await boost_any(data['client'], boost_type)

                    if success:
                        successful_boosts += 1
                        print(f"  ✅ Успешно запущено")
                    else:
                        print(f"  ❌ Не удалось запустить")

                    await asyncio.sleep(3)

            print(f"\n{'=' * 60}")
            print(f"✅ ЕЖЕДНЕВНАЯ НАКРУТКА ЗАВЕРШЕНА")
            print(f"   Успешно: {successful_boosts}/{len(boost_types)} видов")
            print(f"   Время в Новоуральске: {format_novouralsk_time()}")
            print(f"{'=' * 60}\n")

            await asyncio.sleep(60)

        except Exception as e:
            print(f"❌ Ошибка в daily_boost_scheduler: {e}")
            await asyncio.sleep(3600)


# ==================== ГЛАВНАЯ ФУНКЦИЯ ====================
async def main():
    """Главная функция"""
    print("\n" + "=" * 60)
    print("🤖 БОТ ДЛЯ НАКРУТКИ ПОДПИСЧИКОВ")
    print("=" * 60)

    print(f"\n📍 Текущее время в Новоуральске: {format_novouralsk_time()}")
    print(f"📍 Таймзона: UTC+5 (Новоуральск)")

    await setup_clients()

    if not clients:
        print("❌ Нет аккаунтов")
        return

    print(f"\n⚙️ КОНФИГУРАЦИЯ:")
    print(f"   Аккаунтов: {len(clients)}")
    print(f"   Канал: {TARGET_CHANNEL}")
    print(f"   Текущее время: {format_novouralsk_time()}")
    print(f"   Бонусы: каждый час")
    print(f"   Покупка за монеты: 00:05 (Новоуральск)")
    print(f"   Ежедневная накрутка: 00:00 (Новоуральск)")
    print("=" * 60)

    # Запуск всех процессов
    bonus_task = asyncio.create_task(bonus_worker())
    spend_task = asyncio.create_task(daily_spend_worker())
    boost_task = asyncio.create_task(daily_boost_scheduler())

    try:
        await asyncio.gather(bonus_task, spend_task, boost_task)
    except KeyboardInterrupt:
        print("\n\n🛑 Остановка по команде пользователя...")
    except Exception as e:
        print(f"\n\n💥 Критическая ошибка: {e}")
    finally:
        bonus_task.cancel()
        spend_task.cancel()
        boost_task.cancel()

        for phone, data in account_data.items():
            await data['client'].disconnect()

        print("\n✅ Все соединения закрыты")
        print(f"👋 Бот остановлен в {format_novouralsk_time()}")


# ==================== ЗАПУСК ====================
if __name__ == '__main__':
    print("🚀 Инициализация бота...")

    os.makedirs('sessions', exist_ok=True)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nПрервано пользователем")
    except Exception as e:
        print(f"\nФатальная ошибка: {e}")