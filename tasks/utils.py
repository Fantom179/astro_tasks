# tasks/utils.py
import hashlib
from datetime import date

def get_anonymous_number(user_id):
    """Генерирует 4-значный номер для анонимного пользователя, постоянный в течение дня."""
    salt = date.today().strftime('%Y%m%d')
    hash_obj = hashlib.md5(f"{user_id}{salt}".encode())
    return f"anonim{int(hash_obj.hexdigest()[:4], 16) % 10000:04d}"