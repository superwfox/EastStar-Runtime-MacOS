#!/bin/bash
set -euo pipefail

APP_PATH="${1:-runtime/Wine Devel.app}"
WHITELIST="${2:-scripts/wine-x64-whitelist.txt}"
WINE_ROOT="$APP_PATH/Contents/Resources/wine"

if [ ! -d "$WINE_ROOT" ] || [ ! -f "$WHITELIST" ]; then
  echo "Usage: $0 [Wine Devel.app] [whitelist.txt]" >&2
  exit 1
fi

rm -rf \
  "$WINE_ROOT/share/wine/gecko" \
  "$WINE_ROOT/lib/wine/i386-windows" \
  "$WINE_ROOT/lib/GStreamer.framework" \
  "$WINE_ROOT/share/vulkan" \
  "$WINE_ROOT/share/wine/nls/icudtl.dat" \
  "$WINE_ROOT/lib"/libicu*.dylib \
  "$WINE_ROOT/lib"/libxml2*.dylib \
  "$WINE_ROOT/lib"/libxslt*.dylib \
  "$WINE_ROOT/lib"/libexslt*.dylib \
  "$WINE_ROOT/lib"/libMoltenVK*.dylib \
  "$WINE_ROOT/lib"/libvulkan*.dylib \
  "$WINE_ROOT/lib"/libSDL2*.dylib

for MONO_ROOT in "$WINE_ROOT"/share/wine/mono/wine-mono-*; do
  [ -d "$MONO_ROOT" ] || continue
  rm -rf \
    "$MONO_ROOT/bin/libmono-2.0-x86.dll" \
    "$MONO_ROOT/lib/x86" \
    "$MONO_ROOT/lib/x86_64/"{FAudio,FNA3D,FNAMF,monodx,PresentationNative_cor3,SDL3,wmwpfdwhelper,wpfgfx_cor3}.dll \
    "$MONO_ROOT/lib/mono/"*-api \
    "$MONO_ROOT/lib/mono/msbuild" \
    "$MONO_ROOT/lib/mono/xbuild" \
    "$MONO_ROOT/lib/mono/xbuild-frameworks" \
    "$MONO_ROOT/lib/mono/4.5/"{csc,csi,vbc,VBCSCompiler}.exe* \
    "$MONO_ROOT/lib/mono/4.5/"{csc,csi,vbc}.rsp \
    "$MONO_ROOT/lib/mono/4.5/Microsoft.CodeAnalysis"*.dll \
    "$MONO_ROOT/lib/mono/gac/"{Presentation*,Microsoft.Xna*,Microsoft.DirectX*,Microsoft.Build*,System.Web*,System.Windows.Forms*,System.Workflow*,System.Reactive*,System.Data*,System.ServiceModel*,System.Design,System.Drawing*,WineMono.FNA*,WindowsBase,WindowsFormsIntegration,UIAutomation*,ReachFramework,System.Printing,System.Speech}
done

for f in "$WINE_ROOT/lib/wine/x86_64-windows"/*; do
  name=$(basename "$f" | tr '[:upper:]' '[:lower:]')
  if ! grep -Fxiq "$name" "$WHITELIST"; then
    rm -f "$f"
  fi
done

find "$WINE_ROOT" -type l ! -exec test -e {} \; -delete
du -sh "$APP_PATH"
