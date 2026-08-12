#!/bin/sh
set -eu

if [ "${PHASE15_PROXY_HOST_OLLAMA:-0}" = "1" ]; then
    ollama_proxy_target="${PHASE15_OLLAMA_PROXY_TARGET:-host.docker.internal}"
    socat \
        TCP-LISTEN:11434,bind=127.0.0.1,reuseaddr,fork \
        "TCP:${ollama_proxy_target}:11434" &
fi

exec "$@"
