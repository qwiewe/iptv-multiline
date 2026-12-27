#!/bin/sh
set -eu
test ! -e output/result.m3u
test ! -e config/user_config.ini
sh init.sh
for item in /iptv-api-config/*; do
    name=$(basename "$item")
    if [ ! -e "config/$name" ]; then cp -R "$item" "config/$name"; fi
done
sh tests/run.sh
PYTHONPATH=. python tests/boot.py
