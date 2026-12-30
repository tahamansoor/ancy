#!/bin/sh
# Installs ancy for the current user. No root and no Go needed.
# Run it again to upgrade or repair. `make dist` fills in the @...@ values.
set -eu

fail() {
    echo "ancy install: $1" >&2
    exit 1
}

# Everything is in main, called on the last line, so a download that is cut off
# runs nothing.
main() {
    version='@VERSION@'
    url=${ANCY_DOWNLOAD_URL:-https://github.com/tahamansoor/ancy/releases/download/v$version}
    home=${ANCY_INSTALL_DIR:-$HOME/.local/share/ancy}
    bin=${ANCY_BIN_DIR:-$HOME/.local/bin}

    [ "$(uname -s)" = Linux ] || fail "only Linux is supported so far"
    case "$(uname -m)" in
        x86_64 | amd64) wheel='@WHEEL_x86_64@' sum='@SHA_x86_64@' ;;
        aarch64 | arm64) wheel='@WHEEL_aarch64@' sum='@SHA_aarch64@' ;;
        *) fail "no build for this CPU: $(uname -m)" ;;
    esac
    for tool in git bash; do
        command -v "$tool" >/dev/null 2>&1 || fail "please install $tool first"
    done

    python=
    for name in python3 python3.14 python3.13 python3.12; do
        if "$name" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
            python=$name
            break
        fi
    done
    [ -n "$python" ] || fail "Python 3.12 or newer is needed"
    "$python" -c 'import venv, ensurepip' 2>/dev/null ||
        fail "Python cannot create environments; on Debian or Ubuntu: sudo apt install python3-venv"

    mkdir -p "$home/versions" "$bin"
    home=$(cd "$home" && pwd)
    link=$bin/ancy
    previous=
    if [ -L "$link" ]; then
        previous=$(readlink "$link")
        case "$previous" in
            "$home"/versions/*) previous=${previous%/bin/ancy} ;;
            *) fail "$link points somewhere else; move it away first" ;;
        esac
    elif [ -e "$link" ]; then
        fail "$link already exists and is not ancy's link; move it away first"
    fi

    # A new folder each time: the installed version keeps working until the end.
    target=$(mktemp -d "$home/versions/$version-XXXXXX")
    done_=
    trap '[ -n "$done_" ] || rm -rf "$target"' EXIT
    trap 'exit 130' INT TERM

    echo "Downloading ancy $version..."
    "$python" - "$url/$wheel" "$target/$wheel" "$sum" <<'PY' || fail "download failed"
import hashlib, sys, urllib.request

url, path, expected = sys.argv[1:]
try:
    with urllib.request.urlopen(url, timeout=60) as response:
        data = response.read()
except OSError as e:
    sys.exit(f"cannot download {url}: {e}")
if hashlib.sha256(data).hexdigest() != expected:
    sys.exit("the downloaded file does not match its checksum; nothing was changed")
with open(path, "wb") as out:
    out.write(data)
PY

    echo "Installing..."
    "$python" -m venv "$target" || fail "could not create the environment"
    # By file path, never by name: ancy on PyPI is not this project.
    "$target/bin/pip" install --quiet --disable-pip-version-check "$target/$wheel" ||
        fail "could not install"
    rm "$target/$wheel"
    "$target/bin/ancy" --version >/dev/null || fail "the installed ancy does not start"

    ln -s "$target/bin/ancy" "$bin/.ancy-new-$$"
    mv -f "$bin/.ancy-new-$$" "$link"  # replaces the old link in one step
    done_=1

    # Keep the version just replaced, which may still be running.
    for old in "$home"/versions/*; do
        [ "$old" = "$target" ] || [ "$old" = "$previous" ] || rm -rf "$old"
    done

    echo "Installed $("$link" --version) as $link"
    case ":$PATH:" in
        *":$bin:"*) ;;
        *) echo "$bin is not on your PATH. Add this to your shell's startup file:"
           echo "  export PATH=\"$bin:\$PATH\"" ;;
    esac
    echo "Then run ancy from your project folder."
}

main "$@"
