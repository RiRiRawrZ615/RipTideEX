#!/bin/sh
# build vkcap layer + test apps (POC C)
set -e
cd "$(dirname "$0")"
DIR="$(pwd)"
gcc -O2 -g -Wall -Wextra -fPIC -shared -o libvkcap.so vkcap.c -lpthread
gcc -O2 -g -Wall -Wextra -o vkcap_test vkcap_test.c -lvulkan
gcc -O2 -g -Wall -Wextra -o vkcap_rec_test vkcap_rec_test.c -lvulkan
# generate manifest with ABSOLUTE library_path (this loader passes it straight to dlopen)
cat > vk_layer_foss_vkcap.json <<EOF
{
  "file_format_version": "1.2.0",
  "layer": {
    "name": "VK_LAYER_FOSS_vkcap",
    "type": "GLOBAL",
    "api_version": "1.3.0",
    "implementation_version": "0",
    "description": "FOSS POC draw-capture layer (ninja-ripper style) for Linux. Logs JSONL draw events; VKCAP_DUMP_BUFFERS=1 dumps host-visible VB/IB contents.",
    "intro_text": "vkcap POC layer. Env: VKCAP_LOG, VKCAP_DUMP_BUFFERS, VKCAP_DUMP_DIR",
    "function": "vkcap_GetInstanceProcAddr",
    "library_path": "$DIR/libvkcap.so"
  }
}
EOF
echo "built: libvkcap.so vkcap_test vkcap_rec_test + manifest (library_path=$DIR/libvkcap.so)"
