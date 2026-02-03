# Grid Trading Bot para Binance

Bot de Grid Trading automatizado que opera 24/7 en Binance, comprando bajo y vendiendo alto dentro de un rango de precios.

## Que es Grid Trading?

Grid Trading es una estrategia que coloca multiples ordenes de compra y venta en un rango de precios predefinido. Cuando el precio sube, vende. Cuando baja, compra. Cada ciclo buy-sell genera profit.

```
$100,000 |====================| <- SELL
$98,000  |==================  | <- SELL
$96,000  |================    | <- SELL
$94,000  |==============      | <- PRECIO ACTUAL
$92,000  |============        | <- BUY
$90,000  |==========          | <- BUY
```

## Caracteristicas

- **100% Automatico**: Corre 24/7 sin intervencion
- **Persistencia MySQL**: Recupera estado si se reinicia
- **Paper Trading**: Prueba sin dinero real
- **Testnet Support**: Prueba con Binance Testnet
- **Trailing Grid**: Ajusta el rango automaticamente
- **Circuit Breaker**: Pausa en condiciones extremas
- **Notificaciones Telegram**: Alertas de trades y errores
- **Backtesting**: Prueba estrategias con datos historicos
- **Logs Detallados**: JSON logs para analisis

## Requisitos

- Python 3.10+
- MySQL 8.0+
- Cuenta en Binance
- (Opcional) Bot de Telegram

## Instalacion

### 1. Clonar el repositorio

```bash
git clone https://github.com/tu-usuario/grid-bot.git
cd grid-bot
```

### 2. Crear entorno virtual

```bash
python -m venv venv

# Windows
venv\Scripts\activate

# Linux/Mac
source venv/bin/activate
```

### 3. Instalar dependencias

```bash
pip install -r requirements.txt
```

### 4. Configurar base de datos MySQL

```sql
CREATE DATABASE gridbot;
CREATE USER 'gridbot'@'localhost' IDENTIFIED BY 'tu_password_seguro';
GRANT ALL PRIVILEGES ON gridbot.* TO 'gridbot'@'localhost';
FLUSH PRIVILEGES;
```

### 5. Configurar variables de entorno

```bash
cp .env.example .env
```

Editar `.env` con tus credenciales:

```bash
# Binance API (produccion)
BINANCE_API_KEY=tu_api_key
BINANCE_API_SECRET=tu_api_secret

# Binance Testnet (para pruebas)
BINANCE_TESTNET_API_KEY=tu_testnet_key
BINANCE_TESTNET_API_SECRET=tu_testnet_secret

# MySQL
MYSQL_HOST=localhost
MYSQL_PORT=3306
MYSQL_USER=gridbot
MYSQL_PASSWORD=tu_password_seguro
MYSQL_DATABASE=gridbot

# Telegram (opcional)
TELEGRAM_BOT_TOKEN=tu_bot_token
TELEGRAM_CHAT_ID=tu_chat_id
```

### 6. Configurar el grid

Editar `config/config.yaml`:

```yaml
trading:
  symbol: "BTC/USDT"
  total_investment: 200  # USDT

grid:
  type: "arithmetic"
  lower_price: 92000    # Ajustar segun precio actual
  upper_price: 108000
  num_grids: 10

bot:
  check_interval: 30    # segundos
```

## Uso

### Modo Testnet (recomendado para empezar)

```bash
python run.py --testnet
```

### Modo Paper Trading (simulacion)

```bash
python run.py --paper
```

### Modo Produccion (dinero real)

```bash
python run.py --production
```

### Ver configuracion sin ejecutar

```bash
python run.py --dry-run
```

### Ejecutar backtest

```bash
python backtest.py --days 30 --capital 200
```

## Crear API Keys en Binance

### API Keys de Produccion

1. Ir a [Binance API Management](https://www.binance.com/en/my/settings/api-management)
2. Click "Create API"
3. Seleccionar "System generated"
4. **IMPORTANTE - Configurar permisos:**
   - Enable Reading: SI
   - Enable Spot Trading: SI
   - Enable Withdrawals: **NO** (nunca!)
5. Agregar IP del servidor a la whitelist
6. Guardar API Key y Secret

### API Keys de Testnet

1. Ir a [Binance Testnet](https://testnet.binance.vision/)
2. Login con GitHub
3. Click "Generate HMAC_SHA256 Key"
4. Copiar API Key y Secret

## Configurar Telegram (opcional)

1. Hablar con [@BotFather](https://t.me/BotFather) en Telegram
2. Crear nuevo bot: `/newbot`
3. Copiar el token
4. Enviar mensaje a tu bot
5. Obtener chat_id visitando:
   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```

## Deployment en Digital Ocean

### 1. Crear Droplet

- Imagen: Ubuntu 24.04 LTS
- Plan: Basic $6/mes (1GB RAM)
- Agregar SSH key

### 2. Setup servidor

```bash
ssh root@tu-ip

# Actualizar
apt update && apt upgrade -y

# Instalar Python y MySQL
apt install -y python3 python3-pip python3-venv mysql-server

# Crear usuario
adduser gridbot
usermod -aG sudo gridbot
su - gridbot
```

### 3. Instalar bot

```bash
cd ~
git clone https://github.com/tu-usuario/grid-bot.git
cd grid-bot

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
nano .env  # Configurar credenciales
```

### 4. Configurar Supervisor

```bash
sudo apt install supervisor

sudo nano /etc/supervisor/conf.d/gridbot.conf
```

Contenido:

```ini
[program:gridbot]
directory=/home/gridbot/grid-bot
command=/home/gridbot/grid-bot/venv/bin/python run.py --production
user=gridbot
autostart=true
autorestart=true
stderr_logfile=/home/gridbot/grid-bot/logs/supervisor_err.log
stdout_logfile=/home/gridbot/grid-bot/logs/supervisor_out.log
```

```bash
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start gridbot
```

## Estructura del Proyecto

```
grid-bot/
├── src/
│   ├── bot.py              # Logica principal
│   ├── grid.py             # Calculos de grid
│   ├── exchange.py         # Conexion Binance
│   ├── state.py            # Persistencia MySQL
│   ├── config.py           # Configuracion
│   ├── notifications.py    # Telegram + logging
│   ├── metrics.py          # Metricas
│   ├── trailing.py         # Trailing grid
│   ├── circuit_breaker.py  # Pausas de emergencia
│   └── backtest.py         # Backtesting
├── config/
│   └── config.yaml
├── logs/
├── tests/
├── .env.example
├── requirements.txt
├── run.py
└── backtest.py
```

## Advertencias

- **Solo invierte lo que puedas perder**. El mercado crypto es volatil.
- **No uses apalancamiento** con este bot.
- **Testea primero** en testnet o paper trading antes de usar dinero real.
- **Monitorea el bot** regularmente, especialmente las primeras semanas.
- El grid trading funciona mejor en **mercados laterales**. En tendencias fuertes, buy & hold puede ser mejor.

## FAQ

**Q: Cuanto puedo ganar?**
A: Depende de la volatilidad. Expectativa realista: 1-3% mensual en condiciones favorables.

**Q: Que pasa si el precio sale del rango?**
A: El bot queda inactivo hasta que el precio vuelva al rango. No pierde dinero, pero tampoco gana.

**Q: Puedo usar otros pares ademas de BTC/USDT?**
A: Si, pero BTC/USDT es el mas liquido. Otros pares pueden tener spreads mayores.

**Q: Necesito tener la PC encendida?**
A: No si lo despligas en un VPS. Si corres localmente, si.

## Troubleshooting

**Error: API keys invalidas**
- Verificar que copiaste correctamente las keys
- Verificar que tienen los permisos correctos

**Error: Fondos insuficientes**
- Verificar balance en Binance
- Reducir `total_investment` o `num_grids`

**Bot no coloca ordenes**
- Verificar que el precio actual esta dentro del rango
- Verificar logs en `logs/` para errores

## Licencia

MIT License

## Disclaimer

Este software es solo para propositos educativos. El trading de criptomonedas conlleva riesgos significativos. No soy responsable de perdidas financieras.
