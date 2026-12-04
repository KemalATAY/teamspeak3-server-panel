# Downloads and voluntary installation counts

[Türkçe](ISTATISTIK.md)

**Community statistics** is inside the authenticated panel. The download card reads the public GitHub Releases API on demand and caches the answer for one hour. It totals the English and Turkish release ZIP assets. A person who downloads twice contributes two downloads. Git clones and GitHub’s generated source archives do not enter this count. [GitHub release asset API](https://docs.github.com/en/rest/releases/assets)

Download and open the [standalone counter](https://github.com/KemalATAY/teamspeak3-server-panel/raw/refs/heads/main/docs/downloads.html) to see current package totals without installing or updating any panel. It queries only GitHub’s public API.

## What is sent

Sharing is off on a fresh install. A registry must be configured and the local operator must enable sharing in the panel. The screen shows the recipient HTTPS origin first. The client creates a random installation token and reports the panel version roughly once a day. The operator may separately enter a public TS3 **voice** hostname or IP and port. The field is empty by default. The application sends no visitor listings, nicknames, Query credentials, management addresses or remote commands.

The registry stores a one-way digest of the installation token, version, optional voice address and last report time. A registration seen within seven days is active. Old rows are removed after 90 days during registry activity. Turning sharing off stops new reports and requests deletion. An unreachable registry leaves deletion pending and the panel retries. Clones of an already registered database may share an identifier. Counts are self-reported and do not prove how many distinct people run the panel.

## Running the optional registry

Use a separate Ubuntu host and its own HTTPS hostname. No hosted registry is preset. On that host, clone the public repository, create a virtual environment, then start the small service. Keep the generated read token private. This runs in the foreground for first testing.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
umask 077
openssl rand -hex 32 > registry-reader.key
REGISTRY_READ_TOKEN="$(cat registry-reader.key)" PYTHONPATH="$PWD" .venv/bin/python tools/registry.py
```

For continuous use place the same executable under your service manager, set `PYTHONPATH` to the checkout and `REGISTRY_DATA` to a writable private directory. The listener is `127.0.0.1:8077`. Forward only `/v1/report` and `/v1/summary` from the registry’s HTTPS hostname to that listener. Limit incoming requests on the reverse proxy and configure its access-log policy separately. The report path accepts an installation’s own credential. The summary requires the separate reader token.

Set `usage_registry` in an operator’s root-owned panel configuration to that HTTPS origin and restart the panel. The operator can now opt in, anonymously leave the voice field blank, change it or withdraw. Set `usage_reader_token` **only** in the private maintainer dashboard that should see registrations, then restart that dashboard. Keep both tokens out of releases. Ordinary installations can read public download totals without joining.

The report endpoint records a heartbeat. It has no channel for opening a remote panel, issuing commands or managing another installation.
