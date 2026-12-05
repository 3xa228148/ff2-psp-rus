#!/usr/bin/env python3
"""
Русификатор Final Fantasy II (Anniversary Edition) для PSP.

    python3 ff2_rus.py ОБРАЗ [РЕЗУЛЬТАТ]

ОБРАЗ - американская версия игры (ULUS-10263): ISO, CSO или ZSO.
РЕЗУЛЬТАТ - имя нового файла (.iso или .cso). Если не указан, рядом
с исходным образом создаётся "<имя> [RUS]" в том же формате.
Без аргументов скрипт ищет образ в своей папке.

Перевод собирается из папки translation/ (тексты, шрифты), файлы игры
берутся из вашего образа. Исходный образ не изменяется.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from ff2lib import console                                  # noqa: E402

# перенаправленный вывод (файл, канал) на Windows кодируется cp1252, где нет
# кириллицы: переключаем stdout/stderr на UTF-8 до любых сообщений
console.setup()

if sys.version_info < (3, 8):
    sys.exit('Нужен Python 3.8 или новее (сейчас %d.%d).' % sys.version_info[:2])

from ff2lib import image                                   # noqa: E402
from ff2lib.project import BOOT, DATA, EBOOT, Builder, Project, ProjectError  # noqa: E402

IMAGE_EXT = ('.iso', '.cso', '.zso')
ISSUES_URL = 'https://github.com/3xa228148/ff2-psp-rus/issues/new/choose'


def sha1(b):
    return hashlib.sha1(b).hexdigest()


class Log:
    def __init__(self):
        self.warnings = []

    def info(self, msg):
        print(msg, flush=True)

    def warn(self, msg):
        self.warnings.append(msg)
        print('  ВНИМАНИЕ: ' + msg, flush=True)


def fail(msg):
    print('\nОШИБКА: ' + msg, flush=True)
    print('Если не получается разобраться, сообщите о проблеме: ' + ISSUES_URL, flush=True)
    sys.exit(1)


def default_output(src):
    root, ext = os.path.splitext(src)
    ext = '.cso' if ext.lower() in ('.cso', '.zso') else '.iso'
    return root + ' [RUS]' + ext


def find_image():
    found = []
    for d in dict.fromkeys([HERE, os.getcwd()]):
        for fn in sorted(os.listdir(d)):
            if fn.lower().endswith(IMAGE_EXT) and '[RUS]' not in fn:
                found.append(os.path.join(d, fn))
    if not found:
        print(__doc__)
        print('Образ не найден. Положите образ игры (.iso или .cso) в папку\n%s\n'
              'или перетащите его на rusify.bat / укажите путь в командной строке.' % HERE)
        sys.exit(1)
    if len(found) == 1:
        return found[0]
    print('Найдено несколько образов:')
    for i, f in enumerate(found, 1):
        print('  %d. %s' % (i, os.path.basename(f)))
    while True:
        try:
            ans = input('Номер образа для русификации: ').strip()
        except EOFError:
            sys.exit(1)
        if ans.isdigit() and 1 <= int(ans) <= len(found):
            return found[int(ans) - 1]


def run(src, dst):
    log = Log()
    try:
        project = Project(os.path.join(HERE, 'translation'))
    except ProjectError as e:
        fail('ошибка в файлах перевода: %s' % e)
    m = project.manifest

    log.info('Исходный образ: %s' % src)
    try:
        iso = image.read_image(src)
    except (OSError, ValueError) as e:
        fail('не удалось прочитать образ: %s' % e)
    if not image.is_iso9660(iso):
        fail('файл не похож на образ диска PSP (ISO, CSO или ZSO).')
    try:
        umd = image.read_file(iso, '/UMD_DATA.BIN').split(b'|')[0].decode('latin1')
    except LookupError:
        umd = '?'
    if umd != m['game']:
        log.warn('код диска %s, а перевод сделан для %s. Продолжаю, но результат '
                 'не гарантирован.' % (umd, m['game']))
    try:
        data = image.read_file(iso, DATA)
        boot = image.read_file(iso, BOOT)
        image.find_file(iso, EBOOT)
    except LookupError as e:
        fail('в образе нет файла %s - это не Final Fantasy II для PSP.' % e)

    h = sha1(data)
    if h == m['source']['data_sha1'] and sha1(boot) == m['source']['boot_sha1']:
        log.info('Образ оригинальный, проверка пройдена.')
    elif h == m['result'].get('data_sha1'):
        fail('образ уже русифицирован этой версией перевода. Возьмите оригинальный американский образ.')
    else:
        log.warn('образ отличается от оригинального (другой дамп или изменённый образ). '
                 'Продолжаю, но результат не гарантирован.')

    log.info('Сборка перевода из папки translation ...')
    try:
        b = Builder(project, data, boot, log.warn)
        new_data = b.build_archive()
        new_boot = b.build_boot()
    except ProjectError as e:
        fail('ошибка в файлах перевода: %s' % e)
    log.info('  изменено файлов архива: %d, словарь: %d фраз, строк BOOT.BIN вне места: %d байт'
             % (len(b.changed), b.dict_count, b.pool_size))

    log.info('Запись образа ...')
    iso = image.replace_file(iso, EBOOT, new_boot)
    iso = image.replace_file(iso, DATA, new_data)
    iso = image.replace_file(iso, BOOT, new_boot)
    try:
        image.write_image(dst, iso)
    except OSError as e:
        fail('не удалось записать результат: %s' % e)
    log.info('Готово: %s' % dst)
    exact = sha1(new_data) == m['result'].get('data_sha1') and sha1(new_boot) == m['result'].get('boot_sha1')
    if exact:
        log.info('Результат совпадает с эталонной сборкой перевода.')
    elif m['result'].get('data_sha1'):
        log.info('Результат отличается от эталонной сборки (изменён перевод или исходный образ нестандартный).')
    if log.warnings:
        log.info('Предупреждений: %d (см. выше). Проверьте игру перед тем, как делиться образом.' % len(log.warnings))
        log.info('Если с игрой что-то не так, сообщите: ' + ISSUES_URL)


def main(argv):
    args = [a for a in argv[1:] if a]
    if args and args[0] in ('-h', '--help', '/?'):
        print(__doc__)
        return 0
    src = args[0] if args else find_image()
    dst = args[1] if len(args) > 1 else default_output(src)
    if not os.path.isfile(src):
        fail('файл не найден: %s' % src)
    if os.path.abspath(src) == os.path.abspath(dst):
        fail('результат нужно сохранить в другой файл - исходный образ не перезаписывается.')
    if not dst.lower().endswith(('.iso', '.cso')):
        fail('имя результата должно оканчиваться на .iso или .cso')
    run(src, dst)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv))
    except KeyboardInterrupt:
        sys.exit('\nПрервано.')
