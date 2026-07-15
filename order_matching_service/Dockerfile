FROM golang:1.21-alpine AS builder

WORKDIR /app

# Copy all source first so go mod tidy can resolve packages.
# Once Go is installed locally, run `go mod tidy` and commit go.sum
# so this step benefits from Docker layer caching.
COPY . .
RUN go mod tidy && \
    CGO_ENABLED=0 GOOS=linux go build -o ome ./main.go

FROM alpine:3.19
WORKDIR /app
COPY --from=builder /app/ome .
ENTRYPOINT ["./ome"]
