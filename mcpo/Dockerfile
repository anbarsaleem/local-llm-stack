FROM python:3.12-slim

# Install Node.js 20 LTS + envsubst (gettext-base)
RUN apt-get update && \
    apt-get install -y --no-install-recommends curl gnupg gettext-base && \
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

# Install mcpo (MCP → OpenAPI proxy)
RUN pip install --no-cache-dir mcpo

# Pre-install GitHub MCP server package
RUN npm install -g @modelcontextprotocol/server-github

COPY entrypoint.sh /entrypoint.sh
COPY config.json.template /config/config.json.template
RUN chmod +x /entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
