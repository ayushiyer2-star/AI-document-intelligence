# MinIO no longer publishes community container images (2025), so we build the
# open-source server from its official Go module.
FROM golang:1.24-alpine AS build
ENV CGO_ENABLED=0 GOFLAGS=-trimpath
RUN apk add --no-cache git \
    && go install github.com/minio/minio@latest \
    && go install github.com/minio/mc@latest

FROM alpine:3.20
RUN apk add --no-cache ca-certificates curl
COPY --from=build /go/bin/minio /usr/bin/minio
COPY --from=build /go/bin/mc /usr/bin/mc
EXPOSE 9000 9001
ENTRYPOINT ["minio"]
