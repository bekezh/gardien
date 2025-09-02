import logging
import json
import random
from datetime import datetime, timedelta
import asyncio
from typing import Dict, List, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup, KeyboardButton
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ConversationHandler, filters, ContextTypes
import openai
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Настройка логирования
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Состояния для ConversationHandler
(HABIT_NAME, HABIT_FREQUENCY, HABIT_TIME, HABIT_DURATION, 
 EDIT_CHOICE, EDIT_FIELD, EDIT_VALUE) = range(7)

# Мотивационные фразы
MOTIVATIONAL_QUOTES = [
    "🌟 Каждый день - это новая возможность стать лучше!",
    "💪 Ты уже на пути к успеху, продолжай!",
    "🎯 Маленькие шаги ведут к большим результатам!",
    "✨ Привычка - это мост между целями и достижениями!",
    "🚀 Ты делаешь это! Горжусь тобой!",
    "🏆 Постоянство - ключ к мастерству!",
    "💎 Каждое усилие приближает тебя к лучшей версии себя!",
    "🌈 После дождя всегда выходит солнце. Не сдавайся!"
]

class HabitBot:
    def __init__(self, openai_api_key: Optional[str] = None):
        self.scheduler = AsyncIOScheduler()
        self.user_habits = {}  # {user_id: {habit_id: habit_data}}
        self.openai_api_key = openai_api_key
        if openai_api_key:
            openai.api_key = openai_api_key
        self.load_data()
        
    def load_data(self):
        """Загрузка данных пользователей из файла"""
        try:
            with open('user_habits.json', 'r', encoding='utf-8') as f:
                self.user_habits = json.load(f)
        except FileNotFoundError:
            self.user_habits = {}
            
    def save_data(self):
        """Сохранение данных пользователей в файл"""
        with open('user_habits.json', 'w', encoding='utf-8') as f:
            json.dump(self.user_habits, f, ensure_ascii=False, indent=2)
            
    async def get_ai_motivation(self, habit_name: str) -> str:
        """Получение персонализированной мотивации через OpenAI API"""
        if not self.openai_api_key:
            return random.choice(MOTIVATIONAL_QUOTES)
            
        try:
            response = await openai.ChatCompletion.acreate(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "Ты - мотивационный коуч. Дай короткую (1-2 предложения) мотивирующую фразу для человека, который работает над привычкой."},
                    {"role": "user", "content": f"Мотивируй меня продолжать привычку: {habit_name}"}
                ],
                max_tokens=100,
                temperature=0.8
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"Ошибка OpenAI API: {e}")
            return random.choice(MOTIVATIONAL_QUOTES)

    async def send_reminder(self, context: ContextTypes.DEFAULT_TYPE):
        """Отправка напоминания о привычке"""
        job_data = context.job.data
        user_id = job_data['user_id']
        habit_id = job_data['habit_id']
        
        if user_id not in self.user_habits or habit_id not in self.user_habits[user_id]:
            return
            
        habit = self.user_habits[user_id][habit_id]
        
        # Проверяем, не истек ли срок привычки
        end_date = datetime.fromisoformat(habit['end_date'])
        if datetime.now() > end_date:
            # Удаляем задачу из планировщика
            context.job.remove()
            habit['status'] = 'completed'
            self.save_data()
            
            await context.bot.send_message(
                chat_id=user_id,
                text=f"🎉 Поздравляю! Ты успешно завершил работу над привычкой '{habit['name']}'!\n"
                     f"Продолжительность: {habit['duration']} дней.\n\n"
                     f"Хочешь начать новую привычку? Используй /new_habit"
            )
            return
            
        # Получаем мотивацию
        motivation = await self.get_ai_motivation(habit['name'])
        
        # Создаем клавиатуру для отметки выполнения
        keyboard = [
            [
                InlineKeyboardButton("✅ Выполнено", callback_data=f"done_{habit_id}"),
                InlineKeyboardButton("❌ Пропустить", callback_data=f"skip_{habit_id}")
            ]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        
        await context.bot.send_message(
            chat_id=user_id,
            text=f"⏰ Напоминание о привычке: *{habit['name']}*\n\n"
                 f"{motivation}\n\n"
                 f"Отметь выполнение:",
            reply_markup=reply_markup,
            parse_mode='Markdown'
        )

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    user = update.effective_user
    
    keyboard = [
        [KeyboardButton("/new_habit 🆕"), KeyboardButton("/my_habits 📋")],
        [KeyboardButton("/stats 📊"), KeyboardButton("/help ❓")]
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True)
    
    await update.message.reply_text(
        f"Привет, {user.first_name}! 👋\n\n"
        f"Я - Gardien, твой умный помощник по формированию привычек.\n\n"
        f"Что я умею:\n"
        f"• Помогу создать новые привычки\n"
        f"• Буду напоминать о них в нужное время\n"
        f"• Мотивирую тебя продолжать\n"
        f"• Отслеживаю твой прогресс\n\n"
        f"Используй команды ниже или кнопки меню:",
        reply_markup=reply_markup
    )

async def new_habit_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Начало создания новой привычки"""
    await update.message.reply_text(
        "🎯 Давай создадим новую привычку!\n\n"
        "Какую привычку ты хочешь внедрить?\n"
        "Например: 'Пить 2 литра воды', 'Медитировать', 'Читать 30 минут'"
    )
    return HABIT_NAME

async def habit_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохранение названия привычки"""
    context.user_data['habit_name'] = update.message.text
    
    keyboard = [
        [InlineKeyboardButton("Каждый день", callback_data="daily")],
        [InlineKeyboardButton("Несколько раз в день", callback_data="multiple_daily")],
        [InlineKeyboardButton("3 раза в неделю", callback_data="3_weekly")],
        [InlineKeyboardButton("По будням", callback_data="weekdays")],
        [InlineKeyboardButton("По выходным", callback_data="weekends")]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "⏰ Как часто нужно напоминать?",
        reply_markup=reply_markup
    )
    return HABIT_FREQUENCY

async def habit_frequency(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохранение частоты напоминаний"""
    query = update.callback_query
    await query.answer()
    
    context.user_data['frequency'] = query.data
    
    frequency_text = {
        'daily': 'каждый день',
        'multiple_daily': 'несколько раз в день',
        '3_weekly': '3 раза в неделю',
        'weekdays': 'по будням',
        'weekends': 'по выходным'
    }
    
    if query.data == 'multiple_daily':
        await query.edit_message_text(
            "Укажи время напоминаний через запятую\n"
            "Например: 09:00, 14:00, 20:00"
        )
    else:
        await query.edit_message_text(
            f"Выбрано: {frequency_text[query.data]}\n\n"
            "В какое время напоминать?\n"
            "Укажи время в формате ЧЧ:ММ (например: 09:00)"
        )
    
    return HABIT_TIME

async def habit_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохранение времени напоминаний"""
    time_str = update.message.text
    context.user_data['time'] = time_str
    
    await update.message.reply_text(
        "📅 На сколько дней ты хочешь установить эту привычку?\n"
        "Введи количество дней (например: 21, 30, 60)"
    )
    return HABIT_DURATION

async def habit_duration(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Сохранение длительности и создание привычки"""
    bot = context.bot
    try:
        duration = int(update.message.text)
        if duration < 1 or duration > 365:
            raise ValueError
    except ValueError:
        await update.message.reply_text(
            "❌ Пожалуйста, введи число от 1 до 365"
        )
        return HABIT_DURATION
    
    user_id = str(update.effective_user.id)
    habit_id = f"habit_{datetime.now().timestamp()}"
    
    # Инициализируем данные пользователя если их нет
    if user_id not in bot.user_habits:
        bot.user_habits[user_id] = {}
    
    # Создаем привычку
    habit_data = {
        'id': habit_id,
        'name': context.user_data['habit_name'],
        'frequency': context.user_data['frequency'],
        'time': context.user_data['time'],
        'duration': duration,
        'created': datetime.now().isoformat(),
        'end_date': (datetime.now() + timedelta(days=duration)).isoformat(),
        'status': 'active',
        'completed_count': 0,
        'skipped_count': 0
    }
    
    bot.user_habits[user_id][habit_id] = habit_data
    bot.save_data()
    
    # Планируем напоминания
    schedule_reminders(bot, user_id, habit_id, habit_data, context.application)
    
    await update.message.reply_text(
        f"✅ Отлично! Привычка создана:\n\n"
        f"📝 *{habit_data['name']}*\n"
        f"⏰ Напоминания: {get_frequency_text(habit_data['frequency'])}\n"
        f"🕐 Время: {habit_data['time']}\n"
        f"📅 Продолжительность: {duration} дней\n\n"
        f"Я буду напоминать тебе и мотивировать! 💪",
        parse_mode='Markdown'
    )
    
    return ConversationHandler.END

def get_frequency_text(frequency: str) -> str:
    """Получение текстового описания частоты"""
    frequency_text = {
        'daily': 'каждый день',
        'multiple_daily': 'несколько раз в день',
        '3_weekly': '3 раза в неделю',
        'weekdays': 'по будням',
        'weekends': 'по выходным'
    }
    return frequency_text.get(frequency, frequency)

def schedule_reminders(bot: HabitBot, user_id: str, habit_id: str, habit_data: dict, application: Application):
    """Планирование напоминаний для привычки"""
    job_data = {'user_id': user_id, 'habit_id': habit_id}
    
    frequency = habit_data['frequency']
    times = habit_data['time'].split(',')
    
    for time_str in times:
        time_str = time_str.strip()
        hour, minute = map(int, time_str.split(':'))
        
        if frequency == 'daily' or frequency == 'multiple_daily':
            trigger = CronTrigger(hour=hour, minute=minute)
        elif frequency == '3_weekly':
            trigger = CronTrigger(day_of_week='mon,wed,fri', hour=hour, minute=minute)
        elif frequency == 'weekdays':
            trigger = CronTrigger(day_of_week='mon-fri', hour=hour, minute=minute)
        elif frequency == 'weekends':
            trigger = CronTrigger(day_of_week='sat,sun', hour=hour, minute=minute)
        else:
            trigger = CronTrigger(hour=hour, minute=minute)
        
        job_id = f"{user_id}_{habit_id}_{time_str}"
        
        # Удаляем старую задачу если есть
        existing_job = bot.scheduler.get_job(job_id)
        if existing_job:
            existing_job.remove()
        
        # Добавляем новую задачу
        bot.scheduler.add_job(
            bot.send_reminder,
            trigger=trigger,
            id=job_id,
            args=[application],
            data=job_data,
            replace_existing=True
        )

async def my_habits(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать список привычек пользователя"""
    bot = context.bot
    user_id = str(update.effective_user.id)
    
    if user_id not in bot.user_habits or not bot.user_habits[user_id]:
        await update.message.reply_text(
            "У тебя пока нет активных привычек.\n"
            "Используй /new_habit чтобы создать первую!"
        )
        return
    
    habits_text = "📋 *Твои привычки:*\n\n"
    
    for habit_id, habit in bot.user_habits[user_id].items():
        if habit['status'] == 'active':
            end_date = datetime.fromisoformat(habit['end_date'])
            days_left = (end_date - datetime.now()).days
            
            habits_text += f"• *{habit['name']}*\n"
            habits_text += f"  ⏰ {get_frequency_text(habit['frequency'])} в {habit['time']}\n"
            habits_text += f"  📅 Осталось дней: {days_left}\n"
            habits_text += f"  ✅ Выполнено: {habit['completed_count']} раз\n\n"
    
    keyboard = [
        [
            InlineKeyboardButton("✏️ Редактировать", callback_data="edit_habits"),
            InlineKeyboardButton("🗑 Удалить", callback_data="delete_habits")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        habits_text,
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать статистику пользователя"""
    bot = context.bot
    user_id = str(update.effective_user.id)
    
    if user_id not in bot.user_habits:
        await update.message.reply_text(
            "У тебя пока нет статистики.\n"
            "Создай первую привычку с помощью /new_habit!"
        )
        return
    
    total_habits = len(bot.user_habits[user_id])
    active_habits = sum(1 for h in bot.user_habits[user_id].values() if h['status'] == 'active')
    completed_habits = sum(1 for h in bot.user_habits[user_id].values() if h['status'] == 'completed')
    
    total_completed = sum(h['completed_count'] for h in bot.user_habits[user_id].values())
    total_skipped = sum(h['skipped_count'] for h in bot.user_habits[user_id].values())
    
    if total_completed + total_skipped > 0:
        success_rate = (total_completed / (total_completed + total_skipped)) * 100
    else:
        success_rate = 0
    
    stats_text = f"""📊 *Твоя статистика:*

📝 Всего привычек: {total_habits}
✅ Активных: {active_habits}
🏆 Завершенных: {completed_habits}

📈 Выполнений: {total_completed}
📉 Пропусков: {total_skipped}
💯 Успешность: {success_rate:.1f}%

Продолжай в том же духе! 🚀"""
    
    await update.message.reply_text(stats_text, parse_mode='Markdown')

async def handle_completion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка отметки о выполнении привычки"""
    bot = context.bot
    query = update.callback_query
    await query.answer()
    
    data = query.data.split('_')
    action = data[0]
    habit_id = '_'.join(data[1:])
    user_id = str(query.from_user.id)
    
    if user_id not in bot.user_habits or habit_id not in bot.user_habits[user_id]:
        await query.edit_message_text("Привычка не найдена")
        return
    
    habit = bot.user_habits[user_id][habit_id]
    
    if action == 'done':
        habit['completed_count'] += 1
        response = f"✅ Отлично! Привычка '{habit['name']}' выполнена!\n\nТак держать! 💪"
    else:
        habit['skipped_count'] += 1
        response = f"Ничего страшного! Завтра обязательно получится!\n\nПомни: каждый новый день - новая возможность! 🌟"
    
    bot.save_data()
    await query.edit_message_text(response)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена текущей операции"""
    await update.message.reply_text(
        "Операция отменена. Используй команды меню для продолжения работы."
    )
    return ConversationHandler.END

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать справку"""
    help_text = """❓ *Справка по командам:*

/start - Начало работы с ботом
/new_habit - Создать новую привычку
/my_habits - Показать список привычек
/stats - Посмотреть статистику
/help - Показать эту справку
/cancel - Отменить текущую операцию

*Как это работает:*
1. Создай привычку с помощью /new_habit
2. Укажи название, частоту и время напоминаний
3. Получай напоминания и мотивацию
4. Отмечай выполнение привычки
5. Следи за прогрессом в статистике

*Советы:*
• Начни с простых привычек
• Ставь реалистичные цели
• Не создавай много привычек сразу
• Отмечай каждое выполнение

Удачи в формировании полезных привычек! 🌟"""
    
    await update.message.reply_text(help_text, parse_mode='Markdown')

def main():
    """Основная функция запуска бота"""
    # ВАЖНО: Вставьте свои токены здесь
    TELEGRAM_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
    OPENAI_API_KEY = "YOUR_OPENAI_API_KEY"  # Опционально, можно оставить None
    
    # Создаем экземпляр бота
    habit_bot = HabitBot(openai_api_key=OPENAI_API_KEY)
    
    # Создаем приложение
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    # Сохраняем ссылку на habit_bot в application
    application.bot.user_habits = habit_bot.user_habits
    application.bot.save_data = habit_bot.save_data
    application.bot.send_reminder = habit_bot.send_reminder
    application.bot.get_ai_motivation = habit_bot.get_ai_motivation
    application.bot.scheduler = habit_bot.scheduler
    
    # Обработчик создания новой привычки
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('new_habit', new_habit_start)],
        states={
            HABIT_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, habit_name)],
            HABIT_FREQUENCY: [CallbackQueryHandler(habit_frequency)],
            HABIT_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, habit_time)],
            HABIT_DURATION: [MessageHandler(filters.TEXT & ~filters.COMMAND, habit_duration)],
        },
        fallbacks=[CommandHandler('cancel', cancel)]
    )
    
    # Регистрируем обработчики
    application.add_handler(CommandHandler("start", start))
    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("my_habits", my_habits))
    application.add_handler(CommandHandler("stats", stats))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CallbackQueryHandler(handle_completion, pattern="^(done|skip)_"))
    
    # Запускаем планировщик
    habit_bot.scheduler.start()
    
    # Запускаем бота
    print("Бот Gardien запущен!")
    application.run_polling()

if __name__ == '__main__':
    main()
