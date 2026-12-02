"""Russian UI text.  Keys are the English lines used in the code."""

RU = {
    'Automatically check for application updates': 'Автоматически проверять обновления приложения',
    'All events': 'Все события',
    'System events': 'Системные события',
    'Bridge activity': 'Работа моста',
    'Errors and warnings': 'Ошибки и предупреждения',
    'Updates': 'Обновления',
    'Export JSON': 'Экспорт JSON',
    'JSON exported': 'JSON сохранён',
    'Unable to export diagnostics.': 'Не удалось экспортировать диагностику.',
    'Notifications': 'Уведомления',
    'Desktop': 'Работа в Windows',
    'Save desktop preferences': 'Сохранить настройки Windows',
    'Meshtastic connection lost': 'Потеряна связь с Meshtastic',
    'Meshtastic connection restored': 'Связь с Meshtastic восстановлена',
    'Message transfer failed': 'Ошибка передачи сообщения',
    'Mobile connection problem': 'Проблема связи с телефоном',
    'Bridge operation failed': 'Ошибка работы моста',
    'Application updates': 'Обновления приложения',
    'Installed version': 'Установленная версия',
    'Available version': 'Доступная версия',
    'Check for updates': 'Проверить обновления',
    'Checking for updates': 'Проверка обновлений',
    'Updates have not been checked': 'Проверка ещё не выполнена',
    'Unable to check GitHub Releases': 'Не удалось проверить GitHub Releases',
    'No compatible update available': 'Совместимых обновлений нет',
    'Update available': 'Доступно обновление',
    'Last checked': 'Последняя проверка',
    'Open manual update': 'Открыть ручное обновление',
    'Open GitHub for a manual update? Verify the SHA-256 before launching the new file.': 'Открыть GitHub для ручного обновления? Перед запуском нового файла проверьте SHA-256.',
    'Verify downloaded file': 'Проверить загруженный файл',
    'Verifying SHA-256': 'Проверка SHA-256',
    'SHA-256 matches': 'SHA-256 совпадает',
    'Unable to verify SHA-256': 'Не удалось подтвердить SHA-256',
    'Appearance': 'Оформление',
    'Theme': 'Тема',
    'Dark': 'Тёмная',
    'Light': 'Светлая',
    'Unable to save theme': 'Не удалось сохранить тему',
    'Select a contact to view details': 'Выберите контакт, чтобы посмотреть сведения',
    # ---- general, files
    "Unable to read {path}: {exc}": "Не удалось прочитать {path}: {exc}",
    "Unable to save {path}: {exc}": "Не удалось сохранить {path}: {exc}",

    # ---- radio search (console)
    "Searching for Meshtastic with an open port {port} on these networks...":
        "Ищу Meshtastic с открытым портом {port} в этих сетях...",
    "  answered on the port: {count}": "  ответили по порту: {count}",
    "  re-checking with more patience...":
        "  перепроверяю с большим терпением...",
    "  ok: {name} — {host}:{port}": "  ок: {name} — {host}:{port}",
    "Unable to determine the connected networks.":
        "Не удалось определить подключённые сети.",
    "Check that the computer is connected to Wi-Fi or Ethernet.":
        "Проверьте, что компьютер подключён к Wi-Fi или Ethernet.",
    "Connected networks ({count}):": "Подключённые сети ({count}):",
    "Meshtastic with port {port} was not found.":
        "Meshtastic с портом {port} не найден.",
    "Scanning Bluetooth for {seconds:.0f} s...":
        "Сканирую Bluetooth {seconds:.0f} c...",
    "Bluetooth is unavailable: {exc}": "Bluetooth недоступен: {exc}",
    "Bluetooth is busy": "Bluetooth занят другой операцией",
    "Meshtastic was not found over Bluetooth (on an ESP32 BLE is off while "
    "Wi-Fi is on).":
        "Meshtastic по Bluetooth не найден (на ESP32 BLE выключается, когда "
        "включён Wi-Fi).",
    "{count} address(es) dropped without an answer from Bitchat":
        "{count} адрес(ов) отброшено без ответа Bitchat",
    "  dropped devices without a verified signature: {count}":
        "  отброшено устройств без подтверждённой подписи: {count}",
    "Searching for Bitchat phones over Bluetooth ({seconds:.0f} s)...":
        "Ищу телефоны Bitchat по Bluetooth ({seconds:.0f} c)...",
    "No Bitchat phones were found nearby.":
        "Телефоны Bitchat рядом не найдены.",
    "  found {count} address(es), checking Bitchat on each...":
        "  найдено {count} адрес(ов), проверяю Bitchat у каждого...",
    "Bitchat phones did not answer (the app must be open on the screen).":
        "Bitchat-телефоны не ответили (приложение должно быть открыто и на "
        "экране).",
    "  Key (fingerprint) : ": "  Ключ (отпечаток): ",
    "  BLE address      : ": "  BLE-адрес        : ",
    "  BLE name         : ": "  BLE-имя          : ",
    "  Services         : ": "  Сервисы          : ",
    "(none advertised)": "(нет в рекламе)",
    "(none)": "(нет)",
    "\nOne phone will be bound. Check the details:":
        "\nБудет привязан один телефон. Проверьте данные:",
    "\nThe Bluetooth address on iOS is random and may change: the bridge "
    "compares the Bitchat peer ID and the key signature, not the address. "
    "No other phone can connect. Changing the device needs a reset command.":
        "\nАдрес Bluetooth на iOS случайный и может смениться: мост сверяет\n"
        "не адрес, а Bitchat peer ID и подпись ключа. Другие телефоны\n"
        "подключиться не смогут. При смене устройства нужна команда сброса.",
    "Type yes to bind this device: ":
        "Введите yes, чтобы привязать это устройство: ",
    "Confirm once more (yes): ": "Подтвердите ещё раз (yes): ",
    "No Bitchat phones were found.": "Телефоны Bitchat не найдены.",
    "\nBitchat devices found:": "\nНайденные устройства Bitchat:",
    "  0) do not choose": "  0) не выбирать",
    "Device number: ": "Номер устройства: ",
    "No such number.": "Нет такого номера.",
    "pyserial is unavailable: {exc}": "pyserial недоступен: {exc}",
    "No COM ports were found.": "COM-портов не найдено.",
    "No Meshtastic device on the COM ports.":
        "Устройство Meshtastic на COM-портах не найдено.",
    "  skipped {port} — {what}": "  пропущен {port} — {what}",
    "networks searched: {list}": "проверены сети: {list}",
    "no network: connect the computer to Wi-Fi or Ethernet":
        "нет сети: подключите компьютер к Wi-Fi или Ethernet",
    "Bluetooth scan, 8 seconds": "сканирование Bluetooth, 8 секунд",
    "{what}; the radio name \"{name}\" counts too":
        "{what}; имя радио «{name}» тоже учитывается",
    "no COM port is connected": "COM-порт не подключён",
    "COM ports seen: {list}": "видимые COM-порты: {list}",

    # ---- radio link state
    "channel {index} ({label})": "канал {index} ({label})",
    "private chat with {node}": "личный чат с {node}",
    "all channels and private messages": "все каналы и личные сообщения",
    "Meshtastic not found": "Meshtastic не найден",
    "Meshtastic is unavailable: {exc}": "Meshtastic недоступен: {exc}",
    "[LoRa] connected: {target} — node {node}":
        "[LoRa] подключено: {target} — узел {node}",
    "LoRa radio is offline, retrying in the background...":
        "Радио офлайн, продолжаю попытки в фоне...",
    "Lost the link to Meshtastic, reconnecting...":
        "Связь с Meshtastic потеряна, переподключаюсь...",
    "[LoRa] link lost, reconnecting...":
        "[LoRa] связь потеряна, переподключаюсь...",
    "channel {index}": "канал {index}",
    "no name": "без имени",
    "[Bridge] radio unavailable, no channel list received.":
        "[Bridge] радио недоступно, список каналов не получен.",
    "[Bridge] there are no enabled channels.":
        "[Bridge] включённых каналов нет.",
    "[Bridge] Meshtastic channels: {summary}. Default: {default}. "
    "Type \"#N text\" for channel N or \"/dm node text\" for a private message.":
        "[Bridge] каналы Meshtastic: {summary}. По умолчанию: {default}. "
        "Пишите «#N текст» для канала N или «/dm узел текст» лично.",
    "private": "личное",
    "[LoRa] {sender}: message ({chars} chars)":
        "[LoRa] {sender}: сообщение ({chars} симв.)",
    "from LoRa": "из LoRa",
    "private {dest}": "личное {dest}",
    "[Bridge] node \"{node}\" not found, the message was not sent":
        "[Bridge] узел «{node}» не найден, сообщение не отправлено",
    "A message to the node \"{node}\" did not go out":
        "Сообщение для узла «{node}» не ушло",
    "stale": "устарело",
    "to LoRa": "в LoRa",
    "[LoRa] sent from the queue: {count} ({left} left)":
        "[LoRa] отправлено из очереди: {count} (осталось {left})",
    "another phone (@{peer}) is not allowed":
        "другой телефон (@{peer}) не разрешён",

    # ---- Bitchat side
    "other peer, buffered ({size}), will not go to LoRa in the current mode":
        "чужой пир, в буфере {size}, в LoRa не уйдёт в текущем режиме",
    "waiting for manual sync": "ждёт ручной синхронизации",
    "[Bitchat] {sender}: message ({chars} chars) queued for LoRa":
        "[Bitchat] {sender}: сообщение ({chars} симв.) в очереди на LoRa",
    "[Bitchat] {sender}: message ({chars} chars) ({note})":
        "[Bitchat] {sender}: сообщение ({chars} симв.) ({note})",
    "message": "сообщение",
    "[Bit: {text}] {body}": "[Бит: {text}] {body}",
    "the phone has no Bitchat characteristic":
        "у телефона нет Bitchat-характеристики",
    "the device does not provide the Bitchat service":
        "устройство не предоставляет Bitchat-сервис",
    "the phone did not send an announce": "телефон не прислал announce",
    "the announce did not confirm the signature":
        "announce не подтвердил подпись",
    "a phone is already connected to the bridge":
        "к мосту уже подключён телефон",
    "BLE connection to {address} failed: {exc}":
        "BLE-подключение к {address} не удалось: {exc}",
    "[Bitchat] phone disconnected": "[Bitchat] телефон отключился",
    "[Bitchat] phone connected": "[Bitchat] телефон подключён",
    "[Bitchat] catching up on what was missed: {count}":
        "[Bitchat] досылаю пропущенное: {count}",
    "[Bitchat] no phone is connected — sync is not possible":
        "[Bitchat] телефон не подключён — синхронизация невозможна",
    "there is nobody to send the Bitchat reply to ({chars} chars)":
        "некому отправлять ответ Bitchat ({chars} символов)",

    # ---- node / chat lists (console)
    "  0) back": "  0) назад",
    "Node database is empty — the radio has not collected any nodes yet.":
        "Нод-база пуста — радио ещё не собрало список узлов.",
    "\nMeshtastic nodes — page {page}/{pages}, total {total}:":
        "\nУзлы Meshtastic — страница {page}/{pages}, всего {total}:",
    "  n) next page   p) previous   number — choose   0) back":
        "  n) следующая страница   p) предыдущая   номер — выбрать   0) назад",
    "Node number (or short name / !id): ":
        "Номер узла (или short name / !id): ",
    "next": "дальше",
    "previous": "назад",
    "No such node, try again.": "Такой узел не найден, попробуйте ещё раз.",
    "\nChoose a chat:": "\nВыберите беседу:",
    "  {number}) Private chat with a node…":
        "  {number}) Личный чат с узлом…",
    "No such item.": "Нет такого пункта.",
    "Choice: ": "Выбор: ",

    # ---- device menu (console)
    "  1) Change the search port": "  1) Изменить порт поиска",
    "  2) Back to the main menu": "  2) Вернуться в основное меню",
    "Choice [2]: ": "Выбор [2]: ",
    "Search port [{current}]: ": "Порт поиска [{current}]: ",
    "The port must be a number from 1 to 65535.":
        "Порт должен быть числом от 1 до 65535.",
    "Type 1 or 2.": "Введите 1 или 2.",
    "  Meshtastic ↔ Bitchat — radio choice":
        "  Meshtastic ↔ Bitchat — выбор радио",
    "  1) Wi-Fi  — find Meshtastic on the local network":
        "  1) Wi-Fi  — найти Meshtastic в локальной сети",
    "  2) Bluetooth — find Meshtastic over BLE":
        "  2) Bluetooth — найти Meshtastic по BLE",
    "  3) USB    — list the COM ports": "  3) USB    — список COM-портов",
    "  4) Enter an address manually (IP / COM / BLE)":
        "  4) Ввести адрес вручную (IP / COM / BLE)",
    "  0) Exit": "  0) Выход",
    "Type an IP / COM port / BLE address: ":
        "Введите IP / COM-порт / BLE-адрес: ",
    "Type a number from the menu.": "Введите цифру из меню.",
    "all": "все",

    # ---- channel check (console)
    "Everything: channels and private messages — allowed.":
        "Всё: каналы и личные сообщения — разрешено.",
    "A private chat is chosen from the list of nodes of this radio.":
        "Личный чат выбирается списком узлов этого радио.",
    "Channel {index}: the radio is not online yet, the check will run at "
    "start.":
        "Канал {index}: радио ещё не на связи, проверка будет при запуске.",
    "Channel {index} ({label}): present on the radio.":
        "Канал {index} ({label}): есть на радио.",
    "There is no channel {index} on this radio — choose another one or "
    "\"all\".":
        "Канала {index} на этом радио нет — выберите другой или «всё».",
    "Channel {index} was not checked: {exc}":
        "Канал {index} не проверен: {exc}",
    "Everything: channels and private messages":
        "Всё: каналы и личные сообщения",

    # ---- sync (console)
    "periodic sync is off": "периодическая синхронизация выключена",
    "{name}: last {count} every {interval}":
        "{name}: последние {count} каждые {interval}",
    "{count} d.": "{count} дн.",
    "{count} h.": "{count} ч.",
    "{count} min.": "{count} мин.",
    "{count} s": "{count} с",
    "cancel": "отмена",
    "back": "назад",
    "SECOND CONFIRMATION.\n"
    "Even without reading the text, the participants, the time and the volume "
    "of traffic are visible.\nWith automatic sync this happens without your "
    "involvement.\nQuestion: do you confirm the mode for the private channel?":
        "ВТОРОЕ ПОДТВЕРЖДЕНИЕ.\n"
        "Даже без чтения текста участники обмена, время и объём трафика видны.\n"
        "При автоматической синхронизации это происходит без вашего участия.\n"
        "Вопрос: подтверждаете режим для приватного канала?",
    "Type yes to confirm: ": "Введите yes для подтверждения: ",
    "Type yes once more: ": "Введите yes ещё раз: ",
    "{purpose}: cancelled at the first confirmation.":
        "{purpose}: отменено на первом подтверждении.",
    "{purpose}: cancelled at the second confirmation.":
        "{purpose}: отменено на втором подтверждении.",
    "private channel confirmed for this session":
        "приватный канал подтверждён на этот сеанс",
    "WARNING: the mode \"everything that reaches the phone\".\n"
    "The bridge will forward to LoRa messages from any authors that reach the "
    "phone. Fragments in the chain are not signed, so the author can be "
    "forged in this mode, and part of a group's messages will not reach the "
    "bridge.\nAuthor names come from their announce or stay as @xxxx.":
        "ВНИМАНИЕ: режим «всё, что приходит на телефон».\n"
        "Мост будет пересылать в LoRa сообщения любых авторов, которые дойдут\n"
        "до телефона. В цепочке фрагментов нет подписи, поэтому автора в таком\n"
        "режиме можно подделать, а часть сообщений группы до моста не дойдёт.\n"
        "Имена авторов берутся из их announce или остаются в виде @xxxx.",
    "WARNING: forwarding from the chosen Bitchat phones.\n"
    "The bridge will forward to LoRa messages not only from the bound phone "
    "but also from the peers you tick. Their signature is checked against the "
    "key from the announce, but you only see what the phone has relayed.":
        "ВНИМАНИЕ: пересылка от выбранных телефонов Bitchat.\n"
        "Мост будет пересылать в LoRa сообщения не только привязанного\n"
        "телефона, но и тех пиров, которых вы отметите. Их подпись проверяется\n"
        "по ключу из announce, но увидите вы лишь то, что телефон переслал.",
    "The mode \"those I replied to\".\n"
    "LoRa receives messages from the bound phone and from the people you wrote "
    "to yourself in the public chat after their message. Until you answer "
    "someone, their messages do not go to LoRa. The list builds itself and "
    "lives until the bridge stops; the text of the messages is not read for "
    "this.\nThe public chat is not addressed to you personally, so \"reply\" "
    "means only this for the bridge: your message went to #mesh after theirs.":
        "Режим «те, кому я ответил».\n"
        "В LoRa уходят сообщения привязанного телефона и тех людей, которым вы\n"
        "сами написали в общем чате после их сообщения. Пока вы человеку не\n"
        "ответили, его сообщения в LoRa не идут. Список собирается сам и живёт\n"
        "до конца работы моста; текст сообщений для этого не читается.\n"
        "Общий чат не адресован лично вам, поэтому «ответить» мост понимает\n"
        "только так: ваше сообщение ушло в #mesh после его сообщения.",
    "(hint: the list grows as announces arrive from Bitchat peers)":
        "(подсказка: список обновляется по мере поступления announce от "
        "Bitchat-пиров)",
    "only the bound phone": "только привязанный телефон",
    "any phone whose messages reached the bridge":
        "любой телефон, чьи сообщения дошли до моста",
    "bound + {count} chosen phones": "привязанный + {count} выбранных телефонов",
    "bound + {count} phones you replied to":
        "привязанный + {count} телефонов, которым вы ответили",
    " [bound]": " [привязан]",
    " [chosen]": " [выбран]",
    "The phone is already connected — scanning skipped so as not to disturb "
    "the link. The list fills up with announce packets.":
        "Телефон уже подключён — сканирование пропущено, чтобы не мешать "
        "связи. Список пополняется announce-пакетами.",
    "Bitchat phones found: {count}, with a verified announce: {verified}":
        "Найдено телефонов Bitchat: {count}, с проверенным announce: "
        "{verified}",
    "Known Bitchat peers (signature verified):":
        "Известные Bitchat-пиры (подпись проверена):",
    "  s) find phones over Bluetooth": "  s) найти телефоны через Bluetooth",
    "Choose {count} source phone(s) (the bound one is always included).":
        "Выберите {count} телефонов-источников (привязанный и так входит "
        "всегда).",
    "Numbers separated by commas (125 = 1,2,5): ":
        "Номера через запятую (125 = 1,2,5): ",
    "search": "поиск",
    "scan": "сканировать",
    "Did not understand \"{token}\" — type numbers.":
        "Не понял «{token}» — введите номера.",
    "No number {index}.": "Нет номера {index}.",
    "Nothing chosen.": "Ничего не выбрано.",
    "Peers chosen: {count}": "Выбрано пиров: {count}",
    "Bitchat → LoRa now: {mode}": "Bitchat → LoRa сейчас: {mode}",
    "Where to take messages for LoRa:":
        "Откуда брать сообщения для LoRa:",
    "  1) one phone — only the bound one":
        "  1) один телефон — только привязанный",
    "  2) two phones — the bound one + one more":
        "  2) два телефона — привязанный + ещё один",
    "  3) many phones — the bound one + a list":
        "  3) много телефонов — привязанный + список",
    "  4) any phone — everything that reaches the bridge":
        "  4) любой телефон — всё, что доходит до моста",
    "  5) those I replied to — others only after your answer":
        "  5) те, кому я ответил — чужие только после вашего ответа",
    "Item: ": "Пункт: ",
    "LoRa will receive only messages from the bound phone.":
        "В LoRa пойдут только сообщения привязанного телефона.",
    "{count} phone(s) ticked: LoRa will receive messages from all of them and "
    "from the bound phone.":
        "Отмечено {count} телефонов: в LoRa пойдут сообщения всех отмеченных "
        "и привязанного.",
    "Confirm this choice.": "Подтвердите этот выбор.",
    "The mode was not changed.": "Режим не изменён.",
    "[Bitchat] LoRa receives messages from {count} chosen peer(s) + the bound "
    "phone":
        "[Bitchat] в LoRa идут сообщения от {count} выбранных пиров + "
        "привязанного телефона",
    "Currently in the list: {count}": "Сейчас в списке: {count}",
    "[Bitchat] LoRa receives messages from the bound phone and from those you "
    "replied to in the public chat":
        "[Bitchat] в LoRa идут сообщения привязанного телефона и тех, кому вы "
        "ответили в общем чате",
    "[Bitchat] LoRa receives messages from any author":
        "[Bitchat] в LoRa идут сообщения от любых авторов",
    "Sync:": "Синхронизация:",
    "  1) Meshtastic → Bitchat (to the phone)":
        "  1) Meshtastic → Bitchat (телефону)",
    "  2) Bitchat → Meshtastic (to LoRa)":
        "  2) Bitchat → Meshtastic (в LoRa)",
    "  3) Full sync in both directions (at once)":
        "  3) Полная синхронизация в обе стороны (сразу)",
    "  0) cancel": "  0) отмена",
    "Direction: ": "Направление: ",
    "Full sync: every new message goes to the other side at once.":
        "Полная синхронизация: каждое новое сообщение сразу уходит "
        "на другую сторону.",
    "  1) enable": "  1) включить",
    "  2) disable": "  2) выключить",
    "Mode: ": "Режим: ",
    "full sync": "полная синхронизация",
    "[Sync] full sync enabled: new messages go both ways at once.":
        "[Sync] полная синхронизация включена: новые сообщения идут "
        "в обе стороны сразу.",
    "[Sync] queued for LoRa: {count}": "[Sync] в очередь LoRa поставлено: {count}",
    "[Sync] not sent by the forwarding mode: {count} (menu \"b\")":
        "[Sync] не отправлено по режиму пересылки: {count} (меню «b»)",
    "[Sync] full sync disabled: Bitchat → LoRa is manual again.":
        "[Sync] полная синхронизация выключена: Bitchat → LoRa снова "
        "только вручную.",
    "How many of the latest messages to send?":
        "Сколько последних сообщений отправить?",
    "  {number}) last {count}": "  {number}) последние {count}",
    "Amount: ": "Количество: ",
    "Repeat automatically?": "Повторять автоматически?",
    "  1) just now (keep the schedule)":
        "  1) только сейчас (расписание не менять)",
    "  2) every N minutes": "  2) каждые N минут",
    "  3) every N days": "  3) каждые N дней",
    "  4) turn the repeat off": "  4) выключить повтор",
    "Period: ": "Период: ",
    "[Sync] periodic sync for this direction is off.":
        "[Sync] периодическая синхронизация для этого направления выключена.",
    "Interval in minutes (for example 5): ":
        "Интервал в минутах (например 5): ",
    "Did not understand the interval, the repeat is off.":
        "Не понял интервал, повтор выключен.",
    "Interval in days (for example 1): ":
        "Интервал в днях (например 1): ",
    "Sending the last {count} messages to the phone":
        "Отправляю в телефон последние {count} сообщений",
    "Queueing the last {count} messages for LoRa":
        "Ставлю в очередь LoRa последние {count} сообщений",
    "; keeping the schedule": "; без изменения расписания",
    "; repeat every {interval}": "; повтор каждые {interval}",
    "[Sync] the bridge is already stopping.":
        "[Sync] мост уже останавливается.",
    "[Sync] error: {exc}": "[Sync] ошибка: {exc}",
    "[Sync] sent to Bitchat: {count}": "[Sync] отправлено в Bitchat: {count}",
    "[Sync] queued for LoRa: {count} (interval between messages {seconds:.0f} "
    "s)":
        "[Sync] поставлено в очередь LoRa: {count} (интервал между сообщениями "
        "{seconds:.0f} с)",
    "[Sync] periodic sync cancelled.":
        "[Sync] периодическая синхронизация отменена.",
    "[Sync] on schedule to Bitchat: {count}":
        "[Sync] по расписанию в Bitchat: {count}",
    "[Sync] on schedule to LoRa: {count}":
        "[Sync] по расписанию в LoRa: {count}",

    # ---- runtime menu
    "The bridge is running. Console commands:":
        "Мост работает. Команды в консоли:",
    "  s — sync (direction, 5/10/20/50, period)":
        "  s — синхронизация (направление, 5/10/20/50, период)",
    "  b — what to forward from Bitchat to LoRa (phones)":
        "  b — что пересылать из Bitchat в LoRa (телефоны)",
    "  l — state of the buffers and the schedule":
        "  l — состояние буферов и расписания",
    "  r — reset the phone binding (asks for confirmation again)":
        "  r — сброс привязки телефона (потребует повторного подтверждения)",
    "  q — exit": "  q — выход",
    "  s — sync, b — Bitchat → LoRa sources, l — state, r — reset the "
    "binding, q — exit":
        "  s — синхронизация, b — источники Bitchat → LoRa, l — состояние, "
        "r — сброс привязки, q — выход",
    "exit": "выход",
    "sync": "синхронизация",
    "sources": "источники",
    "state": "состояние",
    "reset": "сброс",
    "rebind": "перепривязка",
    "  LoRa → Bitchat: {total} msgs in history, {waiting} not delivered yet":
        "  LoRa → Bitchat: {total} сообщ. в истории, {waiting} ещё не доставлено",
    "  Bitchat → LoRa: {total} msgs in history, {queued} queued for sending":
        "  Bitchat → LoRa: {total} сообщ. в истории, {queued} в очереди на "
        "отправку",
    "not bound": "не привязан",
    "  Phone: {phone}": "  Телефон: {phone}",
    "bound + chosen": "привязанный + выбранные",
    "any phone that reached the bridge": "любой телефон, дошедший до моста",
    "bound + those I replied to": "привязанный + те, кому я ответил",
    " ({count} chosen)": " ({count} выбранных)",
    " ({count} replied)": " ({count} ответивших)",
    "  Mode: {mode}": "  Режим: {mode}",
    "full sync in both directions": "полная синхронизация в обе стороны",
    "auto only LoRa → Bitchat": "авто только LoRa → Bitchat",
    "Reset the binding: the phone will be disconnected, Bitchat data will "
    "stop flowing.":
        "Сброс привязки: телефон будет отключён, данные Bitchat "
        "перестанут передаваться.",
    "Type yes to reset the binding: ":
        "Введите yes, чтобы сбросить привязку: ",
    "Reset cancelled.": "Сброс отменён.",
    "Binding reset. Stop the bridge (q) and start it again to confirm a new "
    "phone.":
        "Привязка сброшена. Остановите мост (q) и запустите снова, чтобы "
        "подтвердить новый телефон.",
    "help": "помощь",

    # ---- startup / shutdown
    "[Bridge] bridge bound to: {target}": "[Bridge] мост привязан к: {target}",
    "Stopping...": "Останавливаюсь...",
    "[Bridge] stopping...": "[Bridge] останавливаюсь...",
    "Exit.": "Выход.",
    "\nChosen: {label}\n": "\nВыбрано: {label}\n",
    "Bitchat device bound: {label}\n": "Устройство Bitchat привязано: {label}\n",
    "Binding cancelled — the bridge will not connect to this phone.\n":
        "Привязка отменена — к этому телефону мост не подключится.\n",
    "No Bitchat device chosen — the bridge connects to nothing.\n":
        "Bitchat-устройство не выбрано — мост ни к чему не "
        "подключается.\n",
    "The Bitchat phone was not confirmed — the bridge connects to nothing. "
    "Start without --host/--port/--ble to go through the choice.":
        "Bitchat-телефон не подтверждён — мост ни к чему не подключается. "
        "Запустите без --host/--port/--ble, чтобы пройти выбор.",
    "\nStopped.": "\nОстановлено.",
    "Choose another device and start again? [y/N]: ":
        "Выбрать другое устройство и запустить снова? [y/N]: ",

    # ---- console: search and devices
    '0) do not choose': '0) не выбирать',
    '0) back': '0) назад',
    '{number}) Private chat with a node…': '{number}) Личный чат с узлом…',
    '1) Change the search port': '1) Изменить порт поиска',
    '2) Back to the main menu': '2) Вернуться в основное меню',
    '[Sync] private channel confirmed for this session': '[Sync] приватный канал подтверждён на этот сеанс',
    '1) Meshtastic → Bitchat (to the phone)': '1) Meshtastic → Bitchat (телефону)',
    '2) Bitchat → Meshtastic (to LoRa)': '2) Bitchat → Meshtastic (в LoRa)',
    '3) Full sync in both directions (at once)': '3) Полная синхронизация в обе стороны (сразу)',
    '0) cancel': '0) отмена',
    '1) just now (keep the schedule)': '1) только сейчас (расписание не менять)',
    '2) every N minutes': '2) каждые N минут',
    '3) every N days': '3) каждые N дней',
    '4) turn the repeat off': '4) выключить повтор',
    's — sync (direction, 5/10/20/50, period)': 's — синхронизация (направление, 5/10/20/50, период)',
    'b — what to forward from Bitchat to LoRa (phones)': 'b — что пересылать из Bitchat в LoRa (телефоны)',
    'l — state of the buffers and the schedule': 'l — состояние буферов и расписания',
    'r — reset the phone binding (asks for confirmation again)': ('r — сброс привязки телефона (потребует '
        'повторного подтверждения)'),
    'q — exit': 'q — выход',
    ('[Bridge] the radio is unavailable, the '
        'channel list was not received'): '[Bridge] радио недоступно, список каналов не получен.',
    '[Bridge] there are no enabled channels': '[Bridge] включённых каналов нет.',
    ('. Default: {default}. Type "#N text" for channel N or '
        '"/dm node text" for a private message.'): ('. По умолчанию: {default}. Пишите «#N текст» для '
        'канала N или «/dm узел текст» лично.'),
    ('[Bitchat] {sender}: message ({chars} chars) '
        '(waiting for manual sync)'): ('[Bitchat] {sender}: сообщение ({chars} симв.) (в '
        'буфере, ждёт ручной синхронизации)'),
    'n) next page   p) previous   number — choose   0) back': ('n) следующая страница   p) предыдущая   '
        'номер — выбрать   0) назад'),
    'Meshtastic ↔ Bitchat — radio choice': 'Meshtastic ↔ Bitchat — выбор радио',
    '1) Wi-Fi  — find Meshtastic on the local network': '1) Wi-Fi  — найти Meshtastic в локальной сети',
    '2) Bluetooth — find Meshtastic over BLE': '2) Bluetooth — найти Meshtastic по BLE',
    # ---- console: the rest of the menus
    '0) Exit': '0) Выход',
    '1) enable': '1) включить',
    '1) one phone — only the bound one': '1) один телефон — только привязанный',
    '2) disable': '2) выключить',
    '2) two phones — the bound one + one more': '2) два телефона — привязанный + ещё один',
    '3) USB    — list the COM ports': '3) USB    — список COM-портов',
    '3) many phones — the bound one + a list': '3) много телефонов — привязанный + список',
    '4) Enter an address manually (IP / COM / BLE)': '4) Ввести адрес вручную (IP / COM / BLE)',
    '4) any phone — everything that reaches the bridge': '4) любой телефон — всё, что доходит до моста',
    '5) those I replied to — others only after your answer': '5) те, кому я ответил — чужие только после вашего ответа',
    'BLE address      : ': 'BLE-адрес        : ',
    'BLE name         : ': 'BLE-имя          : ',
    'Key (fingerprint) : ': 'Ключ (отпечаток) : ',
    'Services         : ': 'Сервисы          : ',
    ('Bitchat → LoRa: {total} msgs in history, '
        '{queued} queued for sending'): ('Bitchat → LoRa: {total} сообщ. в истории, '
        '{queued} в очереди на отправку'),
    ('LoRa → Bitchat: {total} msgs in history, '
        '{waiting} not delivered yet'): ('LoRa → Bitchat: {total} сообщ. в истории, '
        '{waiting} ещё не доставлено'),
    'Mode: {mode}': 'Режим: {mode}',
    'Phone: {phone}': 'Телефон: {phone}',
    ('[Bitchat] {sender}: message ({chars} chars) (other peer, buffered '
        '({size}), will not go to LoRa in the current mode)'): ('[Bitchat] {sender}: сообщение ({chars} симв.) (чужой пир, в '
        'буфере ({size}), в LoRa не уйдёт в текущем режиме)'),
    '[Bridge] Meshtastic channels: ': '[Bridge] каналы Meshtastic: ',
    ('[Bridge] Messages do not go to LoRa automatically. They pile up here; in the console press "s" and choose "Bitchat → '
        'Meshtastic", the count and the period. "/ch" — channels, "#N text" and "/dm node text" — addressing.'): ('[Bridge] Сообщения в LoRa автоматически не уходят. Они копятся здесь; в консоли нажмите «s» и выберите «Bitchat '
        '→ Meshtastic», количество и период. «/ch» — каналы, «#N текст» и «/dm узел текст» — адресация.'),
    ('[Bridge] Sync is started from the bridge console: press "s" and choose the '
        'direction, the count (5/10/20/50) and, if you want, a repeat period.'): ('[Bridge] Синхронизация запускается из консоли моста: нажмите «s» и выберите '
        'направление, количество (5/10/20/50) и при желании период повтора.'),
    '[Bridge] the Meshtastic radio is unavailable.': '[Bridge] радио Meshtastic недоступно.',
    '[LoRa] sent from the queue: {sent} ({left} left)': '[LoRa] отправлено из очереди: {sent} (осталось {left})',
    '[LoRa] stale message skipped (the content is not printed)': ('[LoRa] устаревшее сообщение пропущено '
        '(содержимое не выводится)'),
    '[Sync] {purpose}: cancelled at the first confirmation.': '[Sync] {purpose}: отменено на первом подтверждении.',
    '[Sync] {purpose}: cancelled at the second confirmation.': '[Sync] {purpose}: отменено на втором подтверждении.',
    'answered on the port: {count}': 'ответили по порту: {count}',
    'dropped devices without a verified signature: {count}': 'отброшено устройств без подтверждённой подписи: {count}',
    'found {count} address(es), checking Bitchat on each...': 'найдено {count} адрес(ов), проверяю Bitchat у каждого...',
    'ok: {name} — {host}:{port}': 'ок: {name} — {host}:{port}',
    're-checking with more patience...': 'перепроверяю с большим терпением...',
    ('s — sync, b — Bitchat → LoRa sources, l — state, '
        'r — reset the binding, q — exit'): ('s — синхронизация, b — источники Bitchat → LoRa, l — '
        'состояние, r — сброс привязки, q — выход'),
    's) find phones over Bluetooth': 's) найти телефоны через Bluetooth',
    '{number}) last {count}': '{number}) последние {count}',    ' {count} replied)': ' ({count} ответивших)',
    'One phone will be bound. Check the details:': 'Будет привязан один телефон. Проверьте данные:',
    ('The Bluetooth address on iOS is random and may change: the bridge compares the Bitchat peer ID and the key '
        'signature, not the address. No other phone can connect. Changing the device needs a reset command.'): ('Адрес Bluetooth на iOS случайный и может меняться: мост сверяет не адрес, а Bitchat peer ID и подпись '
        'ключа. Другие телефоны подключиться не смогут. При смене устройства нужна команда сброса.'),
    'Bitchat devices found:': 'Найденные устройства Bitchat:',
    'Choose a chat:': 'Выберите беседу:',
    'Meshtastic nodes — page {page}/{pages}, total {total}:': 'Узлы Meshtastic — страница {page}/{pages}, всего {total}:',
    'Chosen: {label}\n': 'Выбрано: {label}\n',
    'Stopped.': 'Остановлено.',
    '[Bitchat] {sender}: message ({chars} chars) (waiting for manual sync, buffered: {size})':
        '[Bitchat] {sender}: сообщение ({chars} симв.) (в буфере {size}, ждёт ручной синхронизации)',
    # ---- window (Qt)
    'Log': 'Журнал',
    ('Bridge events: links, buffers, sends, refusals. Message text '
        'never appears here — only counters and names.'): ('События моста: связи, буферы, отправки, отказы. Текст '
        'сообщений сюда не попадает — только счётчики и имена.'),
    'Nothing yet.': 'Пока пусто.',
    'Radio': 'Радио',
    'Phone': 'Телефон',
    '{what}: connected. {detail}': '{what}: связь есть. {detail}',
    '{what}: no link.': '{what}: связи нет.',
    'connected': 'связь есть',
    'phone': 'телефон',
    ' from "{author}"': ' от «{author}»',
    'Phone "{label}" bound.': 'Привязан телефон «{label}».',
    'No phone is bound.': 'Телефон не привязан.',
    'Starting the bridge…': 'Запуск моста…',
    'The bridge is stopped.': 'Мост остановлен.',
    'Section': 'Раздел',
    'Bitchat': 'Битчат',
    ('What the bridge is doing: links, forwarding and the log. '
        'Everything for starting is on the Meshtastic tab.'): ('Что происходит с мостом: связи, пересылки и журнал. Всё '
        'для запуска — на вкладке «Мешстастик».'),
    'Delivered to {where}{who}: {count}': 'Передано в {where}{who}: {count}',
    'Connections': 'Подключения',
    ('Both sides are chosen at start. The phone can be '
        'changed without restarting the bridge.'): ('Обе стороны выбираются при запуске. Сменить '
        'телефон можно без перезапуска моста.'),
    'Meshtastic radio': 'Радио Meshtastic',
    'Chat on the radio': 'Чат в радио',
    'Bound phone': 'Привязанный телефон',
    'Key fingerprint': 'Отпечаток ключа',
    'Change phone…': 'Сменить телефон…',
    ('After a phone change the bridge keeps running: it waits for a Bitchat phone '
        'nearby and binds again. The forwarding mode returns to "One phone".'): ('После смены телефона мост остаётся запущенным: он ждёт, пока рядом появится телефон с '
        'Bitchat, и привязывается заново. Режим пересылки возвращается к «Один телефон».'),
    'no link': 'нет связи',
    'key not received yet': 'ключ ещё не получен',
    'Change of phone': 'Смена телефона',
    ('The current phone will be disconnected, the binding and the '
        'forwarding lists are reset, the mode returns to "One phone".'): ('Текущий телефон будет отключён, привязка и списки пересылки '
        'сброшены, режим вернётся к «Один телефон».'),
    'Continue': 'Продолжить',
    'Confirm': 'Подтвердить',
    'Cancel': 'Отмена',
    'Is this final?': 'Это окончательное решение?',
    'Only my phone': 'Только мой телефон',
    'The chosen phone — and nobody else.': 'Выбранный телефон — и никто другой.',
    'Mine and the ticked ones': 'Мой и отмеченные',
    'My phone plus those ticked in the list below.': 'Мой телефон плюс отмеченные в списке ниже.',
    'Those I replied to': 'Те, кому я ответил',
    'My phone plus those you replied to in the public chat.': 'Мой телефон плюс те, кому вы ответили в общем чате.',
    'Any phone': 'Любой телефон',
    'Everything that reached the bridge. The widest mode.': 'Всё, что дошло до моста. Самый широкий режим.',
    'Bitchat → LoRa forwarding': 'Пересылка Bitchat → LoRa',
    ('Who may get from Bitchat to LoRa. The choice covers '
        'every path: manual, full and scheduled.'): ('Кто имеет право попасть из Bitchat в LoRa. Решение действует на '
        'всю пересылку: ручную, полную и по расписанию.'),
    'Phones nearby': 'Телефоны рядом',
    'Apply the chosen': 'Применить выбранные',
    'Only messages from this phone go to LoRa.': 'В LoRa уходят только сообщения этого телефона.',
    ('LoRa receives messages from the bound phone and from '
        'those you replied to ({count} now).'): (('В LoRa идут сообщения привязанного телефона и тех, '
                                                     'кому вы ответили (сейчас {count}).')),
    'Everything that reached the bridge goes to LoRa.': 'В LoRa идёт всё, что дошло до моста.',
    '{label}  (bound, always forwarded)': '{label}  (привязанный, всегда пересылается)',
    'key fingerprint: {fingerprint}': 'отпечаток ключа: {fingerprint}',
    'Nobody visible yet: a phone appears here after its announce.': ('Пока никого не видно: телефон появится '
        'здесь после своего announce.'),
    'Tick at least one phone in the list, then try again.': 'Отметьте хотя бы один телефон в списке, затем повторите.',
    'Change of the forwarding mode': 'Смена режима пересылки',
    'Unable to change the mode.': 'Не удалось сменить режим.',
    'Tick at least one phone.': 'Отметьте хотя бы один телефон.',
    'Overview': 'Обзор',
    ('On the left: whether the bridge and both links are alive. On the right: what '
        'is waiting and what has gone. Message text is never shown.'): ('Слева — жив ли мост и обе связи. Справа — сколько ждёт и что '
        'ушло. Текст сообщений не показывается никогда.'),
    'The bridge is not running': 'Мост не запущен',
    'LoRa radio': 'Радио LoRa',
    'Bitchat phone': 'Телефон Bitchat',
    'waiting\nto be sent to the phone': 'ждут отправки\nна телефон',
    'buffered\nfor LoRa': 'в буфере\nдля LoRa',
    'buffered,\nblocked by the mode': 'в буфере,\nне проходят режим',
    'queued\nfor the LoRa air': 'в очереди\nэфира LoRa',
    'The last action appears here (without the message text).': 'Последнее действие появится здесь (без текста сообщения).',
    'The bridge is running': 'Мост работает',
    'A pulse every second. If it stops, the bridge is stuck.': 'Пульс — раз в секунду. Если он остановился, мост завис.',
    'Starting…': 'Запускается…',
    'Searching for the radio and the phone.': 'Поиск радио и телефона.',
    'The bridge is stopped': 'Мост остановлен',
    'Press "Start" to begin.': 'Нажмите «Запустить», чтобы начать.',
    'From LoRa, not delivered to the phone yet': 'Из LoRa, ещё не передано на телефон',
    'From Bitchat, waiting for a sync to LoRa': 'Из Bitchat, ждёт синхронизации в LoRa',
    'Arrived, but the chosen mode blocks it': 'Пришло, но выбранный режим не пропускает',
    'Goes on air one by one, with an interval': 'Уходит в эфир по одному, с интервалом',
    'to the phone': 'на телефон',
    '{kind}{who}: sent {where} — {count}': '{kind}{who}: ушло {where} — {count}',
    '{count} s ago': '{count} с назад',
    '{count} min ago': '{count} мин назад',
    'total forwarded: {count}': 'всего пересылок: {count}',
    'The bridge is not answering': 'Мост не отвечает',
    ('The engine has been silent for more than '
        'five seconds. See the log.'): 'Движок молчит дольше пяти секунд. Смотрите «Журнал».',
    'Meshtastic': 'Мешстастик',
    ('Find the radio and the phone, choose a channel and press '
        '"Start". The rest is in the settings.'): ('Найдите радио и телефон, выберите канал и нажмите '
        '«Запустить». Остальное — в «Настройках».'),
    '1. Radio — find it with the button': '1. Радио — найдите его кнопкой',
    'Find the radio over Wi-Fi': 'Найти радио по Wi-Fi',
    'Search': 'Поиск',
    'not searched yet': 'ещё не искали',
    'Find Meshtastic over Bluetooth': 'Найти Meshtastic по Bluetooth',
    'COM port list': 'Список COM-портов',
    'address by hand': 'адрес вручную',
    'No radio is chosen.': 'Радио не выбрано.',
    '2. Channel and private chat': '2. Канал и личный чат',
    'All channels': 'Все каналы',
    'Read channels and nodes': 'Прочитать каналы и узлы',
    'Ask the radio: which channels it has and which nodes it hears': 'Спросить радио: какие на нём каналы и какие узлы оно слышит',
    'search a node or a channel by name': 'поиск узла или канала по имени',
    'Channels': 'Каналы',
    'not read yet': 'ещё не читали',
    '3. Bitchat phone': '3. Телефон Bitchat',
    'Find the Bitchat phone': 'Найти телефон Bitchat',
    'Change': 'Сменить',
    'Unbind the current phone': 'Отвязать текущий телефон',
    'No phone is chosen: the bridge starts and waits for one.': 'Телефон не выбран: мост запустится и будет ждать телефон.',
    '4. Sync': '4. Синхронизация',
    '5. Ready to start': '5. Готовность к запуску',
    'Chat: {name}': 'Беседа: {name}',
    'node {node}': 'узел {node}',
    'Connected: ': 'Подключено: ',
    'Radio: ': 'Радио: ',
    'Chat': 'Беседа',
    'not chosen yet': 'ещё не выбрана',
    ('The bridge is running. Stop it with the "Stop '
        'bridge" button at the top of the window.'): ('Мост работает. Остановить его можно кнопкой '
        '«Остановить мост» вверху окна.'),
    ('The radio and the chat are chosen. No Bitchat phone is '
        'bound — the bridge starts and waits for one.'): ('Радио и беседа выбраны. Телефон Bitchat не привязан — '
        'мост запустится и будет ждать его.'),
    ('Ready: "Start bridge" at the top of the window '
        'asks for the phone and starts.'): ('Всё готово: «Запустить мост» вверху окна спросит '
        'подтверждение телефона и запустит.'),
    'Ready: press "Start bridge" at the top of the window.': 'Всё готово: нажмите «Запустить мост» вверху окна.',
    ('The buttons at the top become available '
        'once a radio is chosen.'): 'Кнопки вверху станут доступны, когда будет выбрано радио.',
    'The buttons at the top become available once a chat is chosen.': 'Кнопки вверху станут доступны, когда будет выбрана беседа.',
    'Wait for the search to finish, then start.': 'Дождитесь конца поиска — и запускайте.',
    ' — confirmed at start': ' — подтвердится при запуске',
    ' — choose it in the list': ' — выберите его в списке',
    'not chosen — the bridge will wait': 'не выбран — мост будет ждать',
    'not chosen': 'не выбрано',
    'The bridge is running.': 'Мост работает.',
    'Start by searching for the radio.': 'Начните с поиска радио.',
    ('The radio is there. Bind a phone — or start: '
        'the bridge waits for one.'): ('Радио есть. Можно привязать телефон — или '
        'запускать: мост подождёт телефон.'),
    'Ready: you can start.': 'Готово: можно запускать.',
    'The bridge is running, waiting for a phone ': 'Мост работает, ждёт телефон ',
    'The bridge is running, no Bitchat phone is chosen yet.': 'Мост работает, телефон Bitchat ещё не выбран.',
    'The bridge is running, phone @{peer}.': 'Мост работает, телефон @{peer}.',
    'search is unavailable': 'поиск недоступен',
    'Device search is unavailable.': 'Поиск устройств недоступен.',
    'searching over Wi-Fi: probing the network': 'ищу по Wi-Fi: опрашиваю сеть',
    'searching over Bluetooth…': 'ищу по Bluetooth…',
    'reading the COM port list…': 'читаю список COM-портов…',
    'searching…': 'ищу…',
    'Searching for a radio…': 'Ищу радио…',
    'nothing was found': 'ничего не нашлось',
    'unchecked': 'не проверено',
    'No radio was found. Try another way or type the address.': 'Радио не нашлось. Попробуйте другой способ или введите адрес.',
    'found: {count}': 'нашлось: {count}',
    'Devices found: {count}. Press the one you need.': ('Найдено устройств: {count}. Нажмите на нужное.'),
    'Find the radio first.': 'Сначала найдите радио.',
    'Type the address: an IP, a COM port or a BLE address.': 'Введите адрес: IP, COM-порт или BLE-адрес.',
    'The radio is chosen. Next the channel — and start.': 'Радио выбрано. Теперь канал — и запуск.',
    'Choose the radio first.': 'Сначала выберите радио.',
    'reading channels and nodes…': 'читаю каналы и узлы…',
    'Reading channels and nodes from the radio…': 'Читаю каналы и узлы с радио…',
    'node {target}': 'узел {target}',
    ('The Bluetooth address on iOS is random: the bridge compares the peer '
     'id and the key signature, not the address. No other phone can '
     'connect.'):
        "Адрес Bluetooth на iOS случайный: мост сверяет peer id и подпись "
        "ключа, а не адрес. Другие телефоны подключиться не смогут.",
    '{what}: {state}.': '{what}: {state}.',
    'channels: {channels}, nodes: {nodes}': 'каналов: {channels}, узлов: {nodes}',
    ('Channels: {channels}, nodes: {nodes}. Choose a '
        'channel or a node for a private chat.'): (('Каналов: {channels}, узлов: {nodes}. Выберите '
                                                       'канал или узел для личного чата.')),
    'channel': 'канал',
    '{label} (channel {index})': '{label} (канал {index})',
    'nothing found for "{text}"': 'ничего не найдено по «{text}»',
    'Nothing found: check the name.': 'Ничего не найдено: проверьте имя.',
    'All channels are chosen: private messages go too.': 'Выбраны все каналы: личные сообщения тоже идут.',
    'private chat': 'личный чат',
    'chat': 'беседа',
    'Chosen {place}. You can start.': 'Выбран {place}. Можно запускать.',
    'Phone search is unavailable.': 'Поиск телефонов недоступен.',
    'a search is running…': 'поиск уже идёт…',
    'A phone search is already running — wait for the answer.': 'Поиск телефонов уже идёт — дождитесь ответа.',
    ('searching… the phone must be nearby with Bitchat '
        'open; if there is no answer, I ask again'): ('ищу… телефон должен быть рядом, Bitchat открыт; '
        'если ответа нет, спрошу ещё раз'),
    'Searching for Bitchat phones…': 'Ищу телефоны Bitchat…',
    ('The phone did not answer. Open Bitchat and keep it '
        'nearby. The bridge can start without it.'): ('Телефон не ответил. Откройте Bitchat и держите его '
        'рядом. Мост можно запустить и без него.'),
    'found: 1': 'нашёлся: 1',
    'One phone found. Press "Confirm" or "Start bridge" right away.': ('Найден один телефон. Нажмите «Подтвердить» '
        'или сразу «Запустить мост».'),
    ('Phones found: {count}. Choose one and press '
        '"Confirm" or "Start bridge".'): (('Телефонов найдено: {count}. Выберите один — и нажмите '
                                              '«Подтвердить» или «Запустить мост».')),
    'Phone: ': 'Телефон: ',
    ' — press "Confirm" (or simply start the bridge)': ' — нажмите «Подтвердить» (или просто запустите мост)',
    'No phone is chosen. Press "Find the Bitchat phone".': 'Телефон не выбран. Нажмите «Найти телефон Bitchat».',
    'Find the phone first.': 'Сначала найдите телефон.',
    'This phone has no confirmed peer id.': 'У этого телефона нет подтверждённого peer id.',
    'Bind the phone "{phone}"?': 'Привязать телефон «{phone}»?',
    'Phone confirmation': 'Подтверждение телефона',
    ('\n\nThe Bluetooth address on iOS is random: the bridge compares the peer id and '
        'the key signature, not the address. No other phone can connect.'): ('\n\nАдрес Bluetooth на iOS случайный: мост сверяет peer id и подпись '
        'ключа, а не адрес. Другие телефоны подключиться не смогут.'),
    'The phone is not confirmed.': 'Телефон не подтверждён.',
    'Phone confirmed: {phone}. You can start the bridge.': ('Телефон подтверждён: {phone}. Можно запускать мост.'),
    ('This phone has no confirmed peer id: clear the '
        'choice or search the phone again.'): ('У этого телефона нет подтверждённого peer id: '
        'снимите выбор или найдите телефон заново.'),
    'Stopping the bridge…': 'Останавливаю мост…',
    'Wait for the search to finish.': 'Дождитесь, пока поиск закончится.',
    'Meshtastic was not found on this network.': 'Meshtastic в этой сети не найден.',
    'Meshtastic was not found over Bluetooth.': 'Meshtastic по Bluetooth не найден.',
    'unknown search method: {kind}': 'неизвестный способ поиска: {kind}',
    'The search failed: {text}': 'Поиск не удался: {text}',
    'Another search is running — wait for it to finish.': 'Идёт другой поиск — подождите его конца.',
    'The device did not answer: {text}': 'Устройство не ответило: {text}',
    'Phone search: {text}': 'Поиск телефонов: {text}',
    'A phone search is already running — wait for it to finish.': 'Поиск телефонов уже идёт — подождите его конца.',
    'the radio did not answer': 'радио не ответило',
    'Chat list: {text}': 'Список чатов: {text}',
    'Chat list: another search is running — wait for it to finish.': 'Список чатов: идёт другой поиск — подождите его конца.',
    'The bridge stopped on an error: {exc}': 'Мост остановлен из-за ошибки: {exc}',
    'Radio connected: {target}': 'Радио на связи: {target}',
    ('The radio did not answer: the bridge '
        'retries in the background.'): 'Радио не ответило: мост пробует снова в фоне.',
    'Full sync is off: the scheduled repeat stopped.': ('Полная синхронизация выключена: повтор по '
        'расписанию остановлен.'),
    'the bridge is not running yet': 'мост ещё не запущен',
    'The action was not done: {exc}': 'Действие не выполнено: {exc}',
    'The mode was not changed: {exc}': 'Режим не изменён: {exc}',
    'Full sync is off: new messages wait for a manual send again.': ('Полная синхронизация выключена: новые '
        'сообщения снова ждут ручной отправки.'),
    'The bridge is not running yet: {exc}': 'Мост ещё не запущен: {exc}',
    'Full sync is on: a new message goes to the other side at once.': ('Полная синхронизация включена: новое сообщение '
        'сразу уходит на другую сторону.'),
    ' Queued for LoRa: {count}.': ' В очередь LoRa поставлено: {count}.',
    ' Skipped by the mode: {count}.': ' Пропущено по режиму: {count}.',
    'To the LoRa queue': 'В очередь LoRa',
    'To the phone': 'На телефон',
    'The bridge is not running yet.': 'Мост ещё не запущен.',
    '{what}: error — {exc}': '{what}: ошибка — {exc}',
    'catch-up': 'досылка',
    '{what}: nothing to send.': '{what}: нечего отправлять.',
    'unknown direction': 'неизвестное направление',
    'a period under a minute would flood the air': 'период меньше минуты забьёт эфир',
    'repeat works only with two-way sync on': ('повтор работает только при включённой '
        'синхронизации в обе стороны'),
    'the schedule was not accepted: {exc}': 'расписание не принято: {exc}',
    ('The binding was reset: the bridge waits for the next '
        'Bitchat phone. It has to be confirmed again.'): ('Привязка сброшена: мост ждёт следующий телефон с '
        'Bitchat. Подтверждение потребуется заново.'),
    'Sync': 'Синхронизация',
    ('From the radio to LoRa only on command, because the air '
        'is narrow: every send waits its turn.'): ('С радио в LoRa — по команде, потому что эфир узкий: '
        'каждая отправка ждёт своей очереди.'),
    'What to forward from Bitchat': 'Что пересылать из Bitchat',
    'Catch up now': 'Досылать сейчас',
    'New messages go by themselves; the button sends what piled up': 'Новое уходит само; кнопка досылает то, что накопилось',
    'LoRa → phone': 'На LoRa → телефон',
    'Phone → LoRa': 'Телефон → LoRa',
    'Two-way sync': 'Синхронизация в обе стороны',
    'Off: every new message goes only by the button': 'Выключена: каждое новое сообщение уходит только по кнопке',
    'Every new message goes to the other side at once': 'Каждое новое — сразу на другую сторону',
    'Off': 'Выключена',
    'Scheduled repeat': 'Повтор по расписанию',
    'No repeats': 'Повторов нет',
    '{count} min': '{count} мин',
    'Turn the repeat on': 'Включить повтор',
    'No repeats.': 'Повторов нет.',
    'Radio, chat and phone': 'Радио, чат и телефон',
    'Who is connected to whom; the phone can be unbound here too': 'Кто с кем соединён; здесь же отвязать телефон',
    'Key': 'Ключ',
    'Unbind the phone…': 'Отвязать телефон…',
    ('After a phone change the bridge keeps running: it waits for a Bitchat phone nearby '
        'and binds again. The forwarding mode returns to "Only my phone".'): ('После смены телефона мост остаётся запущенным: он ждёт, пока рядом появится телефон с Bitchat, '
        'и привязывается заново. Режим пересылки возвращается к «Только мой телефон».'),
    ('New messages go by themselves; the button '
        'sends what piled up both ways'): 'Новое уходит само; кнопка досылает накопленное в обе стороны',
    'Off: everything new goes only by the button': 'Выключена: всё новое — только по кнопке',
    ('The radio, the chat and the phone are chosen in steps '
        '1–3, the phone can be unbound here'): ('Радио, чат и телефон выбираются на шагах 1–3, '
        'телефон можно отвязать здесь'),
    'last {count}': 'последние {count}',
    'Nobody yet': 'Пока никого',
    'bound': 'привязан',
    'Phone bound: ': 'Телефон привязан: ',
    'yes': 'да',
    'No phone is bound': 'Телефон не привязан',
    'Two-way sync: ': 'Синхронизация в обе стороны: ',
    'on': 'включена',
    'off': 'выключена',
    'On': 'Включена',
    'On: every new message goes at once': 'Включена: каждое новое сообщение уходит сразу',
    'Unable to turn full sync off.': 'Не удалось выключить полную синхронизацию.',
    'Two-way sync is off.': 'Синхронизация в обе стороны выключена.',
    'Unable to turn full sync on.': 'Не удалось включить полную синхронизацию.',
    'Two-way sync is on: everything new goes at once.': 'Синхронизация в обе стороны включена: всё новое уходит сразу.',
    'The repeat is on.': 'Повтор включён.',
    'Delivered to {where}{who}: {count} ({kind}).': ('Передано в {where}{who}: {count} ({kind}).'),
    ('LoRa receives messages from the bound phone '
        'and {count} ticked phones.'): (('В LoRa идут сообщения привязанного '
                                            'телефона и {count} отмеченных.')),
    'Private chat: {name}': 'Личный чат: {name}',
    'Chat: all channels and private messages': 'Беседа: все каналы и личные сообщения',
    'adio': 'адио',
    'The chat was not checked: {exc}': 'Беседа не проверена: {exc}',
    'Choose the radio first': 'Сначала выберите радио',
    'Press "Wi-Fi", "Bluetooth" or "USB" to find the radio.': 'Нажмите «Wi-Fi», «Bluetooth» или «USB», чтобы найти радио.',
    'Stopping…': 'Останавливается…',
    ('First go through the steps on the Meshtastic '
        'tab: radio, channel, phone.'): ('Сначала пройдите шаги на вкладке '
        '«Мешстастик»: радио, канал, телефон.'),
    'The bridge stopped on an error: {reason}': 'Мост остановлен с ошибкой: {reason}',
    'The bridge stopped: {reason}': 'Мост остановлен: {reason}',
    'alive · {clock}': "живой · {clock:%M:%S')}",
    ('The engine has been silent for more than '
        'five seconds — see the log.'): 'Движок молчит дольше пяти секунд — смотрите «Журнал».',
    'forwarded {where}{who}: {count}': 'передано {where}{who}: {count}',
    'Meshtastic: radio, channel, phone, start': 'Мешстастик: радио, канал, телефон, запуск',
    'Bitchat: the state of the bridge, the log': 'Битчат: состояние моста, журнал',
    'Meshtastic ↔ Bitchat bridge': 'Мост Meshtastic ↔ Bitchat',
    'Start bridge': 'Запустить мост',
    'Stop bridge': 'Остановить мост',
    ('The radio is not online yet: the check '
        'runs when the bridge starts.'): 'Радио ещё не на связи: проверка будет при запуске моста.',
    'Nothing forwarded yet': 'Пересылок ещё не было',
    'Address: {value}': 'Адрес: {value}',
    'Checking…': 'Проверяю…',
    'Unknown radio backend: {kind}': 'Неизвестный радиодвижок: {kind}',
    'A search is running…': 'Поиск идёт…',
    'Searching for phones…': 'Поиск телефонов…',
    'Reading the channels…': 'Читаю каналы…',
    'No radio was found.': 'Радио не найдено.',
    'No phones were found.': 'Телефонов не найдено.',
    'The search was cancelled.': 'Поиск отменён.',
    'Forwarding is on.': 'Пересылка включена.',
    'Forwarding is off.': 'Пересылка выключена.',
    'The repeat is on every {minutes} min.': 'Повтор включён на {minutes} мин.',
    'The repeat is off.': 'Повтор выключен.',
    'No': 'Нет',
    'The log is empty.': 'Журнал пуст.',
    'Connection': 'Насоединение',
    'Link': 'Связь',
    'Links': 'Связи',
    'Messages': 'Сообщения',
    'Buffer': 'Буфер',
    'Bridge': 'Мост',
    'Interface language:': 'Язык интерфейса:',
    'Choice [1]: ': 'Выбор [1]: ',
    'WARNING. The channel is considered private.\nThe bridge works as a transport: it passes data between Bluetooth and LoRa.\nFor truly private content, encrypt it first with a separate app (for example OpenKeychain/PGP) and send the ciphertext.\nQuestion: enable sync for the private channel automatically?': 'ВНИМАНИЕ. Канал считается приватным.\nМост работает как транспорт: он передаёт данные между Bluetooth и LoRa.\nДля действительно закрытого содержимого шифруйте его заранее отдельным\nприложением (например, OpenKeychain/PGP) и отправляйте уже шифротекст.\nВопрос: включить автоматическую синхронизацию для приватного канала?',
    'Interface language': 'Язык интерфейса',
    'One phone found. Press "Confirm" — or start the bridge, it asks the same question.': 'Один телефон нашёлся. Нажмите «Подтвердить» — или запустите мост, он спросит то же самое.',
    'Phones found: {count}. Choose one, then press "Confirm" or start the bridge.': 'Найдено телефонов: {count}. Выберите один, затем нажмите «Подтвердить» или запустите мост.',
    'The repeat skipped a tick: {text}': 'Повтор пропустил такт: {text}',
    'Choose the Bitchat phone first: press "Find the Bitchat phone".': 'Сначала выберите телефон Bitchat: нажмите «Найти телефон Bitchat».',
    'Radio and chat are ready. Now find the Bitchat phone.': 'Радио и беседа готовы. Теперь найдите телефон Bitchat.',
    'The phone is chosen. Press "Confirm" — then the bridge can start.': 'Телефон выбран. Нажмите «Подтвердить» — после этого мост сможет запуститься.',
    'The radio is chosen. Find the Bitchat phone: the bridge starts with a bound phone.': 'Радио выбрано. Найдите телефон Bitchat: мост запускается с привязанным телефоном.',
    'The phone is chosen. Press "Confirm" — after that the bridge can start.': 'Телефон выбран. Нажмите «Подтвердить» — после этого мост сможет запуститься.',
    'Every {count} min: last {last} LoRa → Bitchat': 'Каждые {count} мин: последние {last} LoRa → Bitchat',
    'Turn the repeat off': 'Выключить повтор',
    'Every {count} min: last {last} {way}': 'Каждые {count} мин: последние {last} {way}',
    'No phone is chosen: find the Bitchat phone — the bridge starts with it.': 'Телефон не выбран: найдите телефон Bitchat — мост запускается с ним.',
}

RU.update({'Connecting devices…': 'Подключение устройств…', 'Immediate phone → LoRa': 'Сразу с телефона → LoRa', 'Immediate forwarding is off. Scheduled forwarding stays active.': 'Мгновенная пересылка выключена. Пересылка по расписанию действует независимо.', 'Turn all repeats off': 'Выключить все расписания', 'Choose and confirm a phone, then start the bridge again.': 'Выберите и подтвердите телефон, затем снова запустите мост.'})

RU.update({'Bitchat advertisements were received, but no phone confirmed its identity.': 'Объявления Bitchat получены, но ни один телефон не подтвердил свою личность.'})

RU.update({'No signed announce within {seconds:g} s ({count} notifications).': 'Нет подписанного announce за {seconds:g} с (уведомлений: {count}).', 'No signed announce was received.': 'Подписанный announce не получен.', 'Bitchat was discovered, but identity verification failed: {reason}': 'Bitchat обнаружен, но личность не подтверждена: {reason}'})

# Simplified synchronization and explicit device choices.
RU.update({'Setup': 'Настройка', 'Activity': 'Состояние', 'To Bitchat': 'В Bitchat', 'To Meshtastic': 'В Meshtastic', 'Both directions': 'В обе стороны', 'Automatic': 'Автоматически', 'Manual': 'Вручную — задать частоту', 'One-time': 'Один раз — по кнопке', 'Bound phone': 'Привязанный телефон', 'Selected phones': 'Отмеченные телефоны', 'All phones': 'Все телефоны', 'Synchronization direction': 'Направление обмена', 'Synchronization mode': 'Режим обмена', 'Forward Bitchat messages from': 'Чьи сообщения Bitchat пересылать', 'Sync now': 'Передать новые сообщения', 'Transfer interval': 'Интервал передачи', ' sec': ' сек', 'Settings notice': 'Подсказка к выбору', 'Settings apply immediately.': 'Изменения применяются сразу.', 'Settings apply when the bridge starts.': 'Эти настройки применятся при запуске моста.', 'Direction, mode and message sources — all in one place.': 'Направление, режим и отправители — в одном месте.', 'New messages are forwarded automatically in the selected direction.': 'Новые сообщения передаются сразу по поступлении в выбранном направлении.', 'Set the interval. All new buffered messages are forwarded at this frequency.': 'Задайте интервал ниже. Все новые сообщения из буфера будут передаваться с этой частотой.', 'New buffered messages are forwarded only when you press Sync now.': 'Новые сообщения накапливаются в буфере и передаются только по кнопке ниже.', 'Choose another option in this group to replace the current one.': 'В этой группе нужен один выбор. Чтобы изменить его, отметьте другой вариант.', 'One option per group. The previous selection was replaced.': 'В группе можно выбрать один вариант. Прежняя галочка снята, новый выбор применён.', 'Only ticked phones are forwarded. Nothing is selected automatically.': 'Пересылаются сообщения только отмеченных телефонов. Автоматического выбора нет.', 'Tick at least one phone before starting.': 'Отметьте хотя бы один телефон-источник перед запуском.', 'Tick at least one phone. Forwarding is paused until a source is selected.': 'Отметьте телефон-источник. Пока список пуст, сообщения Bitchat не пересылаются.', 'All phones: any received Bitchat message may be forwarded to Meshtastic.': 'Выбраны все телефоны: любое полученное сообщение Bitchat может уйти в Meshtastic.', 'Devices found: {count}. Tick the radio you want.': 'Найдено устройств: {count}. Отметьте нужную ноду галочкой.', 'One phone found. Tick it to choose it.': 'Найден один телефон. Для выбора поставьте галочку.', 'Phones found: {count}. Tick the phone you want.': 'Найдено телефонов: {count}. Отметьте нужный галочкой.', 'Select phone numbers separated by commas: ': 'Номера нужных телефонов через запятую: ', 'Manual — set a transfer interval': 'Вручную — задать интервал передачи', 'One-time — send new buffered messages now': 'Один раз — передать новые сообщения сейчас', 'Transfer interval in seconds (10–86400): ': 'Интервал передачи в секундах (10–86400): ', 'Invalid interval. Settings were not changed.': 'Некорректный интервал. Настройки не изменены.', 'Synchronization settings applied.': 'Настройки обмена применены.', 'Submitted: Bitchat {phone}, Meshtastic {radio}.': 'Передано устройствам: Bitchat — {phone}, очередь Meshtastic — {radio}.', '  s — direction and synchronization mode': '  s — направление и режим обмена', '  l — devices, buffers and synchronization status': '  l — устройства, буфер и состояние обмена', '  n — send new buffered messages once': '  n — один раз передать новые сообщения из буфера', '[Bitchat] {sender}: new message ({chars} chars), buffered: {size}': '[Bitchat] {sender}: новое сообщение ({chars} симв.), в буфере: {size}', '{count} selected phones': 'отмеченные телефоны: {count}'})

RU['[Bridge] Console: s — direction and mode; n — send new messages once; b — source phones. /ch lists channels.'] = '[Мост] В консоли: s — направление и режим; n — один раз передать новые сообщения; b — телефоны-источники. /ch — список каналов.'

RU['Manual'] = 'Вручную'
RU['One-time'] = 'Один раз'

# Single-step identity decisions and two-way exchange.
RU.update({'Two-way synchronization sends messages between Bitchat and Meshtastic in both directions. Messages allowed by your source selection may reach participants on either side. Continue?': 'Двусторонний '
                                                                                                                                                                                         'обмен '
                                                                                                                                                                                         'пересылает '
                                                                                                                                                                                         'сообщения '
                                                                                                                                                                                         'между '
                                                                                                                                                                                         'Bitchat '
                                                                                                                                                                                         'и '
                                                                                                                                                                                         'Meshtastic '
                                                                                                                                                                                         'в '
                                                                                                                                                                                         'обоих '
                                                                                                                                                                                         'направлениях. '
                                                                                                                                                                                         'Сообщения '
                                                                                                                                                                                         'выбранных '
                                                                                                                                                                                         'авторов '
                                                                                                                                                                                         'могут '
                                                                                                                                                                                         'получить '
                                                                                                                                                                                         'участники '
                                                                                                                                                                                         'с '
                                                                                                                                                                                         'обеих '
                                                                                                                                                                                         'сторон. '
                                                                                                                                                                                         'Продолжить?',
 'Use this phone? [y/N]: ': 'Использовать этот телефон? [y/N]: ',
 'Continue? [y/N]: ': 'Продолжить? [y/N]: ',
 'Configuration': 'Настройки приложения',
 ' — identity confirmation required': ' — нужно подтвердить личность'})

# Connection recovery and reset.
RU.update({'Reset connections': 'Сбросить подключения', 'Clear saved devices, phone identities and connection settings.': 'Очистить сохранённые устройства, подтверждения телефонов и настройки подключений.', 'Stop the bridge and clear all saved devices, phone confirmations and synchronization settings? Pending messages in memory will be lost. Windows Bluetooth pairing is kept.': 'Остановить мост и очистить сохранённые устройства, подтверждения телефонов и настройки синхронизации? Неотправленные сообщения в памяти будут потеряны. Сопряжения Bluetooth в Windows сохранятся.', 'Connections reset. Find and select your devices again.': 'Подключения сброшены. Найдите и выберите устройства заново.', 'Both devices are connected.': 'Оба устройства подключены.', 'Waiting for the selected devices. See the log for connection errors.': 'Ожидание выбранных устройств. Причины ошибок подключения указаны в журнале.', 'Phone connection failed: {reason}': 'Не удалось подключиться к телефону: {reason}'})

RU.update({'Phone search timed out.': 'Время поиска телефона истекло.'})

# Desktop conversations and relay profiles.
RU.update({'4. Bridge settings': '4. Настройка моста',
 'A message must contain 1–255 UTF-8 bytes.': 'Сообщение должно содержать от 1 до 255 байт UTF-8.',
 'Authors': 'Авторы',
 'Bitchat client error; retrying.': 'Ошибка клиента Bitchat; повторное подключение.',
 'Bitchat connected': 'Bitchat подключён',
 'Bitchat participant': 'Собеседник Bitchat',
 'Change nickname': 'Сменить имя',
 'Choose a channel for the public route. Private nodes belong to the private route.': 'Для общего '
                                                                                      'маршрута '
                                                                                      'выберите '
                                                                                      'канал. '
                                                                                      'Личный узел '
                                                                                      'выбирается '
                                                                                      'в частной '
                                                                                      'беседе.',
 'Choose a known Bitchat peer.': 'Выберите известного собеседника Bitchat.',
 'Choose node': 'Выберите узел',
 'Choose one Bitchat participant and one private Meshtastic node.': 'Выберите одного собеседника '
                                                                    'Bitchat и один узел '
                                                                    'Meshtastic.',
 'Choose participant': 'Выберите собеседника',
 'Delivered': 'Доставлено',
 'Direction': 'Направление',
 'Failed': 'Не отправлено',
 'Meshtastic node': 'Узел Meshtastic',
 'Message': 'Сообщение',
 'Mode': 'Режим',
 'New nickname. Applying it performs Wipe and creates a new identity.': 'Новое имя. Применение '
                                                                        'выполнит Wipe и создаст '
                                                                        'новый идентификатор.',
 'Pending': 'В очереди',
 'Private conversation': 'Частная беседа',
 'Private conversations': 'Личные беседы',
 'Private message exceeds 255 UTF-8 bytes; it remains buffered.': 'Личное сообщение длиннее 255 '
                                                                  'байт UTF-8. Оно осталось в '
                                                                  'буфере.',
 'Private routing requires firmware 2.5+ and the selected node public key.': 'Для частного '
                                                                             'маршрута нужны '
                                                                             'прошивка 2.5+ и '
                                                                             'открытый ключ '
                                                                             'выбранного узла.',
 'Public chat': 'Общий чат',
 'Read': 'Прочитано',
 'Relay this conversation to LoRa': 'Транслировать эту беседу в LoRa',
 'Searching for Bitchat peers…': 'Bitchat ···',
 'Send': 'Отправить',
 'Sent': 'Отправлено',
 'Starting Bitchat…': 'Bitchat ···',
 'Status': 'Состояние',
 'Stop the client and bridge, clear chats, saved names and bindings, and create a new identity?': 'Остановить '
                                                                                                  'клиент '
                                                                                                  'и '
                                                                                                  'мост, '
                                                                                                  'очистить '
                                                                                                  'переписку, '
                                                                                                  'сохранённые '
                                                                                                  'имена '
                                                                                                  'и '
                                                                                                  'привязки '
                                                                                                  'и '
                                                                                                  'создать '
                                                                                                  'новый '
                                                                                                  'идентификатор?',
 'The message queue is full.': 'Очередь сообщений заполнена.',
 'Wipe': 'Сбросить всё'})

# Independent administrator chat and bridge status.
RU.update({'Bluetooth: {state}': 'Bluetooth: {state}',
 'Connected phones: {count}': 'Подключённых телефонов: {count}',
 'Incoming Bluetooth: {state}': 'Входящие подключения Bluetooth: {state}',
 'Known participants: {count}': 'Известных собеседников: {count}',
 'Last activity: {time}': 'Последняя активность: {time}',
 'Last error: {error}': 'Последняя ошибка: {error}',
 'No activity yet': 'Ещё не было',
 'Pending messages: {count}': 'Сообщений в очереди: {count}',
 'Radio: {state}': 'Радио: {state}',
 'Secure sessions: {count}': 'Защищённых сеансов: {count}',
 'Submitted to transport: {count}': 'Передано в транспорт: {count}',
 'To Bitchat: {count}': 'В Bitchat: {count}',
 'To LoRa: {count}': 'В LoRa: {count}',
 'disabled': 'выключены',
 'enabled': 'включены'})

# Automatic Bitchat startup and explicit radio routes.
RU.update({'Automatic Bitchat discovery': 'Автоматический поиск Bitchat',
 'Bitchat discovery starts automatically. Select a phone to restrict the relay source.': 'Поиск '
                                                                                         'Bitchat '
                                                                                         'включается '
                                                                                         'автоматически. '
                                                                                         'Выбор '
                                                                                         'телефона '
                                                                                         'ограничивает '
                                                                                         'источник '
                                                                                         'пересылки.',
 'Choose a radio and route on the Bridge tab.': 'Выберите радио и маршрут на вкладке «Мост».',
 'Radio link to {name}': 'Радиосвязь с {name}'})

# Shared desktop roster and concise status vocabulary.
RU.update({'Ready': 'Готов', 'Not ready': 'Не готов', 'Running': 'Работает', 'Stopped': 'Остановлен', 'Connecting…': 'Подключение…', 'Stopping…': 'Остановка…', 'Searching…': 'Поиск…', 'Online': 'На связи', 'No link': 'Нет связи', 'Detected': 'Обнаружен', 'No radio selected': 'Не выбрано', 'No conversation selected': 'Не выбрана', 'No phone selected': 'Не выбран', 'Not confirmed': 'Не подтверждён', 'No response': 'Нет ответа', 'Name, ID or MAC': 'Имя, ID или MAC', 'Bitchat participants': 'Участники Bitchat', 'Name: {value}': 'Имя: {value}', 'Status: {value}': 'Состояние: {value}', 'Endpoint: {value}': 'Адрес: {value}', 'Identity: {value}': 'Личность: {value}', 'Verified': 'Подтверждена', 'Fingerprint: {value}': 'Отпечаток: {value}'})

# Compact chat controls.
RU.update({'Journal': 'Журнал', 'Export TXT': 'Экспорт TXT', 'Unable to export diagnostics.': 'Не удалось сохранить журнал.'})
RU.update({'Blocklist': 'Чёрный список', 'Checked participants are excluded from the bridge. Administrator chats remain available.': 'Отмеченные участники исключены из пересылки мостом. Общение с администратором доступно.'})
RU.update({'1. Radio': '1. Радио', 'Version: {version}': 'Версия: {version}'})

from i18n_client import extra as _client_extra
RU.update(_client_extra('ru'))

RU.update({'2. Meshtastic recipient': '2. Получатель Meshtastic', 'Read nodes': 'Прочитать узлы', 'Name or ID': 'Имя или ID'})

RU.update({'Select recipient': 'Выберите получателя'})
from radio_chat_text import extra as _radio_extra
RU.update(_radio_extra('ru'))

RU.update({'No saved contacts': 'Нет сохранённых контактов', 'Choose BT, COM or Wi-Fi to find a radio': 'Нажмите BT, COM или Wi-Fi, чтобы найти радиоустройство', 'Add a Briar contact in Settings': 'Добавьте контакт Briar в настройках', 'Waiting for nearby participants': 'Ожидание участников поблизости', 'Private notes about this contact (up to 4096 UTF-8 bytes)': 'Личные заметки об этом контакте (до 4096 байт UTF-8)', 'Selected contacts are excluded from bridge forwarding. Administrator chats remain available.': 'Для выбранных контактов заблокирована только пересылка моста. Чаты администратора остаются доступны.'})

RU.update({
    'Text {used}/{limit} UTF-8 bytes · tag and nickname {prefix} bytes': 'Текст {used}/{limit} байт UTF-8 · тег и никнейм {prefix} байт',
    'Shorten text by {excess} B': 'Сократите текст на {excess} байт',
})
