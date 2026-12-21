# Privacy policy — Hadith Check (@CheckHadithBot)

Last updated: 2026-12-19

Hadith Check is designed to keep as little data as possible. This policy applies to
the Telegram bot `@CheckHadithBot` and to the service that answers it. It is written with
the Turkish Personal Data Protection Law (KVKK, No. 6698) and the EU General Data
Protection Regulation (GDPR) in mind.

## What we do not store

By default we store **none** of the following:

- the text of your messages;
- images you send;
- your Telegram user ID, name, username or phone number;
- the chats or groups you use the bot in.

Your message or image is processed in memory to search the hadith collections, then
discarded:

- On its way from the bot to the search worker, it passes through an in-memory queue
  (Redis) that is configured **without persistence**, so it is never written to disk.
  The queued job is removed as soon as a worker picks it up, and the result is deleted
  as soon as it has been read (at most 10 seconds later).
- Images are read by the OCR program through a temporary file on a RAM-only file system
  (`tmpfs`), which is deleted right after reading.
- When the bot reads text from an image, it shows that text back to you so that you can
  see what was searched. It is not kept.

## What our logs contain

Our server logs contain only:

- the type of event (for example "check", "share", "rate limited");
- timings (how long a check took);
- a salted hash of your user ID (a one-way code; without our secret salt it cannot be
  turned back into your ID);
- the match status of a check (FOUND, CLOSEST or NOT_FOUND) and the interface
  language.

The logging code drops any other field, so message text cannot reach the logs by
accident. This is covered by automated tests.

## Kept in memory only

- **Rate limit**: to keep the service fair (20 checks per hour), we count recent checks
  per hashed user ID, in memory.
- **Language choice**: if you use `/lang`, your choice is kept in memory, keyed by the
  hashed user ID.

Both are lost whenever the bot restarts and are never written to disk.

## Telegram

Messages travel through Telegram's servers, which are governed by
[Telegram's privacy policy](https://telegram.org/privacy). We have no control over
what Telegram stores.

## Research data (not active)

A future, **opt-in** `/donate` feature may let you choose to share an anonymized message
for research, with `/forget` to delete it. It is not active. It will not be turned on
without updating this policy, and nothing is ever collected without your explicit
agreement.

## Your rights

Because we do not store personal data, there is normally nothing to access, correct or
delete. If you have a question or a request under KVKK or GDPR, open an issue at
https://github.com/Awsan01/hadith-check/issues (do not include personal data there).

## Changes

Changes to this policy are made in this file, and its history is public in the
repository.
