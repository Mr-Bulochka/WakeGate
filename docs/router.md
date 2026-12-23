# Настройка роутера

Magic packet не аутентифицирован: роутер выполнит скрипт для любого, кто отправит пакет на нужный порт. Доступ к порту ограничивает файрвол.

В примерах: роутер `192.168.88.1`, машина с WakeGate `192.168.88.10`, порт `9`. Команды для MikroTik RouterOS 7. Перед изменениями сохраните конфигурацию (`/export`) и включите Safe Mode.

## Файрвол

Закрепите адрес машины с WakeGate (static lease в DHCP). Порт открыт только для неё:

```routeros
/ip firewall filter
add chain=input action=accept protocol=udp dst-port=9 src-address=192.168.88.10 comment="WakeGate"
add chain=input action=drop protocol=udp dst-port=9 comment="WakeGate: drop others"
```

- Оба правила должны стоять в этом порядке, выше правил `input`, которые принимают трафик из LAN, и выше общих правил `drop`.
- `add` ставит правило в конец. В стандартной конфигурации MikroTik последним идёт общий `drop`, поэтому к каждой команде `add` добавьте `place-before=[find comment="defconf: drop all not coming from LAN"]`. Порядок правил между собой сохранится.
- Если скрипт запускается от уже существующего правила для этого порта, добавьте `src-address` в него, а `drop` поставьте сразу после.
- Если у хостов свои порты (`hosts[].port`), перечислите все: `dst-port=9,40002`.

Проверка: после нажатия кнопки растёт счётчик первого правила, а пакет с другого устройства увеличивает счётчик второго.

```routeros
/ip firewall filter print stats where comment~"WakeGate"
```

Устройство в той же сети может подделать адрес отправителя. Если это существенно, используйте туннель.

## WireGuard

Порт WOL принимается только из туннеля, отправитель подтверждён ключом.

Роутер:

```routeros
/interface wireguard add name=wg-wakegate listen-port=13231
/interface wireguard peers add interface=wg-wakegate public-key="<публичный ключ машины с WakeGate>" allowed-address=10.77.0.2/32
/ip address add address=10.77.0.1/30 interface=wg-wakegate
/ip firewall filter
add chain=input action=accept protocol=udp dst-port=13231 src-address=192.168.88.10 comment="WakeGate: tunnel"
add chain=input action=accept protocol=udp dst-port=9 in-interface=wg-wakegate comment="WakeGate"
add chain=input action=drop protocol=udp dst-port=9 comment="WakeGate: drop others"
```

Эти правила заменяют правила из предыдущего раздела, требования к порядку те же. Без `place-before` стандартный файрвол отбросит пакеты из туннеля: `wg-wakegate` не входит в список `LAN`. Публичный ключ роутера: `/interface wireguard print`.

Машина с WakeGate:

```ini
[Interface]
PrivateKey = <приватный ключ машины с WakeGate>
Address = 10.77.0.2/30

[Peer]
PublicKey = <публичный ключ роутера>
Endpoint = 192.168.88.1:13231
AllowedIPs = 10.77.0.1/32
```

`config.toml`: `address` остаётся адресом в LAN, пакеты уходят на `endpoint`. Он должен быть адресом самого роутера вне подсети LAN.

```toml
[router]
address = "192.168.88.1/24"
endpoint = "10.77.0.1"
```

Туннель должен подниматься автоматически вместе с системой: без него пакеты до роутера не дойдут.
