# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One person who owns and runs 20 to 200 Telegram accounts, mostly in the evening in a dim room, on a desktop screen. (Thousands of accounts must keep working.)

## Product Purpose

Omnigram keeps a person's own Telegram accounts healthy and working from one desktop window. Four jobs matter equally: checking accounts (status, spam, proxies), broadcasts and their runs, chats with AI replies, and warm-up and other background jobs. Success: the user sees at once what is running and what needs attention, and starts any of the four jobs in a click or two.

## Positioning

Every account keeps its own proxy, pace, allowance and history, and long jobs survive a restart or move to the user's own server. Broadcasts go only to people who know the account.

## Operating Context

A native desktop app (Python, PySide6 / Qt widgets, Windows, macOS and Linux), not a web page. Long sessions with a dense account list, filters and actions on many accounts at once. Single-account work opens in its own window. Telegram Desktop is usually open next to it.

## Capabilities and Constraints

- Every existing feature stays reachable; navigation may be regrouped.
- English and Russian; Russian texts are longer and must fit.
- Tables are painted Model/View with no widget per row, so thousands of accounts stay fast.
- Accounts without a proxy never connect without the user's explicit OK; that warning stays a blocking step.
- No profile, limit or status is ever called safe: Telegram publishes no safe numbers.
- Icons are bundled Lucide SVGs.
- Proxy logins, passwords, keys and tokens are never shown in lists.

## Brand Commitments

The name Omnigram and the existing logo (`assets/logo.png`: a network of nodes, cyan to violet on deep navy).

## Evidence on Hand

The running app with synthetic sample data. No testimonials, customer numbers or usage claims exist.

## Product Principles

1. What needs attention comes before what is fine.
2. What is running is always visible and can always be stopped.
3. An action says which accounts it will touch before it starts.
4. Density with order: many rows, few styles.
5. Refusals and limits are stated plainly, never decorated or hidden.

## Accessibility & Inclusion

Text contrast of at least 4.5:1, visible keyboard focus, and no state shown by colour alone.
