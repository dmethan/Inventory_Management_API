#!/usr/bin/env python
"""Точка входу для адміністративних команд Django."""
import os
import sys


def main():
    """Запускає адміністративні команди Django."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Не вдалося імпортувати Django. Перевірте віртуальне середовище та залежності."
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()