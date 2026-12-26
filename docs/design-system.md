# The design system

For anyone who changes a screen. There is no framework and no build step: Gradio draws the page, [ui/assets/style.css](../ui/assets/style.css) dresses it, and the scripts next to it add what Gradio cannot do.

The look in one paragraph: one tinted frame holds the sidebar and the top bar, and the page is a sheet on it. Surfaces are flat, with a 1px line around cards. Colour goes on data, links, focus and the open tab. The main button is ink. Green, amber and red mean good, caution and bad, nothing else.

## Tokens

[ui/assets/tokens.css](../ui/assets/tokens.css) holds every colour, size and font, dark and light. The app, the sign-in page and the "page does not exist" page all read it, so a new brand colour is one edit there. A test fails if `style.css` defines a colour of its own.

| Token | For |
|---|---|
| `--frame`, `--bg` | The frame; the sheet the page sits on |
| `--surface`, `--surface-2`, `--surface-3`, `--hover` | A field; a card; a raised or chosen thing; a row under the pointer |
| `--line`, `--line-hover`, `--line-strong`, `--field-line` | A card; the same under the pointer; a button's edge; a field's edge |
| `--text`, `--muted` | What is read first; everything else |
| `--accent`, `--pop`, `--on-pop` | Data, links, focus; its pale tint; text on the tint |
| `--primary`, `--on-primary` | The one main button of a view |
| `--green`, `--amber`, `--red`, each with `-bg` and `-line` | Status: the mark, its ground, its edge |
| `--ok-text`, `--warn-text`, `--red-text`, `--bad-text` | Status as text |
| `--on-green`, `--on-danger` | Text on a filled green or red |
| `--green-tint`, `--amber-tint`, `--red-tint` | A light wash: `rgb(var(--green-tint) / .1)` |
| `--hl-*` | Highlighted code |
| `--shadow`, `--scrim` | Under what floats; over the page behind a dialog |
| `--t-title`, `--t-h2`, `--t-h3`, `--t-body`, `--t-small`, `--t-tiny`, `--t-num` | Whole `font` values: 22, 16, 14, 14, 13, 12 and 28px |
| `--r-sheet`, `--r-card`, `--r-in`, `--r-btn`, `--r-chip` | Corners: 16, 8, 6, 6, 4px |
| `--ctl`, `--ctl-sm` | Height of a field or button: 36px, and 32px inside a row. A text field, a dropdown and a button side by side all measure 36px, and 44px on a phone |
| `--fast`, `--slow` | How long a colour or a fade takes |
| `--sidebar`, `--topbar`, `--inset`, `--tabbar` | The frame. They change with the window, so use them instead of numbers |

A colour added to the dark block needs a value in the light block too. A test checks it.

## Shared parts

Use these before writing a new rule. They are under "shared parts" in `style.css`. Cards, strips and rows all keep 1.25rem at their sides, 1rem on a phone.

| Part | How |
|---|---|
| Page head | `<div class="page"><div class="page-head"><h1>..</h1><p>..</p><div class="page-acts">buttons</div></div></div>` |
| Buttons | `.primary` (one per view), `.secondary`, `.quiet` (in rows and cards), `.danger`. In Gradio: `variant="primary"`, `"secondary"`, `"stop"` |
| A button that is working | `data-busy="Saving"`, set by [busy.js](../ui/assets/busy.js) |
| Card | `.card`; `.card.lead` for the first thing to do on a page |
| Page tabs | `gr.Radio(elem_classes=["segmented"])`, or `<div class="tabset">` with `aria-selected` on its buttons |
| One value of a few | `gr.Radio(elem_classes=["choice"])` |
| Numbers in a row | `<ul class="strip"><li><span>label</span><b>3.9</b><small>note</small></li></ul>` |
| A list of things | `<ul class="rows"><li><div><a>title</a><small>line</small></div> badge, button</li></ul>` |
| Field | `<label class="field"><span>label</span><input><small>help</small></label>`, with `.bad` for its error |
| Badge | `.badge` with `easy`, `medium`, `hard`, `green`, `amber`, `red` or `blue` |
| Pager | `gr.Row(elem_classes=["pager"])`: button, text, button |
| Grade out of five | `five(score)` in [utils/ui.py](../utils/ui.py) |
| Nothing to show | `empty(title, text, action)` in `utils/ui.py`. `FAILED` there is what a page holds until its first answer |
| A question first | `window.ask({ title, text, yes, danger })` in [ask.js](../ui/assets/ask.js), or `data-confirm` on a button, with `data-ask` for the question itself |
| Something to read | `slot()` and `page()` in [ui/reader.py](../ui/reader.py). [reader.js](../ui/assets/reader.js) opens it over the list it belongs to, at an address of its own such as `#saved/12`. Text from another site goes through `article()` in [api/reading.py](../api/reading.py) first, and nowhere else |
| The voice call | [voice-look.js](../ui/assets/voice-look.js) draws the stage and the previews. A new look is one function that gets the state and the sound level, added to `LOOKS` and `DRAW`, with a name in `NAMES` there and in [api/persona.py](../api/persona.py); it must tell all states apart with the clock standing still. `MOODS` gives calm, happy, thinking and sad their colour (`--mood-*`, for this picture only), pace and bounce for every look; `voiceText.mood` picks one from the words being said |
| During a call | The chat panel belongs to the picture: large, centred, no frame, no "AI teaching" switch. The transcript is hidden until the picture or "Show transcript" is clicked, or a reply has code in it (`data-script` on the body); the picture then slides to the top |
| The introduction | A screen of its own before an interview: `intro_html` in [ui/coding.py](../ui/coding.py), drawn by [intro.js](../ui/assets/intro.js). `data-intro` on the body (`open`, `ready`) hides the workspace. The picture is the voice call's (`voiceLook`), across the full width, with `dots` unless another look was chosen, as in the interview after it. Words are 1.625rem, 1.25rem on a phone or when they are long |
| A conversation | Live: `#chat`. Saved: `<div class="bubble them">` or `"bubble you"`, starting with `<b>name</b>`. A reply is plain text under a name; what the user said is a card on the right |
| More about a control | `tip(id, selector, html)` in `utils/ui.py`: shown while the control is pointed at, focused or tapped |
| A message | `gr.Info`, `gr.Warning`, `gr.Error` |
| An email | [resources/emails.py](../resources/emails.py). The colours are copied from `tokens.css`, because mail clients know no variables, and a test checks them. No pictures or links: they make a new sender look like spam |

## Add a page

1. Write `get_billing_ui()` in `ui/billing.py`: `with gr.Tab("Billing") as tab:`, a page head, and `tab.select(...)` to fill it.
2. Call it inside `gr.Tabs` in [app.py](../app.py).
3. Add the same name to a group in `GROUPS` in [ui/nav.py](../ui/nav.py). The sidebar, the drawer, the top bar and the search take it from there. Its address is `#billing`.
4. Add its icon in `style.css`, next to the others: `[data-page=billing] > i { --icon: url("data:..."); }`.
5. Decide what a visitor without an account sees. Either list its events in `GUEST_EVENTS` in [ui/account.py](../ui/account.py), or add the page to `LOCKED` in [routing.js](../ui/assets/routing.js) with one sentence, so it asks to sign in. Everything not listed is refused.

`tests/test_navigation.py` fails when the link, the tab, the icon or the visitor rule is missing.

The search (Cmd K or Ctrl K, [palette.js](../ui/assets/palette.js)) finds pages by itself. Problems and Learn topics come from `/search` in [ui/problems.py](../ui/problems.py); another kind of result is one more list in that answer and one more group in the script.

## Where billing, teams and roles would go

None of this exists yet. [platform-readiness.md](platform-readiness.md) says what has to come first.

- **Billing** and **Team**: two more names in the Account group.
- **A team switcher**: at the top of the sidebar, under the product's name. The top bar already says which page is open.
- **Roles**: the server decides and the page only follows, as Admin does now. The link is hidden in `nav.py`, [auth.js](../ui/assets/auth.js) shows it when `/auth/me` allows it, and every event checks again.
- **Plan limits**: a line in the card they concern, with a `.track` for how much is used. No banner over the page.

## What Gradio does to the CSS

Each of these has cost hours.

1. Inside `@media`, a selector that starts with `.gradio-container`, `html` or `body` matches nothing: Gradio adds its own in front. That prefix also makes the rules there stronger than the same ones outside, so a rule that must hide something at every size needs one id more (`#a#a`).
2. A rule that does not start with `.gradio-container` is also copied with a stronger prefix. A bare `.card {}` therefore beats `.gradio-container .card {}`. Fix the bare rule.
3. A shorthand with a variable (`font: var(--t-num)`) is dropped when a longhand of the same family follows in the same rule (`font-variant-numeric`). Put the longhand in its own rule.
4. `:is(a, b)` can be split at the comma in the copy.
5. Dialogs, messages and the sidebar button are outside the page wrapper, where `@media` does not reach. Use `html[data-narrow]` (up to 900px) and `html[data-phone]` (up to 640px), or [first.html](../ui/assets/first.html), which Gradio does not rewrite. The rule for reduced motion is there.
6. `.prose` removes the bottom margin of links and buttons with `!important`. Use a gap, or a top margin on what follows.
7. The window scrolls, not a box inside it. Sticky things use `top: var(--topbar)`. Never put a `transform` on a page: it unpins them.
8. The frame is painted over the page by `body::after` in `first.html`. An open problem has no top bar and no sheet.
9. `gr.HTML` centres every link in it and pads every button. Pass `apply_default_css=False` for a page of your own.
10. `@container` and `@supports` are dropped without a word.

## Check a change

- Restart the app: styles and scripts are read at start. `python dev.py` does it for you.
- Look at 1440, 768 and 390 wide, in light and dark, with nothing in the list and with a long title.
- Use the keyboard only: Tab, Enter, Escape. The focus ring must show, and closing a dialog must bring the focus back.
- Look once signed out, and once with reduced motion switched on.
- `python -m pytest tests/test_theme.py tests/test_css.py tests/test_navigation.py tests/test_shell.py tests/test_guest.py`
