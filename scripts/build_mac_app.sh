#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
APP_NAME="Otopark Otomasyon"
APP_BUNDLE="$DIST_DIR/$APP_NAME.app"
DMG_PATH="$DIST_DIR/Otopark-Otomasyon-Kurulum.dmg"
BUILD_TMP="$ROOT_DIR/.build_mac"

rm -rf "$BUILD_TMP" "$APP_BUNDLE" "$DMG_PATH"
mkdir -p "$BUILD_TMP/icon.iconset" "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"

echo "[1/4] Uygulama ikonu hazırlanıyor..."
mkdir -p /tmp/swift_mod_cache
swift -module-cache-path /tmp/swift_mod_cache "$ROOT_DIR/macos/make_icon.swift" "$BUILD_TMP/icon_1024.png"

for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$BUILD_TMP/icon_1024.png" --out "$BUILD_TMP/icon.iconset/icon_${sz}x${sz}.png" >/dev/null
  sz2=$((sz * 2))
  sips -z "$sz2" "$sz2" "$BUILD_TMP/icon_1024.png" --out "$BUILD_TMP/icon.iconset/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$BUILD_TMP/icon.iconset" -o "$APP_BUNDLE/Contents/Resources/AppIcon.icns"

echo "[2/4] macOS uygulaması derleniyor..."
swiftc -O \
  -module-cache-path /tmp/swift_mod_cache \
  -framework AppKit \
  -framework WebKit \
  -o "$APP_BUNDLE/Contents/MacOS/OtoparkOtomasyon" \
  "$ROOT_DIR/macos/OtoparkApp.swift"

echo "[3/4] Sunucu ve arayüz dosyaları paketleniyor..."
cp "$ROOT_DIR/app.py" "$APP_BUNDLE/Contents/Resources/app.py"
cp -R "$ROOT_DIR/static" "$APP_BUNDLE/Contents/Resources/static"

cat > "$APP_BUNDLE/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>tr</string>
  <key>CFBundleExecutable</key>
  <string>OtoparkOtomasyon</string>
  <key>CFBundleIconFile</key>
  <string>AppIcon</string>
  <key>CFBundleIdentifier</key>
  <string>com.otopark.otomasyon</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Otopark Otomasyon</string>
  <key>CFBundleDisplayName</key>
  <string>Otopark Otomasyon</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundleVersion</key>
  <string>1</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSAppTransportSecurity</key>
  <dict>
    <key>NSAllowsLocalNetworking</key>
    <true/>
  </dict>
</dict>
</plist>
PLIST

codesign --force --deep --sign - "$APP_BUNDLE"

echo "[4/4] Kurulum DMG paketi oluşturuluyor..."
DMG_STAGE="$BUILD_TMP/dmg_stage"
mkdir -p "$DMG_STAGE"
cp -R "$APP_BUNDLE" "$DMG_STAGE/"
ln -s /Applications "$DMG_STAGE/Applications"

hdiutil create \
  -volname "Otopark Otomasyon Kurulum" \
  -srcfolder "$DMG_STAGE" \
  -ov \
  -format UDZO \
  "$DMG_PATH" >/dev/null

rm -rf "$BUILD_TMP"
echo "Hazır:"
echo "  Uygulama : $APP_BUNDLE"
echo "  Kurulum  : $DMG_PATH"
