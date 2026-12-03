FROM docker.io/library/archlinux:latest
RUN pacman -Syu --noconfirm --needed base-devel libnetfilter_queue libmnl zlib libcap python-pip curl \
    && pacman -Scc --noconfirm \
    && useradd -m builder
