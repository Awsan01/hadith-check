# Security policy

## Reporting a vulnerability

Please do **not** open a public issue. Use GitHub's private reporting instead:
[Security, then Report a vulnerability](https://github.com/Awsan01/hadith-check/security/advisories/new).
You will get an answer within 7 days.

Useful details: the affected component (bot, API, worker, deployment files), steps to
reproduce, and the impact you see.

## Scope

In scope: this repository's code and deployment files, including the internal API, the
worker queue, the Docker image and `deploy/`.

Especially important: anything that could make the bot show text that is not verbatim
from its sources, attach a wrong grading or source, store or log user messages, images
or IDs, or let a third party inject Telegram updates.

Out of scope: Telegram itself, and the upstream data sources (report problems in hadith
texts to their publishers).

## Supported versions

Only the latest release is supported.
