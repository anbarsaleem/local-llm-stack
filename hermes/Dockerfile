FROM nousresearch/hermes-agent:latest

RUN apt-get update -qq && apt-get install -y --no-install-recommends \
    gh \
    curl \
    netcat-openbsd \
    && rm -rf /var/lib/apt/lists/*

# Install pip into the hermes venv, then gcalcli for Google Calendar
RUN /opt/hermes/.venv/bin/python3 -c "import urllib.request; urllib.request.urlretrieve('https://bootstrap.pypa.io/get-pip.py', '/tmp/get-pip.py')" \
    && /opt/hermes/.venv/bin/python3 /tmp/get-pip.py \
    && /opt/hermes/.venv/bin/pip install --no-cache-dir gcalcli \
    && /opt/hermes/.venv/bin/pip install --no-cache-dir --upgrade google-auth google-auth-oauthlib \
    && rm /tmp/get-pip.py

# Add hermes user to docker group (GID 1001 on host)
RUN groupadd -g 1001 docker && usermod -aG docker hermes

COPY hermes-init.sh /usr/local/bin/hermes-init
RUN chmod +x /usr/local/bin/hermes-init
