#!/bin/sh
# Verify the release in an offline graphical Ubuntu system without installing
# a browser, Python, CUPS, Qt or Pillow during the test.
set -eu
archive=$(realpath "$1")
context=$(mktemp -d)
image="thermal-zine-offline-test:${GITHUB_RUN_ID:-local}"
name="zine-offline-${GITHUB_RUN_ID:-local}-$$"
cleanup() {
    docker rm -f "$name" >/dev/null 2>&1 || true
    rm -rf "$context"
}
trap cleanup EXIT
echo 'Preparing Canonical Ubuntu Base 22.04.5 amd64 for an offline installation test'
url='https://cdimage.ubuntu.com/ubuntu-base/releases/22.04/release/ubuntu-base-22.04.5-base-amd64.tar.gz'
curl --fail --location --silent --show-error --connect-timeout 12 --max-time 100 --retry 1 --retry-max-time 120 \
    "$url" -o "$context/ubuntu-base.tar.gz"
# Canonical's SHA256SUMS at https://cdimage.ubuntu.com/ubuntu-base/releases/22.04/release/
(cd "$context" && printf '%s  %s\n' 242cd8898b33ea806ef5f13b1076ed7c76f9f989d18384452f7166692438ff1a ubuntu-base.tar.gz | sha256sum --check)
cp /etc/ssl/certs/ca-certificates.crt "$context/ca.crt"
cat > "$context/Dockerfile" <<'DOCKER'
FROM scratch
ADD ubuntu-base.tar.gz /
COPY ca.crt /etc/ssl/certs/ca-certificates.crt
RUN echo 'deb https://archive.ubuntu.com/ubuntu jammy main universe' > /etc/apt/sources.list \
    && echo 'deb https://archive.ubuntu.com/ubuntu jammy-updates main universe' >> /etc/apt/sources.list \
    && echo 'deb https://security.ubuntu.com/ubuntu jammy-security main universe' >> /etc/apt/sources.list \
    && printf '%s\n' 'Acquire::ForceIPv4 "true";' 'Acquire::https::Timeout "12";' 'Acquire::Retries "1";' \
        'Acquire::Languages "none";' > /etc/apt/apt.conf.d/99-test \
    && apt-get -o APT::Update::Error-Mode=any update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        xvfb xauth xz-utils curl libgl1 libegl1 libgl1-mesa-dri libglx-mesa0 \
        libwayland-client0 libwayland-cursor0 libwayland-egl1 xkb-data \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home tester
USER tester
ENV HOME=/home/tester
WORKDIR /home/tester
DOCKER
echo 'Preparing the minimal X11 and Mesa graphics environment'
timeout --kill-after=20s 6m docker build --progress=plain -t "$image" "$context"
echo 'Installing and opening the release with external networking disabled'
timeout --kill-after=10s 4m docker run --init --name "$name" --rm -i --network none \
    --mount "type=bind,src=$archive,dst=/tmp/studio.tar.xz,readonly" \
    -e QT_QPA_PLATFORM=xcb -e QTWEBENGINE_DISABLE_SANDBOX=1 -e QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu \
    -e THERMAL_ZINE_STUDIO_DATA_DIR=/home/tester/profile -e QTWEBENGINE_REMOTE_DEBUGGING=127.0.0.1:9222 \
    "$image" xvfb-run -a sh -s <<'TEST'
set -eu
echo 'Extracting and installing the release'
tar -xf /tmp/studio.tar.xz
sh 'Thermal Zine Studio/install.sh'
echo 'Launching the installed editor'
"$HOME/.local/bin/thermal-zine-studio-desktop" >/tmp/studio.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
for attempt in $(seq 45); do
    kill -0 "$pid" 2>/dev/null || break
    if curl --noproxy '*' -fsS --connect-timeout 1 --max-time 2 http://127.0.0.1:9222/json/list \
        >/tmp/pages.json 2>/dev/null && grep -Eq '"title"[[:space:]]*:[[:space:]]*"Thermal Zine Studio"' /tmp/pages.json; then
        port=$(cat "$THERMAL_ZINE_STUDIO_DATA_DIR/loopback-port.txt")
        curl --noproxy '*' -fsS --connect-timeout 1 --max-time 3 "http://127.0.0.1:$port/healthz" | grep -q '"ok"'
        echo 'Verified the installed editor, bundled browser and renderer without network access'
        exit 0
    fi
    if [ $((attempt % 10)) -eq 0 ]; then
        echo "Waiting for the bundled editor, attempt $attempt"; tail -n 8 /tmp/studio.log
    fi
    sleep 1
done
cat /tmp/studio.log /tmp/pages.json >&2
exit 1
TEST
