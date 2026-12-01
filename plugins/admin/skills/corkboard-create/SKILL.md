---
name: admin-corkboard-create
description: Write a pin for a Corkboard board, a small self-contained web page in one folder, such as a page of diagrams or findings to share, an information page, a sign-up sheet, a date poll or a short survey, with a manifest that says who may read it, who may add to it and what it stores. Checks the folder with Corkboard's own checker and previews it locally. Use when asked to make a pin, a small page to share, a sign-up or reservation page, a quick poll or survey, or a page for a board; publishing the folder to a board is admin-corkboard-pin.
---

# Create a Corkboard pin

A pin is one folder: `app.json` (who may read, who may write, what data it
keeps) and `www/` (the page). Corkboard serves many pins from one host; its own
host supplies sign-in, storage, validation and forms, so a pin holds no server
code.

This skill writes and checks the folder on this machine. It does not publish
anything: placing a pin on a board is `admin-corkboard-pin`, and needs the
Keeper's word.

## Setup

`CORKBOARD_HOME` is the path of a Corkboard checkout. Check it before anything
else:

```sh
corkboard_home_status=${CORKBOARD_HOME:+present}
printf 'CORKBOARD_HOME: %s\n' "${corkboard_home_status:-missing}"
```

If it is missing, ask where Corkboard is checked out. Do not guess a path and
do not clone it unasked. Once told, use that path wherever a command below
says `$CORKBOARD_HOME`.

## The reference is Corkboard's, not this skill's

Read `$CORKBOARD_HOME/docs/writing-a-pin.md` before writing a pin, every time.
It is the authority for the manifest keys, collections, field types, the page
rules and the client script, and it changes with Corkboard.
`$CORKBOARD_HOME/examples/` holds complete pins to start from: a public page, a
page behind a code, and a poll with sign-in. Do not write a manifest or a page
script from memory.

## Workflow

1. **Settle four things from the request.** Who may read it: anyone, people
   given a code, or named accounts? May visitors add anything: nobody, any
   signed-in person who can read it, or named accounts only? What is stored,
   if anything? Is it listed on the board's index? Where the request leaves
   who may read unsaid, make it named accounts (`"read": "people"`): the
   board's owner then decides who sees it, one account at a time, and nobody
   else does. Nobody adds entries without an account under any setting. Leave
   `listed` false unless asked: listing shows the title and description to
   everyone, whoever may read the pin. State the choices in the report.
2. **Choose the kind of pin.**
   - **A page to look at** (diagrams, a write-up, a table of findings): a
     sandboxed pin, `"sandbox": true` with `"write": "none"` and no
     collections. Write each page as **one self-contained file**: its script
     and styles inside it, its images as `data:` addresses, nothing loaded
     from any address, not even a file beside it. Pages may link to one
     another. This is the kind to choose for anything that only shows.
     A sandboxed page cannot load the board's theme, so it carries a copy:
     put the contents of `$CORKBOARD_HOME/corkboard/assets/theme.css` in a
     `<style>` element before the page's own styles. The copy does not follow
     a later change to the theme; say so in the report.
   - **A page that takes entries** (a sign-up, a poll, a survey): an ordinary
     pin that uses the host's client script. The rules under "What goes wrong"
     apply to this kind.
3. **Choose where the folder lives.** Beside the project that owns it, never
   inside the Corkboard checkout. Name it for its address: 1 to 32 of `a-z`,
   `0-9` and `-`. A folder holding an access code must not be committed to a
   public repository; say so if it sits in one.
4. **Write `app.json`.** Start from the closest example, but take nothing from
   it on trust: the examples are listed and share one well-known code. For a
   pin behind a code, write a stand-in such as `"code": "made-on-the-board"`
   and never a real one: the board makes its own code when the pin is
   published and keeps it there.
5. **Write `www/`.** `index.html`. For a sandboxed pin, each page complete in
   itself. For a pin that takes entries, a script that imports
   `/_host/client.js` and draws from the state it is given; where the pin has
   `"write": "people"`, show the form by `state.can_write`.
   **Take the board's theme** unless asked for a different look: in an
   ordinary pin, `<link rel="stylesheet" href="/_host/theme.css">` in the
   `<head>`, before any stylesheet of the pin's own. The pin's own
   `style.css` is then for layout only; give any colour, size or font through
   the theme's `--cb-*` variables, never as a value, so the page follows the
   visitor's light or dark setting. Corkboard's `docs/writing-a-pin.md`, "The
   look", lists the variables and the few class names. A checkout with no
   `corkboard/assets/theme.css` predates the theme: say so and stop styling
   by hand around it.
6. **Check it.** `python3 -m corkboard check <folder>`, run from
   `$CORKBOARD_HOME`. It must end `ready to pin`. Fix every problem it prints;
   read its `not served` notes, which name files the host will skip. For a
   sandboxed pin it also lists anything a page would try to load and fail to.
   It says whether the pin takes the board's theme; a pin that does not is a
   choice to state in the report, not a default.
7. **Preview it** (below) and use it before reporting. For a pin that stores
   data that means adding, changing and removing an entry through the page,
   not only seeing the empty page draw.
8. **Report**: the folder's path, the checker's summary and what was not
   verified.

## What goes wrong

A sandboxed pin fails in one way: a page asks for something by address (a
script, a stylesheet, a font, an image, a file of data beside it) and gets
nothing, with no error on the page. Put it in the page.

An ordinary pin is sent a strict content policy, and a page that ignores it
loads blank with no error on the page itself:

- No inline script or style: no code inside `<script>`, no `onclick=`, no
  `style=` attribute, no `<style>` block. Use files in `www/`.
- Nothing from another site: no CDN scripts, fonts, styles or images. Put what
  the page needs in `www/`.
- Relative addresses for the pin's own files (`style.css`, not `/style.css`).
  The pin is served under `/<name>/`.
- Visitor-supplied values go on the page as text (`textContent`, or
  `host.node`), never as markup.
- Nothing secret in `www/`. Everyone who can read the pin can read every file
  in it.
- Rules the manifest cannot express are not enforced. Do not promise a rule in
  the page's wording that only the page's own script checks.

## Preview

Run the host in the background against a scratch directory holding only this
pin, on a free local port. `-B` keeps Python from writing into the checkout.

```sh
scratch=$(mktemp -d)
mkdir "$scratch/apps" "$scratch/data"
cp -R "<folder>" "$scratch/apps/"
(cd "$CORKBOARD_HOME" && exec python3 -B -m corkboard --apps "$scratch/apps" --data "$scratch/data" \
    --port 8790 --insecure-cookies) &
host_pid=$!
```

Open `http://127.0.0.1:8790/<name>/` in a browser. A pin behind a code shows
the host's code prompt first; in this scratch copy the stand-in code is the
code, so enter that. A pin read by named people shows a sign-in page: follow
"A pin with sign-in" below and sign in as the pretend admin. Confirm it draws: a blank page means a content-policy
violation, and the browser's console names it. Stop the host with
`kill "$host_pid"` when done.

Fetching the address with a command-line tool is no substitute. For a pin
behind a code, every address under it returns the code prompt with status 200
until the code has been entered, so a fetch shows the gate and nothing of the
pin. Say plainly if no browser was available and the page was never seen.

### A pin with sign-in

Signing in needs a provider. `$CORKBOARD_HOME/tools/dev_provider.py` is a
pretend one for this machine only. Start it and give the host a config that
points at it. The ports in the config must be the ones actually used:
`public_url` carries the host's port, the three provider addresses carry the
provider's.

```sh
mkdir -p "$scratch/secrets/providers"
printf 'dev\n' > "$scratch/secrets/providers/dev"
cat > "$scratch/host.json" <<'JSON'
{"public_url": "http://127.0.0.1:8790",
 "providers": {"dev": {"label": "Dev sign-in", "client_id": "dev",
   "authorize_url": "http://127.0.0.1:8791/authorize",
   "token_url": "http://127.0.0.1:8791/token",
   "userinfo_url": "http://127.0.0.1:8791/me",
   "scope": "identify", "id_field": "id", "name_fields": ["name"]}}}
JSON
(cd "$CORKBOARD_HOME" && exec python3 -B tools/dev_provider.py --port 8791) &
provider_pid=$!
(cd "$CORKBOARD_HOME" && exec python3 -B -m corkboard --apps "$scratch/apps" --data "$scratch/data" \
    --port 8790 --insecure-cookies --config "$scratch/host.json" --secrets "$scratch/secrets") &
host_pid=$!
```

The provider's page offers three pretend people. Use two of them to see what
one person may not do to another's entry. Stop both with
`kill "$host_pid" "$provider_pid"`.

## Boundaries

- Do not edit Corkboard itself to make a pin work. If the manifest cannot
  express what was asked, say which part and offer the nearest thing it can.
- Do not copy the folder to any board, local or remote, from this skill.
