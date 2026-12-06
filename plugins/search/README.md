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
separate hit. Struck drafts are skipped. Anchor metadata carries the original scene time,
Place and Location at each end. Older anchors can have a null Place.

A canon root is an OKF bundle. Its `.okfignore` and `.okfconfig` apply. Concepts
carry their frontmatter title, description and type. The `pending` patterns
label matched paths as pending. Link metadata holds resolved bundle-relative
paths and unresolved target names. Links are resolved among paths admitted by
the search root, including targets that do not supply indexable frontmatter.
Directory and file symlinks within a root are skipped.

`exclude` and `pending` use OKF's root-relative path and glob syntax. Every
root ignores `.git`, `.jj`, `.obsidian`, `.trash`, `.workspaces` and
`node_modules`. Restart the writer after editing `search.json`. The writer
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
are treated as literal text. Hits have a BM25 score (lower sorts first), a
snippet with `<mark>` tags, and the index's last-write timestamp.

The same query is available from `plugins/search/tools/search_index.py` as
`search(text, *, index=None, root=None, kind=None, campaign=None, limit=10)`.
Search, status and rebuild produce JSON. The writer runs in the foreground.

The cache defaults to `${XDG_CACHE_HOME:-$HOME/.cache}/asha/search/index.sqlite3`.
`--index PATH` selects a different cache for any subcommand. Keep it outside
indexed roots and Memory. `--config PATH` selects a writer configuration.

On startup the writer compares modification times and sizes before hashing
changed files. It also reconciles after inotify queue overflow. Subsequent
events update affected files or moved and newly arrived directories. The writer
keeps the last good record when bytes change during a read or fail UTF-8, OKF
frontmatter, or RP beat checks. A subsequent settled write retries that path.

`rebuild` runs the same writer offline, rehashing all candidates. Stop the
running writer first. For a fresh cache, stop the writer and remove the
disposable index database and any SQLite `-wal` and `-shm` sidecars, then start
the writer or run `rebuild`. The writer resets a recognized index when its
schema version differs.

## User service

Copy `templates/asha-search.service` into `~/.config/systemd/user/`, substitute
the checkout's absolute path in `ExecStart`, and create the configuration
above. Then run:

```sh
systemctl --user daemon-reload
systemctl --user enable --now asha-search.service
systemctl --user status asha-search.service
```

If the service uses custom `ASHA_HOME` or `XDG_CACHE_HOME` values, set those in
the user service environment. Use `journalctl --user -u asha-search.service`
for service errors.
