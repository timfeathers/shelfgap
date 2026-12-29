#!/bin/sh
# For working on Shelfgap itself: get the newest code, copy it to your server and install it there.
# It asks for the server once and remembers it in this clone, after checking that it can connect.
set -eu
cd "$(dirname "$0")"
answers() { ssh -n -o ConnectTimeout=10 -- "$1" true; }

if [ -n "${SERVER:-}" ]; then
    server=$SERVER
    answers "$server" || { echo "Can't connect to $server." >&2; exit 1; }
else
    saved=$(git config --get shelfgap.server || true)
    server=$saved
    until [ -n "$server" ] && answers "$server"; do
        if [ -n "$server" ]; then
            echo "Can't connect to $server. Check that the address is right and the server is on. Ctrl+C stops." >&2
        fi
        printf "Your server, as name@address%s: " "${saved:+ (Enter tries $saved again)}"
        read -r server || { echo; exit 1; }
        server=${server:-$saved}
    done
    git config shelfgap.server "$server"
fi

git fetch origin main
if git merge-base HEAD origin/main >/dev/null; then
    git merge --ff-only origin/main
elif [ -z "$(git status --porcelain)" ]; then
    echo "The project's history starts afresh. Switching this copy to it."
    git reset --hard origin/main
else
    echo "The project's history starts afresh, but this copy has changes that aren't saved. Commit or remove them first." >&2
    exit 1
fi
git archive HEAD | ssh -- "$server" 'mkdir -p shelfgap && tar x -C shelfgap'
exec ssh -t -- "$server" 'sudo ./shelfgap/install.sh'
