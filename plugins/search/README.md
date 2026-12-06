# Search

**Version**: 0.1.0

Search configured RP scene logs and OKF concepts with SQLite FTS5. The
foreground daemon is the single writer. Search and status open the index in
read-only mode and use a WAL snapshot. The tools run directly from the
checkout and need Linux, Python 3.10 or newer and SQLite 3.35 or newer with FTS5.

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
parsed RP header. Search matches the body and anchors. Anchor metadata carries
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
Both commands include `skipped_count` and `skip_reasons` from the index
snapshot. Reasons map to counts for the entries skipped at their last attempt.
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
when its schema version differs.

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
