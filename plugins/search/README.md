# Search

**Version**: 0.2.1

Search configured RP scene logs and OKF concepts with SQLite FTS5. The
foreground daemon is the single writer. Search and status open the index in
read-only mode and use a WAL snapshot. The tools run directly from the
checkout and need Linux, Python 3.10 or newer and SQLite 3.35 or newer
with FTS5 and JSON functions.

## Configuration

Create `search.json` under `${ASHA_HOME:-$HOME/.asha}`, outside the source
checkout. Use distinct root names and absolute or home-relative paths.

```json
{
  "roots": [
    {
      "name": "example-run",
      "kind": "rp",
      "path": "~/notes/example-campaign/log"
    },
    {
      "name": "example-lore",
      "kind": "canon",
      "path": "~/notes/example-bundle",
      "exclude": ["scratch/", "*.tmp.md"],
      "pending": ["proposals/"]
    }
  ]
}
```

An RP root is the campaign's log directory. Its parent directory supplies the
campaign label. Each scene part is a hit, and the campaign state file is a
separate hit. Struck drafts are skipped. The `frontmatter` field holds the
parsed RP header. Search matches scene bodies and anchors. The campaign
state record has its own searchable header field. Anchor metadata carries
the original scene time, Place and Location at each end. Older anchors can
have a null Place.

A canon root is an OKF bundle. Its `.okfignore` and `.okfconfig` apply. Concepts
carry their frontmatter title, description and type. The `pending` patterns
label matched paths as pending. Link metadata holds resolved bundle-relative
paths and unresolved entries with a `target` and a `kind` of `broken`,
`ambiguous`, or `excluded`. The resolver sees Markdown paths excluded from
indexing and admitted targets that lack indexable frontmatter. The writer
skips symlinks within a root and checks each opened source's path before
reading it.

`exclude` and `pending` use OKF's root-relative path and glob syntax. Every
root skips dot-directories and `node_modules`. Restart the writer after
editing `search.json`. The writer
reacts to bundle-level `.okfconfig` and `.okfignore` changes while running.
`asha doctor` reports a search index schema mismatch and prints the writer restart command.

## CLI

```sh
python3 plugins/search/tools/search.py watch
python3 plugins/search/tools/search.py search 'ledger "signal tower"' --kind canon --limit 5
python3 plugins/search/tools/search.py status
python3 plugins/search/tools/search.py rebuild
```

`search TEXT` also accepts `--root NAME` and `--campaign NAME`. Words and
double-quoted phrases are alternatives. FTS operators and punctuation in input
are treated as literal text. Exact canon titles, aliases and file stems sort
first, followed by whole phrases within a name and then other hits. Within
each group the lower BM25 score sorts first. Names carry more weight than
descriptions or body text. Hits include a snippet with `<mark>` tags, the
index's last-write timestamp, and a `stale` flag.

The same query is available from `plugins/search/tools/search_index.py` as
`search(text, *, index=None, root=None, kind=None, campaign=None, limit=10)`.
Search, status and rebuild produce JSON. Search includes `writer_running` at
the top level and on each hit. The field reflects whether the writer lock was
held when the query began. Status reports the same probe as `daemon_running`.
Both commands report `failure_count` and `out_of_scope_count` from the index
snapshot. Failures have counts by reason in `skip_reasons`. Out-of-scope counts
cover discovered Markdown rejected by scope rules. Pruned directories are
outside this count. `skipped_count` is their combined total.
The writer runs in the foreground.

The cache defaults to `${XDG_CACHE_HOME:-$HOME/.cache}/asha/search/index.sqlite3`.
`--index PATH` selects a different cache for any subcommand. Keep it outside
indexed roots and Memory. `--config PATH` selects a writer configuration.

On startup the writer compares modification times and sizes before hashing
changed files. It also reconciles after inotify queue overflow. Subsequent
events update affected files or moved and newly arrived directories. The live
writer leaves the cached hit alone while it waits for a write to close. When
a settled file cannot be read or fails validation, the writer keeps its last
good text and sets `stale`. The next good read clears that flag. RP text is
decoded with replacement for invalid UTF-8 bytes.

`rebuild` rehashes all candidates offline and drops rows it cannot read or
validate. Stop the running writer first. The writer resets a recognized index
when its schema version differs. An unreadable or symlinked `.okfignore`
blocks publication for the bundle until its rules are readable. The watcher
rescans a skipped directory or its descendants after an attribute change.

## MCP lookups

Asha registers the `asha-search` stdio server through the installed Claude
Code or Codex CLI.
Copilot, OpenCode and Pi registration is pending. Run the writer or build
the index offline before using it. The server rechecks its configured roots
on each call and reads a single SQLite publication. A stopped writer can
serve its last publication. An absent or incompatible index returns an
error until the writer publishes a compatible one. A cache with a pending
WAL and missing shared memory needs the writer to recover it before readers
can open it. The MCP server never writes the database. If the writer closes
while a reader opens its connection, SQLite may recreate empty WAL sidecars
(`-wal` and `-shm`).

| Tool | Inputs | Results |
| --- | --- | --- |
| `search` | Literal text, optional kind, campaign, root, project, limit and exclusive `before` | Ranked pointers, snippets, link lists, stale status and snapshot state. With `before`, ranks eligible beats and returns one hit per scene part. |
| `recent` | Campaign, optional root, limit and exclusive `before` | Scene parts ordered by their latest eligible beat, with beat bounds and pointers. |
| `read` | Root plus relative Markdown path, or campaign plus inclusive start and end beats | Source text and pointers. `before` restricts a scene path or a range to earlier beats; a range ending at or after it stops at the last eligible beat. Pass any returned continuation as the next call's arguments, unchanged. |

`root` accepts the configured name or exact absolute path. `project` restricts
search to configured roots under the supplied absolute directory. The tools
return up to ten hits. Search uses the first 32 distinct literal terms from
at most 8,192 characters. Snippets prioritize a window with distinct matches.
Search and recent flag when their byte budget cuts the hit list, and search
flags cut link lists. A read page has up to 7,200 bytes of text and eight
units. Every tool caps its JSON payload at 14,000 bytes. A continuation pins
the publication and scope. Restart the read if either changes.

Search snippets identify evidence to open. A `stale` hit or read may come
from the last good publication after a source changed. Read the applicable
source before quoting it. The index serves canon and live scene text only
from the writer's admitted records.

## User service

Copy `templates/asha-search.service` into `~/.config/systemd/user/`, substitute
the checkout's absolute path in `ExecStart`, and create the configuration
above. Then run:

```sh
systemctl --user daemon-reload
systemctl --user enable --now asha-search.service
systemctl --user status asha-search.service
```

For a custom `ASHA_HOME`, set it in the service environment. The unit creates
and opens write access to `%C/asha/search`, where `%C` comes from the user
manager's cache directory. If you override the cache path only for this unit,
update its writable path to match and ensure that directory exists. Use
`journalctl --user -u asha-search.service` for service errors.
