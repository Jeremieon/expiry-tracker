#!/usr/bin/env bash
# Generates a self-signed certificate for the nginx reverse proxy.
# Run this ONCE before the first `docker compose up`, and again
# whenever the certificate expires (default validity: 10 years).
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/certs"
mkdir -p "$DIR"

openssl req -x509 -nodes -newkey rsa:2048 \
  -keyout "$DIR/selfsigned.key" \
  -out "$DIR/selfsigned.crt" \
  -days 3650 \
  -subj "/CN=kiosk-expiry-tracker" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1"

echo "Certificate written to $DIR"
echo "Browsers will show a 'not secure' warning the first time — that's"
echo "expected for a self-signed cert on an internal tool. Click through"
echo "it once (or 'Advanced -> Proceed') and the browser will remember."
