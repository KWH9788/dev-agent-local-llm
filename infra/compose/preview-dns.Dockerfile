FROM coredns/coredns:1.15.0@sha256:0a9d8c8ddf34347eb59aad9a8784f0710de88d6d112726d11d271f9bc6daca26 AS upstream
FROM python:3.12-slim-bookworm@sha256:34386ef0cb081344d7ec1c103ba398e6e9f64e9ab3a1509accc92a4e24a07258 AS binary
COPY --from=upstream /coredns /upstream-coredns
# Copy without upstream's privileged-port file capability. DNS listens on 1053 in the container.
RUN install -m 0555 /upstream-coredns /coredns

FROM scratch
COPY --from=binary /coredns /coredns
COPY --chmod=0444 preview-dns.Corefile /Corefile
ENTRYPOINT ["/coredns"]
