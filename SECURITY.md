# Security

Send a private report via the repository's vulnerability-reporting interface when it is enabled, or contact the owner through a previously established private channel. Include the affected version, exposure, impact and a minimal synthetic reproduction. Exclude keys, cookies, real project files and clinical data. Embargo details until maintainers agree on disclosure.

The standard workstation deployment binds to loopback. Use an access token, HTTPS and a trusted proxy for remote deployments. Audit any configured relay or browser profile access and avoid exposing the underlying VNC service. Keep local credentials and evidence files outside releases. Rotate any confirmed exposed key and review prior Git history where available.

The current snapshot is an owner-review candidate. A public security support window will be set with the initial release decision.
