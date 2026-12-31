#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_SCRIPT="$SCRIPT_DIR/wayland_icon_fixer.py"
DESKTOP_DST="$HOME/.local/share/applications/wayland-icon-fixer.desktop"

chmod +x "$APP_SCRIPT"
mkdir -p "$HOME/.local/share/applications"

cat > "$DESKTOP_DST" <<EOF
[Desktop Entry]
Name=Wayland Icon Fixer
Comment=Fix generic Wayland icons for Steam games in KDE Plasma
Exec=python3 "$APP_SCRIPT"
Icon=preferences-desktop-icons
Terminal=false
Type=Application
Categories=Utility;KDE;
StartupWMClass=wayland_icon_fixer.py
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
fi

echo "Установлено: $DESKTOP_DST"
echo "Теперь утилиту «Wayland Icon Fixer» можно запускать из меню приложений или закрепить на панели."
