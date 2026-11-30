FROM registry.fedoraproject.org/fedora:latest
RUN dnf -y install gcc make libnetfilter_queue-devel libmnl-devel zlib-devel libcap-devel \
        systemd-devel curl rpm-build python3-pip file desktop-file-utils libxml2 \
    && dnf clean all
