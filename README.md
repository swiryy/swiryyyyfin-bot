# swiryyyyfin_bot — особистий фінансовий бот на Samsung S24 Ultra 📱

Бот допомагає контролювати доходи (стипендія 4 000 грн + ворк у ТГ 1–2к/міс) і витрати (Нон Стоп, шавуха, піца, база), щоб за **3 місяці** назбирати **12 000 грн** на Samsung S24 Ultra.

## 1. Деплой через GitHub + VPS (як сайт, через PM2)

### Крок 1. Створи приватний репозиторій на GitHub
Зайди на https://github.com/new → назва `swiryyyyfin-bot` → обери **Private** → натисни **Create repository** (без README/gitignore).

### Крок 2. Запуш код із ПК (PowerShell у папці `swiryyyykh-bot`)
```powershell
cd "c:\Users\eldou\Downloads\сайт\swiryyyykh-bot"
git remote add origin https://github.com/swiryy/swiryyyyfin-bot.git
git branch -M main
git push -u origin main
```
*(Файл `.env` з токеном автоматично ігнорується через `.gitignore` — на GitHub не потрапить.)*

### Крок 3. Запусти на VPS (через Termius)
```bash
sudo apt update && sudo apt install -y python3 python3-venv git
sudo mkdir -p /opt/swiryyyyfin-bot && sudo chown $USER:$USER /opt/swiryyyyfin-bot
git clone https://github.com/swiryy/swiryyyyfin-bot.git /opt/swiryyyyfin-bot
cd /opt/swiryyyyfin-bot

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

cp .env.example .env
nano .env
```
У `.env` встав `BOT_TOKEN` і свій `ALLOWED_USER_ID` (дізнаєшся командою `/myid` у боті).

Далі запусти 24/7 через **PM2** (як і сайт):
```bash
pm2 start ecosystem.config.cjs
pm2 save
```
*(Або через `systemd` — файл `swiryyyykh-bot.service` теж у папці.)*

### Крок 4. Як оновлювати бота потім (за 5 секунд)
1. На ПК: `git add . && git commit -m "update" && git push`
2. На VPS:
```bash
cd /opt/swiryyyyfin-bot && git pull && .venv/bin/pip install -r requirements.txt && pm2 restart swiryyyyfin-bot
```

---

## 2. Локальний запуск на Windows (для тесту)
Просто запусти `run_local.bat`.
