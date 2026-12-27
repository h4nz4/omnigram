---
name: Omnigram
description: A desktop app for running your own Telegram accounts, drawn like a printed star chart.
colors:
  bg: "#141a45"
  rail: "#1c2357"
  panel: "#1a2150"
  field: "#0f1438"
  line: "#2e377a"
  edge: "#5f6bb8"
  track: "#46519f"
  hover: "#212966"
  selected: "#2b3580"
  text: "#eef0ff"
  muted: "#a9b1e3"
  "off": "#737dbd"
  accent: "#56c7f2"
  accent-hover: "#7ad5f7"
  on-accent: "#0d1236"
  needs-you: "#f4cf7a"
  good: "#8fe3c0"
  bad: "#ff9a9a"
  parked: "#c0a8ff"
  bubble-out: "#2f4aa8"
  bubble-in: "#232b6b"
  bubble-out-muted: "#cdd6ff"
typography:
  page-title:
    fontFamily: "Golos Text"
    fontSize: "26px"
    fontWeight: 600
  panel-title:
    fontFamily: "Golos Text"
    fontSize: "20px"
    fontWeight: 600
  section-title:
    fontFamily: "Golos Text"
    fontSize: "16px"
    fontWeight: 600
  body:
    fontFamily: "Golos Text"
    fontSize: "14px"
    fontWeight: 400
    fontFeature: "tnum"
  strong:
    fontFamily: "Golos Text"
    fontSize: "14px"
    fontWeight: 600
    fontFeature: "tnum"
  note:
    fontFamily: "Golos Text"
    fontSize: "13px"
    fontWeight: 400
  small:
    fontFamily: "Golos Text"
    fontSize: "12px"
    fontWeight: 400
  log:
    fontFamily: "Consolas, JetBrains Mono, Menlo, monospace"
    fontSize: "13px"
    fontWeight: 400
rounded:
  item: "4px"
  control: "6px"
  thumb: "8px"
  bubble: "12px"
spacing:
  tight: "2px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  page-top: "20px"
  page-side: "24px"
components:
  button:
    textColor: "{colors.text}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: "7px 14px"
  button-hover:
    backgroundColor: "{colors.hover}"
  button-pressed:
    backgroundColor: "{colors.selected}"
  button-disabled:
    textColor: "{colors.off}"
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.on-accent}"
    typography: "{typography.strong}"
    rounded: "{rounded.control}"
    padding: "7px 14px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-primary-disabled:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.off}"
  button-danger:
    textColor: "{colors.bad}"
    rounded: "{rounded.control}"
    padding: "7px 14px"
  nav:
    textColor: "{colors.muted}"
    rounded: "{rounded.control}"
    padding: "7px 10px"
  nav-checked:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.text}"
    typography: "{typography.strong}"
  key:
    textColor: "{colors.muted}"
    rounded: "{rounded.control}"
    padding: "5px 10px"
  key-checked:
    backgroundColor: "{colors.selected}"
    textColor: "{colors.text}"
  field:
    backgroundColor: "{colors.field}"
    textColor: "{colors.text}"
    rounded: "{rounded.control}"
    padding: "6px 10px"
  table-row:
    backgroundColor: "{colors.bg}"
    textColor: "{colors.muted}"
    height: "38px"
  table-row-ticked:
    backgroundColor: "{colors.selected}"
  sidebar:
    backgroundColor: "{colors.rail}"
    width: "216px"
  account-panel:
    backgroundColor: "{colors.panel}"
    width: "320px"
  bubble-out:
    backgroundColor: "{colors.bubble-out}"
    textColor: "{colors.text}"
    rounded: "{rounded.bubble}"
    padding: "10px"
  bubble-in:
    backgroundColor: "{colors.bubble-in}"
    textColor: "{colors.text}"
    rounded: "{rounded.bubble}"
    padding: "10px"
---

# Design System: Omnigram

## Overview

**Creative North Star: "The Star Chart"**

Omnigram looks like a printed star chart: an indigo ground, ivory text, and symbols you can tell apart by shape. The account list is the chart. The row of states above it is the key to the symbols, and it is also the status filter.

The app is used for long evenings in a dim room, with many rows on screen. So the surfaces are flat and dark, there are few text styles, and strong colour is rare. Colour is spent on two things: the action to take next, and what needs the owner.

This is a native Qt widgets app. The look is one stylesheet, a palette and a font, all in `omnigram/theme.py` and applied once by `theme.apply(app)`. Widgets pick their style through `objectName`. Tables and chats are painted by delegates that read the same constants.

**Key Characteristics:**
- Dark indigo only. There is no light theme.
- One font family, ranked by size and weight.
- Every state has its own symbol, drawn by `theme.mark(state)`.
- Flat surfaces, separated by tone and 1 px lines.
- Dense tables, a fixed sidebar, and a panel for the chosen accounts.
- English and Russian, with the same layout for both.

## Colors

An indigo ground in close steps, ivory and periwinkle text, one cyan and one gold. Each colour below is a constant in `omnigram/theme.py`, given in brackets.

### Primary
- **Chart Cyan** (#56c7f2, `ACCENT`): the fill of the main button. It also marks keyboard focus, ticked boxes, the open tab, links, unread counts, work in progress and the spinner.
- **Light Cyan** (#7ad5f7, `ACCENT_HOVER`): the main button under the mouse.
- **Cyan's Ink** (#0d1236, `ON_ACCENT`): text and icons on cyan, and on the coloured tags in the chat list.

### Secondary
- **Chart Gold** (#f4cf7a, `NEEDS_YOU`): an error, a limited account, no proxy, a used-up allowance, a chat waiting for the owner.

### Tertiary
- **Mint** (#8fe3c0, `GOOD`): active, sent, finished, online.
- **Coral** (#ff9a9a, `BAD`): dead, failed, and the text of a button that deletes or exposes something.
- **Violet** (#c0a8ff, `PARKED`): cooldown and stopped, which are states the owner chose.

### Neutral
- **Ground** (#141a45, `BG`): pages, dialogs and tables on a page.
- **Rail Indigo** (#1c2357, `RAIL`): the sidebar, the status bar and the Windows 11 title bar.
- **Panel Indigo** (#1a2150, `PANEL`): the panel on the right, menus, drop-down lists and tooltips.
- **Deep Field** (#0f1438, `FIELD`): what you type into, logs, and lists inside a dialog.
- **Hover Indigo** (#212966, `HOVER`) and **Selected Indigo** (#2b3580, `SELECTED`): under the mouse, and chosen.
- **Rule** (#2e377a, `LINE`): 1 px lines between things, and the outline of a disabled control.
- **Control Edge** (#5f6bb8, `EDGE`): the outline of a control or a menu.
- **Track** (#46519f, `TRACK`): scrollbars and the empty part of an allowance line.
- **Ivory** (#eef0ff, `TEXT`): text to read first.
- **Periwinkle** (#a9b1e3, `MUTED`): labels, notes, table headers and ordinary table cells.
- **Disabled** (#737dbd, `OFF`): disabled text only. It is too faint for anything the user must read.

### Chat bubbles
- **Own Bubble** (#2f4aa8, `chat_window.OUT_BUBBLE`) with quieter text in #cdd6ff.
- **Their Bubble** (#232b6b, `chat_window.IN_BUBBLE`) with quieter text in Periwinkle.

Links and file names in an own bubble are Ivory, because Chart Cyan is too close to that blue (4.1:1).

### Named Rules

**The Gold Means You Rule.** Gold marks only what needs the owner. If nobody has to do anything, it is not gold. The pinned star on All tools is cyan for that reason.

**The One Home Rule.** No colour literals outside `theme.py`. The chat bubbles in `chat_window.py`, with their quieter text and media tag, are the only exception. Use `QColor(theme.X)` in a delegate and a new rule in `theme.style()` for a widget, never `setStyleSheet` on the widget.

**The Readable Text Rule.** Text keeps a contrast of at least 4.5:1 on every surface it appears on, Selected Indigo included. Disabled text is the exception.

## Typography

**Body Font:** Golos Text, Regular and SemiBold, bundled in `omnigram/fonts/`. It covers Latin and Cyrillic.
**Log Font:** Consolas, then JetBrains Mono, Menlo or the system's monospace font.

One family does everything. Rank comes from size and weight. Digits have one width (`tnum`, set in `theme.font()`), so columns of numbers line up.

### Hierarchy
- **Page title** (600, 26px, `#pageTitle`): one at the top of each page, usually through `pages.header()`.
- **Panel title** (600, 20px, `#panelTitle`): the chosen account in the right panel. The app name in the sidebar has the same size (`#appTitle`).
- **Section title** (600, 16px, `#sectionTitle`): a group inside a page. Use `theme.heading(text)`.
- **Body** (400, 14px): everything else, and the default for all widgets.
- **Strong** (600, 14px, `#strong`): account names, counts, the open page in the sidebar, the main button.
- **Note** (400, 13px, `#muted`): explanations and labels. Use `theme.muted(text)`; it wraps.
- **Small** (400, 12px): table headers, sidebar counts (`#navCount`), the Pinned label (`#navHeading`), the time in a bubble.
- **Log** (400, 13px, `#log`, `#appLog`): logs and server output only.

### Named Rules

**The Fonts Last Rule.** In `theme.apply` the fonts are set after the style and the stylesheet. Both of those put back the fonts Windows keeps for each kind of widget. Keep `app.setFont` at the end, together with its loop over item views, headers, menus, message boxes, tooltips and the status bar.

**The Same Font in Paint Rule.** A delegate takes its fonts from `theme.font(size, strong)` or from `option.font`. It never names a family.

## Layout

The main window has a fixed sidebar (216px), a page that takes the rest, and a status bar (at least 34px high) with the last log line. The log opens above the status bar (200px high). The window starts at 1360 x 840 and cannot be smaller than 1100 x 640.

A page has margins of 24px at the sides, 20px at the top and 16px at the bottom (`pages.MARGINS`). Its title is on the left and its buttons are on the right. Most pages keep 12px between rows and 8 to 10px between controls in a row. Forms stop growing at 760px (Settings) or 820px (Limits, Server). The Accounts page has no outer margin, so its table runs from the sidebar to the panel.

`MainWindow.fit()` decides what the window's width leaves room for:
- **1400px and wider:** the panel is 320px.
- **1240 to 1399px:** the panel is 284px.
- **At any width:** the account column keeps about 210px. When it would get less, Spam check, Proxy and Messages today get narrower first, then Folder is hidden (`fit()`, `TIGHT`, `NAME_ROOM`).
- **Below 1240px:** the panel is hidden. Its actions stay in the right-click menu and on All tools.
- **Below 1320px:** the Country filter is hidden, unless it is in use.

Columns the user picked are always kept. The account column takes the remaining width. Fixed columns start from `WIDTHS`; the status column is as wide as its longest word in the current language.

Dialogs derive from `theme.Dialog`. When first shown it sets margins of 24px and 20px, 14px between parts and at least 8px between controls in a row. It wraps the notes, puts the main button at the right and keeps the dialog 60px lower than the screen. A form that can be taller than a small screen goes into `theme.Scroll`.

### Named Rules

**The Both Languages Rule.** Every text a user sees goes through `tr()`. Open each new or changed screen in Russian too, at 1280px and at the smallest size. Russian is longer: give a column at least its `sectionSizeHint`, let notes wrap, and do not fix the width of a button with text.

**The No Widget per Row Rule.** Tables are models painted by delegates. Never use `setIndexWidget` or `setCellWidget`. Thousands of accounts must stay quick.

## Elevation & Depth

There are no shadows. Depth is tone: Deep Field is below the ground, the ground is the page, and the panel and the sidebar are slightly lighter. A 1px Rule separates the areas. Menus, drop-down lists and tooltips use Panel Indigo with a Control Edge outline.

While a request runs, `loading.LoadingOverlay` covers the dialog with the ground colour at 225 of 255, shows a cyan ring that turns, counts the seconds and offers Cancel. That ring is the only animation the app draws.

## Shapes

Buttons and fields have corners of 6px (`rounded.control`). List items, menu items and tick boxes have 4px (`rounded.item`). Areas of the window and table rows are square. Chat bubbles have 12px and a picture inside one has 8px. Counts and tags in the chat list are pills.

Lines are 1px. The line under the open tab is 2px.

State symbols are drawn on a 16px grid in `theme.MARKS`:

| Symbol | Colour | States |
|---|---|---|
| Filled disc | Mint | active, clean, online, sent, finished |
| Open ring | Periwinkle | unknown, waiting, skipped, off |
| Half-filled disc | Chart Cyan | running, sending, connecting |
| Ringed disc | Violet | cooldown, stopped |
| Four-point star | Chart Gold | error, unclear, offline |
| Barred circle | Chart Gold | limited, blocked |
| Open diamond | Chart Gold | direct (no proxy) |
| Cross | Coral | dead, failed |

Icons for actions are Lucide outlines from `omnigram/icons/`, loaded with `icons.get(name, color)`. They are 16px in menus, lists and most rows. In a button they sit in a 20px box with room before the text. Never use the platform's theme icons.

### Named Rules

**The Symbol and Word Rule.** A state is always its symbol plus its word. Never colour alone, and never a symbol without a word next to it. A new state gets an entry in `theme.MARKS` with a shape that can be told apart in grey.

## Components

### Buttons
Quiet outlines, with one filled button that says what to do.
- **Shape:** 6px corners, padding of 7px by 14px, 36px high.
- **Ordinary** (no `objectName`): transparent, Control Edge outline, Ivory text. Hover fills it with Hover Indigo and pressing with Selected Indigo.
- **Primary** (`#primary`): Chart Cyan with Cyan's Ink, weight 600. An icon on it is loaded with `theme.ON_ACCENT`.
- **Danger** (`#danger`): an ordinary button with Coral text and, where it has an icon, a Coral icon. It is never filled.
- **Menu** (`#menu`): an ordinary button with an arrow at the right and a `QMenu`.
- **Flat** (`#tool`, `#row`, `#pin`): no outline until focus. For tools, Stop next to a job, and lines in the panel.
- **Focus:** the outline turns Chart Cyan. On the primary button it turns Ivory.
- **Disabled:** Disabled text and a Rule outline. The primary button becomes Hover Indigo.
- **Text from data:** wrap it in `accounts_page.literal()`, because Qt reads `&` as a shortcut mark.

**The One Primary Rule.** One `#primary` button per window: the thing the user most likely came to do. A page or a dialog may have none. The Accounts page is the one exception: with an account chosen, the panel has its own main button beside Check all, because the panel acts on the chosen accounts and the page on all of them. Do not copy that elsewhere.

### Status key
The signature control (`accounts_page.StatusKey`, buttons named `#key`). Each state shows its symbol, its word and its count, and choosing one filters the table. A state with no accounts is left out unless it is the chosen one. The chosen one is filled with Selected Indigo.

### Account table
- **Rows** are 38px on the main pages, 36px in broadcast tables and 34px on Proxies, with a Rule under each. No grid and no stripes.
- **The name** is Ivory and strong, with the @username in Periwinkle after it if there is room. Other cells are Periwinkle, so names and problems stand out.
- **Messages today** is a line 56px long and 4px high that fills with Ivory, then the numbers. When the allowance is used up, the line and the numbers turn gold.
- **Empty values** show a dash.

**The Ticks Win Rule.** Bulk actions use the ticked accounts, or the highlighted ones when nothing is ticked (`MainWindow.targets()`). So while anything is ticked, the ticked rows are filled and the highlighted row only has lines above and below. With no ticks, the highlighted row is filled. `AccountDelegate` paints this. A list without ticks passes `ticks=False`.

### Account panel
The panel (`#panel`) shows whom the next action will touch. One account: its facts and actions. Several: how many, the first names, and the actions for all of them. None: what needs attention and what is running, each with a way to open or stop it. It is rebuilt only when its content changed, so keyboard focus stays in place.

### Sidebar
Buttons named `#nav`, Periwinkle, with a live count at the right (`CountButton`). The open page is filled with Selected Indigo and its text is Ivory and strong. The tools the user pinned come after the pages. Server, Limits and Settings are at the foot.

### Fields
Deep Field with a Control Edge outline, 6px corners and padding of 6px by 10px. Focus turns the outline Chart Cyan. A disabled field takes the ground colour and a Rule outline. Tick boxes and radio buttons are 14px and fill with Chart Cyan. Arrows and ticks come from `omnigram/icons/ui/`; those files hold their own colours, so change them together with `theme.py`.

### Dialogs
`theme.Dialog` on the ground colour. Labels are on the left and fields on the right. Lists and tables inside a dialog are Deep Field with a Rule outline. A Save button in a `QDialogButtonBox` becomes the primary button by itself.

### Status bar
The last log line with the symbol of its first sign (`theme.LOG_MARKS`), and Show log at the right. A notice fills the bar with Selected Indigo while it shows. Set a property that the stylesheet reads with `theme.changed(widget, name, value)`, so that the widget is restyled.

### Empty states
A section title, one note of at most 520px, and the buttons that help. The text starts at the top left, not in the middle.

### Chat window
The chat list is on Rail Indigo with rows of 58px, and the conversation is on the ground colour. Own messages are on the right. Tags in the list say how a chat is answered: Auto in Mint, Draft in Chart Cyan, Your turn in Chart Gold. Each has its word on it.

### Own-IP warning
`MainWindow.warn_direct` is a blocking message box. Cancel is the default. The button that connects is a danger button and stays disabled until the user ticks that they understand. Do not make it shorter or softer.

## Do's and Don'ts

### Do:
- **Do** give each window at most one `#primary` button, with its icon in `theme.ON_ACCENT`.
- **Do** keep Chart Gold (#f4cf7a) for what needs the owner.
- **Do** show a state as `theme.mark(state)` plus its translated word.
- **Do** add new colours, fonts and widget styles to `theme.py`, and reach them through a constant or an `objectName`.
- **Do** derive dialogs from `theme.Dialog` and put tall forms into `theme.Scroll`.
- **Do** pass every text through `tr()` and check the screen in Russian too.
- **Do** say which accounts an action will touch before it starts.
- **Do** give a button that has only an icon a tooltip and an accessible name.
- **Do** show a proxy by its name (`proxy_name`), never as its URL, which holds the login.

### Don't:
- **Don't** write a colour literal outside `theme.py`, except for the chat bubbles.
- **Don't** fill the highlighted row while other rows are ticked. Fill the ticked rows and outline the highlighted one.
- **Don't** set fonts before the style and the stylesheet in `theme.apply`.
- **Don't** put a widget in a table row. Paint it in a delegate.
- **Don't** call a limit, a pace, a status or an account safe. Telegram publishes no safe numbers.
- **Don't** use the same round dot for every state, or colour as the only difference.
- **Don't** build a page from a row of number cards. Counts belong in the status key, the sidebar and plain lists.
- **Don't** add shadows or gradients. Separate things by tone, space or a 1px Rule.
