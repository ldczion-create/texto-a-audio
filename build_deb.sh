#!/bin/sh
# Arma texto-a-audio_VERSION_amd64.deb para Ubuntu 22.04 o más nuevo.
# Todo va adentro (Python, ventanas, voces, OCR, reconocimiento de voz): no depende de paquetes del sistema,
# que según cómo se abre el .deb no siempre se instalan (nos pasó con el catálogo de música).
# Uso: ./build_deb.sh [VERSION]      Necesita: python3-tk, dpkg-deb y lo de requirements.txt + pyinstaller.
set -e
VER=${1:-1.0}
PKG=texto-a-audio
ARQ=amd64
D=build/${PKG}_${VER}_${ARQ}

# el programa en una carpeta (no en un solo archivo: arranca mucho más rápido)
python3 -m PyInstaller --noconfirm --onedir --name $PKG --distpath build/dist --workpath build/pyi \
  --add-data "tessdata:tessdata" \
  --collect-all pypandoc --collect-all pymupdf --collect-all edge_tts --collect-all ttkbootstrap \
  --collect-all faster_whisper --collect-all ctranslate2 --collect-all onnxruntime --collect-all av \
  --hidden-import PIL._tkinter_finder \
  --exclude-module matplotlib --exclude-module pandas --exclude-module scipy \
  texto_a_audio.py

rm -rf "$D" && mkdir -p "$D/DEBIAN" "$D/opt" "$D/usr/bin" "$D/usr/share/applications" "$D/usr/share/doc/$PKG"
cp -r build/dist/$PKG "$D/opt/$PKG"
chmod -R u+rwX,go+rX,go-w "$D"
ln -s /opt/$PKG/$PKG "$D/usr/bin/$PKG"
install -m 644 README.md LICENSE "$D/usr/share/doc/$PKG/"
cat > "$D/usr/share/applications/$PKG.desktop" <<'Y'
[Desktop Entry]
Type=Application
Name=Texto a audio
Comment=Documentos a MP3 con voces naturales, y grabaciones a texto
Exec=texto-a-audio
Icon=audio-x-generic
Terminal=false
StartupWMClass=texto-a-audio
Categories=AudioVideo;Audio;Office;Utility;
Keywords=voz;leer;mp3;audio;pdf;word;desgrabar;transcribir;
Y
cat > "$D/DEBIAN/control" <<Y
Package: $PKG
Version: $VER
Section: sound
Priority: optional
Architecture: $ARQ
Depends: libc6 (>= 2.35), xdg-utils
Maintainer: Luis <ldczion-create@users.noreply.github.com>
Homepage: https://github.com/ldczion-create/texto-a-audio
Description: Texto a audio
 Convierte documentos (Word, PDF, imágenes y más) en un MP3 leído con voces
 naturales, y pasa grabaciones a texto (desgrabar) en la propia computadora.
 Trae todo lo que necesita adentro.
Y
cat > "$D/DEBIAN/postinst" <<'Y'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
exit 0
Y
cat > "$D/DEBIAN/postrm" <<'Y'
#!/bin/sh
set -e
case "$1" in
  remove|purge) rm -rf /opt/texto-a-audio 2>/dev/null || true ;;
esac
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
exit 0
Y
chmod 755 "$D/DEBIAN/postinst" "$D/DEBIAN/postrm"
dpkg-deb --root-owner-group -Zxz --build "$D" "${PKG}_${VER}_${ARQ}.deb"
