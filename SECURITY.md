# Security

## How Fiscally Fit is meant to run

- On your own server, reachable from your home network or a VPN such as Tailscale. **Don't forward its port to the
  internet.** If you must expose it, put it behind HTTPS and an access gate (for example Cloudflare Access), and set
  `COOKIE_SECURE=true`.
- With a strong, unique `APP_SECRET` and `DB_PASSWORD` (`openssl rand -hex 32`). Keep both, and your backups, out of
  any public place. `APP_SECRET` must never change.

## What's protected and how

| | |
| --- | --- |
| Passwords | scrypt hashes; repeated failures lock the address out for a while |
| Two-step login | TOTP (any authenticator app) with one-time backup codes |
| Sessions | signed cookie; idle sign-out (per person), 30-day maximum, optional PIN lock, "sign out everywhere"; password changes end other sessions |
| Login history | every attempt recorded; optional phone alert when a new device signs in |
| Secrets at rest | SimpleFIN token, Plaid keys and access tokens, AI keys and two-step secrets: Fernet, keyed from `APP_SECRET` |
| Private data at rest | receipt photos, Home info files and photos, notes: AES-256-GCM with a random nonce, keyed from `APP_SECRET` |
| Browser | Content-Security-Policy, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`, no caching of API responses, HSTS when `COOKIE_SECURE=true` |
| People's data | each person sees only their own Personal side; the House side only with House access |
| AI | local Ollama by default; a hosted model only if you add one, behind a privacy filter (names, account numbers, contact details swapped out, amounts disguised) |

## Known limits

- The encryption key lives on the same server so the app can work. Encryption protects a stolen disk or a leaked
  database/backup, not a server that's already been taken over. Use full-disk encryption on the host too.
- Amounts, dates, payees and categories are stored unencrypted so search, totals and budgets work.
- Nightly backups are plain `pg_dump` files (the encrypted fields stay encrypted inside them).
- Receipt photos sent to a hosted AI model can't be filtered; a local vision model keeps them at home.

## Reporting a vulnerability

Please **don't open a public issue**. Use GitHub's private vulnerability reporting (the repository's *Security* tab →
*Report a vulnerability*). Include what you found, how to reproduce it and what it affects. You'll get an answer
within a week; fixes are released as soon as they're ready and credited if you'd like.
