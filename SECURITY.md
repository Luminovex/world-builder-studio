# Security

The current release candidate is the review target. Use GitHub private vulnerability reporting under Security if enabled. If unavailable, open a public issue requesting a private channel without disclosing the vulnerability. Include version and sanitized reproduction steps only in the private report.

Use trusted providers, recipes, archives and dedicated local directories. Files may be large or compressed. Inputs are not sandboxed. SHA-256 checks detect changes relative to the manifest. An attacker who can replace both files can replace their hashes. Do not store credentials in provider URLs. Cache metadata, history and logs can contain full URLs and local paths.
