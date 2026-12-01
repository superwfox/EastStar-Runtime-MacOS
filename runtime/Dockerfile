FROM alpine:3.23.0@sha256:51183f2cfa6320055da30872f211093f9ff1d3cf06f39a0bdb212314c5dc7375
RUN apk add --no-cache ca-certificates gnutls wine=10.19-r0 xvfb=21.1.23-r0 \
    && install -d -m 1777 /tmp/.X11-unix
COPY entrypoint.sh /usr/local/bin/eaststar-server
WORKDIR /game
ENTRYPOINT ["/usr/local/bin/eaststar-server"]
HEALTHCHECK --interval=3s --timeout=2s --start-period=90s --retries=6 \
    CMD port=$(printf '%04X' "$EASTSTAR_PORT") && awk -v suffix=":$port" '$2 ~ (suffix "$") && $4 == "07" {found=1} END {exit !found}' /proc/net/udp /proc/net/udp6
