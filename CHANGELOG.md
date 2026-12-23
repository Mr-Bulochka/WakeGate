# История изменений

Формат: [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/), версии по [SemVer](https://semver.org/lang/ru/).

## [1.2.0]

### Добавлено

- Архив для Windows, не требующий Python.
- `--init`: создание `.env` и `config.toml` в диалоге. При первом запуске в терминале открывается сам.
- Dockerfile и `compose.yaml`.
- README: быстрый старт и раздел «Если не работает».

## [1.1.0]

### Добавлено

- Второй фактор TOTP, по желанию.
- `router.endpoint`: отправка через туннель.
- Автозапуск: systemd и планировщик Windows.
- `--check` и `--new-totp`.
- Файл `logs/wakegate.log`.
- Инструкция по файрволу и WireGuard для MikroTik.
- CodeQL и Dependabot.

### Изменено

- `requirements.lock` переименован в `requirements.txt`.

## [1.0.0]

### Добавлено

- Telegram-панель: отправка Wake-on-LAN пакета на роутер по нажатию кнопки.
- Доступ по списку user ID, cooldown на хост, rate limit на пользователя.
- Журнал аудита с ротацией, маскирование токена в логах.
- Сброс устаревших нажатий при старте и после ошибок связи.
