# Security Policy

## Supported Versions

ESA-ADB Audit is under active development. Security fixes are applied to the latest `main` branch only.

## Reporting a Vulnerability

Please do **not** report security vulnerabilities through public GitHub issues, discussions, or pull requests.

Instead, use **GitHub Private Vulnerability Reporting** on this repository:

1. Open the repository's **Security** tab on GitHub.
2. Select **Advisories** -> **Report a vulnerability** (or go directly to https://github.com/vicennpacheco/esa-adb-audit/security/advisories/new).
3. Provide a clear description of the issue, including:
   - The affected file, module, or workflow.
   - Steps to reproduce or a minimal proof of concept.
   - The potential impact and any suggested mitigation.

Please do not include raw ESA-ADB dataset files, private keys, or personal data in your report.

> **Note while the repository is private:** Private Vulnerability Reporting is enabled for external reporters once the repository is made public. While private, authorized collaborators can submit a draft repository security advisory from the **Security** tab.

## Response Expectations

This is an independent research and portfolio project maintained on a best-effort basis. We aim to acknowledge valid reports within 7 days and coordinate a fix before public disclosure.

## Scope

In scope:
- Archive verification and extraction (`src/esa_audit/archive.py`), data ingestion, and the local operator tool.
- CI workflows and dependency management in this repository.

Out of scope:
- Operational spacecraft or production flight-control use (this project is a research and evaluation benchmark, not certified for mission operations).
- Vulnerabilities exclusively inside upstream third-party dependencies or external datasets, which should also be reported to their respective maintainers.
