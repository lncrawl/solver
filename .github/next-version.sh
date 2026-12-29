#!/bin/sh
# Print the version that follows another, with one part of it raised.
#
# A release is asked for as major, minor or patch, and this is the one place
# that turns the word into a number.
#
# Usage: .github/next-version.sh 0.3.1 minor    (prints 0.4.0)
set -eu

current="${1:-}"
part="${2:-}"
current="${current#v}"

# A prerelease has no plain successor: 0.4.0-rc.1 could go on to 0.4.0 or to
# 0.4.1, and guessing would publish a version nobody chose.
if ! printf '%s' "$current" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
	echo "'$current' is not a plain version (want 0.3.1), so there is nothing to count up from" >&2
	exit 1
fi

major="${current%%.*}"
rest="${current#*.}"
minor="${rest%%.*}"
patch="${rest#*.}"

case "$part" in
major) echo "$((major + 1)).0.0" ;;
minor) echo "$major.$((minor + 1)).0" ;;
patch) echo "$major.$minor.$((patch + 1))" ;;
*)
	echo "usage: $0 <version> <major|minor|patch>" >&2
	exit 2
	;;
esac
