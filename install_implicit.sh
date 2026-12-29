#!/bin/sh
# install_implicit.sh - register the RipTideEX Vulkan capture layer as an
# IMPLICIT layer, lsfg-style: the loader discovers it for EVERY Vulkan app
# (native Linux AND Wine/DXVK games), and the manifest's enable_environment
# makes it activate only when VKCAP_ENABLE=1 is set, so it stays a silent
# passthrough otherwise.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
VK="$HERE/vkcap"
if [ ! -f "$VK/libvkcap.so" ]; then
    echo "building vkcap..."
    (cd "$VK" && sh build.sh)
fi
DIR="$HOME/.local/share/vulkan/implicit_layer.d"
mkdir -p "$DIR"
cp "$VK/libvkcap.so" "$DIR/libvkcap_riptideEX.so"
cat > "$DIR/VkLayer_riptideEX.json" <<EOF
{
  "file_format_version": "1.1.0",
  "layer": {
    "name": "VK_LAYER_riptideEX_capture",
    "type": "IMPLICIT",
    "library_path": "$DIR/libvkcap_riptideEX.so",
    "api_version": "1.3.0",
    "implementation_version": "1",
    "description": "RipTideEX draw capture. Enable per-process with VKCAP_ENABLE=1 (plus VKCAP_LOG/VKCAP_DUMP_DIR to steer output).",
    "enable_environment": { "VKCAP_ENABLE": "1" },
    "disable_environment": { "VKCAP_ENABLE": "0" }
  }
}
EOF
echo "installed implicit layer: $DIR/VkLayer_riptideEX.json"
echo "usage: VKCAP_ENABLE=1 VKCAP_LOG=/path/cap.jsonl VKCAP_DUMP_DIR=/path <any vulkan/dxvk/wine app>"
