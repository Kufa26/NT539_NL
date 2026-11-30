FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 LC_ALL=C
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends iproute2 iputils-ping iperf3 procps \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY lab /app/lab
COPY config/topology.json /app/config/topology.json
COPY catalog /app/catalog
EXPOSE 8000
CMD ["python", "-m", "lab.service"]

