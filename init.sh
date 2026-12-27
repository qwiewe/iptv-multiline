#!/bin/sh
set -eu
umask 077
mkdir -p config/local output
for name in user_config.ini user_demo.txt; do
  if [ ! -e "config/$name" ]; then cp "examples/$name" "config/$name"; fi
done
for name in subscribe local whitelist blacklist epg extra-v4 extra-v6; do
  if [ ! -e "config/$name.txt" ]; then : > "config/$name.txt"; fi
done
printf '%s\n' 'Edit config/user_demo.txt and config/local.txt or config/subscribe.txt before starting.'
