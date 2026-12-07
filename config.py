import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def load_local_env(env_path=None):
    """Carga variables desde un archivo .env local sin sobrescribir las del entorno."""
    target = env_path or os.path.join(BASE_DIR, '.env')
    if not os.path.isfile(target):
        return
    with open(target, 'r', encoding='utf-8') as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def is_production():
    """Indica si la aplicación se está ejecutando en entorno de producción."""
    env = (os.environ.get('FLASK_ENV') or os.environ.get('APP_ENV') or '').strip().lower()
    render_flag = os.environ.get('RENDER', '').strip().lower() in {'1', 'true', 'yes'}
    return env == 'production' or render_flag


load_local_env()


class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = os.environ.get('SECRET_KEY') or None

    # SQLite default database path. Ready for PostgreSQL/MySQL migration by changing the URI.
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        f"sqlite:///{os.path.join(BASE_DIR, 'database', 'los_fresnos.db')}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Upload folder paths
    UPLOAD_COMPROBANTES_FOLDER = os.path.join(BASE_DIR, 'uploads', 'comprobantes')
    UPLOAD_BACKUPS_FOLDER = os.path.join(BASE_DIR, 'uploads', 'backups')
    DATABASE_FOLDER = os.path.join(BASE_DIR, 'database')

    # Max file size: 16MB
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    # Allowed formats for receipts
    ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg'}
