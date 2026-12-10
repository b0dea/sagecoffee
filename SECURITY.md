# Security

## Reporting a problem

Please report a vulnerability privately, through **Security → Report a vulnerability** on this
repository's GitHub page. Do not open a public issue for it.

Worth reporting: anything that leaks a token, an account id or a serial number (in logs, error
messages, files or notifications), anything that lets one person reach another person's
machine or account, and unsafe handling of the stored login.

Problems in the vendor's own service or apps are the vendor's to fix; report those to Sage or
Breville.

## What this tool stores and sends

- `sagectl bootstrap` asks for your password and does not store it. It stores a login token in
  a configuration file readable only by you.
- The library talks only to the vendor's own servers, with your own account.
- The pairing link shown on a machine works like a password while its screen is showing.
  `sagectl pair` asks for it without echoing it and does not log it. Never post it.

## Supported versions

Only the newest tagged release gets fixes.
