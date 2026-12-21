#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
source_dir="${1:-$HOME/om2m/src/org.eclipse.om2m.site.in-cse/target/products/in-cse/linux/gtk/x86_64}"
if [[ ! -f "$source_dir/start.sh" || ! -f "$source_dir/configuration/config.ini" ]]; then
    echo "IN-CSE product not found: $source_dir" >&2
    echo "Pass the Linux x86_64 IN-CSE product directory from your Lab 5 build." >&2
    exit 1
fi
if [[ -e om2m-product ]]; then
    echo "om2m-product already exists; move it aside manually before importing." >&2
    exit 1
fi
mkdir om2m-product
# Do not copy the previous database, logs or temporary runtime state.
tar -C "$source_dir" --exclude='./database' --exclude='./log.out' --exclude='*.log' -cf - . | tar -C om2m-product -xf -
echo "Product imported. Review om2m-product/configuration/config.ini before building."
