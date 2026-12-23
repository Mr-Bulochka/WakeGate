# Архитектура

```
Telegram ── long polling ── AccessMiddleware ── handlers ── WakeService ── RouterSender ── UDP ── роутер
                                  │                             │
                                  └────────── AuditLog ─────────┘
```

| Модуль | Ответственность |
|---|---|
| `__main__.py` | CLI, загрузка конфигурации |
| `app.py` | composition root, polling |
| `domain.py` | `Host`, нормализация MAC |
| `config/` | схема, валидация, загрузка токена |
| `security/limits.py` | rate limit, cooldown |
| `security/audit.py` | журнал событий |
| `wol/packet.py`, `sender.py` | формат пакета, транспорт |
| `wol/service.py` | сценарий wake: лимиты → отправка → аудит |
| `bot/` | Telegram: доступ, сброс устаревших апдейтов, панель, обработчики, тексты |
| `logs.py` | логирование с маскированием секретов |

`wol/` и `security/` не зависят от aiogram.

`WakeService.wake` синхронный: между проверкой лимита и отправкой нет точек переключения event loop, поэтому двойное нажатие не создаёт гонку. Состояние лимитов хранится в памяти процесса, рассчитан один экземпляр на токен.
