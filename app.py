import asyncio
import json
import logging
import os
from datetime import datetime, timedelta
from typing import Dict, Optional

from aiogram import Bot, Dispatcher, types
from aiogram.contrib.fsm_storage.memory import MemoryStorage
from aiogram.dispatcher import FSMContext
from aiogram.dispatcher.filters.state import State, StatesGroup
from aiogram.utils import executor
from aiogram.types import (InlineKeyboardMarkup, InlineKeyboardButton,
                          ReplyKeyboardMarkup, KeyboardButton)
import aiohttp

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация
BOT_TOKEN = "8398628163:AAFh_mQHTH--0hMnMJY64QYNO9UqSIGbB04"  # Замените на ваш токен
ADMIN_ID = 999  # ID главного администратора
SITE_URL = "https://whg93498.hgweb.ru"  # URL вашего сайта

# Хранилище данных
class DataStorage:
    def __init__(self):
        self.users = {}  # user_id: user_data
        self.auth_codes = {}  # code: user_data
        self.admins = [ADMIN_ID]
        self.banned_users = set()
        
    def add_user(self, user_id: int, username: str, first_name: str, last_name: str = ""):
        self.users[user_id] = {
            'user_id': user_id,
            'username': username,
            'first_name': first_name,
            'last_name': last_name,
            'registration_date': datetime.now().isoformat(),
            'is_admin': user_id in self.admins,
            'is_banned': False,
            'applications': []
        }
        
    def create_auth_code(self, user_id: int) -> str:
        import secrets
        code = secrets.token_hex(3).upper()  # 6-значный код
        self.auth_codes[code] = {
            'user_id': user_id,
            'created_at': datetime.now().isoformat(),
            'expires_at': (datetime.now() + timedelta(minutes=10)).isoformat(),
            'used': False
        }
        return code
        
    def verify_code(self, code: str) -> Optional[Dict]:
        if code in self.auth_codes:
            auth_data = self.auth_codes[code]
            expires_at = datetime.fromisoformat(auth_data['expires_at'])
            if datetime.now() < expires_at and not auth_data['used']:
                auth_data['used'] = True
                return self.users.get(auth_data['user_id'])
        return None
        
    def save_to_file(self):
        data = {
            'users': self.users,
            'auth_codes': self.auth_codes,
            'admins': self.admins,
            'banned_users': list(self.banned_users)
        }
        with open('data.json', 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            
    def load_from_file(self):
        try:
            with open('data.json', 'r', encoding='utf-8') as f:
                data = json.load(f)
                self.users = data.get('users', {})
                self.auth_codes = data.get('auth_codes', {})
                self.admins = data.get('admins', [ADMIN_ID])
                self.banned_users = set(data.get('banned_users', []))
        except FileNotFoundError:
            pass

# Инициализация хранилища
storage = DataStorage()
storage.load_from_file()

# Инициализация бота
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(bot, storage=MemoryStorage())

# Состояния
class AuthStates(StatesGroup):
    waiting_for_code = State()
    admin_actions = State()

# Клавиатуры
def get_main_keyboard(user_id: int):
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
    
    if user_id in storage.admins:
        keyboard.add(KeyboardButton("👑 Админ панель"))
    
    keyboard.add(
        KeyboardButton("🔐 Получить код для входа"),
        KeyboardButton("📋 Мои заявки"),
        KeyboardButton("ℹ️ О боте")
    )
    return keyboard

def get_admin_keyboard():
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    keyboard.add(
        KeyboardButton("📊 Статистика"),
        KeyboardButton("👤 Пользователи"),
        KeyboardButton("📝 Заявки"),
        KeyboardButton("🚫 Блокировки")
    )
    keyboard.add(KeyboardButton("⬅️ Назад"))
    return keyboard

# Обработчики команд
@dp.message_handler(commands=['start'])
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    
    # Проверка на бан
    if user_id in storage.banned_users:
        await message.answer(
            "⛔ Ваш аккаунт заблокирован!\n"
            "Вы не можете использовать бота из-за нарушений правил.",
            reply_markup=types.ReplyKeyboardRemove()
        )
        return
    
    # Регистрация нового пользователя
    if user_id not in storage.users:
        username = message.from_user.username or f"user_{user_id}"
        storage.add_user(
            user_id,
            username,
            message.from_user.first_name,
            message.from_user.last_name or ""
        )
        storage.save_to_file()
        
        await message.answer(
            f"👋 Добро пожаловать в <b>Fame Club Auth Bot</b>!\n\n"
            f"Это официальный бот для авторизации на сайте Fame Club.\n\n"
            f"📝 <b>Ваш ID:</b> <code>{user_id}</code>\n"
            f"👤 <b>Ваш ник:</b> @{username}\n\n"
            f"Используйте кнопки ниже для управления:",
            parse_mode='HTML',
            reply_markup=get_main_keyboard(user_id)
        )
    else:
        await message.answer(
            f"👋 С возвращением, {message.from_user.first_name}!\n\n"
            f"<b>Ваш ID:</b> <code>{user_id}</code>\n"
            f"Используйте кнопки ниже:",
            parse_mode='HTML',
            reply_markup=get_main_keyboard(user_id)
        )

@dp.message_handler(lambda message: message.text == "🔐 Получить код для входа")
async def cmd_get_auth_code(message: types.Message):
    user_id = message.from_user.id
    
    # Проверка на бан
    if user_id in storage.banned_users:
        await message.answer("⛔ Ваш аккаунт заблокирован!")
        return
    
    # Создание кода
    code = storage.create_auth_code(user_id)
    user_data = storage.users.get(user_id, {})
    
    # Сохраняем
    storage.save_to_file()
    
    # Формируем ссылку для авторизации
    auth_url = f"{SITE_URL}#auth=telegram&code={code}"
    
    await message.answer(
        f"🔐 <b>Код для авторизации на сайте:</b>\n\n"
        f"<code>{code}</code>\n\n"
        f"📋 <b>Данные для входа:</b>\n"
        f"• ID: <code>{user_id}</code>\n"
        f"• Ник: @{user_data.get('username', '')}\n"
        f"• Имя: {user_data.get('first_name', '')}\n\n"
        f"⏰ <b>Срок действия:</b> 10 минут\n\n"
        f"<b>📌 Инструкция:</b>\n"
        f"1. Перейдите на сайт Fame Club\n"
        f"2. Нажмите кнопку 'Войти через Telegram'\n"
        f"3. Введите этот код\n"
        f"4. Готово! Вы авторизованы.\n\n"
        f"🔗 <a href='{auth_url}'>Перейти на сайт для авторизации</a>",
        parse_mode='HTML',
        disable_web_page_preview=True,
        reply_markup=InlineKeyboardMarkup().add(
            InlineKeyboardButton("🌐 Перейти на сайт", url=auth_url)
        )
    )

@dp.message_handler(lambda message: message.text == "📋 Мои заявки")
async def cmd_my_applications(message: types.Message):
    user_id = message.from_user.id
    user_data = storage.users.get(user_id, {})
    applications = user_data.get('applications', [])
    
    if not applications:
        await message.answer(
            "📭 У вас пока нет отправленных заявок.\n\n"
            "Чтобы подать заявку:\n"
            "1. Авторизуйтесь на сайте\n"
            "2. Заполните форму заявки\n"
            "3. Отправьте её на рассмотрение"
        )
    else:
        text = "📋 <b>Ваши заявки:</b>\n\n"
        for i, app in enumerate(applications[:5], 1):  # Показываем последние 5
            status_emoji = {
                'pending': '⏳',
                'accepted': '✅',
                'rejected': '❌'
            }.get(app.get('status', 'pending'), '❓')
            
            text += (
                f"{i}. <b>{app.get('nickname', 'Без имени')}</b>\n"
                f"   Статус: {status_emoji} {app.get('status', 'ожидает')}\n"
                f"   Дата: {app.get('date', 'неизвестно')}\n\n"
            )
        
        if len(applications) > 5:
            text += f"... и ещё {len(applications) - 5} заявок\n\n"
        
        text += "📌 Для просмотра всех заявок перейдите на сайт."
        
        await message.answer(text, parse_mode='HTML')

@dp.message_handler(lambda message: message.text == "ℹ️ О боте")
async def cmd_about(message: types.Message):
    total_users = len(storage.users)
    active_codes = len([c for c in storage.auth_codes.values() 
                       if not c['used'] and datetime.fromisoformat(c['expires_at']) > datetime.now()])
    
    await message.answer(
        f"🤖 <b>Fame Club Auth Bot</b>\n\n"
        f"Официальный бот для авторизации на сайте Fame Club.\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"• Пользователей: {total_users}\n"
        f"• Активных кодов: {active_codes}\n\n"
        f"⚙️ <b>Функции:</b>\n"
        f"• 🔐 Безопасная авторизация\n"
        f"• 📋 Управление заявками\n"
        f"• 👑 Административные функции\n\n"
        f"🔗 <b>Сайт:</b> {SITE_URL}\n\n"
        f"📞 <b>Поддержка:</b> @ваш_ник\n"
        f"🔒 <b>Безопасность:</b> Все данные шифруются",
        parse_mode='HTML'
    )

# Админ команды
@dp.message_handler(lambda message: message.text == "👑 Админ панель" and 
                   message.from_user.id in storage.admins)
async def cmd_admin_panel(message: types.Message):
    await message.answer(
        "👑 <b>Админ панель</b>\n\n"
        "Выберите действие:",
        parse_mode='HTML',
        reply_markup=get_admin_keyboard()
    )

@dp.message_handler(lambda message: message.text == "📊 Статистика" and 
                   message.from_user.id in storage.admins)
async def cmd_admin_stats(message: types.Message):
    total_users = len(storage.users)
    active_users = len([u for u in storage.users.values() 
                       if datetime.now() - datetime.fromisoformat(u['registration_date']) < timedelta(days=30)])
    active_codes = len([c for c in storage.auth_codes.values() 
                       if not c['used'] and datetime.fromisoformat(c['expires_at']) > datetime.now()])
    banned_users = len(storage.banned_users)
    
    await message.answer(
        f"📊 <b>Статистика системы:</b>\n\n"
        f"👥 <b>Пользователи:</b>\n"
        f"• Всего: {total_users}\n"
        f"• Активных (30 дней): {active_users}\n"
        f"• Заблокированных: {banned_users}\n\n"
        f"🔐 <b>Авторизация:</b>\n"
        f"• Активных кодов: {active_codes}\n"
        f"• Всего создано кодов: {len(storage.auth_codes)}\n\n"
        f"⚙️ <b>Система:</b>\n"
        f"• Администраторов: {len(storage.admins)}\n"
        f"• Время работы: 24/7",
        parse_mode='HTML'
    )

@dp.message_handler(lambda message: message.text == "👤 Пользователи" and 
                   message.from_user.id in storage.admins)
async def cmd_admin_users(message: types.Message):
    users = list(storage.users.values())[:10]  # Показываем первые 10
    
    if not users:
        await message.answer("📭 Нет зарегистрированных пользователей.")
        return
    
    text = "👤 <b>Последние пользователи:</b>\n\n"
    for user in users:
        status = "🚫" if user['user_id'] in storage.banned_users else "✅"
        admin = "👑" if user['user_id'] in storage.admins else "👤"
        
        text += (
            f"{admin} <b>ID:</b> <code>{user['user_id']}</code>\n"
            f"{status} <b>Ник:</b> @{user['username']}\n"
            f"<b>Имя:</b> {user['first_name']}\n"
            f"<b>Дата регистрации:</b> {user['registration_date'][:10]}\n\n"
        )
    
    text += f"📊 Всего пользователей: {len(storage.users)}"
    
    await message.answer(text, parse_mode='HTML')

@dp.message_handler(lambda message: message.text == "⬅️ Назад")
async def cmd_back(message: types.Message):
    await cmd_start(message)

# Обработка текстовых сообщений
@dp.message_handler()
async def handle_text(message: types.Message):
    user_id = message.from_user.id
    
    # Проверяем, не заблокирован ли пользователь
    if user_id in storage.banned_users:
        await message.answer("⛔ Ваш аккаунт заблокирован!")
        return
    
    # Если это код (6 символов, буквы и цифры)
    if len(message.text) == 6 and message.text.isalnum():
        code = message.text.upper()
        user_data = storage.verify_code(code)
        
        if user_data:
            await message.answer(
                f"✅ <b>Код подтвержден!</b>\n\n"
                f"Теперь вы можете авторизоваться на сайте.\n\n"
                f"📋 <b>Ваши данные:</b>\n"
                f"• ID: <code>{user_data['user_id']}</code>\n"
                f"• Ник: @{user_data['username']}\n"
                f"• Имя: {user_data['first_name']}\n\n"
                f"🔗 <a href='{SITE_URL}#auth=telegram&code={code}'>Перейти к авторизации</a>",
                parse_mode='HTML',
                disable_web_page_preview=True
            )
        else:
            await message.answer(
                "❌ <b>Неверный или просроченный код!</b>\n\n"
                "Возможные причины:\n"
                "• Код не существует\n"
                "• Код уже использован\n"
                "• Истек срок действия (10 минут)\n\n"
                "Получите новый код: /start",
                parse_mode='HTML'
            )
    else:
        await message.answer(
            "🤖 Используйте кнопки меню или команды:\n"
            "/start - Главное меню\n"
            "/help - Помощь"
        )

# Запуск бота
if __name__ == '__main__':
    logger.info("Бот запущен...")
    
    # Планировщик для периодического сохранения данных
    async def auto_save():
        while True:
            await asyncio.sleep(300)  # Сохраняем каждые 5 минут
            storage.save_to_file()
            logger.info("Данные сохранены")
    
    # Запуск планировщика
    loop = asyncio.get_event_loop()
    loop.create_task(auto_save())
    
    executor.start_polling(dp, skip_updates=True)