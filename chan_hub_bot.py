import asyncio
import logging
import os
from aiohttp import web
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

# --- НАСТРОЙКИ ---
# На хостинге эти данные лучше задавать через переменные окружения (Environment Variables)
BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬТЕ_ВАШ_ТОКЕН_ОТ_BOTFATHER")
ADMIN_ID = int(os.getenv("ADMIN_ID", "123456789"))  # Ваш Telegram ID для получения заявок
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")  # Ссылка от Render/Koyeb (например, https://chan-hub.onrender.com)
WEBHOOK_PATH = "/webhook"
PORT = int(os.getenv("PORT", 8080))

# Курс 1 звезды в USDT (для примера)
STAR_PRICE_USDT = 0.016

# Каталог NFT (в будущем можно перенести в базу данных Supabase)
NFT_CATALOG = {
    "plush_pepe": {"name": "🐸 Plush Pepe #412", "price_day": 2.5, "desc": "Редкий улучшенный подарок Telegram."},
    "durov_cap": {"name": "🧢 Durov's Cap #89", "price_day": 4.0, "desc": "Легендарная кепка для профиля."},
    "astral_shard": {"name": "💎 Astral Shard #105", "price_day": 1.8, "desc": "Анимированный кристалл."},
}

router = Router()

# --- СОСТОЯНИЯ (FSM) ---
class OrderStars(StatesGroup):
    waiting_for_username = State()
    waiting_for_amount = State()

# --- КЛАВИАТУРЫ ---
def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⭐ Купить Telegram Stars", callback_data="buy_stars")],
        [InlineKeyboardButton(text="🖼 Аренда NFT-подарков", callback_data="rent_nft")],
        [
            InlineKeyboardButton(text="👤 Профиль", callback_data="profile"),
            InlineKeyboardButton(text="📢 Наш канал", url="https://t.me/rollsgift")
        ]
    ])

def back_to_main_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 В главное меню", callback_data="main_menu")]
    ])

# --- ОБРАБОТЧИКИ ---
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    text = (
        f"👋 Добро пожаловать в **CHAN HUB**!\n\n"
        f"Здесь вы можете моментально приобрести **Telegram Stars** без верификации KYC "
        f"или взять в аренду редкие **NFT-подарки** для вашего профиля.\n\n"
        f"Выберите нужный раздел ниже:"
    )
    await message.answer(text, reply_markup=main_menu_kb(), parse_mode="Markdown")

@router.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "🏠 **Главное меню CHAN HUB**\nВыберите действие:",
        reply_markup=main_menu_kb(),
        parse_mode="Markdown"
    )

# --- ПОКУПКА ЗВЕЗД ---
@router.callback_query(F.data == "buy_stars")
async def cb_buy_stars(callback: CallbackQuery, state: FSMContext):
    await state.set_state(OrderStars.waiting_for_username)
    await callback.message.edit_text(
        "⭐ **Покупка Telegram Stars**\n\n"
        "Введите `@username` получателя (например, `@durov`), на который нужно отправить звезды:",
        reply_markup=back_to_main_kb(),
        parse_mode="Markdown"
    )

@router.message(OrderStars.waiting_for_username)
async def process_stars_username(message: Message, state: FSMContext):
    username = message.text.strip()
    if not username.startswith("@") or len(username) < 5:
        await message.answer("❌ Некорректный формат. Введите юзернейм начиная с `@` (например, `@username`):", parse_mode="Markdown")
        return

    await state.update_data(username=username)
    await state.set_state(OrderStars.waiting_for_amount)
    await message.answer(
        f"✅ Получатель: **{username}**\n\n"
        f"Введите количество звезд (минимум `50`, максимум `10000`):",
        parse_mode="Markdown"
    )

@router.message(OrderStars.waiting_for_amount)
async def process_stars_amount(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("❌ Пожалуйста, введите целое число (например, `100`):", parse_mode="Markdown")
        return

    amount = int(message.text)
    if amount < 50 or amount > 10000:
        await message.answer("❌ Количество должно быть от `50` до `10000` звезд.", parse_mode="Markdown")
        return

    data = await state.get_data()
    username = data["username"]
    total_usdt = round(amount * STAR_PRICE_USDT, 2)
    await state.clear()

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"💳 Оплатить {total_usdt} USDT", callback_data=f"pay_stars:{username}:{amount}:{total_usdt}")],
        [InlineKeyboardButton(text="🔙 Отмена", callback_data="main_menu")]
    ])

    await message.answer(
        f"🧾 **Чек на покупку звезд**\n\n"
        f"👤 Получатель: **{username}**\n"
        f"⭐ Количество: **{amount} Stars**\n"
        f"💵 К оплате: **{total_usdt} USDT**\n\n"
        f"Нажмите кнопку ниже для перехода к оплате:",
        reply_markup=kb,
        parse_mode="Markdown"
    )

@router.callback_query(F.data.startswith("pay_stars:"))
async def cb_pay_stars(callback: CallbackQuery):
    _, username, amount, total_usdt = callback.data.split(":")
    
    # Уведомление админу (на этапе запуска без авто-API)
    bot = callback.bot
    await bot.send_message(
        ADMIN_ID,
        f"🔔 **Новый заказ на Stars!**\nОт: @{callback.from_user.username} (ID: `{callback.from_user.id}`)\n"
        f"Получатель: {username}\nЗвезд: {amount}\nСумма: {total_usdt} USDT",
        parse_mode="Markdown"
    )

    await callback.message.edit_text(
        f"⏳ **Заявка создана!**\n\n"
        f"Здесь будет ссылка на счет **CryptoBot** на сумму **{total_usdt} USDT**.\n"
        f"После подтверждения оплаты `{amount} ⭐` поступят на аккаунт **{username}**.",
        reply_markup=back_to_main_kb(),
        parse_mode="Markdown"
    )

# --- АРЕНДА NFT ---
@router.callback_query(F.data == "rent_nft")
async def cb_rent_nft(callback: CallbackQuery):
    buttons = []
    for nft_id, info in NFT_CATALOG.items():
        buttons.append([InlineKeyboardButton(
            text=f"{info['name']} — {info['price_day']} USDT/сутки",
            callback_data=f"nft_info:{nft_id}"
        )])
    buttons.append([InlineKeyboardButton(text="🔙 В главное меню", callback_data="main_menu")])

    await callback.message.edit_text(
        "🖼 **Каталог NFT для аренды**\n\nВыберите интересующий подарок для просмотра условий:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
        parse_mode="Markdown"
    )

@router.callback_query(F.data.startswith("nft_info:"))
async def cb_nft_info(callback: CallbackQuery):
    nft_id = callback.data.split(":")[1]
    info = NFT_CATALOG.get(nft_id)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"✅ Арендовать на 1 сутки ({info['price_day']} USDT)", callback_data=f"confirm_rent:{nft_id}")],
        [InlineKeyboardButton(text="🔙 Назад в каталог", callback_data="rent_nft")]
    ])

    await callback.message.edit_text(
        f"**{info['name']}**\n\n"
        f"📝 Описание: {info['desc']}\n"
        f"💰 Стоимость: **{info['price_day']} USDT / 24 часа**\n\n"
        f"После оплаты NFT закрепляется за вами на выбранный срок.",
        reply_markup=kb,
        parse_mode="Markdown"
    )

@router.callback_query(F.data.startswith("confirm_rent:"))
async def cb_confirm_rent(callback: CallbackQuery):
    nft_id = callback.data.split(":")[1]
    info = NFT_CATALOG.get(nft_id)

    await callback.bot.send_message(
        ADMIN_ID,
        f"🔔 **Заявка на аренду NFT!**\nКлиент: @{callback.from_user.username} (ID: `{callback.from_user.id}`)\n"
        f"Лот: {info['name']}\nЦена: {info['price_day']} USDT",
        parse_mode="Markdown"
    )

    await callback.message.edit_text(
        f"🎉 **Бронь на {info['name']} оформлена!**\n\n"
        f"Оплатите счет на **{info['price_day']} USDT** через CryptoBot, и администратор выдаст доступ к NFT.",
        reply_markup=back_to_main_kb(),
        parse_mode="Markdown"
    )

# --- ПРОФИЛЬ ---
@router.callback_query(F.data == "profile")
async def cb_profile(callback: CallbackQuery):
    user = callback.from_user
    await callback.message.edit_text(
        f"👤 **Ваш профиль**\n\n"
        f"🆔 ID: `{user.id}`\n"
        f"📛 Имя: {user.full_name}\n"
        f"💰 Баланс: `0.00 USDT`\n"
        f"📦 Активных аренд: `0`",
        reply_markup=back_to_main_kb(),
        parse_mode="Markdown"
    )

# --- ЗАПУСК НА ВЕБХУКАХ ИЛИ POLLING ---
async def on_startup(bot: Bot):
    if WEBHOOK_URL:
        await bot.set_webhook(f"{WEBHOOK_URL}{WEBHOOK_PATH}")

def main():
    logging.basicConfig(level=logging.INFO)
    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher()
    dp.include_router(router)

    if WEBHOOK_URL:
        # Режим для бесплатного хостинга (Render / Koyeb)
        dp.startup.register(on_startup)
        app = web.Application()
        webhook_requests_handler = SimpleRequestHandler(dispatcher=dp, bot=bot)
        webhook_requests_handler.register(app, path=WEBHOOK_PATH)
        setup_application(app, dp, bot=bot)
        web.run_app(app, host="0.0.0.0", port=PORT)
    else:
        # Локальный запуск на ПК для тестирования
        asyncio.run(dp.start_polling(bot))

if __name__ == "__main__":
    main()
