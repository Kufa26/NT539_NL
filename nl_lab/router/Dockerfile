FROM debian:bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends iproute2 iputils-ping snmp snmpd procps \
    && rm -rf /var/lib/apt/lists/*

COPY router/snmpd.conf /etc/snmp/snmpd.conf
COPY router/entrypoint.sh /usr/local/bin/router-entrypoint
RUN chmod 0755 /usr/local/bin/router-entrypoint

ENTRYPOINT ["/usr/local/bin/router-entrypoint"]
