FROM registry.opensuse.org/opensuse/tumbleweed:latest
RUN zypper --non-interactive install gcc make libnetfilter_queue-devel libmnl-devel zlib-devel \
        libcap-devel pkg-config curl rpm-build python3-pip tar gzip findutils \
    && zypper clean -a
