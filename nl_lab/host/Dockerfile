FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends iproute2 iputils-ping iperf3 \
    && rm -rf /var/lib/apt/lists/*

COPY host/entrypoint.sh /usr/local/bin/host-entrypoint
RUN chmod 0755 /usr/local/bin/host-entrypoint
ENTRYPOINT ["/usr/local/bin/host-entrypoint"]
