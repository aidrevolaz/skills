# Скиллы для Claude Code

**ИИ древолазы**: [Telegram](https://t.me/aidrevolazi) · [YouTube](https://www.youtube.com/@AI-drevolaz)

| Скилл | Что делает |
|---|---|
| [google-merchant](google-merchant/SKILL.md) | Готовит интернет-магазин к Google Merchant Center: проверяет или создаёт товарный фид, сверяет его с сайтом, запрашивает недостающие данные, ведёт по шагам подключения и разбирает отклонения |

## Установка

```bash
git clone https://github.com/aidrevolaz/skills.git
mkdir -p ~/.claude/skills
cp -R skills/google-merchant ~/.claude/skills/
```

Откройте новую сессию Claude Code и напишите `/google-merchant` или обычными словами: «подключи
сайт к мерчант центру».

Скрипту проверки нужен Python 3.9 или новее, дополнительные библиотеки не нужны. Его можно
запускать и отдельно:

```bash
python3 google-merchant/scripts/check.py --site https://site.ru --feed https://site.ru/google-feed.xml
```

Правила сверены со справкой Google 23.12.2026. Google их меняет, поэтому перед внедрением проверяйте
спорные места по ссылкам в `references/`.
