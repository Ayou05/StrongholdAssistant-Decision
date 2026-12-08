#!/usr/bin/env bash
# Use the locally patched MAA Core and its own runtime libraries.
# This wrapper only connects unless --run is explicitly passed through.
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
maa_dir="$(cd "$repo_dir/../MaaAssistantArknights-Stronghold" && pwd)"
core_dir="$maa_dir/build/bin/Debug"
deps_dir="$maa_dir/src/MaaUtils/MaaDeps/runtime/maa-arm64-osx"
core_library="$core_dir/libMaaCore.dylib"
if [[ ! -f "$core_library" || "$maa_dir/src/MaaCore/Task/Stronghold/StrongholdProtocolTaskPlugin.cpp" -nt "$core_library" ||
      "$maa_dir/src/MaaCore/Task/Stronghold/StrongholdProtocolTaskPlugin.h" -nt "$core_library" ]]; then
  echo "MAA 核心比卫戍源码旧。先在 MAA 目录运行：cmake --build build --target MaaCore -j4" >&2
  exit 2
fi
export DYLD_LIBRARY_PATH="$core_dir:$deps_dir${DYLD_LIBRARY_PATH:+:$DYLD_LIBRARY_PATH}"

exec python3 "$repo_dir/tools/maa_pc_and_android_probe.py" \
  --core-library "$core_library" \
  --task-config "$maa_dir/resource/tasks/StrongholdProtocol/StrongholdProtocol.json" \
  "$@"
