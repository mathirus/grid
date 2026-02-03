#!/usr/bin/env python3
"""
Grid Trading Bot - Entry Point

Uso:
    python run.py                    # Ejecutar en modo default (testnet)
    python run.py --testnet          # Ejecutar en Binance Testnet
    python run.py --paper            # Ejecutar en modo paper trading
    python run.py --production       # Ejecutar en produccion (cuidado!)
    python run.py --dry-run          # Solo mostrar configuracion, no ejecutar
    python run.py --config PATH      # Usar archivo de configuracion alternativo
"""
import argparse
import sys
import logging
from pathlib import Path

# Agregar src al path
sys.path.insert(0, str(Path(__file__).parent))

from src.config import load_config, print_config_summary
from src.bot import GridBot
from src.notifications import setup_logging


def parse_args():
    """Parsea argumentos de linea de comandos."""
    parser = argparse.ArgumentParser(
        description="Grid Trading Bot para Binance",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python run.py --testnet           Probar con Binance Testnet
  python run.py --paper             Simular trades sin dinero real
  python run.py --production        Ejecutar con dinero real (cuidado!)
  python run.py --dry-run           Ver configuracion sin ejecutar

Configuracion:
  - Editar config/config.yaml para ajustar parametros del grid
  - Crear .env con las API keys (copiar de .env.example)
        """
    )

    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--testnet",
        action="store_true",
        help="Usar Binance Testnet (default)"
    )
    mode_group.add_argument(
        "--paper",
        action="store_true",
        help="Modo paper trading (simulacion sin dinero real)"
    )
    mode_group.add_argument(
        "--production",
        action="store_true",
        help="Modo produccion con dinero real (CUIDADO!)"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Solo mostrar configuracion, no ejecutar"
    )

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta a archivo de configuracion alternativo"
    )

    parser.add_argument(
        "--log-level",
        type=str,
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        default=None,
        help="Nivel de logging"
    )

    parser.add_argument(
        "--dashboard-port",
        type=int,
        default=None,
        help="Puerto del dashboard web (default: 5000)"
    )

    parser.add_argument(
        "--no-dashboard",
        action="store_true",
        help="Desactivar dashboard web"
    )

    return parser.parse_args()


def determine_mode(args) -> str:
    """Determina el modo de operacion basado en argumentos."""
    if args.production:
        return "production"
    elif args.paper:
        return "paper"
    else:
        return "testnet"  # default


def confirm_production() -> bool:
    """Pide confirmacion para modo produccion."""
    print("\n" + "!" * 60)
    print("ADVERTENCIA: Estas a punto de ejecutar en modo PRODUCCION")
    print("Esto usara dinero REAL en Binance.")
    print("!" * 60 + "\n")

    response = input("Escribe 'SI ENTIENDO' para continuar: ")
    return response.strip() == "SI ENTIENDO"


def main():
    """Funcion principal."""
    args = parse_args()

    # Determinar modo
    mode = determine_mode(args)

    # Confirmar si es produccion
    if mode == "production" and not args.dry_run:
        if not confirm_production():
            print("Operacion cancelada.")
            sys.exit(0)

    try:
        # Cargar configuracion
        config = load_config(
            config_path=args.config,
            mode=mode,
        )

        # Override log level si se especifico
        if args.log_level:
            config.logging.level = args.log_level

        # Override dashboard config
        if args.dashboard_port:
            config.dashboard.port = args.dashboard_port
        if args.no_dashboard:
            config.dashboard.enabled = False

        # Dry run: solo mostrar config
        if args.dry_run:
            print("\n[DRY RUN] Configuracion cargada:\n")
            print_config_summary(config)
            print("\nNo se ejecutara el bot (dry run).")
            sys.exit(0)

        # Crear y ejecutar bot
        bot = GridBot(config)
        bot.run()

    except FileNotFoundError as e:
        print(f"Error: {e}")
        print("Asegurate de tener config/config.yaml y .env configurados.")
        sys.exit(1)

    except ValueError as e:
        print(f"Error de configuracion: {e}")
        sys.exit(1)

    except KeyboardInterrupt:
        print("\nBot detenido por usuario.")
        sys.exit(0)

    except Exception as e:
        logging.error(f"Error fatal: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
