FROM guovern/iptv-api@sha256:f1ddb8285f22c0bde82b3562c49836f5f481ccf6498075265c797dcdaaac1866
WORKDIR /iptv-api
COPY overlay/ ./
COPY tests/ ./tests/
COPY examples/ ./examples/
COPY init.sh ./init.sh
COPY LICENSE README.md ./overlay-info/
ENV IPTV_API_SKIP_VERSION_CHECK=1
RUN python -c "import json;assert json.load(open('version.json'))['version']=='3.1.0'" && sh tests/run.sh
