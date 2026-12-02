"""生产环境配置 —— 从 config.settings 继承，覆盖安全关键项。

gunicorn 通过环境变量 DJANGO_SETTINGS_MODULE=config.settings_prod 使用本配置。
"""
from .settings import *  # noqa: F401,F403

SECRET_KEY = 'T7dltKgmyo9UaNZS0yAfuzFvFdvs3N6JpNRkU_Xwd-FW4a8wsjhH2GcnZzK3I3kkuNg'
DEBUG = False
ALLOWED_HOSTS = [
    '10.3.6.234',
    'localhost',
    '127.0.0.1',
    'qcl-MS-Terminator-Z790-A',
]
