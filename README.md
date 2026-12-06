# 90 KUN INTIZOM - Telegram bot

Kundalik daftar-kitobchaning bot versiyasi.

## Ishga tushirish
1. Telegramda @BotFather ga /newbot yozing, tokenni oling.
2. `pip install -r requirements.txt`
3. `export BOT_TOKEN=...` (ixtiyoriy: `TZ_NAME`, `DB_PATH`)
4. `python bot.py`
5. Botga /start yozing: boshlanish sanasi, garov, ibodat minimumi, dori vaqti, chekish limiti, imzo.

Doimiy ishlashi uchun VPS / Railway / Render da `python bot.py` ni 24/7 ishga tushiring
(botda eslatmalar bor, shuning uchun jarayon o'chmasligi kerak).

## Qanday ishlaydi
- Kun soat 04:00 da almashadi (01:30 da yotadigan kunlar uchun).
- Har kuni xabarlar: ertalab karta, fokus, dori, kechki sayr, kechki belgilash (zaryaddan 40 daq oldin), zaryad, 03:00 oxirgi ogohlantirish.
- 9 ta odat tugmalari, tasdiqlash 2 bosqichli. Tasdiqlangandan keyin o'zgarmaydi.
- 9/9 = yashil. Aks holda qizil: urinish raqami +1, 1-kundan qaytadan, garov eslatmasi, sabab jurnali.
- Tasdiqlanmasa, 04:00 da kun avtomatik yopiladi (9/9 belgilangan bo'lsa yashil, aks holda qizil).
- Hisobot beruvchi: /hisobot dagi havolani yuboring, hisobotlar unga avtomatik boradi.
- Haftalik sharh (7, 14, ... kun), oylik sharh (30, 60), yakuniy sharh (90).
- Tizimni o'zgartirish (/sozlamalar, /limit) faqat yakshanba yoki sharh kunida.

## Buyruqlar
/bugun /belgi /vazifa /vazifa_bugun /xarajat /xarajatlar /jamgarma /chekish /dori /keyinga
/holat /jadval /qoidalar /jurnal /hisobot /sharh /limit /sozlamalar /yordam
