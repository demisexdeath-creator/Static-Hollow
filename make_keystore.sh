#!/usr/bin/env bash
# Makes the signing key for Max's phone app (once). Every APK signed with it can install over the last one.
# Keep keystore/ safe and private: if you lose it, the next APK won't install over the old app (you'd have to
# uninstall first). It's in .gitignore, so it never goes to GitHub; use GitHub secrets for that instead
# (see keystore_to_github_secrets.md).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p keystore
if [ -f keystore/max-release.jks ]; then
  echo "keystore/max-release.jks already exists; not touching it."
  exit 0
fi
PASS="$(head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 24)"
keytool -genkeypair -v \
  -keystore keystore/max-release.jks -storetype PKCS12 \
  -alias max -keyalg RSA -keysize 2048 -validity 10000 \
  -storepass "$PASS" -keypass "$PASS" \
  -dname "CN=Max phone, O=Max, C=US" >/dev/null 2>&1
cat > keystore/keystore.properties <<PROPS
storePassword=$PASS
keyPassword=$PASS
keyAlias=max
PROPS
chmod 600 keystore/keystore.properties keystore/max-release.jks
echo "Made keystore/max-release.jks (alias max). Passwords are in keystore/keystore.properties."
