"""Вывод в консоль: UTF-8 независимо от системной кодировки.

Когда вывод программы перенаправлен в файл или канал, Python кодирует его
системной кодировкой (на Windows с английской или западноевропейской локалью -
cp1252), в которой нет кириллицы, и печать русских сообщений падает с
UnicodeEncodeError. На Linux и macOS кодировка обычно уже UTF-8, и вызов
ничего не меняет.
"""
import sys


def setup():
    """Переключить stdout и stderr на UTF-8.

    Вызывается в начале работы каждой программы-инструмента. Если поток не
    поддерживает reconfigure (например, он подменён в тестах), он пропускается.
    Ошибки кодирования заменяются на '?', а не прерывают работу программы.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure is None:                     # поток подменён или закрыт
            continue
        try:
            reconfigure(encoding='utf-8', errors='replace')
        except (LookupError, ValueError):           # поток уже закрыт
            pass
