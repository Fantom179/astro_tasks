#!/usr/bin/env python
import os
import sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'astro_site.settings')
django.setup()

import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, MessageHandler, filters, ContextTypes
from asgiref.sync import sync_to_async
from django.db import models
from tasks.models import SupportMessage, TelegramUser
from django.conf import settings

logging.basicConfig(level=logging.INFO)

TOKEN = settings.TELEGRAM_BOT_TOKEN
ADMIN_CHAT_ID = int(settings.TELEGRAM_ADMIN_CHAT_ID)

user_state = {}
admin_state = {}

# ----------------------------------------------------------------------
# Вспомогательная функция: получить или создать пользователя
# ----------------------------------------------------------------------

@sync_to_async
def get_or_create_user(user_id, username=None, first_name=None, last_name=None):
    user, created = TelegramUser.objects.get_or_create(
        user_id=user_id,
        defaults={
            'username': username,
            'first_name': first_name,
            'last_name': last_name,
        }
    )
    if not created:
        updated = False
        if username and user.username != username:
            user.username = username
            updated = True
        if first_name and user.first_name != first_name:
            user.first_name = first_name
            updated = True
        if last_name and user.last_name != last_name:
            user.last_name = last_name
            updated = True
        if updated:
            user.save()
    return user

# ----------------------------------------------------------------------
# Общие методы
# ----------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user_state.pop(user_id, None)
    admin_state.pop(user_id, None)

    await get_or_create_user(
        user_id,
        username=update.effective_user.username,
        first_name=update.effective_user.first_name,
        last_name=update.effective_user.last_name
    )

    if user_id == ADMIN_CHAT_ID:
        keyboard = [
            [InlineKeyboardButton("👤 Зайти как пользователь", callback_data='enter_user')],
            [InlineKeyboardButton("🛠 Зайти как администратор", callback_data='enter_admin')]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "👋 Привет! Вы администратор.\n"
            "Выберите режим работы:",
            reply_markup=reply_markup
        )
    else:
        keyboard = [[InlineKeyboardButton("❓ Вопрос", callback_data='question')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(
            "👋 Привет! Я бот поддержки олимпиадного задачника.\n"
            "Нажми кнопку «Вопрос», чтобы задать вопрос, посмотреть FAQ или подать заявку на модераторство.",
            reply_markup=reply_markup
        )

async def admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if user_id != ADMIN_CHAT_ID:
        await update.message.reply_text("⛔ У вас нет прав администратора.")
        return
    await show_admin_panel(update, context)

# ----------------------------------------------------------------------
# Пользовательская часть (вопросы)
# ----------------------------------------------------------------------

async def question_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("📖 FAQ", callback_data='faq')],
        [InlineKeyboardButton("✍️ Другое", callback_data='other')],
        [InlineKeyboardButton("🛡️ Стать модератором", callback_data='moderator')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "Выберите, что вас интересует:",
        reply_markup=reply_markup
    )

async def faq_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("🔙 Назад", callback_data='back_to_choice')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "📖 Часто задаваемые вопросы: https://olimptasks.ru/faq/\n\n"
        "Если вы не нашли ответа, нажмите «Назад» и выберите «Другое», чтобы написать нам.",
        reply_markup=reply_markup
    )

async def other_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Отмена", callback_data='back_to_start')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "✍️ Напишите ваш вопрос одним сообщением. "
        "Администратор получит его и ответит вам в ближайшее время.\n\n"
        "Вы можете прислать текст, фото или файл.\n\n"
        "Чтобы отменить, нажмите «Отмена».",
        reply_markup=reply_markup
    )
    user_state[update.effective_user.id] = 'waiting_question'

# ----------------------------------------------------------------------
# Модераторство
# ----------------------------------------------------------------------

async def moderator_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Отмена", callback_data='back_to_start')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "🛡️ Укажите ваш ник (логин) на сайте olimptasks.ru:",
        reply_markup=reply_markup
    )
    user_state[update.effective_user.id] = 'waiting_moderator_nick'

async def moderator_subject_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    subject = query.data.split('_')[2]  # astronomy, biology, physics, geography
    context.user_data['moderator_subject'] = subject

    # Отправляем пример архива
    example_file = open('/home/deployer/olimptasks/example_collection.zip', 'rb')
    await query.message.reply_document(
        document=example_file,
        filename='example_collection.zip',
        caption="📦 Вот пример оформления архива. Распакуйте, изучите структуру и создайте свой архив по аналогии."
    )
    example_file.close()

    keyboard = [[InlineKeyboardButton("❌ Отмена", callback_data='back_to_start')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "📤 Теперь пришлите ваш zip-архив с одним сборником задач по выбранному предмету.\n"
        "Архив должен содержать папку сборника и файлы задач.\n\n"
        "Если передумали, нажмите «Отмена».",
        reply_markup=reply_markup
    )
    user_state[update.effective_user.id] = 'waiting_moderator_archive'

async def back_to_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("📖 FAQ", callback_data='faq')],
        [InlineKeyboardButton("✍️ Другое", callback_data='other')],
        [InlineKeyboardButton("🛡️ Стать модератором", callback_data='moderator')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "Выберите, что вас интересует:",
        reply_markup=reply_markup
    )

async def back_to_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    user_state.pop(user_id, None)
    keyboard = [[InlineKeyboardButton("❓ Вопрос", callback_data='question')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "👋 Привет! Я бот поддержки олимпиадного задачника.\n"
        "Нажми кнопку «Вопрос», чтобы задать вопрос, посмотреть FAQ или подать заявку на модераторство.",
        reply_markup=reply_markup
    )

# ----------------------------------------------------------------------
# Администраторская часть
# ----------------------------------------------------------------------

async def enter_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    logging.info("enter_admin called")
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    logging.info(f"user_id: {user_id}, ADMIN_CHAT_ID: {ADMIN_CHAT_ID}")
    if user_id != ADMIN_CHAT_ID:
        await query.edit_message_text("⛔ У вас нет прав администратора.")
        return
    await show_admin_panel(update, context)

async def enter_user(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    admin_state.pop(user_id, None)
    keyboard = [[InlineKeyboardButton("❓ Вопрос", callback_data='question')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await query.edit_message_text(
        "👋 Привет! Я бот поддержки олимпиадного задачника.\n"
        "Нажми кнопку «Вопрос», чтобы задать вопрос, посмотреть FAQ или подать заявку на модераторство.",
        reply_markup=reply_markup
    )

@sync_to_async
def get_users_list():
    user_ids = SupportMessage.objects.values('user_id').annotate(
        last_date=models.Max('timestamp')
    ).order_by('-last_date')
    users = []
    for item in user_ids:
        uid = item['user_id']
        tg_user = TelegramUser.objects.filter(user_id=uid).first()
        if tg_user:
            users.append(tg_user)
        else:
            users.append(TelegramUser(user_id=uid, username=None, first_name=str(uid), last_name=''))
    return users

@sync_to_async
def get_unread_count(user_id):
    return SupportMessage.objects.filter(
        user_id=user_id,
        is_from_user=True,
        admin_replied=False
    ).count()

@sync_to_async
def get_last_msg(user_id):
    return SupportMessage.objects.filter(user_id=user_id).first()

async def show_admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    users = await get_users_list()
    if not users:
        keyboard = [[InlineKeyboardButton("🔙 Выход", callback_data='back_to_start')]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.effective_message.reply_text(
            "📭 Пока нет сообщений от пользователей.",
            reply_markup=reply_markup
        )
        return

    keyboard = []
    for user in users:
        user_id = user.user_id
        unread_count = await get_unread_count(user_id)
        last_msg = await get_last_msg(user_id)
        display_name = user.get_display_name()
        label = display_name
        if unread_count:
            label += f" 🔴({unread_count})"
        if last_msg:
            label += f" - {last_msg.timestamp.strftime('%d.%m %H:%M')}"
        keyboard.append([InlineKeyboardButton(label, callback_data=f'admin_chat_{user_id}')])

    keyboard.append([InlineKeyboardButton("🔙 Выход", callback_data='back_to_start')])
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.effective_message.reply_text(
        "👥 Список пользователей (сортировка по последнему сообщению):",
        reply_markup=reply_markup
    )

async def admin_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    if user_id != ADMIN_CHAT_ID:
        return
    target_user_id = int(query.data.split('_')[2])
    admin_state[user_id] = target_user_id

    @sync_to_async
    def get_messages(uid):
        return list(SupportMessage.objects.filter(user_id=uid).order_by('timestamp')[:20])

    messages = await get_messages(target_user_id)

    @sync_to_async
    def get_user(uid):
        return TelegramUser.objects.filter(user_id=uid).first()
    target_user = await get_user(target_user_id)
    display_name = target_user.get_display_name() if target_user else f"Пользователь {target_user_id}"

    if messages:
        history = f"📜 История сообщений с {display_name}:\n\n"
        for msg in messages:
            sender = "👤 Пользователь" if msg.is_from_user else "🛠 Админ"
            history += f"{sender} ({msg.timestamp.strftime('%H:%M')}):\n{msg.text}\n\n"
        if len(history) > 4000:
            history = history[-4000:]
        await query.edit_message_text(history[:4000])
    else:
        await query.edit_message_text(f"💬 Нет сообщений с {display_name}.")

    keyboard = [[InlineKeyboardButton("🔙 Выйти из чата", callback_data='admin_exit_chat')]]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.effective_message.reply_text(
        f"📝 Теперь вы можете отвечать {display_name}. Все ваши сообщения будут отправлены пользователю.\n"
        "Чтобы выйти из чата, нажмите кнопку ниже.",
        reply_markup=reply_markup
    )

    @sync_to_async
    def mark_read(uid):
        SupportMessage.objects.filter(
            user_id=uid,
            is_from_user=True,
            admin_replied=False
        ).update(admin_replied=True)
    await mark_read(target_user_id)

async def admin_exit_chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id
    admin_state.pop(user_id, None)
    await show_admin_panel(update, context)

# ----------------------------------------------------------------------
# Обработка входящих сообщений (основная)
# ----------------------------------------------------------------------

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    await get_or_create_user(
        user_id,
        username=update.effective_user.username,
        first_name=update.effective_user.first_name,
        last_name=update.effective_user.last_name
    )

    text = update.message.text or ''
    photo = update.message.photo
    document = update.message.document

    # Если администратор и в состоянии чата
    if user_id == ADMIN_CHAT_ID and admin_state.get(user_id):
        target_user_id = admin_state[user_id]
        @sync_to_async
        def create_admin_message():
            SupportMessage.objects.create(
                user_id=target_user_id,
                text=text or "Фото/файл",
                is_from_user=False,
                admin_replied=True
            )
        await create_admin_message()

        try:
            if text:
                await context.bot.send_message(chat_id=target_user_id, text=f"📩 Ответ от администратора:\n\n{text}")
            elif photo:
                await context.bot.send_photo(chat_id=target_user_id, photo=photo[-1].file_id, caption="📩 Ответ от администратора")
            elif document:
                await context.bot.send_document(chat_id=target_user_id, document=document.file_id, caption="📩 Ответ от администратора")
            await update.message.reply_text("✅ Сообщение отправлено пользователю.")
        except Exception as e:
            await update.message.reply_text(f"⚠️ Ошибка при отправке: {e}")
            logging.error(f"Error sending to user {target_user_id}: {e}")
        return

    # Обработка заявки на модераторство (состояния)
    state = user_state.get(user_id)

    # Состояние: ожидание ника
    if state == 'waiting_moderator_nick':
        nick = text.strip()
        if nick:
            context.user_data['moderator_nick'] = nick
            # Предлагаем выбрать предмет
            keyboard = [
                [InlineKeyboardButton("🔭 Астрономия", callback_data='moderator_subject_astronomy')],
                [InlineKeyboardButton("🧬 Биология", callback_data='moderator_subject_biology')],
                [InlineKeyboardButton("⚛️ Физика", callback_data='moderator_subject_physics')],
                [InlineKeyboardButton("🌍 География", callback_data='moderator_subject_geography')],
                [InlineKeyboardButton("❌ Отмена", callback_data='back_to_start')]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(
                "Выберите предмет, по которому вы хотите стать модератором:",
                reply_markup=reply_markup
            )
            user_state[user_id] = 'waiting_moderator_subject'
        else:
            await update.message.reply_text("⚠️ Ник не может быть пустым. Введите ваш логин на сайте.")
        return

    # Состояние: ожидание выбора предмета (обрабатывается через callback, но на всякий случай)
    if state == 'waiting_moderator_subject':
        # Если пользователь что-то пишет вместо выбора предмета
        await update.message.reply_text("Пожалуйста, выберите предмет из кнопок выше.")
        return

    # Состояние: ожидание архива
    if state == 'waiting_moderator_archive':
        if document and document.file_name.endswith('.zip'):
            nick = context.user_data.get('moderator_nick', 'Не указан')
            subject = context.user_data.get('moderator_subject', 'Не указан')
            admin_message = f"📩 **Заявка на модераторство**\n\nНик: {nick}\nПредмет: {subject}\nTelegram ID: {user_id}"
            try:
                await context.bot.send_message(chat_id=ADMIN_CHAT_ID, text=admin_message)
                await context.bot.send_document(chat_id=ADMIN_CHAT_ID, document=document.file_id, caption=f"Архив от {nick} ({subject})")
                await update.message.reply_text(
                    "✅ Ваша заявка на модераторство отправлена администратору.\n"
                    "Он рассмотрит её и свяжется с вами.\n\n"
                    "Если у вас есть ещё вопросы, нажмите /start."
                )
                user_state.pop(user_id, None)
                context.user_data.pop('moderator_nick', None)
                context.user_data.pop('moderator_subject', None)
            except Exception as e:
                await update.message.reply_text(f"⚠️ Ошибка при отправке заявки: {e}")
                logging.error(f"Error sending moderator request: {e}")
        else:
            await update.message.reply_text(
                "⚠️ Пожалуйста, пришлите **zip-архив** (файл с расширением .zip).\n"
                "Если передумали, нажмите «Отмена»."
            )
        return

    # Обычный пользователь (или администратор в пользовательском режиме)
    if state != 'waiting_question':
        await start(update, context)
        return

    # Состояние: обычный вопрос
    msg_text = text or "Фото/файл"
    @sync_to_async
    def create_user_message():
        SupportMessage.objects.create(
            user_id=user_id,
            text=msg_text,
            is_from_user=True,
            admin_replied=False
        )
    await create_user_message()

    @sync_to_async
    def get_user(uid):
        return TelegramUser.objects.filter(user_id=uid).first()
    user = await get_user(user_id)
    user_display = user.get_display_name() if user else str(user_id)

    admin_message = f"📩 Новое сообщение от {user_display} (ID: {user_id})\n\n{msg_text}"
    try:
        await context.bot.send_message(chat_id=ADMIN_CHAT_ID, text=admin_message)
        if photo:
            await context.bot.send_photo(chat_id=ADMIN_CHAT_ID, photo=photo[-1].file_id)
        elif document:
            await context.bot.send_document(chat_id=ADMIN_CHAT_ID, document=document.file_id)
    except Exception as e:
        logging.error(f"Error sending to admin: {e}")

    await update.message.reply_text(
        "✅ Ваше сообщение отправлено администратору. "
        "Он ответит вам в ближайшее время.\n\n"
        "Если у вас есть ещё вопросы, нажмите /start, чтобы начать заново."
    )
    user_state.pop(user_id, None)

# ----------------------------------------------------------------------
# Запуск
# ----------------------------------------------------------------------

def main():
    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_start))

    app.add_handler(CallbackQueryHandler(question_callback, pattern='^question$'))
    app.add_handler(CallbackQueryHandler(faq_callback, pattern='^faq$'))
    app.add_handler(CallbackQueryHandler(other_callback, pattern='^other$'))
    app.add_handler(CallbackQueryHandler(moderator_callback, pattern='^moderator$'))
    app.add_handler(CallbackQueryHandler(moderator_subject_callback, pattern='^moderator_subject_'))
    app.add_handler(CallbackQueryHandler(back_to_choice, pattern='^back_to_choice$'))
    app.add_handler(CallbackQueryHandler(back_to_start, pattern='^back_to_start$'))
    app.add_handler(CallbackQueryHandler(enter_admin, pattern='^enter_admin$'))
    app.add_handler(CallbackQueryHandler(enter_user, pattern='^enter_user$'))
    app.add_handler(CallbackQueryHandler(admin_chat, pattern='^admin_chat_'))
    app.add_handler(CallbackQueryHandler(admin_exit_chat, pattern='^admin_exit_chat$'))

    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.add_handler(MessageHandler(filters.PHOTO, handle_message))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_message))

    app.run_polling()

if __name__ == "__main__":
    print("Запуск Telegram-бота...")
    main()