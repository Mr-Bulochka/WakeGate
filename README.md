# WakeGate

[![CI](https://github.com/Mr-Bulochka/WakeGate/actions/workflows/ci.yml/badge.svg)](https://github.com/Mr-Bulochka/WakeGate/actions/workflows/ci.yml)

Telegram-панель для включения компьютеров через роутер. Одно нажатие отправляет на роутер один Wake-on-LAN пакет, дальше работают скрипты роутера. К компьютерам бот не обращается.

*Telegram control panel that sends Wake-on-LAN packets to a gateway router, which runs its own scripts. Documentation is in Russian.*

```mermaid
flowchart LR
    A[Telegram] -->|long polling| B[WakeGate]
    B -->|UDP magic packet| C[Роутер]
    C -->|скрипт роутера| D[Компьютер]
```

```
WakeGate · 192.168.88.1
┌──────────────────────────┐
│  PC-01 · 192.168.88.11   │
├──────────────────────────┤
│  PC-02 · 192.168.88.12   │
└──────────────────────────┘
```

## Возможности

- Панель на inline-кнопках, постраничная при большом числе хостов.
- Доступ по списку Telegram user ID, только в личном чате. Остальным бот не отвечает.
- Второй фактор TOTP, по желанию.
- Cooldown на хост и rate limit на пользователя.
- Журнал аудита в JSON Lines с ротацией.
- Нажатия, накопленные за время простоя или обрыва связи, отбрасываются.
- Входящие порты не нужны: используется long polling.

## Требования

- Постоянно включённая машина с доступом к роутеру и к `api.telegram.org`
- Роутер, который обрабатывает magic packet на UDP-порту: [настройка](docs/router.md)
- Токен бота: [@BotFather](https://t.me/BotFather), команда `/newbot`
- Свой Telegram user ID: например, [@userinfobot](https://t.me/userinfobot)
- IP и MAC компьютеров: `ipconfig /all` в Windows, `ip addr` в Linux

## Быстрый старт: Windows

Python не нужен.

1. Скачайте `WakeGate-windows-x64.zip` со страницы [релизов](https://github.com/Mr-Bulochka/WakeGate/releases/latest) и распакуйте.
2. Переименуйте `.env.example` в `.env`, `config.example.toml` в `config.toml`.
3. Откройте их в Блокноте и заполните: токен в `.env`, остальное в `config.toml` ([параметры](#конфигурация)).
4. Запустите `wakegate.exe` и отправьте боту `/start`.

Архив не подписан, SmartScreen может показать предупреждение. Контрольная сумма: `SHA256SUMS` в релизе.

## Быстрый старт: Docker

```sh
git clone https://github.com/Mr-Bulochka/WakeGate.git
cd WakeGate
cp .env.example .env && chmod 600 .env
cp config.example.toml config.toml
# заполнить .env и config.toml
docker compose up -d --build
```

Лог: `docker compose logs -f`. Контейнер перезапускается вместе с системой.

## Установка из исходников

Python 3.11+.

```sh
git clone https://github.com/Mr-Bulochka/WakeGate.git
cd WakeGate
```

Windows:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m pip install --no-deps --no-build-isolation -e .
copy .env.example .env
copy config.example.toml config.toml
# заполнить .env и config.toml
.venv\Scripts\python -m wakegate
```

Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
install -m 600 .env.example .env
cp config.example.toml config.toml
# заполнить .env и config.toml
.venv/bin/python -m wakegate
```

## Конфигурация

Два файла рядом с программой.

`.env`: токен бота от @BotFather.

```
WAKEGATE_TOKEN=1234567890:AAH...
```

Переменная окружения с тем же именем имеет приоритет.

`config.toml`: доступ, роутер, компьютеры.

```toml
admins = [123456789]

[router]
address = "192.168.88.1/24"

[[hosts]]
name = "PC-01"
ip = "192.168.88.11"
mac = "AA:BB:CC:DD:EE:01"
```

> [!WARNING]
> `123456789` из примера может принадлежать чужому аккаунту. Замените его на свой user ID.

| Ключ | По умолчанию | |
|---|---|---|
| `admins` | обязателен | Telegram user ID с доступом |
| `router.address` | обязателен | IP роутера с фактическим префиксом подсети, не публичный |
| `router.port` | `9` | UDP-порт |
| `router.endpoint` | `router.address` | адрес отправки, если роутер доступен через туннель |
| `hosts[].name` | обязателен | имя на кнопке, до 32 символов |
| `hosts[].ip` | обязателен | адрес компьютера в подсети роутера |
| `hosts[].mac` | обязателен | MAC для magic packet |
| `hosts[].port` | `router.port` | UDP-порт для хоста |
| `limits.host_cooldown` | `5` | интервал между пакетами на хост, с |
| `limits.requests` | `10` | запросов на пользователя за окно |
| `limits.window` | `60` | окно, с |
| `totp.enabled` | `false` | второй фактор |
| `totp.session_hours` | `12` | срок доступа после ввода кода, ч |

Изменения применяются после перезапуска. Проверка без запуска: `python -m wakegate --check`.

### TOTP

1. `python -m wakegate --new-totp` печатает строку для `.env` и URI для приложения-аутентификатора.
2. Строку добавьте в `.env`, секрет или URI в аутентификатор.
3. В `config.toml`: `[totp]`, `enabled = true`.

Панель открывается после отправки боту текущего кода. Секрет общий для всех `admins`. Часы машины должны быть синхронизированы.

## Команды

| Параметр | |
|---|---|
| без параметров | запуск |
| `--check` | проверить настройки, не запуская бота |
| `--new-totp` | новый секрет TOTP |
| `--home DIR` | каталог с `config.toml`, `.env` и `logs/`, по умолчанию текущий |

В архиве для Windows вместо `python -m wakegate` используется `wakegate.exe`.

Панель открывается командой `/start`. На один токен должен работать один экземпляр.

Лог: `logs/wakegate.log`, аудит: `logs/audit.jsonl`.

## Автозапуск

Windows, PowerShell от имени администратора, из папки WakeGate:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\autostart.ps1
```

Задача планировщика стартует при загрузке без входа пользователя и в течение минуты поднимает упавший процесс. Удаление: тот же скрипт с `-Remove`.

Linux, проект в `/opt/wakegate`:

```sh
sudo useradd --system --shell /usr/sbin/nologin wakegate
sudo git clone https://github.com/Mr-Bulochka/WakeGate.git /opt/wakegate
cd /opt/wakegate
sudo python3 -m venv .venv
sudo .venv/bin/python -m pip install -r requirements.txt
sudo .venv/bin/python -m pip install --no-deps --no-build-isolation .
sudo install -d -o wakegate -m 700 logs
sudo install -o wakegate -m 600 .env.example .env
sudo install -o wakegate -m 600 config.example.toml config.toml
# заполнить .env и config.toml
sudo cp deploy/wakegate.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now wakegate
```

## Контракт с роутером

- Одна команда: одна UDP-датаграмма unicast на `router.address`, payload 102 байта (`FF`×6 + MAC×16).
- Хост определяется по MAC в payload либо по dst-port, если задан `hosts[].port`.
- `hosts[].ip` в пакет не входит.
- `sent` означает передачу датаграммы сетевому стеку. Подтверждения доставки в UDP нет.
- Magic packet не аутентифицирован: порт должен быть открыт только для машины с WakeGate. Правила файрвола и WireGuard: [docs/router.md](docs/router.md).

## Если не работает

| Симптом | Проверить |
|---|---|
| Бот не отвечает на `/start` | Процесс запущен; user ID есть в `admins`; чат личный. Отказы видны в `logs/audit.jsonl` как `denied` |
| `token rejected by Telegram` | Токен в `.env`. После перевыпуска в @BotFather старый не действует |
| `Telegram is unavailable` | Доступ к `api.telegram.org`. Бот повторяет попытки сам |
| `Conflict` в логе | Запущен второй экземпляр с тем же токеном |
| `sent`, но компьютер не включился | Счётчик правила на роутере ([docs/router.md](docs/router.md)). Не растёт: порт, файрвол или адрес роутера. Растёт: скрипт роутера, MAC или Wake-on-LAN в BIOS и драйвере сетевой карты |
| `send failed` | Маршрут до роутера, туннель. Причина в `logs/wakegate.log` |
| `cooldown`, `Rate limit` | Сработали `limits` |
| Код TOTP не подходит | Часы машины и телефона; код одноразовый |

## Разработка

```sh
python -m pip install -e ".[dev]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
```

`tests/test_e2e.py` запускает реальный процесс против локальной имитации Bot API и UDP-приёмника вместо роутера. Токен и интернет не нужны.

- [Настройка роутера](docs/router.md)
- [Архитектура](docs/architecture.md)
- [Модель угроз](docs/security.md)
- [Сообщить об уязвимости](SECURITY.md)
- [История изменений](CHANGELOG.md)

## Лицензия

[MIT](LICENSE)
