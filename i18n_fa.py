"""Persian UI text.  Keys are the English lines used in the code."""

FA = {
    'Automatically check for application updates': 'بررسی خودکار به\u200cروزرسانی برنامه',
    'All events': 'همه رویدادها',
    'System events': 'رویدادهای سیستم',
    'Bridge activity': 'فعالیت پل',
    'Errors and warnings': 'خطاها و هشدارها',
    'Updates': 'به\u200cروزرسانی\u200cها',
    'Export JSON': 'خروجی JSON',
    'JSON exported': 'خروجی JSON ذخیره شد',
    'Unable to export diagnostics.': 'صدور اطلاعات عیب\u200cیابی ممکن نبود.',
    'Notifications': 'اعلان\u200cها',
    'Desktop': 'تنظیمات دسکتاپ',
    'Save desktop preferences': 'ذخیره تنظیمات دسکتاپ',
    'Meshtastic connection lost': 'اتصال Meshtastic قطع شد',
    'Meshtastic connection restored': 'اتصال Meshtastic برقرار شد',
    'Message transfer failed': 'انتقال پیام ناموفق بود',
    'Mobile connection problem': 'مشکل اتصال به تلفن',
    'Bridge operation failed': 'عملیات پل ناموفق بود',
    'Application updates': 'به\u200cروزرسانی برنامه',
    'Installed version': 'نسخه نصب\u200cشده',
    'Available version': 'نسخه موجود',
    'Check for updates': 'بررسی به\u200cروزرسانی',
    'Checking for updates': 'در حال بررسی به\u200cروزرسانی',
    'Updates have not been checked': 'به\u200cروزرسانی هنوز بررسی نشده',
    'Unable to check GitHub Releases': 'بررسی GitHub Releases ممکن نبود',
    'No compatible update available': 'به\u200cروزرسانی سازگاری در دسترس نیست',
    'Update available': 'به\u200cروزرسانی موجود است',
    'Last checked': 'آخرین بررسی',
    'Open manual update': 'باز کردن به\u200cروزرسانی دستی',
    'Open GitHub for a manual update? Verify the SHA-256 before launching the new file.': 'GitHub برای به\u200cروزرسانی دستی باز شود؟ پیش از اجرای فایل جدید SHA-256 را بررسی کنید.',
    'Verify downloaded file': 'بررسی فایل دانلودشده',
    'Verifying SHA-256': 'در حال بررسی SHA-256',
    'SHA-256 matches': 'SHA-256 مطابقت دارد',
    'Unable to verify SHA-256': 'تأیید SHA-256 ممکن نبود',
    'Appearance': 'ظاهر',
    'Theme': 'پوسته',
    'Dark': 'تیره',
    'Light': 'روشن',
    'Unable to save theme': 'ذخیره پوسته انجام نشد',
    'Select a contact to view details': 'برای دیدن جزئیات، یک مخاطب را انتخاب کنید',
    'Unable to read {path}: {exc}': 'خواندن {path} ممکن نشد: {exc}',
    'Unable to save {path}: {exc}': 'ذخیره {path} ممکن نشد: {exc}',
    ('Searching for Meshtastic with an open port '
        '{port} on these networks...'): 'جست\u200cوجوی Meshtastic با پورت باز {port} در این شبکه\u200cها...',
    '  answered on the port: {count}': '  پاسخ روی پورت: {count}',
    '  re-checking with more patience...': '  بررسی دوباره با صبر بیشتر...',
    '  ok: {name} — {host}:{port}': '  آماده: {name} — {host}:{port}',
    'Unable to determine the connected networks.': 'تعیین شبکه\u200cهای متصل ممکن نشد.',
    'Check that the computer is connected to Wi-Fi or Ethernet.': 'بررسی کنید که رایانه به Wi-Fi یا Ethernet وصل باشد.',
    'Connected networks ({count}):': 'شبکه\u200cهای متصل ({count}):',
    'Meshtastic with port {port} was not found.': 'Meshtastic با پورت {port} پیدا نشد.',
    'Scanning Bluetooth for {seconds:.0f} s...': 'جست\u200cوجوی بلوتوث به مدت {seconds:.0f} ثانیه...',
    'Bluetooth is unavailable: {exc}': 'بلوتوث در دسترس نیست: {exc}',
    'Bluetooth is busy': 'بلوتوث مشغول عملیات دیگری است',
    ('Meshtastic was not found over Bluetooth (on an '
        'ESP32 BLE is off while Wi-Fi is on).'): ('Meshtastic روی بلوتوث پیدا نشد (روی ESP32 وقتی '
        'Wi-Fi روشن است BLE خاموش می\u200cشود).'),
    '{count} address(es) dropped without an answer from Bitchat': '{count} نشانی بدون پاسخ Bitchat کنار گذاشته شد',
    '  dropped devices without a verified signature: {count}': '  دستگاه\u200cهای بدون امضای تأییدشده کنار گذاشته شد: {count}',
    ('Searching for Bitchat phones over '
        'Bluetooth ({seconds:.0f} s)...'): 'جست\u200cوجوی گوشی\u200cهای Bitchat روی بلوتوث ({seconds:.0f} ثانیه)...',
    'No Bitchat phones were found nearby.': 'هیچ گوشی Bitchat در نزدیکی پیدا نشد.',
    '  found {count} address(es), checking Bitchat on each...': '  {count} نشانی پیدا شد، Bitchat روی هر یک بررسی می\u200cشود...',
    ('Bitchat phones did not answer (the app '
        'must be open on the screen).'): 'گوشی\u200cهای Bitchat پاسخ ندادند (برنامه باید روی صفحه باز باشد).',
    '  Key (fingerprint) : ': '  کلید (اثر انگشت) : ',
    '  BLE address      : ': '  نشانی BLE       : ',
    '  BLE name         : ': '  نام BLE         : ',
    '  Services         : ': '  سرویس\u200cها         : ',
    '(none advertised)': '(بدون آگهی)',
    '(none)': '(هیچ)',
    '\nOne phone will be bound. Check the details:': '\nیک گوشی متصل خواهد شد. اطلاعات را بررسی کنید:',
    ('\nThe Bluetooth address on iOS is random and may change: the bridge compares the Bitchat peer ID and the key '
        'signature, not the address. No other phone can connect. Changing the device needs a reset command.'): ('\nنشانی بلوتوث در iOS تصادفی است و می\u200cتواند تغییر کند: پل شناسه همتا (peer ID) و امضای کلید را می\u200cسنجد، '
        'نه نشانی را. هیچ گوشی دیگری نمی\u200cتواند وصل شود. تغییر دستگاه به فرمان بازنشانی نیاز دارد.'),
    'Type yes to bind this device: ': 'برای اتصال این دستگاه yes را تایپ کنید: ',
    'Confirm once more (yes): ': 'یک بار دیگر تأیید کنید (yes): ',
    'No Bitchat phones were found.': 'هیچ گوشی Bitchat پیدا نشد.',
    '\nBitchat devices found:': '\nدستگاه\u200cهای Bitchat یافت\u200cشده:',
    '  0) do not choose': '  0) انتخاب نکن',
    'Device number: ': 'شماره دستگاه: ',
    'No such number.': 'چنین شماره\u200cای وجود ندارد.',
    'pyserial is unavailable: {exc}': 'pyserial در دسترس نیست: {exc}',
    'No COM ports were found.': 'هیچ پورت COM پیدا نشد.',
    'No Meshtastic device on the COM ports.':
        'دستگاه Meshtastic روی پورت‌های COM پیدا نشد.',
    '  skipped {port} — {what}': '  رد شد {port} — {what}',
    'networks searched: {list}': 'شبکه‌های بررسی‌شده: {list}',
    'no network: connect the computer to Wi-Fi or Ethernet':
        'شبکه‌ای نیست: رایانه را به Wi-Fi یا اترنت وصل کنید',
    'Bluetooth scan, 8 seconds': 'جست‌وجوی بلوتوث، ۸ ثانیه',
    '{what}; the radio name "{name}" counts too':
        '{what}؛ نام رادیو «{name}» هم معتبر است',
    'no COM port is connected': 'هیچ پورت COM وصل نیست',
    'COM ports seen: {list}': 'پورت‌های COM: {list}',
    'channel {index} ({label})': 'کانال {index} ({label})',
    'private chat with {node}': 'چت خصوصی با {node}',
    'all channels and private messages': 'همه کانال\u200cها و پیام\u200cهای خصوصی',
    'Meshtastic not found': 'Meshtastic پیدا نشد',
    'Meshtastic is unavailable: {exc}': 'Meshtastic در دسترس نیست: {exc}',
    '[LoRa] connected: {target} — node {node}': '[LoRa] متصل شد: {target} — گره {node}',
    'LoRa radio is offline, retrying in the background...': 'رادیو LoRa آفلاین است، تلاش دوباره در پس\u200cزمینه...',
    'Lost the link to Meshtastic, reconnecting...': 'ارتباط با Meshtastic قطع شد، اتصال دوباره...',
    '[LoRa] link lost, reconnecting...': '[LoRa] ارتباط قطع شد، اتصال دوباره...',
    'channel {index}': 'کانال {index}',
    'no name': 'بدون نام',
    '[Bridge] radio unavailable, no channel list received.': '[Bridge] رادیو در دسترس نیست، فهرست کانال\u200cها دریافت نشد.',
    '[Bridge] there are no enabled channels.': '[Bridge] هیچ کانال فعالی وجود ندارد.',
    ('[Bridge] Meshtastic channels: {summary}. Default: {default}. Type "#N '
        'text" for channel N or "/dm node text" for a private message.'): ('[Bridge] کانال\u200cهای Meshtastic: {summary}. پیش\u200cفرض: {default}. برای '
        'کانال N بنویسید "#N متن" یا برای پیام خصوصی "/dm گره متن".'),
    'private': 'خصوصی',
    '[LoRa] {sender}: message ({chars} chars)': '[LoRa] {sender}: پیام ({chars} نویسه)',
    'from LoRa': 'از LoRa',
    'private {dest}': 'خصوصی {dest}',
    '[Bridge] node "{node}" not found, the message was not sent': '[Bridge] گره "{node}" پیدا نشد، پیام ارسال نشد',
    'A message to the node "{node}" did not go out': 'پیام برای گره "{node}" ارسال نشد',
    'stale': 'کهنه',
    'to LoRa': 'به LoRa',
    '[LoRa] sent from the queue: {count} ({left} left)': '[LoRa] از صف ارسال شد: {count} ({left} باقی مانده)',
    'another phone (@{peer}) is not allowed': 'گوشی دیگر (@{peer}) مجاز نیست',
    ('other peer, buffered ({size}), will not go '
        'to LoRa in the current mode'): 'همتای دیگر، در بافر ({size})، در حالت فعلی به LoRa نمی\u200cرود',
    'waiting for manual sync': 'در انتظار همگام\u200cسازی دستی',
    '[Bitchat] {sender}: message ({chars} chars) queued for LoRa': '[Bitchat] {sender}: پیام ({chars} نویسه) در صف LoRa قرار گرفت',
    '[Bitchat] {sender}: message ({chars} chars) ({note})': '[Bitchat] {sender}: پیام ({chars} نویسه) ({note})',
    'message': 'پیام',
    '[Bit: {text}] {body}': '[Bit: {text}] {body}',
    'the phone has no Bitchat characteristic': 'گوشی مشخصه Bitchat را ندارد',
    'the device does not provide the Bitchat service': 'دستگاه سرویس Bitchat را ارائه نمی\u200cدهد',
    'the phone did not send an announce': 'گوشی announce نفرستاد',
    'the announce did not confirm the signature': 'announce امضا را تأیید نکرد',
    'a phone is already connected to the bridge': 'گوشی دیگری پیش\u200cتر به پل متصل شده است',
    'BLE connection to {address} failed: {exc}': 'اتصال BLE به {address} ناموفق بود: {exc}',
    '[Bitchat] phone disconnected': '[Bitchat] گوشی قطع شد',
    '[Bitchat] phone connected': '[Bitchat] گوشی متصل شد',
    '[Bitchat] catching up on what was missed: {count}': '[Bitchat] جبران مطالب ازدست\u200cرفته: {count}',
    '[Bitchat] no phone is connected — sync is not possible': '[Bitchat] هیچ گوشی متصل نیست — همگام\u200cسازی ممکن نیست',
    'there is nobody to send the Bitchat reply to ({chars} chars)': 'کسی برای ارسال پاسخ Bitchat نیست ({chars} نویسه)',
    '  0) back': '  0) بازگشت',
    ('Node database is empty — the radio has not '
        'collected any nodes yet.'): 'پایگاه گره\u200cها خالی است — رادیو هنوز هیچ گره\u200cای جمع نکرده است.',
    '\nMeshtastic nodes — page {page}/{pages}, total {total}:': '\nگره\u200cهای Meshtastic — صفحه {page}/{pages}، مجموع {total}:',
    '  n) next page   p) previous   number — choose   0) back': '  n) صفحه بعد   p) قبلی   شماره — انتخاب   0) بازگشت',
    'Node number (or short name / !id): ': 'شماره گره (یا نام کوتاه / !id): ',
    'next': 'بعدی',
    'previous': 'قبلی',
    'No such node, try again.': 'چنین گره\u200cای نیست، دوباره تلاش کنید.',
    '\nChoose a chat:': '\nیک گفت\u200cوگو انتخاب کنید:',
    '  {number}) Private chat with a node…': '  {number}) چت خصوصی با یک گره…',
    'No such item.': 'چنین موردی وجود ندارد.',
    'Choice: ': 'انتخاب: ',
    '  1) Change the search port': '  1) تغییر پورت جست\u200cوجو',
    '  2) Back to the main menu': '  2) بازگشت به منوی اصلی',
    'Choice [2]: ': 'انتخاب [2]: ',
    'Search port [{current}]: ': 'پورت جست\u200cوجو [{current}]: ',
    'The port must be a number from 1 to 65535.': 'پورت باید عددی از ۱ تا ۶۵۵۳۵ باشد.',
    'Type 1 or 2.': '۱ یا ۲ را تایپ کنید.',
    '  Meshtastic ↔ Bitchat — radio choice': '  Meshtastic ↔ Bitchat — انتخاب رادیو',
    '  1) Wi-Fi  — find Meshtastic on the local network': '  1) Wi-Fi  — یافتن Meshtastic در شبکه محلی',
    '  2) Bluetooth — find Meshtastic over BLE': '  2) بلوتوث — یافتن Meshtastic روی BLE',
    '  3) USB    — list the COM ports': '  3) USB    — فهرست پورت\u200cهای COM',
    '  4) Enter an address manually (IP / COM / BLE)': '  4) وارد کردن نشانی به\u200cصورت دستی (IP / COM / BLE)',
    '  0) Exit': '  0) خروج',
    'Type an IP / COM port / BLE address: ': 'نشانی IP / پورت COM / BLE را تایپ کنید: ',
    'Type a number from the menu.': 'عددی از منو را وارد کنید.',
    'all': 'همه',
    'Everything: channels and private messages — allowed.': 'همه: کانال\u200cها و پیام\u200cهای خصوصی — مجاز.',
    'A private chat is chosen from the list of nodes of this radio.': 'چت خصوصی از فهرست گره\u200cهای همین رادیو انتخاب می\u200cشود.',
    ('Channel {index}: the radio is not online yet, '
        'the check will run at start.'): ('کانال {index}: رادیو هنوز آنلاین نیست، بررسی '
        'در زمان شروع انجام می\u200cشود.'),
    'Channel {index} ({label}): present on the radio.': 'کانال {index} ({label}): روی رادیو موجود است.',
    ('There is no channel {index} on this radio — '
        'choose another one or "all".'): ('کانال {index} روی این رادیو نیست — کانال '
        'دیگری یا «همه» را انتخاب کنید.'),
    'Channel {index} was not checked: {exc}': 'کانال {index} بررسی نشد: {exc}',
    'Everything: channels and private messages': 'همه: کانال\u200cها و پیام\u200cهای خصوصی',
    'periodic sync is off': 'همگام\u200cسازی دوره\u200cای خاموش است',
    '{name}: last {count} every {interval}': '{name}: آخرین {count} هر {interval}',
    '{count} d.': '{count} روز',
    '{count} h.': '{count} ساعت',
    '{count} min.': '{count} دقیقه',
    '{count} s': '{count} ثانیه',
    'cancel': 'لغو',
    'back': 'بازگشت',
    ('SECOND CONFIRMATION.\nEven without reading the text, the participants, the time and the volume of traffic are visible.\nWith '
        'automatic sync this happens without your involvement.\nQuestion: do you confirm the mode for the private channel?'): ('تأیید دوم.\nحتی بدون خواندن متن، شرکت\u200cکنندگان، زمان و حجم ترافیک دیده می\u200cشوند.\nبا همگام\u200cسازی '
        'خودکار این کار بدون دخالت شما رخ می\u200cدهد.\nپرسش: حالت کانال خصوصی را تأیید می\u200cکنید؟'),
    'Type yes to confirm: ': 'برای تأیید yes را تایپ کنید: ',
    'Type yes once more: ': 'یک بار دیگر yes را تایپ کنید: ',
    '{purpose}: cancelled at the first confirmation.': '{purpose}: در تأیید نخست لغو شد.',
    '{purpose}: cancelled at the second confirmation.': '{purpose}: در تأیید دوم لغو شد.',
    'private channel confirmed for this session': 'کانال خصوصی برای این نشست تأیید شد',
    ('WARNING: the mode "everything that reaches the phone".\nThe bridge will forward to LoRa messages from any authors that reach the phone. Fragments in the chain are not signed, '
        "so the author can be forged in this mode, and part of a group's messages will not reach the bridge.\nAuthor names come from their announce or stay as @xxxx."): ('هشدار: حالت «هرچه به گوشی می\u200cرسد».\nپل پیام\u200cهای هر نویسنده\u200cای را که به گوشی برسد به LoRa می\u200cفرستد. در زنجیره قطعه\u200cها امضا نیست، پس در این حالت '
        'نویسنده را می\u200cتوان جعل کرد و بخشی از پیام\u200cهای گروه به پل نمی\u200cرسد.\nنام نویسندگان از announce آن\u200cها می\u200cآید یا به شکل @xxxx می\u200cماند.'),
    ('WARNING: forwarding from the chosen Bitchat phones.\nThe bridge will forward to LoRa messages not only from the bound phone but also from the '
        'peers you tick. Their signature is checked against the key from the announce, but you only see what the phone has relayed.'): ('هشدار: ارسال از گوشی\u200cهای انتخاب\u200cشده Bitchat.\nپل نه\u200cتنها پیام\u200cهای گوشی متصل، بلکه پیام\u200cهای همتاهایی را که علامت می\u200cزنید به '
        'LoRa می\u200cفرستد. امضای آن\u200cها با کلید announce بررسی می\u200cشود، اما شما فقط چیزی را می\u200cبینید که گوشی بازفرستاده است.'),
    ('The mode "those I replied to".\nLoRa receives messages from the bound phone and from the people you wrote to yourself in the public chat after their message. Until you answer someone, their messages do not go to LoRa. The list builds '
        'itself and lives until the bridge stops; the text of the messages is not read for this.\nThe public chat is not addressed to you personally, so "reply" means only this for the bridge: your message went to #mesh after theirs.'): ('حالت «کسانی که به آن\u200cها پاسخ دادم».\nLoRa پیام\u200cهای گوشی متصل و کسانی را می\u200cگیرد که خودتان در چت عمومی پس از پیام آن\u200cها نوشته\u200cاید. تا وقتی به کسی پاسخ نداده\u200cاید، پیام\u200cهایش به LoRa نمی\u200cرود. فهرست خودش '
        'ساخته می\u200cشود و تا پایان کار پل می\u200cماند؛ متن پیام\u200cها برای این کار خوانده نمی\u200cشود.\nچت عمومی خطاب به شما نیست، پس «پاسخ» برای پل تنها این معنا را دارد: پیام شما پس از پیام او به #mesh رفت.'),
    '(hint: the list grows as announces arrive from Bitchat peers)': ('(راهنما: فهرست با رسیدن announce از '
        'همتاهای Bitchat به\u200cروز می\u200cشود)'),
    'only the bound phone': 'فقط گوشی متصل',
    'any phone whose messages reached the bridge': 'هر گوشی که پیام\u200cهایش به پل برسد',
    'bound + {count} chosen phones': 'متصل + {count} گوشی انتخاب\u200cشده',
    'bound + {count} phones you replied to': 'متصل + {count} گوشی که پاسخ داده\u200cاید',
    ' [bound]': ' [متصل]',
    ' [chosen]': ' [انتخاب\u200cشده]',
    ('The phone is already connected — scanning skipped so as not to '
        'disturb the link. The list fills up with announce packets.'): ('گوشی از پیش متصل است — پیمایش برای مزاحمت نداشتن ارتباط انجام '
        'نشد. فهرست با بسته\u200cهای announce پر می\u200cشود.'),
    ('Bitchat phones found: {count}, with a '
        'verified announce: {verified}'): ('گوشی\u200cهای Bitchat یافت\u200cشده: {count}، با '
        'announce تأییدشده: {verified}'),
    'Known Bitchat peers (signature verified):': 'همتاهای شناخته\u200cشده Bitchat (امضا تأیید شده):',
    '  s) find phones over Bluetooth': '  s) یافتن گوشی\u200cها روی بلوتوث',
    ('Choose {count} source phone(s) (the bound '
        'one is always included).'): '{count} گوشی منبع را انتخاب کنید (گوشی متصل همیشه هست).',
    'Numbers separated by commas (125 = 1,2,5): ': 'شماره\u200cها با کاما (125 = 1,2,5): ',
    'search': 'جست\u200cوجو',
    'scan': 'پیمایش',
    'Did not understand "{token}" — type numbers.': '"{token}" فهمیده نشد — شماره وارد کنید.',
    'No number {index}.': 'شماره {index} وجود ندارد.',
    'Nothing chosen.': 'هیچ\u200cچیز انتخاب نشد.',
    'Peers chosen: {count}': 'همتاهای انتخاب\u200cشده: {count}',
    'Bitchat → LoRa now: {mode}': 'Bitchat → LoRa اکنون: {mode}',
    'Where to take messages for LoRa:': 'پیام\u200cها برای LoRa از کجا گرفته شوند:',
    '  1) one phone — only the bound one': '  1) یک گوشی — فقط متصل',
    '  2) two phones — the bound one + one more': '  2) دو گوشی — متصل + یکی دیگر',
    '  3) many phones — the bound one + a list': '  3) چند گوشی — متصل + یک فهرست',
    '  4) any phone — everything that reaches the bridge': '  4) هر گوشی — هرچه به پل برسد',
    '  5) those I replied to — others only after your answer': '  5) کسانی که پاسخ دادم — دیگران فقط پس از پاسخ شما',
    'Item: ': 'مورد: ',
    'LoRa will receive only messages from the bound phone.': 'فقط پیام\u200cهای گوشی متصل به LoRa می\u200cرود.',
    ('{count} phone(s) ticked: LoRa will receive messages from '
        'all of them and from the bound phone.'): ('{count} گوشی علامت خورد: پیام\u200cهای همه آن\u200cها '
        'و گوشی متصل به LoRa می\u200cرود.'),
    'Confirm this choice.': 'این انتخاب را تأیید کنید.',
    'The mode was not changed.': 'حالت تغییر نکرد.',
    ('[Bitchat] LoRa receives messages from {count} '
        'chosen peer(s) + the bound phone'): ('[Bitchat] LoRa پیام\u200cهای {count} همتای '
        'انتخاب\u200cشده + گوشی متصل را می\u200cگیرد'),
    'Currently in the list: {count}': 'اکنون در فهرست: {count}',
    ('[Bitchat] LoRa receives messages from the bound phone and '
        'from those you replied to in the public chat'): ('[Bitchat] LoRa پیام\u200cهای گوشی متصل و کسانی که در '
        'چت عمومی پاسخ داده\u200cاید را می\u200cگیرد'),
    '[Bitchat] LoRa receives messages from any author': '[Bitchat] LoRa پیام\u200cهای هر نویسنده\u200cای را می\u200cگیرد',
    'Sync:': 'همگام\u200cسازی:',
    '  1) Meshtastic → Bitchat (to the phone)': '  1) Meshtastic → Bitchat (به گوشی)',
    '  2) Bitchat → Meshtastic (to LoRa)': '  2) Bitchat → Meshtastic (به LoRa)',
    '  3) Full sync in both directions (at once)': '  3) همگام\u200cسازی کامل دوطرفه (یک\u200cجا)',
    '  0) cancel': '  0) لغو',
    'Direction: ': 'جهت: ',
    'Full sync: every new message goes to the other side at once.': 'همگام\u200cسازی کامل: هر پیام تازه بی\u200cدرنگ به سوی دیگر می\u200cرود.',
    '  1) enable': '  1) فعال',
    '  2) disable': '  2) غیرفعال',
    'Mode: ': 'حالت: ',
    'full sync': 'همگام\u200cسازی کامل',
    '[Sync] full sync enabled: new messages go both ways at once.': ('[Sync] همگام\u200cسازی کامل فعال شد: پیام\u200cهای '
        'تازه بی\u200cدرنگ دوطرفه می\u200cروند.'),
    '[Sync] queued for LoRa: {count}': '[Sync] در صف LoRa قرار گرفت: {count}',
    '[Sync] not sent by the forwarding mode: {count} (menu "b")': '[Sync] به دلیل حالت ارسال فرستاده نشد: {count} (منوی "b")',
    '[Sync] full sync disabled: Bitchat → LoRa is manual again.': ('[Sync] همگام\u200cسازی کامل خاموش شد: Bitchat '
        '→ LoRa دوباره دستی است.'),
    'How many of the latest messages to send?': 'چند پیام آخر فرستاده شود؟',
    '  {number}) last {count}': '  {number}) آخرین {count}',
    'Amount: ': 'تعداد: ',
    'Repeat automatically?': 'خودکار تکرار شود؟',
    '  1) just now (keep the schedule)': '  1) فقط اکنون (زمان\u200cبندی بماند)',
    '  2) every N minutes': '  2) هر N دقیقه',
    '  3) every N days': '  3) هر N روز',
    '  4) turn the repeat off': '  4) تکرار خاموش شود',
    'Period: ': 'دوره: ',
    '[Sync] periodic sync for this direction is off.': '[Sync] همگام\u200cسازی دوره\u200cای برای این جهت خاموش است.',
    'Interval in minutes (for example 5): ': 'فاصله به دقیقه (مثلاً 5): ',
    'Did not understand the interval, the repeat is off.': 'فاصله فهمیده نشد، تکرار خاموش شد.',
    'Interval in days (for example 1): ': 'فاصله به روز (مثلاً 1): ',
    'Sending the last {count} messages to the phone': 'فرستادن آخرین {count} پیام به گوشی',
    'Queueing the last {count} messages for LoRa': 'گذاشتن آخرین {count} پیام در صف LoRa',
    '; keeping the schedule': '؛ زمان\u200cبندی بدون تغییر',
    '; repeat every {interval}': '؛ تکرار هر {interval}',
    '[Sync] the bridge is already stopping.': '[Sync] پل از پیش در حال توقف است.',
    '[Sync] error: {exc}': '[Sync] خطا: {exc}',
    '[Sync] sent to Bitchat: {count}': '[Sync] به Bitchat فرستاده شد: {count}',
    ('[Sync] queued for LoRa: {count} (interval '
        'between messages {seconds:.0f} s)'): ('[Sync] در صف LoRa قرار گرفت: {count} (فاصله '
        'پیام\u200cها {seconds:.0f} ثانیه)'),
    '[Sync] periodic sync cancelled.': '[Sync] همگام\u200cسازی دوره\u200cای لغو شد.',
    '[Sync] on schedule to Bitchat: {count}': '[Sync] طبق زمان\u200cبندی به Bitchat: {count}',
    '[Sync] on schedule to LoRa: {count}': '[Sync] طبق زمان\u200cبندی به LoRa: {count}',
    'The bridge is running. Console commands:': 'پل در حال کار است. فرمان\u200cهای کنسول:',
    '  s — sync (direction, 5/10/20/50, period)': '  s — همگام\u200cسازی (جهت، 5/10/20/50، دوره)',
    '  b — what to forward from Bitchat to LoRa (phones)': '  b — چه چیزی از Bitchat به LoRa برود (گوشی\u200cها)',
    '  l — state of the buffers and the schedule': '  l — وضعیت بافرها و زمان\u200cبندی',
    '  r — reset the phone binding (asks for confirmation again)': '  r — بازنشانی اتصال گوشی (تأیید دوباره می\u200cخواهد)',
    '  q — exit': '  q — خروج',
    ('  s — sync, b — Bitchat → LoRa sources, l — state, '
        'r — reset the binding, q — exit'): ('  s — همگام\u200cسازی، b — منابع Bitchat → LoRa، l — '
        'وضعیت، r — بازنشانی اتصال، q — خروج'),
    'exit': 'خروج',
    'sync': 'همگام\u200cسازی',
    'sources': 'منابع',
    'state': 'وضعیت',
    'reset': 'بازنشانی',
    'rebind': 'اتصال دوباره',
    ('  LoRa → Bitchat: {total} msgs in history, '
        '{waiting} not delivered yet'): ('  LoRa → Bitchat: {total} پیام در '
        'تاریخچه، {waiting} هنوز نرسیده'),
    ('  Bitchat → LoRa: {total} msgs in history, '
        '{queued} queued for sending'): ('  Bitchat → LoRa: {total} پیام در '
        'تاریخچه، {queued} در صف ارسال'),
    'not bound': 'متصل نشده',
    '  Phone: {phone}': '  گوشی: {phone}',
    'bound + chosen': 'متصل + انتخاب\u200cشده',
    'any phone that reached the bridge': 'هر گوشی که به پل رسیده',
    'bound + those I replied to': 'متصل + کسانی که پاسخ دادم',
    ' ({count} chosen)': ' ({count} انتخاب\u200cشده)',
    ' ({count} replied)': ' ({count} پاسخ\u200cداده)',
    '  Mode: {mode}': '  حالت: {mode}',
    'full sync in both directions': 'همگام\u200cسازی کامل دوطرفه',
    'auto only LoRa → Bitchat': 'فقط خودکار LoRa → Bitchat',
    ('Reset the binding: the phone will be disconnected, '
        'Bitchat data will stop flowing.'): ('بازنشانی اتصال: گوشی قطع می\u200cشود، داده '
        'Bitchat دیگر منتقل نمی\u200cشود.'),
    'Type yes to reset the binding: ': 'برای بازنشانی اتصال yes را تایپ کنید: ',
    'Reset cancelled.': 'بازنشانی لغو شد.',
    ('Binding reset. Stop the bridge (q) and start it '
        'again to confirm a new phone.'): ('اتصال بازنشانی شد. پل را متوقف کنید (q) و دوباره '
        'راه بیندازید تا گوشی تازه تأیید شود.'),
    'help': 'راهنما',
    '[Bridge] bridge bound to: {target}': '[Bridge] پل متصل شد به: {target}',
    'Stopping...': 'در حال توقف...',
    '[Bridge] stopping...': '[Bridge] در حال توقف...',
    'Exit.': 'خروج.',
    '\nChosen: {label}\n': '\nانتخاب شد: {label}\n',
    'Bitchat device bound: {label}\n': 'دستگاه Bitchat متصل شد: {label}\n',
    ('Binding cancelled — the bridge will not '
        'connect to this phone.\n'): 'اتصال لغو شد — پل به این گوشی وصل نمی\u200cشود.\n',
    'No Bitchat device chosen — the bridge connects to nothing.\n': ('هیچ دستگاه Bitchat انتخاب نشد — پل به '
        'هیچ دستگاهی وصل نمی\u200cشود.\n'),
    ('The Bitchat phone was not confirmed — the bridge connects to nothing. '
        'Start without --host/--port/--ble to go through the choice.'): ('گوشی Bitchat تأیید نشد — پل به هیچ دستگاهی وصل نمی\u200cشود. بدون '
        '--host/--port/--ble راه بیندازید تا انتخاب انجام شود.'),
    '\nStopped.': '\nمتوقف شد.',
    'Choose another device and start again? [y/N]: ': 'دستگاه دیگری انتخاب و دوباره راه\u200cاندازی شود؟ [y/N]: ',
    '0) do not choose': '0) انتخاب نکن',
    '0) back': '0) بازگشت',
    '{number}) Private chat with a node…': '{number}) چت خصوصی با یک گره…',
    '1) Change the search port': '1) تغییر پورت جست\u200cوجو',
    '2) Back to the main menu': '2) بازگشت به منوی اصلی',
    '[Sync] private channel confirmed for this session': '[Sync] کانال خصوصی برای این نشست تأیید شد',
    '1) Meshtastic → Bitchat (to the phone)': '1) Meshtastic → Bitchat (به گوشی)',
    '2) Bitchat → Meshtastic (to LoRa)': '2) Bitchat → Meshtastic (به LoRa)',
    '3) Full sync in both directions (at once)': '3) همگام\u200cسازی کامل دوطرفه (یک\u200cجا)',
    '0) cancel': '0) لغو',
    '1) just now (keep the schedule)': '1) فقط اکنون (زمان\u200cبندی بماند)',
    '2) every N minutes': '2) هر N دقیقه',
    '3) every N days': '3) هر N روز',
    '4) turn the repeat off': '4) تکرار خاموش شود',
    's — sync (direction, 5/10/20/50, period)': 's — همگام\u200cسازی (جهت، 5/10/20/50، دوره)',
    'b — what to forward from Bitchat to LoRa (phones)': 'b — چه چیزی از Bitchat به LoRa برود (گوشی\u200cها)',
    'l — state of the buffers and the schedule': 'l — وضعیت بافرها و زمان\u200cبندی',
    'r — reset the phone binding (asks for confirmation again)': 'r — بازنشانی اتصال گوشی (تأیید دوباره می\u200cخواهد)',
    'q — exit': 'q — خروج',
    ('[Bridge] the radio is unavailable, the '
        'channel list was not received'): '[Bridge] رادیو در دسترس نیست، فهرست کانال\u200cها دریافت نشد',
    '[Bridge] there are no enabled channels': '[Bridge] هیچ کانال فعالی وجود ندارد',
    ('. Default: {default}. Type "#N text" for channel N or '
        '"/dm node text" for a private message.'): ('. پیش\u200cفرض: {default}. برای کانال N بنویسید "#N متن" '
        'یا برای پیام خصوصی "/dm گره متن".'),
    ('[Bitchat] {sender}: message ({chars} chars) '
        '(waiting for manual sync)'): ('[Bitchat] {sender}: پیام ({chars} نویسه) (در '
        'بافر، در انتظار همگام\u200cسازی دستی)'),
    'n) next page   p) previous   number — choose   0) back': 'n) صفحه بعد   p) قبلی   شماره — انتخاب   0) بازگشت',
    'Meshtastic ↔ Bitchat — radio choice': 'Meshtastic ↔ Bitchat — انتخاب رادیو',
    '1) Wi-Fi  — find Meshtastic on the local network': '1) Wi-Fi  — یافتن Meshtastic در شبکه محلی',
    '2) Bluetooth — find Meshtastic over BLE': '2) بلوتوث — یافتن Meshtastic روی BLE',
    '0) Exit': '0) خروج',
    '1) enable': '1) فعال',
    '1) one phone — only the bound one': '1) یک گوشی — فقط متصل',
    '2) disable': '2) غیرفعال',
    '2) two phones — the bound one + one more': '2) دو گوشی — متصل + یکی دیگر',
    '3) USB    — list the COM ports': '3) USB    — فهرست پورت\u200cهای COM',
    '3) many phones — the bound one + a list': '3) چند گوشی — متصل + یک فهرست',
    '4) Enter an address manually (IP / COM / BLE)': '4) وارد کردن نشانی به\u200cصورت دستی (IP / COM / BLE)',
    '4) any phone — everything that reaches the bridge': '4) هر گوشی — هرچه به پل برسد',
    '5) those I replied to — others only after your answer': '5) کسانی که پاسخ دادم — دیگران فقط پس از پاسخ شما',
    'BLE address      : ': 'نشانی BLE       : ',
    'BLE name         : ': 'نام BLE         : ',
    'Key (fingerprint) : ': 'کلید (اثر انگشت) : ',
    'Services         : ': 'سرویس\u200cها         : ',
    ('Bitchat → LoRa: {total} msgs in history, '
        '{queued} queued for sending'): 'Bitchat → LoRa: {total} پیام در تاریخچه، {queued} در صف ارسال',
    ('LoRa → Bitchat: {total} msgs in history, '
        '{waiting} not delivered yet'): 'LoRa → Bitchat: {total} پیام در تاریخچه، {waiting} هنوز نرسیده',
    'Mode: {mode}': 'حالت: {mode}',
    'Phone: {phone}': 'گوشی: {phone}',
    ('[Bitchat] {sender}: message ({chars} chars) (other peer, buffered '
        '({size}), will not go to LoRa in the current mode)'): ('[Bitchat] {sender}: پیام ({chars} نویسه) (همتای دیگر، در '
        'بافر ({size})، در حالت فعلی به LoRa نمی\u200cرود)'),
    '[Bridge] Meshtastic channels: ': '[Bridge] کانال\u200cهای Meshtastic: ',
    ('[Bridge] Messages do not go to LoRa automatically. They pile up here; in the console press "s" and choose "Bitchat → '
        'Meshtastic", the count and the period. "/ch" — channels, "#N text" and "/dm node text" — addressing.'): ('[Bridge] پیام\u200cها خودکار به LoRa نمی\u200cروند. اینجا جمع می\u200cشوند؛ در کنسول "s" را بزنید و "Bitchat → '
        'Meshtastic"، تعداد و دوره را انتخاب کنید. "/ch" — کانال\u200cها، "#N متن" و "/dm گره متن" — نشانی\u200cدهی.'),
    ('[Bridge] Sync is started from the bridge console: press "s" and choose the '
        'direction, the count (5/10/20/50) and, if you want, a repeat period.'): ('[Bridge] همگام\u200cسازی از کنسول پل آغاز می\u200cشود: "s" را بزنید و جهت، تعداد '
        '(5/10/20/50) و در صورت تمایل دوره تکرار را انتخاب کنید.'),
    '[Bridge] the Meshtastic radio is unavailable.': '[Bridge] رادیو Meshtastic در دسترس نیست.',
    '[LoRa] sent from the queue: {sent} ({left} left)': '[LoRa] از صف ارسال شد: {sent} ({left} باقی مانده)',
    '[LoRa] stale message skipped (the content is not printed)': '[LoRa] پیام کهنه نادیده گرفته شد (محتوا نمایش داده نمی\u200cشود)',
    '[Sync] {purpose}: cancelled at the first confirmation.': '[Sync] {purpose}: در تأیید نخست لغو شد.',
    '[Sync] {purpose}: cancelled at the second confirmation.': '[Sync] {purpose}: در تأیید دوم لغو شد.',
    'answered on the port: {count}': 'پاسخ روی پورت: {count}',
    'dropped devices without a verified signature: {count}': 'دستگاه\u200cهای بدون امضای تأییدشده کنار گذاشته شد: {count}',
    'found {count} address(es), checking Bitchat on each...': '{count} نشانی پیدا شد، Bitchat روی هر یک بررسی می\u200cشود...',
    'ok: {name} — {host}:{port}': 'آماده: {name} — {host}:{port}',
    're-checking with more patience...': 'بررسی دوباره با صبر بیشتر...',
    ('s — sync, b — Bitchat → LoRa sources, l — state, '
        'r — reset the binding, q — exit'): ('s — همگام\u200cسازی، b — منابع Bitchat → LoRa، l — '
        'وضعیت، r — بازنشانی اتصال، q — خروج'),
    's) find phones over Bluetooth': 's) یافتن گوشی\u200cها روی بلوتوث',
    '{number}) last {count}': '{number}) آخرین {count}',
    ' {count} replied)': ' ({count} پاسخ\u200cداده)',
    'One phone will be bound. Check the details:': 'یک گوشی متصل خواهد شد. اطلاعات را بررسی کنید:',
    ('The Bluetooth address on iOS is random and may change: the bridge compares the Bitchat peer ID and the key '
        'signature, not the address. No other phone can connect. Changing the device needs a reset command.'): ('نشانی بلوتوث در iOS تصادفی است و می\u200cتواند تغییر کند: پل شناسه همتا (peer ID) و امضای کلید را می\u200cسنجد، نه '
        'نشانی را. هیچ گوشی دیگری نمی\u200cتواند وصل شود. تغییر دستگاه به فرمان بازنشانی نیاز دارد.'),
    'Bitchat devices found:': 'دستگاه\u200cهای Bitchat یافت\u200cشده:',
    'Choose a chat:': 'یک گفت\u200cوگو انتخاب کنید:',
    'Meshtastic nodes — page {page}/{pages}, total {total}:': 'گره\u200cهای Meshtastic — صفحه {page}/{pages}، مجموع {total}:',
    'Chosen: {label}\n': 'انتخاب شد: {label}\n',
    'Stopped.': 'متوقف شد.',
    ('[Bitchat] {sender}: message ({chars} chars) (waiting '
        'for manual sync, buffered: {size})'): ('[Bitchat] {sender}: پیام ({chars} نویسه) (در بافر '
        '{size}، در انتظار همگام\u200cسازی دستی)'),
    'Log': 'گزارش',
    ('Bridge events: links, buffers, sends, refusals. Message text '
        'never appears here — only counters and names.'): ('رویدادهای پل: ارتباط\u200cها، بافرها، ارسال\u200cها، ردها. متن پیام '
        'هرگز اینجا نمی\u200cآید — فقط شمارنده\u200cها و نام\u200cها.'),
    'Nothing yet.': 'هنوز خالی است.',
    'Radio': 'رادیو',
    'Phone': 'گوشی',
    '{what}: connected. {detail}': '{what}: متصل است. {detail}',
    '{what}: no link.': '{what}: ارتباطی نیست.',
    'phone': 'گوشی',
    ' from "{author}"': ' از "{author}"',
    'Phone "{label}" bound.': 'گوشی "{label}" متصل شد.',
    'No phone is bound.': 'هیچ گوشی متصل نیست.',
    'Starting the bridge…': 'راه\u200cاندازی پل…',
    'The bridge is stopped.': 'پل متوقف شد.',
    'Section': 'بخش',
    'Bitchat': 'Bitchat',
    ('What the bridge is doing: links, forwarding and the log. '
        'Everything for starting is on the Meshtastic tab.'): ('پل چه می\u200cکند: ارتباط\u200cها، ارسال\u200cها و گزارش. همه\u200cچیز '
        'برای راه\u200cاندازی در زبانه Meshtastic است.'),
    'Delivered to {where}{who}: {count}': 'به {where}{who} رسید: {count}',
    'Connections': 'اتصال\u200cها',
    ('Both sides are chosen at start. The phone can be '
        'changed without restarting the bridge.'): ('دو طرف در زمان راه\u200cاندازی انتخاب می\u200cشوند. گوشی را '
        'می\u200cتوان بدون راه\u200cاندازی دوباره پل عوض کرد.'),
    'Meshtastic radio': 'رادیو Meshtastic',
    'Chat on the radio': 'چت روی رادیو',
    'Bound phone': 'گوشی متصل',
    'Key fingerprint': 'اثر انگشت کلید',
    'Change phone…': 'تغییر گوشی…',
    ('After a phone change the bridge keeps running: it waits for a Bitchat phone '
        'nearby and binds again. The forwarding mode returns to "One phone".'): ('پس از تغییر گوشی پل روشن می\u200cماند: منتظر گوشی Bitchat در نزدیکی می\u200cماند و '
        'دوباره متصل می\u200cشود. حالت ارسال به "یک گوشی" بازمی\u200cگردد.'),
    'no link': 'بدون ارتباط',
    'key not received yet': 'کلید هنوز دریافت نشده',
    'Change of phone': 'تغییر گوشی',
    ('The current phone will be disconnected, the binding and the '
        'forwarding lists are reset, the mode returns to "One phone".'): ('گوشی کنونی قطع می\u200cشود، اتصال و فهرست\u200cهای ارسال بازنشانی '
        'می\u200cشوند، حالت به "یک گوشی" بازمی\u200cگردد.'),
    'Continue': 'ادامه',
    'Confirm': 'تأیید',
    'Cancel': 'لغو',
    'Is this final?': 'این تصمیم نهایی است؟',
    'Only my phone': 'فقط گوشی من',
    'The chosen phone — and nobody else.': 'گوشی انتخاب\u200cشده — و هیچ گوشی دیگری.',
    'Mine and the ticked ones': 'گوشی من و موارد علامت\u200cخورده',
    'My phone plus those ticked in the list below.': 'گوشی من به\u200cهمراه موارد علامت\u200cخورده در فهرست زیر.',
    'Those I replied to': 'کسانی که پاسخ دادم',
    'My phone plus those you replied to in the public chat.': 'گوشی من به\u200cهمراه کسانی که در چت عمومی به آن\u200cها پاسخ داده\u200cاید.',
    'Any phone': 'هر گوشی',
    'Everything that reached the bridge. The widest mode.': 'هرچه به پل برسد. گسترده\u200cترین حالت.',
    'Bitchat → LoRa forwarding': 'ارسال Bitchat → LoRa',
    ('Who may get from Bitchat to LoRa. The choice covers '
        'every path: manual, full and scheduled.'): ('چه کسی می\u200cتواند از Bitchat به LoRa برسد. این تصمیم بر همه '
        'ارسال\u200cها اثر دارد: دستی، کامل و زمان\u200cبندی\u200cشده.'),
    'Phones nearby': 'گوشی\u200cهای نزدیک',
    'Apply the chosen': 'اعمال انتخاب\u200cشده\u200cها',
    'Only messages from this phone go to LoRa.': 'فقط پیام\u200cهای این گوشی به LoRa می\u200cرود.',
    ('LoRa receives messages from the bound phone and from '
        'those you replied to ({count} now).'): ('LoRa پیام\u200cهای گوشی متصل و کسانی که پاسخ داده\u200cاید '
        'را می\u200cگیرد ({count} نفر اکنون).'),
    'Everything that reached the bridge goes to LoRa.': 'هرچه به پل برسد به LoRa می\u200cرود.',
    '{label}  (bound, always forwarded)': '{label}  (متصل، همیشه ارسال می\u200cشود)',
    'key fingerprint: {fingerprint}': 'اثر انگشت کلید: {fingerprint}',
    'Nobody visible yet: a phone appears here after its announce.': ('هنوز کسی دیده نمی\u200cشود: گوشی پس از announce '
        'خودش اینجا ظاهر می\u200cشود.'),
    'Tick at least one phone in the list, then try again.': 'دست\u200cکم یک گوشی را در فهرست علامت بزنید و دوباره تلاش کنید.',
    'Change of the forwarding mode': 'تغییر حالت ارسال',
    'Unable to change the mode.': 'تغییر حالت ممکن نشد.',
    'Tick at least one phone.': 'دست\u200cکم یک گوشی را علامت بزنید.',
    'Overview': 'نمای کلی',
    ('On the left: whether the bridge and both links are alive. On the right: what '
        'is waiting and what has gone. Message text is never shown.'): ('چپ: آیا پل و هر دو ارتباط زنده\u200cاند. راست: چه چیزی در انتظار است و '
        'چه چیزی رفته. متن پیام هرگز نمایش داده نمی\u200cشود.'),
    'The bridge is not running': 'پل اجرا نمی\u200cشود',
    'LoRa radio': 'رادیو LoRa',
    'Bitchat phone': 'گوشی Bitchat',
    'waiting\nto be sent to the phone': 'در انتظار ارسال\\nبه گوشی',
    'buffered\nfor LoRa': 'در بافر\\nبرای LoRa',
    'buffered,\nblocked by the mode': 'در بافر،\\nمردود حالت',
    'queued\nfor the LoRa air': 'در صف\\nهوای LoRa',
    'The last action appears here (without the message text).': 'آخرین اقدام اینجا نمایش داده می\u200cشود (بدون متن پیام).',
    'The bridge is running': 'پل در حال اجراست',
    'A pulse every second. If it stops, the bridge is stuck.': 'ضربان هر ثانیه. اگر متوقف شود، پل گیر کرده است.',
    'Starting…': 'در حال راه\u200cاندازی…',
    'Searching for the radio and the phone.': 'جست\u200cوجوی رادیو و گوشی.',
    'The bridge is stopped': 'پل متوقف است',
    'Press "Start" to begin.': 'برای شروع "راه\u200cاندازی" را بزنید.',
    'From LoRa, not delivered to the phone yet': 'از LoRa، هنوز به گوشی نرسیده',
    'From Bitchat, waiting for a sync to LoRa': 'از Bitchat، در انتظار همگام\u200cسازی به LoRa',
    'Arrived, but the chosen mode blocks it': 'رسیده، اما حالت انتخابی رد می\u200cکند',
    'Goes on air one by one, with an interval': 'یکی\u200cیکی با فاصله به هوا می\u200cرود',
    'to the phone': 'به گوشی',
    '{kind}{who}: sent {where} — {count}': '{kind}{who}: به {where} رفت — {count}',
    '{count} s ago': '{count} ثانیه پیش',
    '{count} min ago': '{count} دقیقه پیش',
    'total forwarded: {count}': 'مجموع ارسال\u200cها: {count}',
    'The bridge is not answering': 'پل پاسخ نمی\u200cدهد',
    ('The engine has been silent for more than '
        'five seconds. See the log.'): 'موتور بیش از پنج ثانیه ساکت بوده است. گزارش را ببینید.',
    'Meshtastic': 'Meshtastic',
    ('Find the radio and the phone, choose a channel and press '
        '"Start". The rest is in the settings.'): ('رادیو و گوشی را پیدا کنید، کانال را انتخاب کنید و '
        '"راه\u200cاندازی" را بزنید. بقیه در تنظیمات است.'),
    '1. Radio — find it with the button': '۱. رادیو — با دکمه پیدا کنید',
    'Find the radio over Wi-Fi': 'یافتن رادیو روی Wi-Fi',
    'Search': 'جست\u200cوجو',
    'not searched yet': 'هنوز جست\u200cوجو نشده',
    'Find Meshtastic over Bluetooth': 'یافتن Meshtastic روی بلوتوث',
    'COM port list': 'فهرست پورت\u200cهای COM',
    'address by hand': 'نشانی به\u200cصورت دستی',
    'No radio is chosen.': 'هیچ رادیویی انتخاب نشده.',
    '2. Channel and private chat': '۲. کانال و چت خصوصی',
    'All channels': 'همه کانال\u200cها',
    'Read channels and nodes': 'خواندن کانال\u200cها و گره\u200cها',
    'Ask the radio: which channels it has and which nodes it hears': 'از رادیو بپرسید: چه کانال\u200cهایی دارد و چه گره\u200cهایی را می\u200cشنود',
    'search a node or a channel by name': 'جست\u200cوجوی گره یا کانال با نام',
    'Channels': 'کانال\u200cها',
    'not read yet': 'هنوز خوانده نشده',
    '3. Bitchat phone': '۳. گوشی Bitchat',
    'Find the Bitchat phone': 'یافتن گوشی Bitchat',
    'Change': 'تغییر',
    'Unbind the current phone': 'قطع اتصال گوشی کنونی',
    'No phone is chosen: the bridge starts and waits for one.': 'هیچ گوشی انتخاب نشده: پل راه می\u200cافتد و منتظر گوشی می\u200cماند.',
    '4. Sync': '۴. همگام\u200cسازی',
    '5. Ready to start': '۵. آمادگی برای راه\u200cاندازی',
    'Chat: {name}': 'گفت\u200cوگو: {name}',
    'node {node}': 'گره {node}',
    'Connected: ': 'متصل: ',
    'Radio: ': 'رادیو: ',
    'Chat': 'گفت\u200cوگو',
    'not chosen yet': 'هنوز انتخاب نشده',
    ('The bridge is running. Stop it with the "Stop '
        'bridge" button at the top of the window.'): ('پل در حال اجراست. با دکمه "توقف پل" در بالای '
        'پنجره می\u200cتوانید متوقفش کنید.'),
    ('The radio and the chat are chosen. No Bitchat phone is '
        'bound — the bridge starts and waits for one.'): ('رادیو و گفت\u200cوگو انتخاب شده\u200cاند. گوشی Bitchat متصل '
        'نیست — پل راه می\u200cافتد و منتظرش می\u200cماند.'),
    ('Ready: "Start bridge" at the top of the window '
        'asks for the phone and starts.'): ('همه\u200cچیز آماده است: "راه\u200cاندازی پل" در بالای پنجره '
        'تأیید گوشی را می\u200cپرسد و راه می\u200cاندازد.'),
    'Ready: press "Start bridge" at the top of the window.': 'همه\u200cچیز آماده است: "راه\u200cاندازی پل" را در بالای پنجره بزنید.',
    ('The buttons at the top become available '
        'once a radio is chosen.'): 'دکمه\u200cهای بالا وقتی رادیو انتخاب شود فعال می\u200cشوند.',
    'The buttons at the top become available once a chat is chosen.': 'دکمه\u200cهای بالا وقتی گفت\u200cوگو انتخاب شود فعال می\u200cشوند.',
    'Wait for the search to finish, then start.': 'منتظر پایان جست\u200cوجو بمانید، سپس راه بیندازید.',
    ' — confirmed at start': ' — در زمان راه\u200cاندازی تأیید می\u200cشود',
    ' — choose it in the list': ' — آن را در فهرست انتخاب کنید',
    'not chosen — the bridge will wait': 'انتخاب نشده — پل منتظر می\u200cماند',
    'not chosen': 'انتخاب نشده',
    'The bridge is running.': 'پل در حال اجراست.',
    'Start by searching for the radio.': 'با جست\u200cوجوی رادیو شروع کنید.',
    ('The radio is there. Bind a phone — or start: '
        'the bridge waits for one.'): ('رادیو هست. می\u200cتوانید گوشی را متصل کنید — یا راه '
        'بیندازید: پل منتظر گوشی می\u200cماند.'),
    'Ready: you can start.': 'آماده: می\u200cتوانید راه بیندازید.',
    'The bridge is running, waiting for a phone ': 'پل در حال اجراست، منتظر گوشی ',
    'The bridge is running, no Bitchat phone is chosen yet.': 'پل در حال اجراست، هنوز گوشی Bitchat انتخاب نشده.',
    'The bridge is running, phone @{peer}.': 'پل در حال اجراست، گوشی @{peer}.',
    'search is unavailable': 'جست\u200cوجو در دسترس نیست',
    'Device search is unavailable.': 'جست\u200cوجوی دستگاه در دسترس نیست.',
    'searching over Wi-Fi: probing the network': 'جست\u200cوجو روی Wi-Fi: شبکه بررسی می\u200cشود',
    'searching over Bluetooth…': 'جست\u200cوجو روی بلوتوث…',
    'reading the COM port list…': 'خواندن فهرست پورت\u200cهای COM…',
    'searching…': 'در حال جست\u200cوجو…',
    'Searching for a radio…': 'در حال جست\u200cوجوی رادیو…',
    'nothing was found': 'چیزی پیدا نشد',
    'unchecked': 'بررسی‌نشده',
    'No radio was found. Try another way or type the address.': ('رادیویی پیدا نشد. روش دیگری را امتحان '
        'کنید یا نشانی را وارد کنید.'),
    'found: {count}': 'پیدا شد: {count}',
    'Devices found: {count}. Press the one you need.': 'دستگاه\u200cهای پیدا\u200cشده: {count}. روی مورد لازم بزنید.',
    'Find the radio first.': 'ابتدا رادیو را پیدا کنید.',
    'Type the address: an IP, a COM port or a BLE address.': 'نشانی را وارد کنید: IP، پورت COM یا نشانی BLE.',
    'The radio is chosen. Next the channel — and start.': 'رادیو انتخاب شد. اکنون کانال — و راه\u200cاندازی.',
    'Choose the radio first.': 'ابتدا رادیو را انتخاب کنید.',
    'reading channels and nodes…': 'خواندن کانال\u200cها و گره\u200cها…',
    'Reading channels and nodes from the radio…': 'خواندن کانال\u200cها و گره\u200cها از رادیو…',
    'node {target}': 'گره {target}',
    'channels: {channels}, nodes: {nodes}': 'کانال\u200cها: {channels}، گره\u200cها: {nodes}',
    ('Channels: {channels}, nodes: {nodes}. Choose a '
        'channel or a node for a private chat.'): ('کانال\u200cها: {channels}، گره\u200cها: {nodes}. برای چت '
        'خصوصی یک کانال یا گره انتخاب کنید.'),
    'channel': 'کانال',
    '{label} (channel {index})': '{label} (کانال {index})',
    'nothing found for "{text}"': 'چیزی برای "{text}" پیدا نشد',
    'Nothing found: check the name.': 'چیزی پیدا نشد: نام را بررسی کنید.',
    'All channels are chosen: private messages go too.': 'همه کانال\u200cها انتخاب شده\u200cاند: پیام\u200cهای خصوصی هم می\u200cروند.',
    'private chat': 'چت خصوصی',
    'chat': 'گفت\u200cوگو',
    'Chosen {place}. You can start.': '{place} انتخاب شد. می\u200cتوانید راه بیندازید.',
    'Phone search is unavailable.': 'جست\u200cوجوی گوشی در دسترس نیست.',
    'a search is running…': 'جست\u200cوجو از پیش در جریان است…',
    'A phone search is already running — wait for the answer.': 'جست\u200cوجوی گوشی از پیش در جریان است — منتظر پاسخ بمانید.',
    ('searching… the phone must be nearby with Bitchat '
        'open; if there is no answer, I ask again'): ('در حال جست\u200cوجو… گوشی باید نزدیک و Bitchat باز '
        'باشد؛ اگر پاسخی نیاید، دوباره می\u200cپرسم'),
    'Searching for Bitchat phones…': 'در حال جست\u200cوجوی گوشی\u200cهای Bitchat…',
    ('The phone did not answer. Open Bitchat and keep it '
        'nearby. The bridge can start without it.'): ('گوشی پاسخ نداد. Bitchat را باز کنید و نزدیک نگه '
        'دارید. پل بدون آن هم راه می\u200cافتد.'),
    'found: 1': 'پیدا شد: ۱',
    'One phone found. Press "Confirm" or "Start bridge" right away.': 'یک گوشی پیدا شد. "تأیید" را بزنید یا بی\u200cدرنگ "راه\u200cاندازی پل".',
    'Phones found: {count}. Choose one, then press \"Confirm\" or start the bridge.': '{count} گوشی پیدا شد. یکی را برگزینید، سپس «تأیید» را بزنید یا پل را راه‌اندازی کنید.',
    'Phone: ': 'گوشی: ',
    ' — press "Confirm" (or simply start the bridge)': ' — "تأیید" را بزنید (یا فقط پل را راه بیندازید)',
    'No phone is chosen. Press "Find the Bitchat phone".': 'هیچ گوشی انتخاب نشده. "یافتن گوشی Bitchat" را بزنید.',
    'Find the phone first.': 'ابتدا گوشی را پیدا کنید.',
    'This phone has no confirmed peer id.': 'این گوشی peer id تأییدشده ندارد.',
    'Bind the phone "{phone}"?': 'گوشی "{phone}" متصل شود؟',
    'Phone confirmation': 'تأیید گوشی',
    ('\n\nThe Bluetooth address on iOS is random: the bridge compares the peer id and '
        'the key signature, not the address. No other phone can connect.'): ('\\n\\nنشانی بلوتوث در iOS تصادفی است: پل peer id و امضای کلید را '
        'می\u200cسنجد، نه نشانی را. هیچ گوشی دیگری نمی\u200cتواند وصل شود.'),
    'The phone is not confirmed.': 'گوشی تأیید نشد.',
    'Phone confirmed: {phone}. You can start the bridge.': 'گوشی تأیید شد: {phone}. می\u200cتوانید پل را راه بیندازید.',
    ('This phone has no confirmed peer id: clear the '
        'choice or search the phone again.'): ('این گوشی peer id تأییدشده ندارد: انتخاب را '
        'بردارید یا گوشی را دوباره پیدا کنید.'),
    'Stopping the bridge…': 'در حال توقف پل…',
    'Wait for the search to finish.': 'منتظر پایان جست\u200cوجو بمانید.',
    'Meshtastic was not found on this network.': 'Meshtastic در این شبکه پیدا نشد.',
    'Meshtastic was not found over Bluetooth.': 'Meshtastic روی بلوتوث پیدا نشد.',
    'unknown search method: {kind}': 'روش جست\u200cوجوی ناشناخته: {kind}',
    'The search failed: {text}': 'جست\u200cوجو ناموفق بود: {text}',
    'Another search is running — wait for it to finish.': 'جست\u200cوجوی دیگری در جریان است — منتظر پایانش بمانید.',
    'The device did not answer: {text}': 'دستگاه پاسخ نداد: {text}',
    'Phone search: {text}': 'جست\u200cوجوی گوشی: {text}',
    'A phone search is already running — wait for it to finish.': 'جست\u200cوجوی گوشی از پیش در جریان است — منتظر پایانش بمانید.',
    'the radio did not answer': 'رادیو پاسخ نداد',
    'Chat list: {text}': 'فهرست گفت\u200cوگوها: {text}',
    'Chat list: another search is running — wait for it to finish.': ('فهرست گفت\u200cوگوها: جست\u200cوجوی دیگری در جریان '
        'است — منتظر پایانش بمانید.'),
    'The bridge stopped on an error: {exc}': 'پل به\u200cدلیل خطا متوقف شد: {exc}',
    'Radio connected: {target}': 'رادیو متصل است: {target}',
    ('The radio did not answer: the bridge '
        'retries in the background.'): 'رادیو پاسخ نداد: پل در پس\u200cزمینه دوباره تلاش می\u200cکند.',
    'Full sync is off: the scheduled repeat stopped.': 'همگام\u200cسازی کامل خاموش شد: تکرار زمان\u200cبندی\u200cشده متوقف شد.',
    'the bridge is not running yet': 'پل هنوز راه نیفتاده است',
    'The action was not done: {exc}': 'اقدام انجام نشد: {exc}',
    'The mode was not changed: {exc}': 'حالت تغییر نکرد: {exc}',
    'Full sync is off: new messages wait for a manual send again.': ('همگام\u200cسازی کامل خاموش شد: پیام\u200cهای تازه '
        'دوباره منتظر ارسال دستی\u200cاند.'),
    'The bridge is not running yet: {exc}': 'پل هنوز راه نیفتاده است: {exc}',
    'Full sync is on: a new message goes to the other side at once.': 'همگام\u200cسازی کامل روشن شد: پیام تازه بی\u200cدرنگ به سوی دیگر می\u200cرود.',
    ' Queued for LoRa: {count}.': ' در صف LoRa قرار گرفت: {count}.',
    ' Skipped by the mode: {count}.': ' به\u200cدلیل حالت رد شد: {count}.',
    'To the LoRa queue': 'به صف LoRa',
    'To the phone': 'به گوشی',
    'The bridge is not running yet.': 'پل هنوز راه نیفتاده است.',
    '{what}: error — {exc}': '{what}: خطا — {exc}',
    'catch-up': 'جبران',
    '{what}: nothing to send.': '{what}: چیزی برای فرستادن نیست.',
    'unknown direction': 'جهت ناشناخته',
    'a period under a minute would flood the air': 'دوره کمتر از یک دقیقه هوا را پر می\u200cکند',
    'repeat works only with two-way sync on': 'تکرار فقط با همگام\u200cسازی دوطرفه روشن کار می\u200cکند',
    'the schedule was not accepted: {exc}': 'زمان\u200cبندی پذیرفته نشد: {exc}',
    ('The binding was reset: the bridge waits for the next '
        'Bitchat phone. It has to be confirmed again.'): ('اتصال بازنشانی شد: پل منتظر گوشی بعدی Bitchat '
        'است. تأیید دوباره لازم است.'),
    'Sync': 'همگام\u200cسازی',
    ('From the radio to LoRa only on command, because the air '
        'is narrow: every send waits its turn.'): ('از رادیو به LoRa فقط با فرمان، چون هوا باریک است: '
        'هر ارسال نوبت خود را می\u200cگذراند.'),
    'What to forward from Bitchat': 'چه چیزی از Bitchat ارسال شود',
    'Catch up now': 'جبران همین حالا',
    'New messages go by themselves; the button sends what piled up': 'پیام\u200cهای تازه خودشان می\u200cروند؛ دکمه آنچه را جمع شده می\u200cفرستد',
    'LoRa → phone': 'LoRa → گوشی',
    'Phone → LoRa': 'گوشی → LoRa',
    'Two-way sync': 'همگام\u200cسازی دوطرفه',
    'Off: every new message goes only by the button': 'خاموش: هر پیام تازه فقط با دکمه می\u200cرود',
    'Every new message goes to the other side at once': 'هر پیام تازه بی\u200cدرنگ به سوی دیگر می\u200cرود',
    'Off': 'خاموش',
    'Scheduled repeat': 'تکرار زمان\u200cبندی\u200cشده',
    'No repeats': 'تکراری نیست',
    '{count} min': '{count} دقیقه',
    'Turn the repeat on': 'روشن کردن تکرار',
    'No repeats.': 'تکراری نیست.',
    'Radio, chat and phone': 'رادیو، گفت\u200cوگو و گوشی',
    'Who is connected to whom; the phone can be unbound here too': 'چه کسی به چه کسی وصل است؛ قطع اتصال گوشی هم اینجا انجام می\u200cشود',
    'Key': 'کلید',
    'Unbind the phone…': 'قطع اتصال گوشی…',
    ('After a phone change the bridge keeps running: it waits for a Bitchat phone nearby '
        'and binds again. The forwarding mode returns to "Only my phone".'): ('پس از تغییر گوشی پل روشن می\u200cماند: منتظر گوشی Bitchat در نزدیکی می\u200cماند و '
        'دوباره متصل می\u200cشود. حالت ارسال به "فقط گوشی من" بازمی\u200cگردد.'),
    ('New messages go by themselves; the button '
        'sends what piled up both ways'): ('پیام\u200cهای تازه خودشان می\u200cروند؛ دکمه آنچه '
        'جمع شده را دوطرفه می\u200cفرستد'),
    'Off: everything new goes only by the button': 'خاموش: همه چیز تازه فقط با دکمه می\u200cرود',
    ('The radio, the chat and the phone are chosen in steps '
        '1–3, the phone can be unbound here'): ('رادیو، گفت\u200cوگو و گوشی در گام\u200cهای ۱–۳ انتخاب '
        'می\u200cشوند، گوشی را می\u200cتوان اینجا قطع کرد'),
    'last {count}': 'آخرین {count}',
    'Nobody yet': 'هنوز کسی نیست',
    'bound': 'متصل',
    'Phone bound: ': 'گوشی متصل: ',
    'yes': 'بله',
    'No phone is bound': 'هیچ گوشی متصل نیست',
    'Two-way sync: ': 'همگام\u200cسازی دوطرفه: ',
    'on': 'روشن',
    'off': 'خاموش',
    'On': 'روشن',
    'On: every new message goes at once': 'روشن: هر پیام تازه بی\u200cدرنگ می\u200cرود',
    'Unable to turn full sync off.': 'خاموش کردن همگام\u200cسازی کامل ممکن نشد.',
    'Two-way sync is off.': 'همگام\u200cسازی دوطرفه خاموش شد.',
    'Unable to turn full sync on.': 'روشن کردن همگام\u200cسازی کامل ممکن نشد.',
    'Two-way sync is on: everything new goes at once.': 'همگام\u200cسازی دوطرفه روشن شد: هر چیز تازه بی\u200cدرنگ می\u200cرود.',
    'The repeat is on.': 'تکرار روشن شد.',
    'Delivered to {where}{who}: {count} ({kind}).': 'به {where}{who} رسید: {count} ({kind}).',
    ('LoRa receives messages from the bound phone '
        'and {count} ticked phones.'): 'LoRa پیام\u200cهای گوشی متصل و {count} گوشی علامت\u200cخورده را می\u200cگیرد.',
    'Private chat: {name}': 'چت خصوصی: {name}',
    'Chat: all channels and private messages': 'گفت\u200cوگو: همه کانال\u200cها و پیام\u200cهای خصوصی',
    'adio': 'adio',
    'The chat was not checked: {exc}': 'گفت\u200cوگو بررسی نشد: {exc}',
    'Choose the radio first': 'ابتدا رادیو را انتخاب کنید',
    'Press "Wi-Fi", "Bluetooth" or "USB" to find the radio.': 'برای یافتن رادیو "Wi-Fi"، "بلوتوث" یا "USB" را بزنید.',
    'Stopping…': 'در حال توقف…',
    ('First go through the steps on the Meshtastic '
        'tab: radio, channel, phone.'): ('ابتدا گام\u200cهای زبانه Meshtastic را '
        'بگذرانید: رادیو، کانال، گوشی.'),
    'The bridge stopped on an error: {reason}': 'پل به\u200cدلیل خطا متوقف شد: {reason}',
    'The bridge stopped: {reason}': 'پل متوقف شد: {reason}',
    'alive · {clock}': 'زنده · {clock}',
    ('The engine has been silent for more than '
        'five seconds — see the log.'): 'موتور بیش از پنج ثانیه ساکت بوده است — گزارش را ببینید.',
    'forwarded {where}{who}: {count}': 'ارسال شد {where}{who}: {count}',
    'Meshtastic: radio, channel, phone, start': 'Meshtastic: رادیو، کانال، گوشی، راه\u200cاندازی',
    'Bitchat: the state of the bridge, the log': 'Bitchat: وضعیت پل، گزارش',
    'Meshtastic ↔ Bitchat bridge': 'پل Meshtastic ↔ Bitchat',
    'Start bridge': 'راه\u200cاندازی پل',
    'Stop bridge': 'توقف پل',
    ('The radio is not online yet: the check '
        'runs when the bridge starts.'): ('رادیو هنوز آنلاین نیست: بررسی در زمان '
        'راه\u200cاندازی پل انجام می\u200cشود.'),
    'Nothing forwarded yet': 'هنوز ارسالی نبوده',
    'Address: {value}': 'نشانی: {value}',
    'Checking…': 'در حال بررسی…',
    'Unknown radio backend: {kind}': 'بک\u200cاند رادیو ناشناخته: {kind}',
    'A search is running…': 'جست\u200cوجو در جریان است…',
    'Searching for phones…': 'در حال جست\u200cوجوی گوشی\u200cها…',
    'Reading the channels…': 'در حال خواندن کانال\u200cها…',
    'No radio was found.': 'رادیویی پیدا نشد.',
    'No phones were found.': 'گوشی\u200cای پیدا نشد.',
    'The search was cancelled.': 'جست\u200cوجو لغو شد.',
    'Forwarding is on.': 'ارسال روشن است.',
    'Forwarding is off.': 'ارسال خاموش است.',
    'The repeat is on every {minutes} min.': 'تکرار هر {minutes} دقیقه روشن شد.',
    'The repeat is off.': 'تکرار خاموش شد.',
    'No': 'نه',
    'The log is empty.': 'گزارش خالی است.',
    'Connection': 'اتصال',
    'Link': 'ارتباط',
    'Links': 'ارتباط\u200cها',
    'Messages': 'پیام\u200cها',
    'Buffer': 'بافر',
    'Bridge': 'پل',
    'Interface language:': 'زبان رابط:',
    'Choice [1]: ': 'انتخاب [1]: ',
'connected': 'متصل است',
'The Bluetooth address on iOS is random: the bridge compares the peer id and the key signature, not the address. No other phone can connect.':
    'نشانی بلوتوث در iOS تصادفی است: پل peer id و امضای کلید را می\u200cسنجد، نه نشانی را. هیچ گوشی دیگری نمی\u200cتواند وصل شود.',
'{what}: {state}.':
    '{what}: {state}.',
'WARNING. The channel is considered private.\nThe bridge works as a transport: it passes data between Bluetooth and LoRa.\nFor truly private content, encrypt it first with a separate app (for example OpenKeychain/PGP) and send the ciphertext.\nQuestion: enable sync for the private channel automatically?':
    'هشدار. این کانال خصوصی به شمار می\u200cآید.\nپل فقط یک حامل است: داده را میان بلوتوث و LoRa جابه\u200cجا می\u200cکند.\nبرای محتوای واقعاً خصوصی، آن را از پیش با برنامه\u200cای جدا (مثلاً OpenKeychain/PGP) رمز کنید و متن رمزشده را بفرستید.\nپرسش: همگام\u200cسازی برای کانال خصوصی به\u200cطور خودکار فعال شود؟',
    'Interface language': 'زبان رابط',
    'One phone found. Press "Confirm" — or start the bridge, it asks the same question.': 'یک گوشی پیدا شد. «تأیید» را بزنید — یا پل را راه‌اندازی کنید؛ همان پرسش را می‌پرسد.',
    'Phones found: {count}. Choose one, then press "Confirm" or start the bridge.': '{count} گوشی پیدا شد. یکی را برگزینید، سپس «تأیید» را بزنید یا پل را راه‌اندازی کنید.',
    'The repeat skipped a tick: {text}': 'تکرار یک نوبت را از دست داد: {text}',
    'Choose the Bitchat phone first: press "Find the Bitchat phone".': 'نخست گوشی Bitchat را انتخاب کنید: «یافتن گوشی Bitchat» را بزنید.',
    'Radio and chat are ready. Now find the Bitchat phone.': 'رادیو و گفتگو آماده‌اند. اکنون گوشی Bitchat را پیدا کنید.',
    'The phone is chosen. Press "Confirm" — then the bridge can start.': 'گوشی انتخاب شد. «تأیید» را بزنید — سپس پل می‌تواند راه‌اندازی شود.',
    'The radio is chosen. Find the Bitchat phone: the bridge starts with a bound phone.': 'رادیو انتخاب شد. گوشی Bitchat را پیدا کنید: پل با گوشی پیوندخورده راه‌اندازی می‌شود.',
    'The phone is chosen. Press "Confirm" — after that the bridge can start.': 'گوشی انتخاب شد. «تأیید» را بزنید — پس از آن پل می‌تواند راه‌اندازی شود.',
    'Every {count} min: last {last} LoRa → Bitchat': 'هر {count} دقیقه: {last} پیام آخر LoRa → Bitchat',
    'Turn the repeat off': 'خاموش کردن تکرار',
    'Every {count} min: last {last} {way}': 'هر {count} دقیقه: {last} پیام آخر {way}',
    'No phone is chosen: find the Bitchat phone — the bridge starts with it.': 'گوشی انتخاب نشده است: گوشی Bitchat را پیدا کنید — پل با آن راه‌اندازی می‌شود.',
}

FA.update({'Connecting devices…': 'در حال اتصال دستگاه\u200cها…', 'Immediate phone → LoRa': 'ارسال فوری تلفن → LoRa', 'Immediate forwarding is off. Scheduled forwarding stays active.': 'ارسال فوری خاموش است. ارسال زمان\u200cبندی\u200cشده مستقل اجرا می\u200cشود.', 'Turn all repeats off': 'خاموش کردن همه زمان\u200cبندی\u200cها', 'Choose and confirm a phone, then start the bridge again.': 'تلفن را انتخاب و تأیید کنید، سپس پل را دوباره راه\u200cاندازی کنید.'})

FA.update({'Phones found: {count}. Choose one and press "Confirm" or "Start bridge".': '{count} تلفن یافت شد. یکی را انتخاب کنید و «تأیید» یا «شروع پل» را بزنید.'})

FA.update({'Bitchat advertisements were received, but no phone confirmed its identity.': 'اعلان\u200cهای Bitchat دریافت شد، اما هیچ تلفنی هویت خود را تأیید نکرد.'})

FA.update({'No signed announce within {seconds:g} s ({count} notifications).': 'در {seconds:g} ثانیه اعلان امضاشده دریافت نشد ({count} اعلان).', 'No signed announce was received.': 'اعلان امضاشده دریافت نشد.', 'Bitchat was discovered, but identity verification failed: {reason}': 'Bitchat پیدا شد، اما تأیید هویت ناموفق بود: {reason}'})

# Simplified synchronization and explicit device choices.
FA.update({'Setup': 'راه\u200cاندازی', 'Activity': 'وضعیت', 'To Bitchat': 'به Bitchat', 'To Meshtastic': 'به Meshtastic', 'Both directions': 'دوطرفه', 'Automatic': 'خودکار', 'Manual': 'دستی — تعیین فاصله ارسال', 'One-time': 'یک\u200cبار — با دکمه', 'Bound phone': 'تلفن متصل', 'Selected phones': 'تلفن\u200cهای انتخاب\u200cشده', 'All phones': 'همه تلفن\u200cها', 'Synchronization direction': 'جهت همگام\u200cسازی', 'Synchronization mode': 'حالت همگام\u200cسازی', 'Forward Bitchat messages from': 'پیام\u200cهای Bitchat از چه کسانی ارسال شود', 'Sync now': 'ارسال پیام\u200cهای جدید', 'Transfer interval': 'فاصله ارسال', ' sec': ' ثانیه', 'Settings notice': 'راهنمای تنظیمات', 'Settings apply immediately.': 'تغییرات فوراً اعمال می\u200cشوند.', 'Settings apply when the bridge starts.': 'این تنظیمات هنگام شروع پل اعمال می\u200cشوند.', 'Direction, mode and message sources — all in one place.': 'جهت، حالت و فرستندگان در یک مکان.', 'New messages are forwarded automatically in the selected direction.': 'پیام\u200cهای جدید بلافاصله در جهت انتخاب\u200cشده ارسال می\u200cشوند.', 'Set the interval. All new buffered messages are forwarded at this frequency.': 'فاصله را تعیین کنید. همه پیام\u200cهای جدید با این تناوب ارسال می\u200cشوند.', 'New buffered messages are forwarded only when you press Sync now.': 'پیام\u200cهای جدید در بافر می\u200cمانند و فقط با دکمه زیر ارسال می\u200cشوند.', 'Choose another option in this group to replace the current one.': 'در این گروه یک گزینه لازم است. برای تغییر، گزینه دیگری را انتخاب کنید.', 'One option per group. The previous selection was replaced.': 'در هر گروه یک گزینه مجاز است. انتخاب قبلی با گزینه جدید جایگزین شد.', 'Only ticked phones are forwarded. Nothing is selected automatically.': 'فقط پیام\u200cهای تلفن\u200cهای علامت\u200cخورده ارسال می\u200cشوند. انتخاب خودکار وجود ندارد.', 'Tick at least one phone before starting.': 'پیش از شروع حداقل یک تلفن مبدأ را انتخاب کنید.', 'Tick at least one phone. Forwarding is paused until a source is selected.': 'یک تلفن مبدأ را انتخاب کنید. تا آن زمان ارسال پیام\u200cهای Bitchat متوقف است.', 'All phones: any received Bitchat message may be forwarded to Meshtastic.': 'همه تلفن\u200cها انتخاب شده\u200cاند؛ هر پیام دریافتی Bitchat ممکن است به Meshtastic ارسال شود.', 'Devices found: {count}. Tick the radio you want.': '{count} دستگاه پیدا شد. گره مورد نظر را انتخاب کنید.', 'One phone found. Tick it to choose it.': 'یک تلفن پیدا شد. برای انتخاب آن علامت بزنید.', 'Phones found: {count}. Tick the phone you want.': '{count} تلفن پیدا شد. تلفن مورد نظر را انتخاب کنید.', 'Select phone numbers separated by commas: ': 'شماره تلفن\u200cها را با ویرگول جدا کنید: ', 'Manual — set a transfer interval': 'دستی — تعیین فاصله ارسال', 'One-time — send new buffered messages now': 'یک\u200cبار — ارسال پیام\u200cهای جدید اکنون', 'Transfer interval in seconds (10–86400): ': 'فاصله ارسال به ثانیه (۱۰–۸۶۴۰۰): ', 'Invalid interval. Settings were not changed.': 'فاصله نامعتبر است. تنظیمات تغییر نکردند.', 'Synchronization settings applied.': 'تنظیمات همگام\u200cسازی اعمال شد.', 'Submitted: Bitchat {phone}, Meshtastic {radio}.': 'تحویل به دستگاه\u200cها: Bitchat {phone}، صف Meshtastic {radio}.', '  s — direction and synchronization mode': '  s — جهت و حالت همگام\u200cسازی', '  l — devices, buffers and synchronization status': '  l — دستگاه\u200cها، بافر و وضعیت همگام\u200cسازی', '  n — send new buffered messages once': '  n — ارسال یک\u200cباره پیام\u200cهای جدید بافر', '[Bitchat] {sender}: new message ({chars} chars), buffered: {size}': '[Bitchat] {sender}: پیام جدید ({chars} نویسه)، بافر: {size}', '{count} selected phones': '{count} تلفن انتخاب\u200cشده'})

FA['[Bridge] Console: s — direction and mode; n — send new messages once; b — source phones. /ch lists channels.'] = '[پل] کنسول: s — جهت و حالت؛ n — ارسال یک\u200cباره پیام\u200cهای جدید؛ b — تلفن\u200cهای مبدأ. /ch فهرست کانال\u200cها.'

FA['Manual'] = 'دستی'
FA['One-time'] = 'یک\u200cبار'

# Single-step identity decisions and two-way exchange.
FA.update({'Two-way synchronization sends messages between Bitchat and Meshtastic in both directions. Messages allowed by your source selection may reach participants on either side. Continue?': 'همگام\u200cسازی '
                                                                                                                                                                                         'دوطرفه '
                                                                                                                                                                                         'پیام\u200cها '
                                                                                                                                                                                         'را '
                                                                                                                                                                                         'بین '
                                                                                                                                                                                         'Bitchat '
                                                                                                                                                                                         'و '
                                                                                                                                                                                         'Meshtastic '
                                                                                                                                                                                         'در '
                                                                                                                                                                                         'هر '
                                                                                                                                                                                         'دو '
                                                                                                                                                                                         'جهت '
                                                                                                                                                                                         'می\u200cفرستد. '
                                                                                                                                                                                         'پیام\u200cهای '
                                                                                                                                                                                         'فرستندگان '
                                                                                                                                                                                         'مجاز '
                                                                                                                                                                                         'ممکن '
                                                                                                                                                                                         'است '
                                                                                                                                                                                         'به '
                                                                                                                                                                                         'هر '
                                                                                                                                                                                         'دو '
                                                                                                                                                                                         'طرف '
                                                                                                                                                                                         'برسند. '
                                                                                                                                                                                         'ادامه '
                                                                                                                                                                                         'می\u200cدهید؟',
 'Use this phone? [y/N]: ': 'از این تلفن استفاده شود؟ [y/N]: ',
 'Continue? [y/N]: ': 'ادامه؟ [y/N]: ',
 'Configuration': 'تنظیمات برنامه',
 ' — identity confirmation required': ' — تأیید هویت لازم است'})

FA.update({'Reset connections': 'بازنشانی اتصال\u200cها', 'Clear saved devices, phone identities and connection settings.': 'دستگاه\u200cهای ذخیره\u200cشده، هویت تلفن\u200cها و تنظیمات اتصال پاک شوند.', 'Stop the bridge and clear all saved devices, phone confirmations and synchronization settings? Pending messages in memory will be lost. Windows Bluetooth pairing is kept.': 'پل متوقف شود و دستگاه\u200cهای ذخیره\u200cشده، تأیید تلفن\u200cها و تنظیمات همگام\u200cسازی پاک شوند؟ پیام\u200cهای ارسال\u200cنشده در حافظه از دست می\u200cروند. جفت\u200cسازی بلوتوث ویندوز حفظ می\u200cشود.', 'Connections reset. Find and select your devices again.': 'اتصال\u200cها بازنشانی شدند. دوباره دستگاه\u200cها را پیدا و انتخاب کنید.', 'Both devices are connected.': 'هر دو دستگاه متصل هستند.', 'Waiting for the selected devices. See the log for connection errors.': 'در انتظار دستگاه\u200cهای انتخاب\u200cشده. خطاهای اتصال را در گزارش ببینید.', 'Phone connection failed: {reason}': 'اتصال به تلفن ناموفق بود: {reason}'})

FA.update({'Phone search timed out.': 'مهلت جستجوی تلفن به پایان رسید.'})

# Desktop conversations and relay profiles.
FA.update({'4. Bridge settings': '۴. تنظیمات پل',
 'A message must contain 1–255 UTF-8 bytes.': 'پیام باید شامل ۱ تا ۲۵۵ بایت UTF-8 باشد.',
 'Authors': 'فرستندگان',
 'Bitchat client error; retrying.': 'خطای کارخواه Bitchat؛ تلاش مجدد.',
 'Bitchat connected': 'Bitchat متصل است',
 'Bitchat participant': 'مخاطب Bitchat',
 'Change nickname': 'تغییر نام',
 'Choose a channel for the public route. Private nodes belong to the private route.': 'برای مسیر '
                                                                                      'عمومی یک '
                                                                                      'کانال '
                                                                                      'انتخاب '
                                                                                      'کنید. گره '
                                                                                      'خصوصی در '
                                                                                      'مسیر خصوصی '
                                                                                      'انتخاب '
                                                                                      'می\u200cشود.',
 'Choose a known Bitchat peer.': 'یک مخاطب شناخته\u200cشدهٔ Bitchat انتخاب کنید.',
 'Choose node': 'انتخاب گره',
 'Choose one Bitchat participant and one private Meshtastic node.': 'یک مخاطب Bitchat و یک گره '
                                                                    'Meshtastic انتخاب کنید.',
 'Choose participant': 'انتخاب مخاطب',
 'Delivered': 'تحویل شد',
 'Direction': 'جهت',
 'Failed': 'ارسال نشد',
 'Meshtastic node': 'گره Meshtastic',
 'Message': 'پیام',
 'Mode': 'حالت',
 'New nickname. Applying it performs Wipe and creates a new identity.': 'نام جدید. اعمال آن '
                                                                        'داده\u200cها را پاک '
                                                                        'می\u200cکند و هویت '
                                                                        'تازه\u200cای '
                                                                        'می\u200cسازد.',
 'Pending': 'در صف',
 'Private conversation': 'گفتگوی خصوصی',
 'Private conversations': 'گفتگوهای خصوصی',
 'Private message exceeds 255 UTF-8 bytes; it remains buffered.': 'پیام خصوصی بیش از ۲۵۵ بایت '
                                                                  'UTF-8 است و در بافر باقی '
                                                                  'می\u200cماند.',
 'Private routing requires firmware 2.5+ and the selected node public key.': 'مسیر خصوصی به '
                                                                             'میان\u200cافزار ۲٫۵ '
                                                                             'یا جدیدتر و کلید '
                                                                             'عمومی گره '
                                                                             'انتخاب\u200cشده نیاز '
                                                                             'دارد.',
 'Public chat': 'گفتگوی عمومی',
 'Read': 'خوانده شد',
 'Relay this conversation to LoRa': 'ارسال این گفتگو به LoRa',
 'Searching for Bitchat peers…': 'Bitchat ···',
 'Send': 'ارسال',
 'Sent': 'ارسال شد',
 'Starting Bitchat…': 'Bitchat ···',
 'Status': 'وضعیت',
 'Stop the client and bridge, clear chats, saved names and bindings, and create a new identity?': 'کارخواه '
                                                                                                  'و '
                                                                                                  'پل '
                                                                                                  'متوقف '
                                                                                                  'شوند، '
                                                                                                  'گفتگوها، '
                                                                                                  'نام\u200cها '
                                                                                                  'و '
                                                                                                  'پیوندهای '
                                                                                                  'ذخیره\u200cشده '
                                                                                                  'پاک '
                                                                                                  'شوند '
                                                                                                  'و '
                                                                                                  'هویت '
                                                                                                  'تازه '
                                                                                                  'ساخته '
                                                                                                  'شود؟',
 'The message queue is full.': 'صف پیام\u200cها پر است.',
 'Wipe': 'پاک\u200cسازی'})

# Independent administrator chat and bridge status.
FA.update({'Bluetooth: {state}': 'بلوتوث: {state}',
 'Connected phones: {count}': 'تلفن\u200cهای متصل: {count}',
 'Incoming Bluetooth: {state}': 'اتصال ورودی بلوتوث: {state}',
 'Known participants: {count}': 'مخاطبان شناخته\u200cشده: {count}',
 'Last activity: {time}': 'آخرین فعالیت: {time}',
 'Last error: {error}': 'آخرین خطا: {error}',
 'No activity yet': 'هنوز فعالیتی نیست',
 'Pending messages: {count}': 'پیام\u200cهای در صف: {count}',
 'Radio: {state}': 'رادیو: {state}',
 'Secure sessions: {count}': 'نشست\u200cهای امن: {count}',
 'Submitted to transport: {count}': 'تحویل به انتقال: {count}',
 'To Bitchat: {count}': 'به Bitchat: {count}',
 'To LoRa: {count}': 'به LoRa: {count}',
 'disabled': 'غیرفعال',
 'enabled': 'فعال'})

# Automatic Bitchat startup and explicit radio routes.
FA.update({'Automatic Bitchat discovery': 'کشف خودکار Bitchat',
 'Bitchat discovery starts automatically. Select a phone to restrict the relay source.': 'کشف '
                                                                                         'Bitchat '
                                                                                         'خودکار '
                                                                                         'آغاز '
                                                                                         'می\u200cشود. '
                                                                                         'انتخاب '
                                                                                         'تلفن '
                                                                                         'منبع '
                                                                                         'ارسال را '
                                                                                         'محدود '
                                                                                         'می\u200cکند.',
 'Choose a radio and route on the Bridge tab.': 'در زبانهٔ پل رادیو و مسیر را انتخاب کنید.',
 'Radio link to {name}': 'پیوند رادیویی با {name}'})

# Shared desktop roster and concise status vocabulary.
FA.update({'Ready': 'آماده', 'Not ready': 'آماده نیست', 'Running': 'در حال اجرا', 'Stopped': 'متوقف', 'Connecting…': 'در حال اتصال…', 'Stopping…': 'در حال توقف…', 'Searching…': 'در حال جستجو…', 'Online': 'متصل', 'No link': 'قطع', 'Detected': 'پیدا شد', 'No radio selected': 'انتخاب نشده', 'No conversation selected': 'انتخاب نشده', 'No phone selected': 'انتخاب نشده', 'Not confirmed': 'تأیید نشده', 'No response': 'بدون پاسخ', 'Name, ID or MAC': 'نام، شناسه یا MAC', 'Bitchat participants': 'شرکت\u200cکنندگان Bitchat', 'Name: {value}': 'نام: {value}', 'Status: {value}': 'وضعیت: {value}', 'Endpoint: {value}': 'نشانی: {value}', 'Identity: {value}': 'هویت: {value}', 'Verified': 'تأییدشده', 'Fingerprint: {value}': 'اثر انگشت: {value}'})

# Compact chat controls.
FA.update({'Journal': 'گزارش', 'Export TXT': 'خروجی TXT', 'Unable to export diagnostics.': 'ذخیره گزارش ممکن نیست.'})
FA.update({'Blocklist': 'فهرست مسدود', 'Checked participants are excluded from the bridge. Administrator chats remain available.': 'پیام‌های افراد علامت‌خورده از پل عبور نمی‌کند. گفت‌وگو با مدیر همچنان ممکن است.'})
FA.update({'1. Radio': '۱. رادیو', 'Version: {version}': 'نسخه: {version}'})

from i18n_client import extra as _client_extra
FA.update(_client_extra('fa'))

FA.update({'2. Meshtastic recipient': '۲. گیرنده Meshtastic', 'Read nodes': 'خواندن گره\u200cها', 'Name or ID': 'نام یا شناسه'})

FA.update({'Select recipient': 'گیرنده را انتخاب کنید'})
from radio_chat_text import extra as _radio_extra
FA.update(_radio_extra('fa'))

FA.update({'No saved contacts': 'مخاطب ذخیره شده\u200cای وجود ندارد', 'Choose BT, COM or Wi-Fi to find a radio': 'برای پیدا کردن رادیو، BT یا COM یا Wi-Fi را انتخاب کنید', 'Add a Briar contact in Settings': 'یک مخاطب Briar را در تنظیمات اضافه کنید', 'Waiting for nearby participants': 'در انتظار کاربران نزدیک', 'Private notes about this contact (up to 4096 UTF-8 bytes)': 'یادداشت خصوصی درباره این مخاطب (حداکثر ۴۰۹۶ بایت UTF-8)', 'Selected contacts are excluded from bridge forwarding. Administrator chats remain available.': 'فقط ارسال مجدد پل برای مخاطبان انتخابی مسدود است. گفتگوی مدیر همچنان در دسترس است.'})

FA.update({
    'Text {used}/{limit} UTF-8 bytes · tag and nickname {prefix} bytes': 'متن {used}/{limit} بایت UTF-8 · برچسب و نام مستعار {prefix} بایت',
    'Shorten text by {excess} B': 'متن را {excess} بایت کوتاه کنید',
})
