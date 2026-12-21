# Putting the signing key in GitHub (so GitHub builds install over each other)

The key lives in `keystore/` on the computer that ran `make_keystore.sh`. It is never committed.
GitHub Actions reads it from four repository secrets instead
(repo > Settings > Secrets and variables > Actions > New repository secret):

| Secret | Value |
|---|---|
| `MAX_KEYSTORE_BASE64` | the keystore file as base64: `base64 -w0 keystore/max-release.jks` (Windows PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("keystore\max-release.jks"))`) |
| `MAX_KEYSTORE_PASSWORD` | `storePassword` from `keystore/keystore.properties` |
| `MAX_KEY_ALIAS` | `max` |
| `MAX_KEY_PASSWORD` | `keyPassword` from `keystore/keystore.properties` |

With the GitHub CLI, from this folder:

```sh
gh secret set MAX_KEYSTORE_BASE64 < <(base64 -w0 keystore/max-release.jks)
gh secret set MAX_KEYSTORE_PASSWORD --body "$(grep storePassword keystore/keystore.properties | cut -d= -f2)"
gh secret set MAX_KEY_ALIAS --body max
gh secret set MAX_KEY_PASSWORD --body "$(grep keyPassword keystore/keystore.properties | cut -d= -f2)"
```

Use the SAME key everywhere (your PC builds and GitHub builds). A phone only accepts an update signed
with the key the app was first installed with.
