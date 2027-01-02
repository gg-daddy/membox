FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive
ENV BLOOD_CC=clang-18
ENV BLOOD_CPU=generic
ENV PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

# ubuntu:24.04 ships clang-18 in the distro archive, matching CI BLOOD_CC=clang-18.
# libc6-dev and binutils are required because Blood invokes clang to link programs.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        binutils \
        ca-certificates \
        clang-18 \
        curl \
        gh \
        git \
        gzip \
        libc6-dev \
        passwd \
        python3 \
        ripgrep \
        sudo \
        tar \
    && rm -rf /var/lib/apt/lists/* \
    && if ! id -u ubuntu >/dev/null 2>&1; then \
         useradd --create-home --shell /bin/bash --uid 1000 --user-group ubuntu; \
       fi \
    && echo 'ubuntu ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/ubuntu \
    && chmod 0440 /etc/sudoers.d/ubuntu

COPY install-cloud-tools.sh /tmp/install-cloud-tools.sh
RUN bash /tmp/install-cloud-tools.sh \
    && rm -f /tmp/install-cloud-tools.sh

USER ubuntu
WORKDIR /home/ubuntu
