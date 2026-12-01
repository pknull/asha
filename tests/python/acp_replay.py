"""Replay a recorded ACP conversation (tests/fixtures/acp-pi) through a client codec.

Recorded agent frames are fed in order. Recorded client frames mark where the
client must have written: the codec's own queued frames are drained there and
must carry the same method. Response IDs are remapped from the recorded
client's IDs to the codec's own by method. Recorded client calls the codec
never makes (session/set_config_option) are skipped with their responses.
"""
import json
from pathlib import Path

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "acp-pi"


def load(name):
    return [json.loads(line) for line in (FIXTURES / name).read_text().splitlines()]


def written(protocol):
    frames = []
    while protocol.outbound:
        raw = b""
        while protocol.outbound and not raw.endswith(b"\n"):
            piece = protocol.chunk()
            protocol.advance(len(piece))
            raw += piece
        frames.append(json.loads(raw))
    return frames


def replay(protocol, records, *, after_feed=None, before=None):
    """Feed ``records``; return (events, frames the codec wrote).

    ``after_feed()`` runs after each agent frame (a test answers chair requests
    there). ``before(record)`` runs before each record (a test cancels there).
    """
    events, sent, recorded_methods, ours, skipped = [], [], {}, {}, set()

    def capture():
        for item in written(protocol):
            sent.append(item)
            if "method" in item and "id" in item:
                ours[item["method"]] = item["id"]

    capture()
    for record in records:
        if before is not None:
            before(record)
            capture()
        frame = record["frame"]
        if record["dir"] == "out":
            method = frame.get("method")
            if "id" in frame and method:
                recorded_methods[frame["id"]] = method
            if method == "session/set_config_option":
                skipped.add(frame["id"])
                continue
            if method is None or method == "session/cancel":
                continue  # replies to agent requests and cancels come from the test, not the log
            capture()
            assert method in [item.get("method") for item in sent], (method, sent[-3:])
            continue
        if "method" not in frame:
            if frame["id"] in skipped:
                continue
            frame = dict(frame, id=ours[recorded_methods[frame["id"]]])
        events += protocol.feed(frame)
        if after_feed is not None:
            after_feed()
        protocol.poll()
        capture()
    return events, sent
