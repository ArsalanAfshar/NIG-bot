---
title: Omni Bot
emoji: 🎨
colorFrom: indigo
colorTo: blue
sdk: gradio
sdk_version: 4.44.1
app_file: omni_bot/app.py
pinned: false
short_description: ربات تلگرام ویرایش تصویر Omni (ZeroGPU)
suggested_hardware: zero-a10g
---

# ربات ویرایش تصویر Omni (Qwen-Image 2.1)

ربات تلگرام برای ویرایش عکس با مدل **Qwen-Image 2.1 Uncensored Omni** از Space زیر:
[jamaltan32/qwen-image-21-uncensored-omni](https://huggingface.co/spaces/jamaltan32/qwen-image-21-uncensored-omni)

## امکانات

- **ساده:** کاربر عکس می‌فرستد و یکی از تمپلیت‌های آماده را انتخاب می‌کند.
- **حرفه‌ای:** کاربر عکس می‌فرستد، پرامپت دلخواه می‌نویسد و حالت «سریع» یا «کیفیت بالاتر» را انتخاب می‌کند.
- **تمپلیت‌ها از داخل ربات:** مدیر با دستور `/template_add` تمپلیت اضافه و با `/template_del` حذف می‌کند. نیازی به تغییر کد نیست.
- **چند اکانت HF:** توکن‌های چند اکانت را ثبت می‌کنید. ربات همیشه اکانتی را انتخاب می‌کند که سهمیه‌ی بیشتری دارد.
- **ذخیره‌ی پایدار:** توکن‌ها، تمپلیت‌ها و دسترسی مدیر در یک Dataset خصوصی و رمزنگاری‌شده ذخیره می‌شوند و بعد از Restart و به‌روزرسانی باقی می‌مانند.
- **رابط ساده برای کاربر:** کاربر عادی هیچ دستور مدیریتی نمی‌بیند.

> ⚠️ **هشدار مهم:** این مدل فیلتر خروجی ندارد و فقط برای **۱۸+** است. تولید محتوای جنسی درباره‌ی افراد زیر سن قانونی و ساخت تصویر از افراد واقعی بدون رضایت آن‌ها ممنوع است. مجوز مدل **تحقیقاتی و غیرتجاری** است (Qwen Research License). ربات را فقط برای خودتان و افرادی که می‌شناسید باز بگذارید.

---

## Endpoint مدل (تأییدشده از خود Space)

مقادیر زیر از `https://jamaltan32-qwen-image-21-uncensored-omni.hf.space/gradio_api/info`
خوانده شده‌اند (همان چیزی که صفحه‌ی **Use via API** نشان می‌دهد):

- نام endpoint: **`/generate`** (پیش‌فرض `OMNI_API_NAME=/generate`). این Space یک
  endpoint آماده‌سازی روی CPU هم دارد (`/prepare`) که ربات لازمش ندارد.
- فراخوانی با ورودی‌های **اسم‌دار** انجام می‌شود:
  `POST {OMNI_SPACE_BASE}/gradio_api/call/v2/generate` با بدنه‌ی
  `{"prompt": "...", "image": <فایل یا null>, "mode": "...", "negative_prompt": " ", "size": "Square 1:1 (1024x1024)"}`.
  بقیه‌ی پارامترهای Space (`steps`، `true_cfg_scale`، `seed`) اختیاری‌اند و Space خودش
  مقدار پیش‌فرض حالت انتخاب‌شده را می‌گذارد.
- برچسب‌های حالت: `Turbo - 8 steps (fast)` و `Quality - 35 steps (slower)`.
- خروجی: یک تصویر (`ImageData` با `url`) که از رویداد `complete` خوانده و دانلود می‌شود.
- احراز هویت: هدر **`X-HF-Authorization: Bearer <token>`**؛ پروکسی Hugging Face این هدر را
  می‌خواند و حذف می‌کند، پس سهمیه‌ی ZeroGPU همان اکانت شمرده می‌شود ولی توکن به کد Space
  نمی‌رسد. (هدر `Authorization` به کد Space می‌رسد و نباید توکن کاربر در آن باشد.)

اگر Space مدل روزی endpoint یا نام پارامترهایش را عوض کرد، فقط `build_payload` در
`omni_bot/client.py` را اصلاح کنید و در صورت لزوم `OMNI_API_NAME` را در Secrets عوض کنید.

## ساختار فایل‌ها

| فایل | کاربرد |
|---|---|
| `omni_bot/app.py` | نقطه‌ی ورود Space؛ صفحه‌ی وضعیت و اجرای ربات در نخ پس‌زمینه |
| `omni_bot/bot.py` | ربات تلگرام (aiogram): عکس، تمپلیت، پرامپت، حالت، دستورات مدیر |
| `omni_bot/client.py` | ارتباط با Space مدل (آپلود، اجرا، دریافت نتیجه، دانلود) |
| `omni_bot/router.py` | انتخاب اکانت با بیشترین سهمیه و چرخش در صورت اتمام سهمیه |
| `omni_bot/store.py` | ذخیره‌ی رمزنگاری‌شده‌ی توکن‌ها، ادمین‌ها و تمپلیت‌ها |
| `omni_bot/commands.py` | متن پیام‌ها و منطق خالص دستورات |
| `omni_bot/config.py` | خواندن تنظیمات از Secrets |
| `requirements.txt` | وابستگی‌ها (در ریشه‌ی مخزن) |

---

## راه‌اندازی (قدم‌به‌قدم)

هر مرحله یک **بررسی موفقیت** دارد. قبل از رفتن به مرحله‌ی بعد آن را انجام دهید.

### مرحله ۱: ساخت ربات تلگرام جدید

۱. در تلگرام به `@BotFather` بروید و `/newbot` را بزنید.
۲. یک نام و یک username (با پایان `bot`) انتخاب کنید.
۳. توکنی که BotFather می‌دهد را نگه دارید. **آن را در چت یا گیت نفرستید.**

✅ **بررسی:** BotFather پیام «Done! Congratulations» و توکن را نشان دهد.

### مرحله ۲: ساخت Dataset خصوصی برای ذخیره‌ی داده‌ها

۱. در Hugging Face روی **New → Dataset** بزنید. نام مثلاً `PhotoEdit` را بگذارید و **Private** را انتخاب کنید (یا در cmd: `hf repos create Arsalan8787/PhotoEdit --repo-type dataset --private`).
۲. یک توکن HF با دسترسی **Write** بسازید (Settings → Access Tokens). این توکن را در Secrets به‌نام `STORE_HF_TOKEN` قرار می‌دهیم.

✅ **بررسی:** صفحه‌ی Dataset با برچسب Private باز شود.

### مرحله ۳: ساخت کلید رمزنگاری و رمز مدیر

۱. یک رشته‌ی تصادفی طولانی بسازید. در PowerShell:
```
python -c "import secrets; print(secrets.token_urlsafe(48))"
```
۲. این مقدار را به‌عنوان `TOKEN_ENCRYPTION_KEY` ذخیره کنید. **این کلید را هرگز عوض نکنید** مگر اینکه بخواهید همه‌ی توکن‌ها را دوباره وارد کنید.
۳. یک رمز مدیر دلخواه بسازید و آن را `ADMIN_SECRET` بنامید.

✅ **بررسی:** دو مقدار را جایی امن ذخیره کرده باشید (نه در چت).

### مرحله ۴: ساخت Space جدید (ZeroGPU)

> **نکته مهم درباره‌ی هزینه:** ساخت Space با SDK **Gradio** روی سخت‌افزار **CPU basic** برای حساب‌های رایگان
> دیگر رایگان نیست و به اشتراک PRO یا پرداخت نیاز دارد. اما هر حساب شخصی رایگانِ «سالم»
> (ایمیل تأییدشده و قدیمی‌تر از ۳۰ روز) می‌تواند **تا ۲ Space روی ZeroGPU** را رایگان اجرا کند.
> پس این ربات را روی **ZeroGPU** می‌سازیم؛ در این حالت خودِ Space به GPU نیاز ندارد و
> سهمیه‌ی GPU هم مصرف نمی‌شود (تابع `@spaces.GPU` در `omni_bot/app.py` عمداً بی‌استفاده است
> و فقط برای اینکه ZeroGPU هنگام بالا آمدن، Space را رد نکند).

۱. در Hugging Face روی **New Space** بزنید. نام مثلاً `PhotoEdit` را بگذارید.
۲. SDK را **Gradio** انتخاب کنید و در بخش Hardware گزینه‌ی **ZeroGPU** را انتخاب کنید
   (نام فنی‌اش `zero-a10g` است).
۳. فایل‌های این مخزن را در Space بگذارید. ساختار باید در ریشه‌ی Space این‌گونه باشد:
```
README.md          ← همین فایل (با بخش YAML بالای آن)
requirements.txt
omni_bot/          ← کل پوشه‌ی omni_bot
```
   ساده‌ترین راه: از ویندوز در پوشه‌ی همین مخزن دستور `hf upload` را بزنید (بخش «ارسال سریع از ویندوز»).
۴. **قبل از Restart**، در Space به **Settings → Variables and secrets** بروید و این مقادیر را به‌صورت **Secret** اضافه کنید:

| نام | مقدار |
|---|---|
| `BOT_TOKEN` | توکن ربات از BotFather |
| `ADMIN_SECRET` | رمز مدیر |
| `TOKEN_ENCRYPTION_KEY` | کلید رمزنگاری |
| `STORE_HF_TOKEN` | توکن Write برای Dataset |
| `STORE_DATASET` | مثلاً `Arsalan8787/PhotoEdit` |

۵. اختیاری: `OMNI_RESERVE_SECONDS` (پیش‌فرض ۱۲۰)، `OMNI_API_NAME` (پیش‌فرض `/generate`)، `OMNI_SIZE` (پیش‌فرض `Square 1:1 (1024x1024)`) و `OMNI_NEGATIVE_PROMPT` (پیش‌فرض یک فاصله).
۶. Space را **Restart** کنید (Settings → Restart) تا Secretها و کد اعمال شوند.

✅ **بررسی:** Space وضعیت **Running** بگیرد و صفحه‌ی آن «وضعیت ربات: در حال راه‌اندازی» یا «متوقف شد» (بدون خطا) نشان دهد. اگر خطا دیدید، متن آن را در صفحه ببینید.

> اگر هنگام ساخت Space پیام پرداخت/402 گرفتید، یعنی حساب HF شما شرط «سالم بودن» (ایمیل تأییدشده و
> حداقل ۳۰ روز از ساخت حساب) را ندارد یا سهمیه‌ی ۲ Space رایگان ZeroGPU پر شده است. در آن صورت
> باید اشتراک PRO بگیرید یا از حساب قدیمی‌تر استفاده کنید.
>
> اگر Space را قبلاً (روی CPU basic) ساخته‌ای و پیام 402 گرفته‌ای، لازم نیست از اول بسازی: در همان
> Space به Settings → Hardware برو و **ZeroGPU** را انتخاب کن (یا در cmd:
> `hf spaces settings <user>/<space> --hardware zero-a10g`).

### مرحله ۵: فعال‌سازی مدیر

۱. در تلگرام به ربات خود پیام `/start` بدهید.
۲. بفرستید: `/admin <رمز مدیر>`

✅ **بررسی:** ربات راهنمای مدیر (شامل بخش «بخش مدیریت») را نشان دهد. منوی دستورات (کنار کادر پیام) هم بخش مدیریت را نشان دهد.

### مرحله ۶: تنظیم Endpoint مدل (مهم)

این مرحله را یک بار انجام دهید تا مطمئن شوید ربات با Space درست صحبت می‌کند.

۱. آدرس `https://jamaltan32-qwen-image-21-uncensored-omni.hf.space/gradio_api/info` را باز کنید (یا در صفحه‌ی Space روی **Use via API** بزنید).
۲. نام endpoint را ببینید (اکنون `/generate` است و `OMNI_API_NAME` همین است).
۳. اگر نام عوض شده بود، در Secrets مقدار `OMNI_API_NAME` را تغییر دهید.
۴. اگر نام پارامترها عوض شد، فقط `build_payload` در `client.py` را مطابق آن اصلاح کنید.

✅ **بررسی:** در تست مرحله‌ی ۹، تصویر خروجی برگردد و پیام خطای «پاسخ نامنتظره» یا «خطای Space» نیاید.

### مرحله ۷: افزودن توکن‌های HF

۱. هر اکانت HF که می‌خواهید استفاده کنید، یک توکن با دسترسی **Read** بسازد.
۲. در ربات بفرستید: `/addtokens` و سپس توکن‌ها را هر کدام در یک خط.
   (یا تک‌به‌تک: `/addtoken hf_...`)

✅ **بررسی:** پیام «افزوده شد: N» را ببینید. با `/tokens` فهرست توکن‌ها و سهمیه‌ی هرکدام (مثلاً `300s`) نمایش داده شود.

### مرحله ۸: افزودن تمپلیت‌ها

۱. نمونه:
```
/template_add عکس انیمه | anime style portrait, soft light, detailed
```
۲. بعد از ساخت چند تمپلیت، با `/templates` فهرست را ببینید.

✅ **بررسی:** پیام «تمپلیت N ثبت شد» و در `/templates` تمپلیت جدید دیده شود.

### مرحله ۹: تست نهایی

۱. با یک عکس کوچک، از تمپلیت استفاده کنید: عکس بفرستید ← یکی از دکمه‌های تمپلیت را بزنید.
۲. با یک عکس، پرامپت دلخواه بفرستید: عکس ← «پرامپت دلخواه» ← متن ← «سریع».
۳. بعد از تولید، `/tokens` را بزنید و سهمیه‌ی کم‌شده را ببینید.

✅ **بررسی:** تصویر خروجی به‌صورت فایل JPG برسد و سهمیه‌ی یک اکانت کم شده باشد.

### مرحله ۱۰: بررسی پایداری

۱. Space را **Restart** کنید (Settings → Restart).
۲. بعد از راه‌اندازی، `/tokens` و `/templates` را بزنید.
۳. در Dataset، فایل `omni_store.enc.json` را ببینید.

✅ **بررسی:** توکن‌ها، تمپلیت‌ها و دسترسی مدیر بعد از Restart باقی باشند.

---

## ارسال سریع از ویندوز (cmd) به Space

بعد از ساخت Space در مرحله ۴، هر بار که کد در شاخه‌ی `main` گیت‌هاب عوض شد، با این دستورها
تغییرات را مستقیم به Space بفرست. فقط **یک بار** پیش‌نیازها را نصب کن:

```bat
pip install -U huggingface_hub
hf auth login
```

(`hf auth login` یک کد یک‌بارمصرف می‌دهد؛ در مرورگر بازش کن و وارد حساب HF شو. اگر توکن داری:
`hf auth login --token hf_...` — توکن را در چت یا گیت نگذار.)

بعد در cmd داخل پوشه‌ی مخزن (مثلاً `cd /d C:\Users\Arsalan\NIG-bot`) این را بزن:

**گام ۱ — اگر Space یا Dataset را هنوز نساخته‌ای** (اگر ساخته‌ای، از گام ۲ شروع کن):

```bat
hf repos create Arsalan8787/PhotoEdit --type space --sdk gradio --flavor zero-a10g --public
hf repos create Arsalan8787/PhotoEdit --repo-type dataset --private
```

حتماً برای Space، `--flavor zero-a10g` را بده؛ بدون آن سخت‌افزار `cpu-basic` انتخاب می‌شود که برای حساب رایگان
خطای پرداخت (402) می‌دهد. اگر Space را قبلاً روی `cpu-basic` ساخته‌ای، فقط سخت‌افزارش را عوض کن:

```bat
hf spaces settings Arsalan8787/PhotoEdit --hardware zero-a10g
```

(معادلش در وب: Space → Settings → Hardware → ZeroGPU.)

**گام ۲ — Secretها** (یا از وب: Space → Settings → Variables and secrets):

```bat
hf spaces secrets add Arsalan8787/PhotoEdit -s BOT_TOKEN=... -s ADMIN_SECRET=... -s TOKEN_ENCRYPTION_KEY=... -s STORE_HF_TOKEN=... -s STORE_DATASET=Arsalan8787/PhotoEdit
```

**گام ۳ — فرستادن کد از `main` به Space:**

```bat
git pull
hf upload Arsalan8787/PhotoEdit . . --repo-type=space --exclude ".cache*" --exclude "*.venv*" --exclude "*__pycache__*" --exclude "*.pyc" --exclude "*pytest_cache*" --commit-message "deploy from GitHub main"
```

- آرگومان اول (`Arsalan8787/PhotoEdit`) نام Space است؛ اگر نام دیگری گذاشتی عوضش کن.
- اگر خطای `cannot update files under a '.cache/' folder` گرفتی، یعنی اشتباهی از پوشه‌ای
  آپلود می‌کنی که `.cache` دارد (مثلاً `C:\Users\Arsalan`). از داخل پوشه‌ی مخزن
  (`cd /d C:\Users\Arsalan\NIG-bot`) آپلود کن؛ `--exclude ".cache*"` هم آن پوشه را کنار می‌گذارد.
- آرگومان دوم و سوم (`. .`) یعنی «همه‌ی این پوشه را در ریشه‌ی Space بگذار». (ریشه‌ی این مخزن = ریشه‌ی Space.)
- پوشه‌ی `.git` خودکار کنار گذاشته می‌شود (نیازی به `--exclude ".git*"` نیست؛ آن حتی `.gitignore` را هم حذف می‌کرد).
- `.env` هم به‌خاطر `.gitignore` فرستاده نمی‌شود؛ توکن‌ها فقط در Secrets خود Space باشند.
- بعد از هر آپلود، Space خودش دوباره build می‌شود. اگر Secret اضافه/عوض کردی، یک بار
  **Settings → Restart** بزن (یا `hf spaces restart Arsalan8787/PhotoEdit`).
- اگر خواستی فقط یک فایل را بفرستی:
  `hf upload Arsalan8787/PhotoEdit omni_bot/app.py omni_bot/app.py --repo-type=space`
- وضعیت و لاگ Space:
  ```bat
  hf spaces info Arsalan8787/PhotoEdit
  hf spaces logs -f Arsalan8787/PhotoEdit
  ```

> اگر خطای ۴۰۲/پرداخت گرفتی یعنی حساب HF شرط ساخت/اجرای Space روی ZeroGPU را ندارد (بخش مرحله ۴ را ببین).

---

## نکات مهم

- **تنظیم سهمیه‌ی رزرو:** `OMNI_RESERVE_SECONDS` مقدار سهمیه‌ای است که قبل از هر تولید از یک اکانت کافی می‌دانیم. اگر مدل زمان بیشتری مصرف می‌کند، مقدار را بالا ببرید. بعد از چند تولید، مصرف واقعی را از `/tokens` ببینید و مقدار را تنظیم کنید.
- **پیام «ظرفیت تمام شده»:** یعنی هیچ اکانتی سهمیه‌ی کافی ندارد. به سهمیه‌ی ریست‌شونده (حدود ۲۴ ساعت) یا افزودن توکن جدید نیاز است.
- **Space مدل به‌روز شود:** اگر نام endpoint یا ورودی‌ها در Space تغییر کرد، مراحل ۶ را تکرار کنید.
- **کلید رمزنگاری:** اگر `TOKEN_ENCRYPTION_KEY` عوض شود، ربات داده‌ها را باز نمی‌کند و ذخیره متوقف می‌شود تا داده‌ها از بین نروند.
- **توکن‌های فاش‌شده:** اگر توکنی را جایی فرستاده‌اید، آن را در HF باطل (revoke) کنید و توکن جدید بسازید.
- **Heartbeat:** اگر Space بعد از مدتی بیکاری خواب برود، از یک سرویس پینگ رایگان (مثل UptimeRobot) برای آدرس Space استفاده کنید.
- **مجوز:** مدل تحت Qwen Research License است و برای استفاده‌ی تجاری مناسب نیست.
- **آواتار ربات:** تصویر `assets/bot_profile.png` در مخزن قبلی وجود نداشت و لازم هم نیست. در این مخزن پسوند `.png` نادیده گرفته نشده است، پس در صورت نیاز می‌توانید آن را معمولی کامیت کنید؛ اما ساده‌ترین راه این است که آواتار را مستقیماً در @BotFather (Edit Bot → Profile Photo) آپلود کنید.
