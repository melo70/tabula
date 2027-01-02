#!/usr/bin/env sh
# Install or uninstall Tabula man pages (English & Italian) on Linux/Unix systems.
#
# Usage:
#   ./scripts/install-man.sh                    # Install to /usr/local/share/man (may require sudo)
#   ./scripts/install-man.sh --user             # Install to ~/.local/share/man (no sudo needed)
#   ./scripts/install-man.sh --prefix /opt      # Install to /opt/share/man
#   ./scripts/install-man.sh --uninstall [--user | --prefix DIR]

set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
REPO_ROOT=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)

PREFIX="/usr/local"
UNINSTALL=0

while [ $# -gt 0 ]; do
    case "$1" in
        --user)
            PREFIX="${HOME}/.local"
            shift
            ;;
        --prefix)
            if [ $# -lt 2 ] || [ -z "$2" ]; then
                echo "Error: --prefix requires a non-empty directory argument." >&2
                exit 2
            fi
            PREFIX="$2"
            shift 2
            ;;
        --uninstall)
            UNINSTALL=1
            shift
            ;;
        -h|--help)
            sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            exit 2
            ;;
    esac
done

MAN_BASE="${PREFIX}/share/man"
EN_DEST="${MAN_BASE}/man1/tabula.1.gz"
IT_DEST="${MAN_BASE}/it/man1/tabula.1.gz"

if [ "$UNINSTALL" -eq 1 ]; then
    rm -f "$EN_DEST" "$IT_DEST"
    echo "Removed Tabula man pages from ${MAN_BASE}"
    if command -v mandb >/dev/null 2>&1; then
        mandb -q "$MAN_BASE" 2>/dev/null || true
    fi
    exit 0
fi

EN_SRC="${REPO_ROOT}/man/man1/tabula.1"
IT_SRC="${REPO_ROOT}/man/it/man1/tabula.1"

if [ ! -f "$EN_SRC" ] || [ ! -f "$IT_SRC" ]; then
    echo "Error: man page sources not found under ${REPO_ROOT}/man" >&2
    exit 1
fi

mkdir -p "${MAN_BASE}/man1" "${MAN_BASE}/it/man1"

install_gz() {
    src_file="$1"
    dest_file="$2"
    dest_dir=$(dirname -- "$dest_file")
    tmp_file=$(mktemp "${dest_dir}/.tabula.man.XXXXXX")
    trap 'rm -f "$tmp_file"' EXIT HUP INT TERM
    gzip -c -9 "$src_file" > "$tmp_file"
    chmod 0644 "$tmp_file"
    mv -f "$tmp_file" "$dest_file"
    trap - EXIT HUP INT TERM
}

install_gz "$EN_SRC" "$EN_DEST"
install_gz "$IT_SRC" "$IT_DEST"

if command -v mandb >/dev/null 2>&1; then
    mandb -q "$MAN_BASE" 2>/dev/null || true
fi

echo "Installed English man page -> ${EN_DEST}"
echo "Installed Italian man page -> ${IT_DEST}"
echo ""
echo "View with:"
echo "  man tabula          (uses system locale; add ${MAN_BASE} to MANPATH if needed)"
echo "  man -L en tabula    (English)"
echo "  man -L it tabula    (Italiano)"
