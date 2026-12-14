"""English source strings and Russian translations for the desktop process."""

LANGUAGES = {"en": "English", "ru": "Русский"}
_language = "en"
_RU = {
    "Finish or clear the queue first.": "Сначала завершите или очистите очередь.",
    "Retry in new folder": "Повторить в новой папке",
    "Select a recent job and clear the queue first.": "Выберите новое задание в истории и очистите очередь.",
    "Build demo": "Создать демо",
    "Working folder": "Рабочая папка",
    "Retry with the original settings?": "Повторить с исходными настройками?",
    "Online": "С сетью",
    'Low': 'Минимальная',
    'Medium': 'Средняя',
    'High': 'Высокая',
    'Boundaries and settlements': 'Границы и населённые пункты',
    'Land cover and elevation': 'Покрытие и рельеф',
    'Satellite imagery and orthophotos': 'Спутниковые снимки и ортофото',
    'Country imagery': 'Спутниковая основа страны',
    'Satellite tiles': 'Спутниковые тайлы',
    'Ready': 'Ожидание задания',
    'Country': 'Страна',
    'Generate': 'Генерация',
    'Resources': 'Ресурсы',
    'Maps': 'Карты',
    'History': 'История',
    'Countries': 'Каталог стран',
    'Search by name or ISO code': 'Поиск по названию или ISO',
    'Add to queue': 'Добавить в очередь',
    'Offline': 'Офлайн',
    'Satellite and aerial imagery': 'Спутник и ортофото',
    'Pack limit (MiB)': 'Бюджет на пакет, МиБ',
    'Status': 'Состояние',
    'Start queue': 'Запустить очередь',
    'Stop': 'Остановить',
    'Clear pending': 'Убрать ожидающие',
    'Cache and source data': 'Кэш и исходные данные',
    'Map output folder': 'Папка готовых карт',
    'Choose folder': 'Выбрать диск / папку',
    'Open': 'Открыть',
    'Cache': 'Кэш',
    'Clear cache…': 'Очистить кэш…',
    'Downloaded': 'Получено',
    'Source': 'Источник',
    'Open folder': 'Открыть папку',
    'Verify SHA-256': 'Проверить SHA‑256',
    'Find maps': 'Найти карты',
    'Select a map': 'Выберите готовую карту',
    'Date': 'Дата',
    'Outcome': 'Итог',
    'Duration': 'Время',
    'Output': 'Результат',
    'Open job folder': 'Открыть папку задания',
    'RAM': 'ОЗУ',
    'Sensors': 'Датчики',
    'Network ↓': 'Сеть ↓',
    'Disk R+W': 'Диск R+W',
    'Storage': 'Хранилище',
    'Running': 'Выполняется',
    'Pending': 'Ожидает',
    'Choose cache and map folders.': 'Выберите папки для кэша и карт.',
    'Choose a map folder outside the cache.': 'Выберите папку карт вне кэша.',
    'Start': 'Запуск',
    'Queue stopped': 'Очередь остановлена',
    'Queue complete': 'Очередь завершена',
    'Failed': 'Ошибка',
    'Stopped': 'Остановлено',
    'Complete': 'Готово',
    'Stopping process': 'Остановка процесса',
    'Persistent cache · ': 'Постоянный кэш · ',
    'Updated': 'Обновлён',
    'Opening folder': 'Открытие папки',
    'Clear cache': 'Очистка кэша',
    'archive': 'архив',
    'No maps found': 'Готовые карты не найдены',
    'Integrity verified': 'Целостность подтверждена',
    'Verification failed': 'Проверка не пройдена',
    ' s': ' с',
    'Log unavailable.': 'Журнал недоступен.',
    'Exit': 'Выход',
    'Stop the queue and close Studio?': 'Остановить очередь и закрыть Studio?',
    'Check the ISO code and pack size.': 'Проверьте ISO-код и бюджет пакета.',
    'No regular HTTP cache folder found.': 'Обычная папка http кэша не найдена.',
    'The cache contains unexpected files or links.': 'В кэше обнаружены посторонние файлы или ссылки.',
    'The cache contains nested directories or links.': 'В кэше обнаружены вложенные папки или ссылки.',
    '/s': '/с',
    'Unavailable': 'Недоступно',
    '{2}/{3} MiB': '{2}/{3} МиБ',
    'The archive is outside the package folder.': 'Архив находится вне каталога пакетов.',
    'Too many tiles for local preview.': 'Слишком много тайлов для локального обзора.',
    'Selected': 'Выбрано',
    'Starting Geo Builder': 'Запуск Geo Builder',
    'Stopping': 'Остановка',
    'Downloaded for this build · map': 'Получено при генерации · карта',
    'imagery': 'снимки',
    'Preview unavailable': 'Превью недоступно',
    'Verification': 'Проверка',
    'MiB': 'МиБ',
    'KiB': 'КиБ',
    'used': 'занято',
    'free': 'свободно',
    'Delete cached sources in {folder}?\nStop any external Geo Builder jobs first. Finished maps will be kept.': 'Удалить источники из {folder}?\nОстановите внешние запуски Geo Builder. Готовые карты сохранятся.',
    'Wait for the current task to finish before switching languages.': 'Дождитесь завершения текущей задачи перед сменой языка.',
}


def set_language(code):
    global _language
    _language = code if code in LANGUAGES else "en"
    return _language


def tr(text):
    return _RU[text] if _language == "ru" else text


def history_status(value):
    # Older histories store translated strings, sometimes with a process code.
    label, separator, rest = value.partition(" (")
    for key in ("Failed", "Stopped", "Complete"):
        if label in (key, _RU[key]):
            return tr(key) + separator + rest
    return value
_RU.update({
    "First build needs data. Turn off Offline to download it.":"Для первой сборки страны снимите галочку «Офлайн», чтобы скачать данные.",
    "Workspace":"Карта", "Details":"Подробности", "Build map":"Собрать карту",
    "Select a country first":"Выберите страну", "−":"−", "+":"+","Fit":"Вписать",
    "Draw":"Рисовать","Undo":"Отменить","Reset":"Сбросить","Render PNG":"Рендер PNG",
    "Brightness":"Яркость","Contrast":"Контраст","Saturation":"Насыщенность",
    "Land cover":"Покров","Elevation":"Рельеф","Downloading":"Загрузка",
    "Packaging":"Упаковка","Rendering":"Рендеринг","Loading map…":"Загрузка карты…",
    "Choose a country and build a map, or build the demo.":"Выберите страну и нажмите «Собрать карту» или создайте демо.",
    "Wheel to zoom, drag to pan. Draw to add a point or line.":"Колесо — масштаб, перетаскивание — сдвиг. Включите «Рисовать» для точек и линий.",
    "Choose a .png file outside the map package.":"Выберите файл .png вне пакета карты.",
    "Missing data. Turn off Offline and retry.":"Нет данных в кэше. Снимите галочку «Офлайн» и повторите сборку."
})
