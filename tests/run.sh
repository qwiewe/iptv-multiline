#!/bin/sh
set -eu
python -m compileall -q main.py service/app.py utils/aggregator.py utils/channel.py utils/discover.py utils/six.py utils/live_quality.py
PYTHONPATH=. python tests/offline.py
