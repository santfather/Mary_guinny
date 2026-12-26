#!/usr/bin/env bash
#
# make_demo_gif.sh — лёгкий GIF для README из готового рендера (WP-POLISH-M5).
#
# Почему отдельный скрипт, а не «руками в ffmpeg»: GIF должен быть воспроизводимым,
# не больше 5 МБ (H10) и одинаковым по параметрам во всех демо. Полные ролики в git
# не попадают — они лежат в GitHub Releases (решение D-2 плана).
#
# Использование:
#   scripts/make_demo_gif.sh --input <видео.mp4> --output docs/demo/<имя>.gif \
#       [--start 1.0] [--duration 4] [--width 480] [--fps 12] [--max-mb 5] [--force]
#   scripts/make_demo_gif.sh --input <видео> --output <gif> --dry-run
#   scripts/make_demo_gif.sh --check
#
# Коды выхода: 0 — готово; 1 — ошибка входа; 2 — GIF не уложился в лимит.
#
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
MAX_MB_DEFAULT=5

INPUT=""
OUTPUT=""
START="1.0"
DURATION="4"
WIDTH="480"
FPS="12"
MAX_MB="$MAX_MB_DEFAULT"
DRY_RUN=0
FORCE=0
CHECK_ONLY=0

err() { printf 'ошибка: %s\n' "$*" >&2; }
info() { printf '%s\n' "$*"; }

usage() {
    sed -n '6,18p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --input)    INPUT="${2:-}"; shift 2 ;;
        --output)   OUTPUT="${2:-}"; shift 2 ;;
        --start)    START="${2:-}"; shift 2 ;;
        --duration) DURATION="${2:-}"; shift 2 ;;
        --width)    WIDTH="${2:-}"; shift 2 ;;
        --fps)      FPS="${2:-}"; shift 2 ;;
        --max-mb)   MAX_MB="${2:-}"; shift 2 ;;
        --dry-run)  DRY_RUN=1; shift ;;
        --force)    FORCE=1; shift ;;
        --check)    CHECK_ONLY=1; shift ;;
        -h|--help)  usage; exit 0 ;;
        *)          err "неизвестный аргумент: $1"; usage; exit 1 ;;
    esac
done

command -v ffmpeg >/dev/null 2>&1 || { err "не найден ffmpeg (brew install ffmpeg)"; exit 1; }
command -v ffprobe >/dev/null 2>&1 || { err "не найден ffprobe"; exit 1; }

if [ "$CHECK_ONLY" -eq 1 ]; then
    info "ffmpeg:  $(ffmpeg -version | head -1)"
    info "ffprobe: $(ffprobe -version | head -1)"
    info "каталог демо: $ROOT/docs/demo"
    [ -d "$ROOT/docs/demo" ] && info "  существует" || info "  будет создан при первом запуске"
    exit 0
fi

[ -n "$INPUT" ] && [ -n "$OUTPUT" ] || { err "нужны --input и --output (или --check)"; usage; exit 1; }
[ -f "$INPUT" ] || { err "входного файла нет: $INPUT"; exit 1; }

# Длительность исходника — чтобы не запросить сегмент за его пределами.
read -r SRC_DURATION < <(
    ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$INPUT" 2>/dev/null \
    || echo "0"
)
SRC_DURATION="${SRC_DURATION%%.*}"
[ -n "${SRC_DURATION:-}" ] || SRC_DURATION=0
if [ "$SRC_DURATION" -gt 0 ] 2>/dev/null; then
    START_INT="${START%%.*}"
    if [ "${START_INT:-0}" -ge "$SRC_DURATION" ] 2>/dev/null; then
        err "start=$START за пределами ролика (${SRC_DURATION} с)"; exit 1
    fi
    REMAIN=$(( SRC_DURATION - ${START_INT:-0} ))
    DUR_INT="${DURATION%%.*}"
    if [ "${DUR_INT:-0}" -gt "$REMAIN" ] 2>/dev/null; then
        info "предупреждение: duration=$DURATION больше остатка ($REMAIN с) — урезано"
        DURATION="$REMAIN"
    fi
fi

OUT_DIR="$(dirname -- "$OUTPUT")"
if [ "$DRY_RUN" -eq 0 ]; then
    mkdir -p -- "$OUT_DIR"
fi

if [ -e "$OUTPUT" ] && [ "$FORCE" -eq 0 ]; then
    err "файл уже существует: $OUTPUT (перезаписать: --force)"; exit 1
fi

# mktemp -t в macOS добавляет суффикс ПОСЛЕ шаблона, из-за чего .png перестаёт быть
# расширением и ffmpeg не понимает формат. Поэтому берём временный каталог.
TMP_DIR="$(mktemp -d -t mary-demo-XXXXXX)"
PALETTE="$TMP_DIR/palette.png"
cleanup() { rm -rf -- "$TMP_DIR"; }
trap cleanup EXIT

# Двухпроходный GIF: palettegen + paletteuse дают заметно меньше веса и грязи,
# чем одиночный -vf scale (проверено на рендерах 576×1024).
# Команды собираются в функции: при повторе меняются FPS/WIDTH, и пересобирать
# массивы надёжнее, чем править их по индексам.
build_cmds() {
    PALETTE_FILTER="fps=$FPS,scale=$WIDTH:-1:flags=lanczos,palettegen=stats_mode=diff"
    USE_FILTER="fps=$FPS,scale=$WIDTH:-1:flags=lanczos[x];[x][1:v]paletteuse=dither=bayer:bayer_scale=3"
    gen_cmd=(
        ffmpeg -hide_banner -loglevel error -y
        -ss "$START" -t "$DURATION" -i "$INPUT"
        -vf "$PALETTE_FILTER"
        "$PALETTE"
    )
    use_cmd=(
        ffmpeg -hide_banner -loglevel error -y
        -ss "$START" -t "$DURATION" -i "$INPUT" -i "$PALETTE"
        -lavfi "$USE_FILTER"
        -loop 0 "$OUTPUT"
    )
}

run_pass() {
    build_cmds
    "${gen_cmd[@]}"
    "${use_cmd[@]}"
}

if [ "$DRY_RUN" -eq 1 ]; then
    build_cmds
    info "[dry-run] ${gen_cmd[*]}"
    info "[dry-run] ${use_cmd[*]}"
    info "[dry-run] лимит: ${MAX_MB} МБ; при превышении — повтор с fps=$((FPS-2)), width=$((WIDTH*4/5))"
    exit 0
fi

run_pass

# Контроль размера: GIF обязан быть ≤ max-mb (H10: тяжёлое — в Releases, не в git).
size_bytes() { wc -c < "$1" | tr -d ' '; }
LIMIT_BYTES=$(( MAX_MB * 1024 * 1024 ))
SIZE_BYTES="$(size_bytes "$OUTPUT")"

if [ "$SIZE_BYTES" -gt "$LIMIT_BYTES" ]; then
    info "GIF $(awk -v b="$SIZE_BYTES" 'BEGIN{printf "%.2f", b/1048576}') МБ > ${MAX_MB} МБ — повтор с меньшими параметрами"
    [ "$FPS" -gt 4 ] && FPS=$(( FPS - 2 ))
    WIDTH=$(( WIDTH * 4 / 5 ))
    run_pass
    SIZE_BYTES="$(size_bytes "$OUTPUT")"
    if [ "$SIZE_BYTES" -gt "$LIMIT_BYTES" ]; then
        err "даже с fps=$FPS width=$WIDTH GIF $(awk -v b="$SIZE_BYTES" 'BEGIN{printf "%.2f", b/1048576}') МБ больше ${MAX_MB} МБ — уменьшите --duration"
        rm -f -- "$OUTPUT"
        exit 2
    fi
fi

DIMS="$(ffprobe -v error -select_streams v:0 -show_entries stream=width,height \
    -of csv=p=0:s=x "$OUTPUT" 2>/dev/null || echo "?")"
info "готово: $OUTPUT"
info "  размер: $(awk -v b="$SIZE_BYTES" 'BEGIN{printf "%.2f", b/1048576}') МБ (лимит ${MAX_MB} МБ)"
info "  кадр:   $DIMS, fps=$FPS, ${DURATION} с начиная с ${START} с"
info "  полный ролик в git не кладём — только в GitHub Releases (решение D-2)"
