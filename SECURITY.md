# Security policy

Report suspected vulnerabilities through a private GitHub security advisory for this repository. Include a reproduction, affected route and impact; avoid publishing exploitable details before a fix is available.

The service is read-only for Bitcoin. It never requests a seed phrase, private key, wallet signature or transaction signing. Bitcoin Core RPC credentials are operator environment settings and are never returned by API routes. Core RPC should remain on a private interface. User input cannot choose an arbitrary outbound URL or initiate network scans. Raw public crawler IPs and local peer addresses are not stored or exposed.

The default API has bounded request size, query ranges, SSE connection count and a basic in-process rate guard. A high-traffic public deployment needs TLS, a reverse proxy, per-client rate limiting, monitoring and regular backups. PDF generation uses fixed-size summaries from a bounded recent block slice. Report HTML escapes observed fields.

## Known transitive advisory

The December 2026 `pip-audit` run found **CVE-2026-137940** in Pillow 13.0.0, which ReportLab depends on. The described crash path requires an application to run Pillow ImageMath division or modulo on a crafted mode-I TIFF. This service has no image upload, TIFF decoding or ImageMath path; its PDF route draws text and shapes from bounded block records. No upstream fixed Pillow version was available when checked. The CI dependency scan explicitly ignores this single advisory with this rationale while still scanning for other findings. Revisit the exception when a fixed version is published or when image functionality is added.

`npm audit --omit=dev --audit-level=high` reported zero findings in the local production dependency graph at the same check. Git history and CI secret scans are also part of publication checks. No security scan result is a guarantee of absence of vulnerabilities.
