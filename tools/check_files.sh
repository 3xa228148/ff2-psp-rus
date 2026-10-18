#!/bin/sh
# Проверка, что в репозиторий не попали файлы игры и прочее лишнее.
#   sh tools/check_files.sh            - все файлы в git
#   sh tools/check_files.sh ФАЙЛ...    - только указанные
# В проекте нет двоичных файлов: шрифты хранятся текстом. Любой файл - не больше 1 МБ.
cd "$(dirname "$0")/.." || exit 2
if [ $# -gt 0 ]; then printf '%s\n' "$@"; else git ls-files; fi | {
    bad=0
    while IFS= read -r f; do
        [ -f "$f" ] || continue
        case "$f" in
            *.[iI][sS][oO]|*.[cC][sS][oO]|*.[zZ][sS][oO]|*.[bB][iI][nN]|*.[pP][bB][pP]|*.[pP][pP][sS][tT]|*_sac|*_ein|*_gat|*_wbl|*_dcg|*_jim)
                echo "лишнее: $f - файл игры или эмулятора"; bad=1; continue ;;
        esac
        size=$(wc -c < "$f")
        if [ "$size" -gt 1048576 ]; then
            echo "лишнее: $f - слишком большой файл ($size байт)"; bad=1
        fi
        if [ -s "$f" ] && ! grep -qI '' "$f"; then
            echo "лишнее: $f - двоичный файл"; bad=1
        fi
    done
    [ $bad -eq 0 ] && echo "Лишних файлов нет."
    exit $bad
}
