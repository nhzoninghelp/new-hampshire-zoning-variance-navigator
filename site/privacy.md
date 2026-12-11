---
title: "Privacy policy · New Hampshire Zoning Variance & ZBA Navigator"
description: "What the New Hampshire Zoning Variance & ZBA Navigator connector receives, keeps and sends: request contents are not stored, logs hold no content, and it contacts only the towns' official websites."
url: https://nhzoninghelp.com/privacy
language: en
updated: 2026-12-11
---

# Privacy policy

New Hampshire Zoning Variance & ZBA Navigator is free and asks for no account, no sign-in and no payment. The plugin and its connector have no analytics and no telemetry. It can be used in two ways: the plugin with its hosted connector, or the same code run on your own computer.

## The plugin and its hosted connector

The plugin is text only: instructions for Claude, written in Markdown. Nothing in it runs on your computer.

**What the connector receives.** Only what Claude sends in a tool call: a town, dates, a street or ordinance section, the address of a document on a town's website, quotes to check against a public record, or, to look up a property card, an address or a map and lot. Your own files (plans, applications, letters, transcripts) are read by Claude in your conversation and are never sent to the connector, which refuses file paths and addresses outside the towns' official sources.

**What it keeps.** Request contents are used only to produce that answer and are not stored: not in a database, files or logs. The logs record, for each request, the time, the method, the tool name, the result code and how long it took, and nothing else. They are kept for at most 30 days. Network addresses are used only for rate limiting, held in memory for at most one hour, and never logged. The connector does keep a copy of the public records it reads from the towns' websites (agendas, minutes, decisions, ordinances, and the property cards looked up), so that later questions can be answered without reading them again. It keeps no record of who asked for them or of the questions asked.

**What it sends.** Nothing is shared with third parties. The only outgoing requests are to the towns' official websites and the services they use to publish records, described below. A property card lookup sends the address or map and lot you asked about to the town's assessing service, the same request its search box makes.

**Hosting.** The server runs on a machine operated by this project. Requests reach it only through Cloudflare (a Cloudflare Tunnel; no port is open to the internet), so Cloudflare carries them and may keep its own technical records under the [Cloudflare privacy policy](https://www.cloudflare.com/privacypolicy/). Such records are used only to diagnose problems.

What you type into Claude and the documents Claude reads for you are handled by Claude under Anthropic's terms and your account settings, as with any conversation.

## Running it on your own computer

Everything stays on your computer, with no server in between:

- **Your case folder:** your documents, the notes and the exported package, in the folder you choose.
- **The data folder:** a cache of the public documents read (PDF files, their text and a search index), page images rendered, and, if you install them, the optional reading tools and speech model. By default `~/.new-hampshire-zoning-variance-navigator`. Delete it at any time; it is rebuilt as needed.
- **Recordings and transcripts:** transcription runs on your computer. Recordings are never uploaded.

Only if you agree to install the optional tools does it contact the Python Package Index (pypi.org), for the reading and transcription packages, and huggingface.co, once, for the speech model.

## What both contact, and how

Only to read public records:

- the town's official website and the services it uses to publish agendas, minutes, the zoning ordinance and assessing records (for example a city file server or Vision Government Solutions);
- robots.txt on each of those sites.

Each request identifies itself as `new-hampshire-zoning-variance-navigator/<version> (+https://github.com/nhzoninghelp/new-hampshire-zoning-variance-navigator)`. It honours robots.txt, waits at least one second between requests to the same site (longer when a site asks), and never signs in, solves CAPTCHAs or downloads video. Where a site does not allow automated reading, you get the site's address and steps instead.

The requests contain only what is needed to read a public page: the page's address, the year of an agenda archive being listed (the same request the site's year menu makes), or the property address being looked up in the assessor's database. Nothing else about you or your case is sent.

## The information pages

The pages at `nhzoninghelp.com` use no cookies and no tracking. They use Cloudflare Web Analytics, which counts page views without cookies or other stored identifiers: which page was viewed, the referring site, the country, the type of browser and device, and page load times. It does not build profiles of visitors. The connector itself has no analytics script.

## The contact form

If you use the contact form at [https://nhzoninghelp.com/contact](https://nhzoninghelp.com/contact), your message, the topic you choose and, if you give it, your e-mail address are sent by e-mail to the person who runs this project. They are not stored on any server or written to any log. Messages are kept in that mailbox only as long as needed to reply, and are never published or shared without your permission. Cloudflare Turnstile checks that the form is sent by a person, not a bot; it processes information about your browser and connection for that purpose under the [Cloudflare privacy policy](https://www.cloudflare.com/privacypolicy/).

## Changes and contact

Changes to this policy are published on this page with a new date. Last changed: 2026-12-10. For privacy questions, use the contact form at [https://nhzoninghelp.com/contact](https://nhzoninghelp.com/contact) or write to [info@nhzoninghelp.com](mailto:info@nhzoninghelp.com).
