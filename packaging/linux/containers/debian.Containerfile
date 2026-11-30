FROM docker.io/library/debian:12
ENV PIP_BREAK_SYSTEM_PACKAGES=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config \
        libnetfilter-queue-dev libmnl-dev zlib1g-dev libcap-dev curl ca-certificates \
        python3-pip dpkg-dev \
    && rm -rf /var/lib/apt/lists/*
