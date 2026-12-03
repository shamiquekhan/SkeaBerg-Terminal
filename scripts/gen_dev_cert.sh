#!/bin/sh
# Generate a self-signed certificate for local TLS testing only.
# Never commit or use these files in production.
set -eu

mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
  -keyout certs/dev-key.pem \
  -out certs/dev-cert.pem \
  -subj "/CN=localhost" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

echo "wrote certs/dev-cert.pem and certs/dev-key.pem"
echo "run: make api API_SSL_CERTFILE=certs/dev-cert.pem API_SSL_KEYFILE=certs/dev-key.pem"
