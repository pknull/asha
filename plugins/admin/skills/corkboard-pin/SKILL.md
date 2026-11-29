---
name: admin-corkboard-pin
description: Pin, update or unpin a folder on a Corkboard board, which publishes or removes a small web page. Checks the folder against Corkboard's rules and against records the pin already holds, shows exactly what would be published, waits for the Keeper's word, places the folder by whatever reaches that board, and confirms the page answers. Use when asked to pin, publish, deploy, update, take down or unpin a pin or a small page on a board; writing the folder in the first place is admin-corkboard-create.
---

# Pin and unpin on a Corkboard board

A board serves every folder in its apps directory. Pinning is placing a folder
there; unpinning is removing it. The host notices within a second and nothing
restarts. There is no upload command, because a board may be on this machine
or another and how to reach it is a fact about one setup.

Pinning publishes. Unpinning takes something down. Both need the Keeper's word
for this pin, this time, after seeing what will change. An earlier go-ahead
for another pin, or for an earlier version of this one, does not carry over.

## Setup

```sh
corkboard_home_status=${CORKBOARD_HOME:+present}
corkboard_apps_status=${CORKBOARD_APPS:+present}
corkboard_data_status=${CORKBOARD_DATA:+present}
corkboard_url_status=${CORKBOARD_URL:+present}
printf 'CORKBOARD_HOME: %s\n' "${corkboard_home_status:-missing}"
printf 'CORKBOARD_APPS: %s\n' "${corkboard_apps_status:-missing}"
printf 'CORKBOARD_DATA: %s\n' "${corkboard_data_status:-missing}"
printf 'CORKBOARD_URL: %s\n' "${corkboard_url_status:-missing}"
```

- `CORKBOARD_HOME`: a Corkboard checkout, for its checker. Required.
- `CORKBOARD_APPS`: the board's apps directory. A local path, or a note of
  where it is on another machine.
- `CORKBOARD_DATA`: the board's data directory, where reachable from here.
- `CORKBOARD_URL`: the board's public address, to confirm a pin answers.

If the apps directory is not given, ask where the board is. Never search
machines for a board, and never guess a host or path. Where the board is on
another machine, its details live in the Keeper's private notes; do not write
a host name, address or path into any tracked file.

## Pin or update

1. **Check the folder.** From `$CORKBOARD_HOME`:
   `python3 -m corkboard check <folder>`, adding `--data "$CORKBOARD_DATA"`
   when that directory is readable from here. It must end `ready to pin`. A
   problem stops the work; report it and do not pin. When the data directory
   is on the board's machine, run the same check there, where both the folder
   and the data can be read.
2. **For an update, compare with what is pinned.** Say what changes: the
   title, who may read, who may write, the code, the listing, the collections.
   Two changes need naming outright:
   - A changed `code` ends every visitor's access until they are given the new
     one, and that cannot be undone by changing it back.
   - A tightened rule under existing records: the checker reports it. Those
     records stay visible but cannot be saved again.
3. **Show the Keeper what will be published** and wait: the checker's summary
   (name and address, title, who may read, who may write, whether it is listed
   on the index, expiry, files), where it will be placed, and for an update
   the changes from step 2. Do not proceed on silence.
4. **Place the folder** as `<apps>/<name>/`, complete, replacing any earlier
   version as a whole so no stale file stays behind.
   - Board on this machine: copy the folder in. Move a replaced version to the
     trash, not to permanent deletion.
   - Board on another machine: this is a change to a server. Use
     `devops-change` and its gated pattern: check first, keep the replaced
     version beside the new one under a dated name, verify, and be able to put
     it back.
5. **Confirm it answers.** Request `<board address>/<name>/`. A public pin
   returns its page; a pin behind a code returns the code prompt, which is
   success. A 503 means the host could not load the folder, and the reason is
   in the host's log; a 404 means the folder is not where the host looks. Do
   not report a pin as live on the strength of the copy alone.
6. **Report**: the address, who may read and write, and what was verified. For
   a pin behind a code, give the Keeper the code to hand out himself. Do not
   post, send or store the code anywhere else.

## Unpin

1. Say what will go: the pin's address, and how many records it holds if the
   data directory is readable.
2. Wait for the Keeper's word.
3. Remove `<apps>/<name>/`: to the trash on this machine, or through
   `devops-change` to a dated holding folder on another.
4. Leave the pin's records alone. They live in `<data>/<name>/app.db`, not in
   the folder, and removing them is a separate request that needs its own
   word. Offer to save them first: `<board address>/<name>/api/state` returns
   them as JSON while the pin is still up.
5. Confirm the address now returns 404.

## Boundaries

- Do not change a board's configuration, sign-in providers or admins from
  this skill.
- Do not edit a pin's records in the data directory.
- Do not enter an access code into a board's prompt on someone's behalf, and
  do not sign in to a board.
- A pin's folder is published as it stands. If it needs changing first, that
  is `admin-corkboard-create`.
