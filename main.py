import os
import logging
from typing import Dict, Optional, Tuple
from datetime import datetime
import asyncio

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton, ChatPermissions
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
    ConversationHandler
)
from telegram.error import BadRequest
from PIL import Image
import io

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
SETTING_LANGUAGE, EDITING_PROFILE, WAITING_FOR_PARTNER, CHATTING, RATING_PARTNER, SUPPORT = range(6)

# Хранение данных
user_data: Dict[int, Dict] = {}
active_chats: Dict[int, int] = {}  # user_id: partner_id
waiting_queue = []
user_ratings: Dict[int, Dict] = {}  # user_id: {likes: int, dislikes: int}

# Константы
LANGUAGES = {
    'ru': 'Русский',
    'en': 'English'
}

TEXTS = {
    'ru': {
        'start': '🎮 Добро пожаловать в MLBB Chat!\n\nВыберите язык / Select language:',
        'menu': '📱 *Главное меню MLBB Chat*:\n\n👤 Мой профиль\n🔍 Найти собеседника\n💬 Мой чат\n⭐ Рейтинг\n⚙️ Настройки\n🆘 Помощь',
        'profile': '👤 *Ваш профиль*:\n🏆 Ранг: {rank}\n🎭 Аватар: {has_avatar}\n❤️ Лайков: {likes}\n👎 Дизлайков: {dislikes}\n\nИзменить:',
        'searching': '🔍 Ищем для вас собеседника...\nОчередь: {queue} чел.',
        'found_partner': '✅ Найден собеседник! Начинайте общение.\n\n⚠️ Правила:\n1. Не спамить\n2. Не оскорблять\n3. Сохранять анонимность\n4. Тематика: MLBB',
        'no_partner': '❌ У вас нет активного собеседника',
        'disconnected': '🔌 Собеседник отключился',
        'send_message': '📨 Напишите сообщение:',
        'rate_partner': '⭐ Оцените собеседника:',
        'settings': '⚙️ *Настройки*:',
        'change_lang': 'Выберите язык:',
        'change_avatar': 'Отправьте изображение для аватара (квадратное, до 1MB):',
        'change_rank': 'Выберите ваш ранг в MLBB:',
        'help': '🆘 *Помощь*\n\n📞 Тех.поддержка: @ma1djuga\n\n📋 Функции бота:\n• Анонимный чат по MLBB\n• Рейтинговая система\n• Настройка профиля\n• Выбор языка\n\n⚠️ При нарушении правил - бан!',
        'avatar_set': '✅ Аватар установлен!',
        'avatar_error': '❌ Ошибка! Отправьте изображение (jpeg/png)',
        'rank_set': '✅ Ранг обновлен: {rank}',
        'language_set': '✅ Язык изменен на русский',
        'leave_chat': 'Вы вышли из чата',
        'error': '❌ Ошибка! Попробуйте снова'
    },
    'en': {
        'start': '🎮 Welcome to MLBB Chat!\n\nChoose language / Выберите язык:',
        'menu': '📱 *Main Menu MLBB Chat*:\n\n👤 My Profile\n🔍 Find Partner\n💬 My Chat\n⭐ Rating\n⚙️ Settings\n🆘 Help',
        'profile': '👤 *Your Profile*:\n🏆 Rank: {rank}\n🎭 Avatar: {has_avatar}\n❤️ Likes: {likes}\n👎 Dislikes: {dislikes}\n\nEdit:',
        'searching': '🔍 Searching for a partner...\nQueue: {queue} people',
        'found_partner': '✅ Partner found! Start chatting.\n\n⚠️ Rules:\n1. No spam\n2. No insults\n3. Keep anonymity\n4. MLBB theme',
        'no_partner': '❌ You have no active partner',
        'disconnected': '🔌 Partner disconnected',
        'send_message': '📨 Write a message:',
        'rate_partner': '⭐ Rate your partner:',
        'settings': '⚙️ *Settings*:',
        'change_lang': 'Choose language:',
        'change_avatar': 'Send image for avatar (square, up to 1MB):',
        'change_rank': 'Select your MLBB rank:',
        'help': '🆘 *Help*\n\n📞 Technical support: @ma1djuga\n\n📋 Bot features:\n• Anonymous MLBB chat\n• Rating system\n• Profile customization\n• Language selection\n\n⚠️ Violation of rules - ban!',
        'avatar_set': '✅ Avatar set!',
        'avatar_error': '❌ Error! Send an image (jpeg/png)',
        'rank_set': '✅ Rank updated: {rank}',
        'language_set': '✅ Language changed to English',
        'leave_chat': 'You left the chat',
        'error': '❌ Error! Try again'
    }
}

# Ранги MLBB
MLBB_RANKS = {
    'ru': ['Воин', 'Элита', 'Мастер', 'Грандмастер', 'Эпик', 'Легенда', 'Мифич', 'Мифич Слава', 'Мифич Честь'],
    'en': ['Warrior', 'Elite', 'Master', 'Grandmaster', 'Epic', 'Legend', 'Mythic', 'Mythic Glory', 'Mythic Honor']
}


class UserProfile:
    def __init__(self, user_id: int):
        self.user_id = user_id
        self.language = 'ru'
        self.rank = 'Воин' if self.language == 'ru' else 'Warrior'
        self.avatar = None
        self.likes = 0
        self.dislikes = 0
        self.avatar_file_id = None

    def get_text(self, key: str, **kwargs) -> str:
        text = TEXTS[self.language].get(key, key)
        return text.format(**kwargs) if kwargs else text

    def to_dict(self) -> Dict:
        return {
            'language': self.language,
            'rank': self.rank,
            'avatar': self.avatar,
            'likes': self.likes,
            'dislikes': self.dislikes,
            'avatar_file_id': self.avatar_file_id
        }


def get_user_profile(user_id: int) -> UserProfile:
    if user_id not in user_data:
        user_data[user_id] = UserProfile(user_id)
    return user_data[user_id]


# Клавиатуры
def get_main_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    texts = TEXTS[lang]
    keyboard = [
        [InlineKeyboardButton("👤 Профиль" if lang == 'ru' else "👤 Profile", callback_data='profile')],
        [InlineKeyboardButton("🔍 Найти" if lang == 'ru' else "🔍 Find", callback_data='search')],
        [InlineKeyboardButton("💬 Чат" if lang == 'ru' else "💬 Chat", callback_data='current_chat')],
        [InlineKeyboardButton("⭐ Рейтинг" if lang == 'ru' else "⭐ Rating", callback_data='rating')],
        [InlineKeyboardButton("⚙️ Настройки" if lang == 'ru' else "⚙️ Settings", callback_data='settings')],
        [InlineKeyboardButton("🆘 Помощь" if lang == 'ru' else "🆘 Help", callback_data='help')]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_language_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("🇷🇺 Русский", callback_data='lang_ru')],
        [InlineKeyboardButton("🇬🇧 English", callback_data='lang_en')],
        [InlineKeyboardButton("◀️ Назад" if 'ru' in user_data else "◀️ Back", callback_data='back_menu')]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_profile_keyboard(lang: str) -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("🖼 Аватар" if lang == 'ru' else "🖼 Avatar", callback_data='change_avatar')],
        [InlineKeyboardButton("🏆 Ранг" if lang == 'ru' else "🏆 Rank", callback_data='change_rank')],
        [InlineKeyboardButton("◀️ Назад" if lang == 'ru' else "◀️ Back", callback_data='back_menu')]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_rank_keyboard(lang: str) -> InlineKeyboardMarkup:
    ranks = MLBB_RANKS[lang]
    keyboard = []
    for i in range(0, len(ranks), 2):
        row = []
        if i < len(ranks):
            row.append(InlineKeyboardButton(ranks[i], callback_data=f'rank_{i}'))
        if i + 1 < len(ranks):
            row.append(InlineKeyboardButton(ranks[i + 1], callback_data=f'rank_{i + 1}'))
        keyboard.append(row)
    keyboard.append([InlineKeyboardButton("◀️ Назад" if lang == 'ru' else "◀️ Back", callback_data='profile')])
    return InlineKeyboardMarkup(keyboard)


def get_chat_keyboard(lang: str) -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("❌ Выйти" if lang == 'ru' else "❌ Leave", callback_data='leave_chat'),
         InlineKeyboardButton("⭐ Оценить" if lang == 'ru' else "⭐ Rate", callback_data='rate_partner')],
        [InlineKeyboardButton("◀️ Меню" if lang == 'ru' else "◀️ Menu", callback_data='back_menu')]
    ]
    return InlineKeyboardMarkup(keyboard)


def get_rating_keyboard(lang: str) -> InlineKeyboardMarkup:
    keyboard = [
        [InlineKeyboardButton("❤️ Лайк" if lang == 'ru' else "❤️ Like", callback_data='like'),
         InlineKeyboardButton("👎 Дизлайк" if lang == 'ru' else "👎 Dislike", callback_data='dislike')],
        [InlineKeyboardButton("◀️ Назад" if lang == 'ru' else "◀️ Back", callback_data='back_chat')]
    ]
    return InlineKeyboardMarkup(keyboard)


# Обработчики команд
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user = update.effective_user
    profile = get_user_profile(user.id)

    keyboard = [
        [InlineKeyboardButton("🇷🇺 Русский", callback_data='lang_ru')],
        [InlineKeyboardButton("🇬🇧 English", callback_data='lang_en')]
    ]

    await update.message.reply_text(
        profile.get_text('start'),
        reply_markup=InlineKeyboardMarkup(keyboard)
    )
    return SETTING_LANGUAGE


async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    lang = query.data.split('_')[1]

    profile = get_user_profile(user_id)
    profile.language = lang

    # Устанавливаем ранг по умолчанию на выбранном языке
    profile.rank = MLBB_RANKS[lang][0]

    await query.edit_message_text(
        profile.get_text('language_set' if lang == 'en' else 'language_set'),
        reply_markup=get_main_menu_keyboard(lang)
    )


async def menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(
        profile.get_text('menu'),
        reply_markup=get_main_menu_keyboard(profile.language),
        parse_mode='Markdown'
    )


async def show_profile(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    has_avatar = "✅ Есть" if profile.avatar_file_id else "❌ Нет"
    if profile.language == 'en':
        has_avatar = "✅ Yes" if profile.avatar_file_id else "❌ No"

    text = profile.get_text('profile',
                            rank=profile.rank,
                            has_avatar=has_avatar,
                            likes=profile.likes,
                            dislikes=profile.dislikes)

    if profile.avatar_file_id:
        try:
            await query.message.reply_photo(
                photo=profile.avatar_file_id,
                caption=text,
                reply_markup=get_profile_keyboard(profile.language),
                parse_mode='Markdown'
            )
            await query.delete_message()
            return
        except Exception as e:
            logger.error(f"Error sending avatar: {e}")
            profile.avatar_file_id = None

    await query.edit_message_text(
        text,
        reply_markup=get_profile_keyboard(profile.language),
        parse_mode='Markdown'
    )


async def change_avatar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(profile.get_text('change_avatar'))
    return EDITING_PROFILE


async def handle_avatar(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_id = update.message.from_user.id
    profile = get_user_profile(user_id)

    if update.message.photo:
        # Берем самое большое фото
        photo = update.message.photo[-1]

        # Сохраняем file_id для повторного использования
        profile.avatar_file_id = photo.file_id

        await update.message.reply_text(
            profile.get_text('avatar_set'),
            reply_markup=get_profile_keyboard(profile.language)
        )
        return ConversationHandler.END
    else:
        await update.message.reply_text(profile.get_text('avatar_error'))
        return EDITING_PROFILE


async def change_rank(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(
        profile.get_text('change_rank'),
        reply_markup=get_rank_keyboard(profile.language)
    )


async def set_rank(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)
    rank_index = int(query.data.split('_')[1])

    profile.rank = MLBB_RANKS[profile.language][rank_index]

    await query.edit_message_text(
        profile.get_text('rank_set', rank=profile.rank),
        reply_markup=get_profile_keyboard(profile.language)
    )


async def search_partner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id in active_chats:
        partner_id = active_chats[user_id]
        await query.edit_message_text(
            profile.get_text('found_partner'),
            reply_markup=get_chat_keyboard(profile.language)
        )
        return

    if user_id not in waiting_queue:
        waiting_queue.append(user_id)

    await query.edit_message_text(
        profile.get_text('searching', queue=len(waiting_queue)),
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Отмена" if profile.language == 'ru' else "❌ Cancel",
                                  callback_data='cancel_search')]
        ])
    )

    # Поиск партнера в фоне
    context.application.create_task(find_partner_for_user(user_id, context))


async def cancel_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id in waiting_queue:
        waiting_queue.remove(user_id)

    await query.edit_message_text(
        profile.get_text('menu'),
        reply_markup=get_main_menu_keyboard(profile.language),
        parse_mode='Markdown'
    )


async def find_partner_for_user(user_id: int, context: ContextTypes.DEFAULT_TYPE):
    while user_id in waiting_queue and len(waiting_queue) >= 2:
        # Ищем другого пользователя в очереди
        for partner_id in waiting_queue:
            if partner_id != user_id and partner_id not in active_chats:
                # Нашли пару
                waiting_queue.remove(user_id)
                waiting_queue.remove(partner_id)

                active_chats[user_id] = partner_id
                active_chats[partner_id] = user_id

                # Уведомляем обоих пользователей
                for uid in [user_id, partner_id]:
                    profile = get_user_profile(uid)
                    try:
                        await context.bot.send_message(
                            chat_id=uid,
                            text=profile.get_text('found_partner'),
                            reply_markup=get_chat_keyboard(profile.language)
                        )
                    except Exception as e:
                        logger.error(f"Error notifying user {uid}: {e}")

                return

        await asyncio.sleep(2)


async def show_current_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id in active_chats:
        await query.edit_message_text(
            profile.get_text('send_message'),
            reply_markup=get_chat_keyboard(profile.language)
        )
    else:
        await query.edit_message_text(
            profile.get_text('no_partner'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )


async def handle_chat_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.message.from_user.id

    if user_id not in active_chats:
        profile = get_user_profile(user_id)
        await update.message.reply_text(
            profile.get_text('no_partner'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )
        return

    partner_id = active_chats[user_id]
    profile = get_user_profile(user_id)

    # Отправляем сообщение партнеру
    try:
        if update.message.text:
            sent_msg = await context.bot.send_message(
                chat_id=partner_id,
                text=f"💬 *Сообщение*:\n{update.message.text}\n\n_(Нажмите ❌ чтобы выйти)_" if profile.language == 'ru'
                else f"💬 *Message*:\n{update.message.text}\n\n_(Press ❌ to leave)_",
                parse_mode='Markdown',
                reply_markup=get_chat_keyboard(get_user_profile(partner_id).language)
            )
            # Сохраняем ID сообщения для удаления
            context.user_data.setdefault('sent_messages', []).append(sent_msg.message_id)

        elif update.message.photo:
            sent_msg = await context.bot.send_photo(
                chat_id=partner_id,
                photo=update.message.photo[-1].file_id,
                caption="📷 *Фото*\n\n_(Нажмите ❌ чтобы выйти)_" if profile.language == 'ru'
                else "📷 *Photo*\n\n_(Press ❌ to leave)_",
                parse_mode='Markdown',
                reply_markup=get_chat_keyboard(get_user_profile(partner_id).language)
            )
            context.user_data.setdefault('sent_messages', []).append(sent_msg.message_id)

        # Удаляем сообщение пользователя через 30 секунд
        await asyncio.sleep(30)
        try:
            await update.message.delete()
        except BadRequest:
            pass

    except Exception as e:
        logger.error(f"Error sending message: {e}")
        # Если партнер заблокировал бота
        del active_chats[user_id]
        if partner_id in active_chats:
            del active_chats[partner_id]

        await update.message.reply_text(
            profile.get_text('disconnected'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )


async def leave_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id in active_chats:
        partner_id = active_chats[user_id]

        # Уведомляем партнера
        if partner_id in active_chats:
            partner_profile = get_user_profile(partner_id)
            try:
                await context.bot.send_message(
                    chat_id=partner_id,
                    text=partner_profile.get_text('disconnected'),
                    reply_markup=get_main_menu_keyboard(partner_profile.language)
                )
            except Exception:
                pass

        # Удаляем из активных чатов
        if user_id in active_chats:
            del active_chats[user_id]
        if partner_id in active_chats:
            del active_chats[partner_id]

    await query.edit_message_text(
        profile.get_text('leave_chat'),
        reply_markup=get_main_menu_keyboard(profile.language)
    )


async def rate_partner(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id not in active_chats:
        await query.edit_message_text(
            profile.get_text('no_partner'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )
        return

    await query.edit_message_text(
        profile.get_text('rate_partner'),
        reply_markup=get_rating_keyboard(profile.language)
    )


async def handle_rating(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id not in active_chats:
        await query.edit_message_text(
            profile.get_text('no_partner'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )
        return

    partner_id = active_chats[user_id]
    partner_profile = get_user_profile(partner_id)

    if query.data == 'like':
        partner_profile.likes += 1
        rating_msg = "❤️ Вы поставили лайк!" if profile.language == 'ru' else "❤️ You liked!"
    else:  # dislike
        partner_profile.dislikes += 1
        rating_msg = "👎 Вы поставили дизлайк!" if profile.language == 'ru' else "👎 You disliked!"

    # Выходим из чата после оценки
    if user_id in active_chats:
        del active_chats[user_id]
    if partner_id in active_chats:
        del active_chats[partner_id]

    await query.edit_message_text(
        rating_msg,
        reply_markup=get_main_menu_keyboard(profile.language)
    )


async def show_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(
        profile.get_text('settings'),
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("🌐 Язык" if profile.language == 'ru' else "🌐 Language",
                                  callback_data='change_language')],
            [InlineKeyboardButton("◀️ Назад" if profile.language == 'ru' else "◀️ Back",
                                  callback_data='back_menu')]
        ])
    )


async def change_language_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(
        profile.get_text('change_lang'),
        reply_markup=get_language_keyboard()
    )


async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✉️ Написать в поддержку" if profile.language == 'ru' else "✉️ Contact support",
                              url='https://t.me/ma1djuga')],
        [InlineKeyboardButton("◀️ Назад" if profile.language == 'ru' else "◀️ Back",
                              callback_data='back_menu')]
    ])

    await query.edit_message_text(
        profile.get_text('help'),
        reply_markup=keyboard,
        parse_mode='Markdown',
        disable_web_page_preview=True
    )


async def show_rating(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    # Получаем топ пользователей по рейтингу
    top_users = []
    for uid, data in user_data.items():
        if isinstance(data, UserProfile):
            score = data.likes - data.dislikes
            top_users.append((uid, score, data.likes, data.dislikes))

    top_users.sort(key=lambda x: x[1], reverse=True)

    if profile.language == 'ru':
        rating_text = "🏆 *Топ игроков MLBB Chat*:\n\n"
        for i, (uid, score, likes, dislikes) in enumerate(top_users[:10], 1):
            try:
                user = await context.bot.get_chat(uid)
                username = f"@{user.username}" if user.username else f"ID: {uid}"
                rating_text += f"{i}. {username}: +{likes} ❤️ / -{dislikes} 👎\n"
            except:
                rating_text += f"{i}. ID: {uid}: +{likes} ❤️ / -{dislikes} 👎\n"

        rating_text += f"\nВаш рейтинг: +{profile.likes} ❤️ / -{profile.dislikes} 👎"
    else:
        rating_text = "🏆 *MLBB Chat Leaderboard*:\n\n"
        for i, (uid, score, likes, dislikes) in enumerate(top_users[:10], 1):
            try:
                user = await context.bot.get_chat(uid)
                username = f"@{user.username}" if user.username else f"ID: {uid}"
                rating_text += f"{i}. {username}: +{likes} ❤️ / -{dislikes} 👎\n"
            except:
                rating_text += f"{i}. ID: {uid}: +{likes} ❤️ / -{dislikes} 👎\n"

        rating_text += f"\nYour rating: +{profile.likes} ❤️ / -{profile.dislikes} 👎"

    await query.edit_message_text(
        rating_text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("◀️ Назад" if profile.language == 'ru' else "◀️ Back",
                                  callback_data='back_menu')]
        ]),
        parse_mode='Markdown'
    )


async def back_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    await query.edit_message_text(
        profile.get_text('menu'),
        reply_markup=get_main_menu_keyboard(profile.language),
        parse_mode='Markdown'
    )


async def back_to_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    profile = get_user_profile(user_id)

    if user_id in active_chats:
        await query.edit_message_text(
            profile.get_text('send_message'),
            reply_markup=get_chat_keyboard(profile.language)
        )
    else:
        await query.edit_message_text(
            profile.get_text('no_partner'),
            reply_markup=get_main_menu_keyboard(profile.language)
        )


async def error_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(f"Exception while handling an update: {context.error}")

    if update and update.effective_user:
        profile = get_user_profile(update.effective_user.id)
        try:
            await context.bot.send_message(
                chat_id=update.effective_user.id,
                text=profile.get_text('error')
            )
        except:
            pass


def main() -> None:
    """Запуск бота."""
    # Получаем токен бота из переменных окружения
    TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
    if not TOKEN:
        TOKEN = 'YOUR_BOT_TOKEN_HERE'  # Замените на ваш токен

    # Создаем Application
    application = Application.builder().token(TOKEN).build()

    # ConversationHandler для настройки профиля
    conv_handler = ConversationHandler(
        entry_points=[
            CommandHandler('start', start),
            CallbackQueryHandler(set_language, pattern='^lang_'),
            CallbackQueryHandler(change_avatar, pattern='^change_avatar$')
        ],
        states={
            SETTING_LANGUAGE: [
                CallbackQueryHandler(set_language, pattern='^lang_')
            ],
            EDITING_PROFILE: [
                MessageHandler(filters.PHOTO, handle_avatar)
            ]
        },
        fallbacks=[
            CallbackQueryHandler(menu, pattern='^back_menu$')
        ]
    )

    # Регистрируем обработчики
    application.add_handler(conv_handler)

    # Обработчики кнопок
    application.add_handler(CallbackQueryHandler(menu, pattern='^back_menu$'))
    application.add_handler(CallbackQueryHandler(show_profile, pattern='^profile$'))
    application.add_handler(CallbackQueryHandler(change_rank, pattern='^change_rank$'))
    application.add_handler(CallbackQueryHandler(set_rank, pattern='^rank_'))
    application.add_handler(CallbackQueryHandler(search_partner, pattern='^search$'))
    application.add_handler(CallbackQueryHandler(cancel_search, pattern='^cancel_search$'))
    application.add_handler(CallbackQueryHandler(show_current_chat, pattern='^current_chat$'))
    application.add_handler(CallbackQueryHandler(leave_chat, pattern='^leave_chat$'))
    application.add_handler(CallbackQueryHandler(rate_partner, pattern='^rate_partner$'))
    application.add_handler(CallbackQueryHandler(handle_rating, pattern='^(like|dislike)$'))
    application.add_handler(CallbackQueryHandler(show_settings, pattern='^settings$'))
    application.add_handler(CallbackQueryHandler(change_language_settings, pattern='^change_language$'))
    application.add_handler(CallbackQueryHandler(show_help, pattern='^help$'))
    application.add_handler(CallbackQueryHandler(show_rating, pattern='^rating$'))
    application.add_handler(CallbackQueryHandler(back_to_chat, pattern='^back_chat$'))

    # Обработчик сообщений в чате
    application.add_handler(MessageHandler(
        filters.TEXT & ~filters.COMMAND,
        handle_chat_message
    ))
    application.add_handler(MessageHandler(
        filters.PHOTO & ~filters.COMMAND,
        handle_chat_message
    ))

    # Обработчик ошибок
    application.add_error_handler(error_handler)

    # Запуск бота
    print("Бот запущен...")
    application.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == '__main__':
    main()