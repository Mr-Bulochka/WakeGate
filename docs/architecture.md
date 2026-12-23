# Архитектура

```mermaid
flowchart LR
    T[Telegram] --> A[AccessMiddleware] --> L[LockMiddleware] --> H[handlers] --> W[WakeService] --> S[RouterSender] -->|UDP| R[Роутер]
    A & L & W --> J[AuditLog]
```

| Модуль | Ответственность |
|---|---|
| `__main__.py` | CLI, загрузка конфигурации |
| `app.py` | composition root, polling |
| `domain.py` | `Host`, нормализация MAC |
| `config/` | схема, валидация, загрузка токена |
| `security/limits.py` | rate limit, cooldown |
| `security/totp.py` | TOTP, сессии доступа |
| `security/audit.py` | журнал событий |
| `deploy/` | автозапуск: systemd, планировщик Windows |
| `wol/packet.py`, `sender.py` | формат пакета, транспорт |
| `wol/service.py` | сценарий wake: лимиты → отправка → аудит |
| `bot/` | Telegram: доступ, сброс устаревших апдейтов, панель, обработчики, тексты |
| `logs.py` | логирование с маскированием секретов |

`wol/` и `security/` не зависят от aiogram.

`WakeService.wake` синхронный: между проверкой лимита и отправкой нет точек переключения event loop, поэтому двойное нажатие не создаёт гонку. Состояние лимитов хранится в памяти процесса, рассчитан один экземпляр на токен.
