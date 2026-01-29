from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
import asyncio
import os
from config import API_ID, API_HASH, PHONE_NUMBERS


async def setup_sessions():
    """Создание сессий для всех номеров"""
    print("Настройка сессий...")

    if not os.path.exists('sessions'):
        os.makedirs('sessions')

    for phone in PHONE_NUMBERS:
        try:
            print(f"\n--- Настройка {phone} ---")
            client = TelegramClient(f'sessions/{phone}', API_ID, API_HASH)
            await client.connect()

            if not await client.is_user_authorized():
                print(f"Отправка кода на {phone}...")
                await client.send_code_request(phone)
                code = input(f"Код для {phone}: ").strip()

                try:
                    await client.sign_in(phone, code)
                except SessionPasswordNeededError:
                    password = input(f"Пароль 2FA для {phone}: ").strip()
                    await client.sign_in(password=password)

            me = await client.get_me()
            print(f"✅ Успех: {me.first_name} ({me.phone})")
            await client.disconnect()

        except Exception as e:
            print(f"❌ Ошибка {phone}: {e}")


if __name__ == '__main__':
    asyncio.run(setup_sessions())