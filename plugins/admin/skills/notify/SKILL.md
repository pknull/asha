---
name: admin-notify
description: "Show a desktop popup on this Linux machine with notify-send, from the current session or from a background job such as at, cron or a systemd unit. Use when asked to pop something up, ping or notify the Keeper on the desktop, or when another skill or a finished job needs to reach them there; a popup at a later time is scheduled through admin-at."
---

# Desktop popup

One popup on this desktop, through whatever notification service is running
(dunst, for example). It does not reach a phone or another machine. When to
notify belongs to the skill or request that calls this one; send one only when
the Keeper asked for it.

## Send now

```sh
notify-send -u normal -a APP -- 'TITLE' 'BODY'
```

- `-u critical` normally stays up until dismissed. `normal` and `low` time out
  after a few seconds, so use them only for what can be missed.
- `-a APP` names the sender, such as `asha-reminder`, so its popups and jobs
  can be found again.
- The body is markup: write `&` as `&amp;`, `<` as `&lt;` and `>` as `&gt;`.
- Both strings sit in single quotes: write each `'` inside them as `'\''`.
  That keeps `$` and backticks as plain text.
- Use one line of text each, with no control characters, tokens or private
  message contents: the popup shows on a screen others may see.

Exit 0 means the notification service accepted it, not that anyone read it.

## From a background job

A job from `at`, cron or a system service has no desktop session, so give it
the session bus. The loop retries until the popup is accepted, which covers a
job that runs before login.

```sh
export DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$(id -u)/bus"
until notify-send -u critical -a APP -- 'TITLE' 'BODY'; do sleep 30; done
```

Leave `$(id -u)` as written: it runs inside the job. The loop has no end, so
use it for one-time jobs. In a repeating job, send once without the loop, or
failed runs pile up.
