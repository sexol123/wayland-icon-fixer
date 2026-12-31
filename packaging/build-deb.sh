#!/usr/bin/env bash
set -euo pipefail

VERSION="${1:-1.0.0}"
VERSION="${VERSION#v}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_NAME="wayland-icon-fixer"
ARCH="all"
BUILD_ROOT="$(mktemp -d)"
STAGE_DIR="$BUILD_ROOT/${PKG_NAME}_${VERSION}_${ARCH}"
DIST_DIR="$ROOT_DIR/dist"

trap 'rm -rf "$BUILD_ROOT"' EXIT

mkdir -p "$STAGE_DIR/DEBIAN"
mkdir -p "$STAGE_DIR/usr/bin"
mkdir -p "$STAGE_DIR/usr/share/$PKG_NAME"
mkdir -p "$STAGE_DIR/usr/share/applications"
mkdir -p "$STAGE_DIR/usr/share/doc/$PKG_NAME"
mkdir -p "$DIST_DIR"

install -m 0755 "$ROOT_DIR/wayland_icon_fixer.py" "$STAGE_DIR/usr/share/$PKG_NAME/wayland_icon_fixer.py"
install -m 0644 "$ROOT_DIR/packaging/wayland-icon-fixer.desktop" "$STAGE_DIR/usr/share/applications/wayland-icon-fixer.desktop"
install -m 0644 "$ROOT_DIR/LICENSE" "$STAGE_DIR/usr/share/doc/$PKG_NAME/copyright"
install -m 0644 "$ROOT_DIR/README.md" "$STAGE_DIR/usr/share/doc/$PKG_NAME/README.md"

cat > "$STAGE_DIR/usr/bin/$PKG_NAME" <<'EOF'
#!/usr/bin/env sh
exec /usr/bin/python3 /usr/share/wayland-icon-fixer/wayland_icon_fixer.py "$@"
EOF
chmod 0755 "$STAGE_DIR/usr/bin/$PKG_NAME"

cat > "$STAGE_DIR/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.10), python3-pyqt6
Maintainer: Serhii <serhii@users.noreply.github.com>
Description: Fix generic Wayland and XWayland taskbar icons in KDE Plasma
 A PyQt6 utility for KDE Plasma (Wayland) that fixes generic Wayland and
 XWayland icons by adding StartupWMClass, creating KWin window rules,
 creating app_id symlinks, or generating Steam SDL launch options.
EOF

OUTPUT_DEB="$DIST_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --build --root-owner-group "$STAGE_DIR" "$OUTPUT_DEB"
echo "Built: $OUTPUT_DEB"
