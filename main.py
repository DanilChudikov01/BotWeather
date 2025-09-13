import logging
import requests
from aiogram import Bot, Dispatcher, executor, types
from aiogram.types import ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, time
import asyncio

API_TOKEN = '8168633199:AAHLmwQqiB1FIvqj6lPT_QZG66MxgvNHWP0'

bot = Bot(token=API_TOKEN)
dp = Dispatcher(bot)
scheduler = AsyncIOScheduler()

logging.basicConfig(level=logging.INFO)

users = {}

# --- Кнопки ---
main_keyboard = ReplyKeyboardMarkup(resize_keyboard=True)
main_keyboard.add(KeyboardButton("Погода сейчас"), KeyboardButton("Погода на завтра"))
main_keyboard.add(KeyboardButton("Отменить подписку"))

# --- Получение погоды ---
def get_weather(city: str, lang='ru'):
    try:
        response = requests.get(f'https://wttr.in/{city}?format=j1&lang={lang}')
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        print(f"Ошибка при получении погоды: {e}")
    return None

def format_day_forecast(day_data):
    periods = {"0": "🌙 Ночь", "6": "🌅 Утро", "12": "🌤 День", "18": "🌇 Вечер"}
    result = ""
    for hour in day_data['hourly']:
        h = int(hour['time']) // 100
        if str(h) not in periods:
            continue
        label = periods[str(h)]
        temp = hour['tempC']
        desc = hour['lang_ru'][0]['value']
        rain = hour['chanceofrain']
        result += f"{label}: {desc}, {temp}°C, дождь: {rain}%\n"
    return result.strip()

# --- Хендлеры ---
@dp.message_handler(commands=['start'])
async def start_cmd(message: types.Message):
    await message.answer("Привет! В каком городе России вы хотите получать прогноз погоды?")
    users[message.from_user.id] = {}

@dp.message_handler(lambda m: m.from_user.id in users and 'city' not in users[m.from_user.id] and 'temp_city' not in users[m.from_user.id])
async def confirm_city(message: types.Message):
    city = message.text.strip()
    weather = get_weather(city)
    if weather:
        users[message.from_user.id]['temp_city'] = city
        current = weather['current_condition'][0]
        await message.answer(
            f"Вы имели в виду город: {city.capitalize()}? (пример: {current['lang_ru'][0]['value']}, {current['temp_C']}°C)",
            reply_markup=ReplyKeyboardMarkup(resize_keyboard=True).add(KeyboardButton("Да"), KeyboardButton("Нет"))
        )
    else:
        await message.answer("Не удалось найти такой город. Попробуйте ещё раз.")

@dp.message_handler(lambda m: m.text in ["Да", "Нет"])
async def handle_confirmation(message: types.Message):
    user_id = message.from_user.id
    user_data = users.get(user_id)
    if not user_data or 'temp_city' not in user_data:
        await message.answer("Пожалуйста, сначала введите команду /start.")
        return

    if message.text == "Да":
        user_data['city'] = user_data['temp_city']
        del user_data['temp_city']
        await message.answer("Отлично! Во сколько утром присылать прогноз на текущий день? (например 07:00)", reply_markup=ReplyKeyboardRemove())
    else:
        del user_data['temp_city']
        await message.answer("Хорошо, введите город ещё раз.", reply_markup=ReplyKeyboardRemove())

@dp.message_handler(lambda m: m.from_user.id in users and 'city' in users[m.from_user.id] and 'morning_time' not in users[m.from_user.id])
async def set_morning_time(message: types.Message):
    try:
        t = datetime.strptime(message.text.strip(), "%H:%M").time()
        users[message.from_user.id]['morning_time'] = t
        await message.answer("А во сколько вечером присылать прогноз на следующий день? (например 20:00)")
    except:
        await message.answer("Пожалуйста, введите время в формате ЧЧ:ММ")

@dp.message_handler(lambda m: m.from_user.id in users and 'morning_time' in users[m.from_user.id] and 'evening_time' not in users[m.from_user.id])
async def set_evening_time(message: types.Message):
    try:
        t = datetime.strptime(message.text.strip(), "%H:%M").time()
        users[message.from_user.id]['evening_time'] = t
        await message.answer("Спасибо! Вы подписаны на рассылку прогноза погоды.", reply_markup=main_keyboard)
        schedule_user(message.from_user.id)
    except:
        await message.answer("Пожалуйста, введите время в формате ЧЧ:ММ")

# --- Расписание ---
def schedule_user(user_id):
    user = users[user_id]
    mt = user['morning_time']
    et = user['evening_time']
    scheduler.add_job(send_weather_update, 'cron', hour=mt.hour, minute=mt.minute, args=[user_id, 'today'], id=f"{user_id}_morning", replace_existing=True)
    scheduler.add_job(send_weather_update, 'cron', hour=et.hour, minute=et.minute, args=[user_id, 'tomorrow'], id=f"{user_id}_evening", replace_existing=True)

# --- Рассылка и команды ---
async def send_weather_update(user_id, day='today'):
    user = users.get(user_id)
    if not user:
        return
    weather = get_weather(user['city'])
    if not weather:
        await bot.send_message(user_id, "Не удалось получить данные о погоде.")
        return

    if day == 'today':
        forecast = weather['weather'][0]
        label = "сегодня"
    else:
        forecast = weather['weather'][1]
        label = "завтра"

    msg = f"🌦 Прогноз погоды в {user['city'].capitalize()} на {label} ({forecast['date']}):\n\n"
    msg += format_day_forecast(forecast)

    await bot.send_message(user_id, msg)

    # Уведомление о дожде
    max_rain = max([int(h['chanceofrain']) for h in forecast['hourly']])
    if day == 'today' and max_rain >= 50 and user.get('last_forecast') != forecast['date']:
        user['last_forecast'] = forecast['date']
        await bot.send_message(user_id, "🌧 Внимание! Возможен дождь сегодня!")

@dp.message_handler(lambda m: m.text == "Погода сейчас")
async def now_weather(message: types.Message):
    user = users.get(message.from_user.id)
    if not user or 'city' not in user:
        await message.answer("Сначала введите город командой /start")
        return
    weather = get_weather(user['city'])
    if weather:
        current = weather['current_condition'][0]
        msg = f"🌡 Сейчас в {user['city'].capitalize()}:\n"
        msg += f"{current['lang_ru'][0]['value']}, {current['temp_C']}°C\n"
        msg += f"Влажность: {current['humidity']}%\n"
        await message.answer(msg)
    else:
        await message.answer("Не удалось получить данные.")

@dp.message_handler(lambda m: m.text == "Погода на завтра")
async def forecast_tomorrow(message: types.Message):
    user = users.get(message.from_user.id)
    if not user or 'city' not in user:
        await message.answer("Сначала введите город командой /start")
        return
    await send_weather_update(message.from_user.id, 'tomorrow')

@dp.message_handler(lambda m: m.text == "Отменить подписку")
async def cancel_subscription(message: types.Message):
    user_id = message.from_user.id
    try:
        scheduler.remove_job(f"{user_id}_morning")
        scheduler.remove_job(f"{user_id}_evening")
    except:
        pass
    users.pop(user_id, None)
    await message.answer("Вы отписались от рассылки. Если захотите снова — введите /start", reply_markup=ReplyKeyboardRemove())

# --- Запуск ---
async def on_startup(_):
    scheduler.start()
    print("Бот запущен.")

if __name__ == '__main__':
    executor.start_polling(dp, on_startup=on_startup)
