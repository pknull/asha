---
name: admin-corkboard-pin
description: Publish or update a pin on a Corkboard board, which puts a small web page online. Checks the folder with Corkboard's own checker, shows what would be published, waits for the Keeper's word, places it with Corkboard's put command and reports what the board answered. Use when asked to pin, publish, put up or update a pin or a small page on a board, or to take one down; writing the folder in the first place is admin-corkboard-create. Requires CORKBOARD_HOME and CORKBOARD_BOARD from the Asha secrets wrapper.
---

# Publish a pin on a Corkboard board

A board serves every folder in its apps directory. Publishing is placing a
folder there, and Corkboard has one command for it, `put`: it checks the
folder, sends its `app.json` and `www/`, and renames them into place whole,
keeping the version it replaces. Nothing restarts.

Where the board is belongs to one person's setup, not to this skill or to any
repository. It arrives as an environment variable, and this skill never needs
to know its value.

Publishing puts something online. It needs the Keeper's word for this pin,
this time, after seeing what will be published. An earlier go-ahead for
another pin, or for an earlier version of this one, does not carry over.

## Setup

```sh
corkboard_home_status=${CORKBOARD_HOME:+present}
corkboard_board_status=${CORKBOARD_BOARD:+present}
corkboard_url_status=${CORKBOARD_URL:+present}
printf 'CORKBOARD_HOME: %s\n' "${corkboard_home_status:-missing}"
printf 'CORKBOARD_BOARD: %s\n' "${corkboard_board_status:-missing}"
printf 'CORKBOARD_URL: %s\n' "${corkboard_url_status:-missing}"
```

- `CORKBOARD_HOME`: a Corkboard checkout, for its commands. Required.
- `CORKBOARD_BOARD`: where the board is, as `put` takes it. Required.
- `CORKBOARD_URL`: the board's public address. Optional; lets the report give
  the page's address.

If a required one is missing, say which and stop: it is set in the Asha
secrets file, and the session must have been started through `asha`. Do not
ask for a host or a path to type in its place, do not search machines for a
board, and do not print, log or write down the value of `CORKBOARD_BOARD`.

## Publish or update

1. **Check the folder.** From `$CORKBOARD_HOME`:
   `python3 -B -m corkboard check <folder>`. It must end `ready to pin`. A
   problem stops the work; report it and do not publish.
2. **Show the Keeper what will be published** and wait: the checker's summary
   (name, title, who may read, who may write, whether it is sandboxed, whether
   it is listed on the index, expiry, files). Do not proceed on silence.
3. **Place it.**

   ```sh
   (cd "$CORKBOARD_HOME" && python3 -B -m corkboard put "<folder>")
   ```

   `put` reads the board from `CORKBOARD_BOARD`. Do not pass `--to`. It prints
   `placed <name>` and, for an update, where the replaced version was kept.
   Anything else, or a non-zero exit, means the pin was not placed: report
   the message as it stands and stop. Do not work around a refusal by copying
   files some other way.
4. **Report**: the pin's name and, where `CORKBOARD_URL` is set, its address
   (`$CORKBOARD_URL/<name>/`); who may read and write; and that the board
   placed it. Then say what is the Keeper's to do:
   - A pin read by named people (`read: people`) is seen by nobody but the
     board's admins until he gives accounts access on the board's People page.
     Each person signs in once first.
   - A pin behind a code has its code on the board, made there on first
     publication and kept on every later one. It is never shown. Do not fetch
     it, and do not ask for it.
   - A pin with `write: people` takes entries only from accounts he lets
     write, on the same page.

`--new-code` gives a pin behind a code a fresh one, which turns away every
browser holding the old one. Use it only when the Keeper asks for a new code.

## Take a pin down

`put` does not remove pins. Taking one down means removing its folder from the
board's apps directory, which is a change on the board's own machine and the
Keeper's to make or to direct. Say so, and say that the pin's records and its
list of people stay until they are cleared separately.

## Boundaries

- Do not write a board's host name, address or path into any file, message or
  commit, and do not copy them out of the environment.
- Do not change who may read or write a pin on the board. The People page is
  the Keeper's.
- Do not sign in to a board, and do not enter an access code on anyone's
  behalf.
- Do not change a board's configuration, sign-in providers or admins.
- A pin's folder is published as it stands. If it needs changing first, that
  is `admin-corkboard-create`.
