#!/bin/sh
# The packager substitutes the release version before archiving this file.
set -eu
version='@VERSION@'
app='Thermal Zine Studio'
id='io.github.newbarktownkris.ThermalZineStudio'
src=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd -P)
base="$HOME/.local/opt/thermal-zine-studio"
target="$base/$version"
bin="$HOME/.local/bin"
entry="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
link="$bin/thermal-zine-studio-desktop"

mkdir -p -- "$base" "$bin" "$entry"
exec 9>"$base/.install.lock"
flock 9

case ${1:-} in
    --uninstall)
        # An older version's uninstaller must not remove a newer version's launcher.
        if [ "$(readlink -- "$link" || true)" = "$target/$app" ]; then
            rm -f -- "$link" "$entry/$id.desktop"
        fi
        if [ -f "$target/.studio-release" ] && [ "$(cat "$target/.studio-release")" = "$version" ]; then
            rm -rf -- "$target"
        fi
        exit 0 ;;
    '') ;;
    *) echo 'Usage: sh install.sh [--uninstall]' >&2; exit 2 ;;
esac

if [ -e "$link" ] && [ ! -L "$link" ]; then
    echo "A different executable already occupies $link" >&2
    exit 1
fi
[ -x "$src/$app" ] && [ -s "$src/_internal/thermal_studio/zine_icon.png" ] || {
    echo 'Extract the complete application archive before installing.' >&2
    exit 1
}
stage=$(mktemp -d "$base/.install-XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
if [ ! -e "$target" ]; then
    cp -a -- "$src/." "$stage/app"
    printf '%s\n' "$version" > "$stage/app/.studio-release"
    mv -T -- "$stage/app" "$target"
elif [ ! -f "$target/.studio-release" ] || [ "$(cat "$target/.studio-release")" != "$version" ]; then
    echo "Another installation occupies $target" >&2
    exit 1
fi

# The desktop entry specification escapes quoted Exec arguments twice, and
# treats percent signs as field codes. Icon paths use only string escaping.
exec_path=$(printf '%s' "$link" | sed 's/["$\x60\\]/\\&/g;s/%/%%/g;s/\\/\\\\/g')
icon_path=$(printf '%s' "$target/_internal/thermal_studio/zine_icon.png" | sed 's/\\/\\\\/g')
desktop=$(mktemp "$entry/.$id.XXXXXXXX")
trap 'rm -rf -- "$stage"; rm -f -- "$desktop"' EXIT
cat > "$desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Thermal Zine Studio
GenericName=Zine Editor
Exec="$exec_path"
Icon=$icon_path
Terminal=false
Categories=Graphics;Publishing;
Keywords=zine;receipt;thermal;halftone;
StartupWMClass=Thermal Zine Studio
EOF
chmod 644 "$desktop"
ln -sfnT -- "$target/$app" "$link"
mv -fT -- "$desktop" "$entry/$id.desktop"
printf 'Installed %s %s. Open it from the Graphics menu or run "%s".\n' "$app" "$version" "$link"
