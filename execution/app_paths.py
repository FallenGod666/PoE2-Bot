import os

APP_DIR_NAME = "Poe2-Bot"
DEFAULT_PRESET_NAME = "Default"
DEFAULT_BUILD_URL = "https://poe.ninja/poe2/builds"


def get_app_data_dir():
    """
    Retorna o diretório persistente do app em AppData\\Roaming\\Poe2-Bot,
    criando a pasta automaticamente se ainda não existir.
    """
    appdata = os.environ.get("APPDATA")
    if not appdata:
        appdata = os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    app_dir = os.path.join(appdata, APP_DIR_NAME)
    os.makedirs(app_dir, exist_ok=True)
    return app_dir


def get_config_path():
    """Retorna o caminho completo do config.json dentro de AppData\\Roaming\\Poe2-Bot."""
    return os.path.join(get_app_data_dir(), "config.json")


def get_debug_log_path():
    """Retorna o caminho do arquivo de log dentro de AppData\\Roaming\\Poe2-Bot\\logs."""
    logs_dir = os.path.join(get_app_data_dir(), "logs")
    os.makedirs(logs_dir, exist_ok=True)
    return os.path.join(logs_dir, "bot_debug.log")
