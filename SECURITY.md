# Security Policy

## Reporting a vulnerability

Open a [private security advisory](https://github.com/ken-ty/claude-code-exporter/security/advisories/new).
Please do not file a public issue for something exploitable.

## What is exposed

**`/metrics` binds `0.0.0.0` by default** so a Prometheus server on the LAN can reach
it. It serves counts, memory and CPU.

It does **not** serve working directories, session names, session IDs, prompts, or any
other session content. That is enforced by a test.

Restrict it with `--bind 127.0.0.1` and reach it over an SSH tunnel if the network is
not trusted. There is no authentication or TLS, which is a deliberate limit for a
single-file tool with no dependencies.

**Session counts are still information.** They reveal when you are working and how
hard. Treat the endpoint accordingly on a shared network.

## Privileges

Runs as a normal user, reads its own registry, and calls `ps`. It needs no elevated
privileges and should not be given any.
