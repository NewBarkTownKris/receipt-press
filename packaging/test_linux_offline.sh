#!/bin/sh
# Exercise the release on a minimal graphical system without network or build tools.
set -eu
archive=$(realpath "$1")
image="thermal-zine-offline-test:${GITHUB_RUN_ID:-local}"
docker build -t "$image" - <<'DOCKER'
FROM ubuntu:22.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    xvfb xauth xz-utils curl libgl1 libegl1 libgl1-mesa-dri libglx-mesa0 \
    libwayland-client0 libwayland-cursor0 libwayland-egl1 xkb-data \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home tester
USER tester
WORKDIR /home/tester
DOCKER
docker run --rm -i --network none --mount "type=bind,src=$archive,dst=/tmp/studio.tar.xz,readonly" \
    -e QT_QPA_PLATFORM=xcb -e QTWEBENGINE_DISABLE_SANDBOX=1 -e QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu \
    -e THERMAL_ZINE_STUDIO_DATA_DIR=/home/tester/profile -e QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9222 \
    "$image" xvfb-run -a sh -s <<'TEST'
set -eu
tar -xf /tmp/studio.tar.xz
sh 'Thermal Zine Studio/install.sh'
"$HOME/.local/bin/thermal-zine-studio-desktop" >/tmp/boot.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for attempt in $(seq 60); do
    if ! kill -0 "$pid" 2>/dev/null; then break; fi
    if curl -fsS http://127.0.0.1:9222/json/list 2>/dev/null | grep -q '"title": "Thermal Zine Studio"'; then
        port=$(cat "$THERMAL_ZINE_STUDIO_DATA_DIR/loopback-port.txt")
        curl -fsS "http://127.0.0.1:$port/healthz" | grep -q '"ok"'
        echo 'Offline Linux install, bundled browser and local renderer started.'
        exit 0
    fi
    sleep 1
done
cat /tmp/boot.log >&2
exit 1
TEST
