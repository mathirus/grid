# GridMaster v2.0 - Grid Trading Bot

## Descripcion
Bot de grid trading para Binance que opera automaticamente comprando y vendiendo en niveles de precio predefinidos. Incluye dashboard web, comandos interactivos de Telegram y resumen diario automatico.

## Guia rapida - Instalacion y ejecucion

### Requisitos
- Python 3.10+
- MySQL (via XAMPP en Windows o `mysql-server` en Linux)

### 1. Clonar el repositorio
```bash
git clone https://github.com/mathirus/grid.git
cd grid
```

### 2. Instalar dependencias
```bash
pip install -r requirements.txt
```

### 3. Crear la base de datos MySQL
```bash
# Linux:
sudo mysql -e "CREATE DATABASE gridbot; CREATE USER 'gridbot'@'localhost' IDENTIFIED BY 'gridbot_secure_2024'; GRANT ALL ON gridbot.* TO 'gridbot'@'localhost'; FLUSH PRIVILEGES;"

# Windows (XAMPP): abrir shell de MySQL y ejecutar:
# CREATE DATABASE gridbot;
# CREATE USER 'gridbot'@'localhost' IDENTIFIED BY 'gridbot_secure_2024';
# GRANT ALL ON gridbot.* TO 'gridbot'@'localhost';
# FLUSH PRIVILEGES;
```
Las tablas se crean automaticamente al iniciar el bot.

### 4. Configurar credenciales
```bash
cp .env.example .env
nano .env   # o notepad .env en Windows
```

Completar en `.env`:
```
# Binance Testnet (gratis para probar): https://testnet.binance.vision/
BINANCE_TESTNET_API_KEY=tu_key_aqui
BINANCE_TESTNET_API_SECRET=tu_secret_aqui

# Binance Produccion (dinero real): https://www.binance.com/en/my/settings/api-management
BINANCE_API_KEY=
BINANCE_API_SECRET=

# MySQL
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=gridbot
MYSQL_PASSWORD=gridbot_secure_2024
MYSQL_DATABASE=gridbot

# Telegram: crear bot con @BotFather, obtener chat_id con @userinfobot
TELEGRAM_BOT_TOKEN=tu_token
TELEGRAM_CHAT_ID=tu_chat_id

# Modo default
BOT_MODE=paper
```

### 5. Configurar el grid
Editar `config/config.yaml`:
```yaml
trading:
  symbol: "SOL/USDT"        # Par a operar
  total_investment: 600      # Capital en USDT

grid:
  type: "arithmetic"
  lower_price: 101           # Ajustar al precio actual del par
  upper_price: 107           # Rango de ~6% alrededor del precio
  num_grids: 15              # Mas grids = mas trades, menos profit cada uno
```

**IMPORTANTE:** `lower_price` y `upper_price` deben rodear el precio actual del par. Si SOL esta a $104, un rango de $101-$107 esta bien. Si el precio se mueve mucho, hay que ajustar.

### 6. Ejecutar

```bash
# Simulacion (sin dinero real) - EMPEZAR SIEMPRE CON ESTO
python run.py --paper

# Binance Testnet (dinero ficticio del exchange)
python run.py --testnet

# Produccion (dinero real - CUIDADO)
python run.py --production

# Solo ver la config sin ejecutar
python run.py --dry-run
```

### 7. Verificar que funciona
- **Dashboard**: abrir http://localhost:5000 en el navegador
- **Telegram**: enviar `/status` al bot en Telegram
- **Logs**: revisar `logs/` o la consola

---

## Comandos CLI completos

```bash
python run.py --paper                      # Paper trading (simulacion)
python run.py --testnet                    # Binance Testnet
python run.py --production                 # Produccion (dinero real)
python run.py --dry-run                    # Solo mostrar config
python run.py --paper --dashboard-port 8080  # Dashboard en puerto 8080
python run.py --paper --no-dashboard       # Sin dashboard web
python run.py --paper --log-level DEBUG    # Logs detallados
python run.py --config /ruta/config.yaml   # Config alternativa
```

## Comandos de Telegram

| Comando | Descripcion |
|---------|-------------|
| `/status` | Estado rapido: precio, P&L, trades, ordenes activas, uptime |
| `/stats` | Estadisticas detalladas: win rate, profit factor, drawdown |
| `/trades` | Ultimos 5 trades con precios y profit |
| `/grid` | Visualizacion ASCII del grid con ordenes activas |
| `/help` | Lista de comandos |

## Dashboard Web

Acceder en `http://localhost:5000` (o el puerto configurado).

Secciones:
- **Header**: modo, estado (verde/rojo/amarillo), symbol, uptime
- **Cards**: precio actual, P&L, trades, win rate, drawdown, valor portfolio
- **Grafico grid**: niveles del grid con precio actual
- **Grafico profit/hora**: barras verdes/rojas por hora
- **Tabla trades**: ultimos 20 trades con profit
- **Config**: configuracion actual (readonly)

Se actualiza automaticamente cada 10 segundos.

## API REST (para integraciones)

| Endpoint | Descripcion |
|----------|-------------|
| `GET /api/status` | Estado del bot (running, paused, mode, symbol, precio, uptime) |
| `GET /api/metrics` | Metricas completas (P&L, win rate, drawdown, etc) |
| `GET /api/trades` | Ultimos trades de las 24h |
| `GET /api/grid` | Grid levels + precio actual + ordenes activas |
| `GET /api/hourly` | Profit por hora (24h) |
| `GET /api/config` | Configuracion actual (sin API keys) |

---

## Deploy en VPS Linux (Ubuntu/Debian)

### Instalacion
```bash
# Instalar dependencias del sistema
sudo apt update && sudo apt install -y python3 python3-pip python3-venv mysql-server git

# Crear base de datos
sudo mysql -e "CREATE DATABASE gridbot; CREATE USER 'gridbot'@'localhost' IDENTIFIED BY 'gridbot_secure_2024'; GRANT ALL ON gridbot.* TO 'gridbot'@'localhost'; FLUSH PRIVILEGES;"

# Clonar y configurar
git clone https://github.com/mathirus/grid.git
cd grid
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
nano .env  # completar credenciales
nano config/config.yaml  # ajustar grid al precio actual
```

### Correr como servicio (systemd)
```bash
sudo nano /etc/systemd/system/gridbot.service
```

Contenido:
```ini
[Unit]
Description=GridMaster Trading Bot
After=mysql.service network.target

[Service]
Type=simple
User=tu_usuario
WorkingDirectory=/home/tu_usuario/grid
ExecStart=/home/tu_usuario/grid/venv/bin/python run.py --paper
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Activar:
```bash
sudo systemctl daemon-reload
sudo systemctl enable gridbot
sudo systemctl start gridbot
```

### Comandos de gestion
```bash
sudo systemctl status gridbot       # Ver estado
sudo systemctl stop gridbot         # Parar
sudo systemctl restart gridbot      # Reiniciar
sudo journalctl -u gridbot -f       # Ver logs en vivo
sudo journalctl -u gridbot -n 100   # Ultimas 100 lineas
```

### Acceder al dashboard desde afuera
```bash
# Opcion A: Abrir puerto
sudo ufw allow 5000

# Opcion B (mas seguro): SSH tunnel desde tu PC
ssh -L 5000:localhost:5000 usuario@IP_DEL_VPS
# Luego abrir http://localhost:5000 en tu navegador
```

---

## Estructura del Proyecto

```
grid-bot/
├── src/
│   ├── bot.py                   # Orquestador principal (GridBot)
│   ├── config.py                # Configuracion (dataclasses + YAML + .env)
│   ├── exchange.py              # Wrapper de Binance via CCXT
│   ├── grid.py                  # Calculo de niveles del grid
│   ├── state.py                 # Persistencia en MySQL (SQLAlchemy)
│   ├── metrics.py               # Metricas: P&L, win rate, drawdown
│   ├── notifications.py         # Telegram notifier + DailySummaryScheduler
│   ├── trailing.py              # Trailing grid (ajuste automatico de rango)
│   ├── circuit_breaker.py       # Pausas de emergencia por volatilidad/perdida
│   ├── dashboard.py             # Dashboard web Flask (API REST + HTML)
│   ├── telegram_commands.py     # Comandos interactivos de Telegram
│   └── backtest.py              # Backtesting
├── config/
│   └── config.yaml              # Configuracion principal
├── templates/
│   └── index.html               # Dashboard HTML (dark theme, Chart.js)
├── logs/                        # Logs rotativos + trades.jsonl
├── tests/
├── run.py                       # Entry point CLI
├── requirements.txt             # Dependencias Python
├── .env                         # Credenciales (NO se sube al repo)
└── .env.example                 # Template de .env
```

## Arquitectura

### Flujo principal
```
run.py → load_config() → GridBot.__init__() → GridBot.run()
    ├── _initialize()              # Precio actual, calculo grid, verificar balance
    ├── _setup_initial_grid()      # Colocar BUY debajo y SELL arriba del precio
    ├── _notify_start()            # Notificar por Telegram
    ├── dashboard.start()          # Flask en thread daemon (:5000)
    ├── telegram_commands.start()  # Polling de comandos en thread separado
    └── _main_loop()               # Loop cada N segundos:
        ├── get_current_price()
        ├── circuit_breaker.check()
        ├── paper_check_fills()         # (solo paper mode)
        ├── _check_orders()             # Verificar fills → colocar orden inversa
        ├── _check_trailing()           # Ajustar grid si precio sale del rango
        ├── _update_metrics()           # Portfolio value, drawdown
        ├── _save_metrics_snapshot()    # Cada 15 min a MySQL
        └── daily_scheduler.run_pending()  # Resumen diario
```

### Logica de trading
1. Se divide el rango (lower_price → upper_price) en N niveles
2. Se colocan BUY orders debajo del precio actual y SELL arriba
3. Cuando una BUY se ejecuta → se coloca SELL en el nivel superior
4. Cuando una SELL se ejecuta → se coloca BUY en el nivel inferior + se registra profit
5. Profit por ciclo = (step_size / precio_promedio) - fees

## Datos disponibles del GridBot (para desarrollo)

```python
bot.metrics.get_summary()           # Dict con todas las metricas
bot.metrics.get_recent_trades(24)   # Lista de TradeMetrics ultimas 24h
bot.metrics.get_hourly_profit(24)   # Profit por hora
bot.config                          # Toda la configuracion
bot.grid_levels                     # Lista de precios del grid
bot.order_map                       # {order_id: {grid_level, side, price}}
bot.running                         # bool
bot.circuit_breaker.is_paused       # bool
bot.exchange.get_current_price(sym) # Precio actual
bot.exchange.get_balance("USDT")    # Balance
```

## Base de datos (MySQL)

### Tablas (se crean automaticamente)
- `active_orders` - Ordenes abiertas (order_id PK, symbol, side, price, quantity, grid_level, status)
- `completed_trades` - Ciclos buy-sell completados (buy/sell price, profit, fees)
- `bot_state` - Key-value store (last_shutdown, etc)
- `metrics_snapshots` - Snapshots cada 15 min (trades, profit, balance, drawdown)
- `event_logs` - Eventos con severity (info/warning/error)

### Limpiar datos para empezar de cero
```bash
mysql -u root -e "USE gridbot; DELETE FROM active_orders; DELETE FROM completed_trades; DELETE FROM bot_state; DELETE FROM metrics_snapshots; DELETE FROM event_logs;"
```

## Patrones del codigo

- Python 3.10+, type hints, dataclasses
- Logging con `logging.getLogger(__name__)`
- Configuracion en dataclasses con valores default
- TelegramNotifier usa `requests` + HTML parse_mode
- TelegramCommands usa `python-telegram-bot` v20+ (async)
- Main loop sincrono con `time.sleep(config.bot.check_interval)`
- Estado persistido en MySQL via SQLAlchemy
- Dashboard y Telegram commands corren en threads daemon

## Troubleshooting

### "Can't connect to MySQL"
- Verificar que MySQL esta corriendo
- Windows: XAMPP → Start MySQL
- Linux: `sudo systemctl start mysql`
- Verificar credenciales en `.env`

### "Duplicate entry for key 'ix_active_orders_order_id'"
- Hay datos viejos. Limpiar: `mysql -u root -e "USE gridbot; DELETE FROM active_orders;"`

### Precio fuera del rango del grid
- Si el precio esta fuera de `lower_price`-`upper_price`, solo hay ordenes de un lado
- Ajustar rango en `config/config.yaml` al precio actual del par

### Dashboard no carga
- Verificar que `dashboard.enabled: true` en config o que no se paso `--no-dashboard`
- Verificar que el puerto no este ocupado
- Probar con `--dashboard-port 8080`

### Bot no hace trades
- El precio tiene que moverse hasta un nivel del grid para que se ejecute una orden
- Verificar que el rango del grid esta centrado en el precio actual
- En paper mode, los fills se simulan cuando el precio cruza un nivel
