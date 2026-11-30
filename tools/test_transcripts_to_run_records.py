"""Tests for transcripts_to_run_records.py. Run: python3 -m unittest discover -s tools -v"""

from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import transcripts_to_run_records as t  # noqa: E402

REPO = "acme/site"


def assistant(ts, mid, model="model-a", inp=1, out=10, read=100, write=20, w5=0, content=None):
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {
            "id": mid,
            "model": model,
            "content": content or [],
            "usage": {
                "input_tokens": inp,
                "output_tokens": out,
                "cache_read_input_tokens": read,
                "cache_creation_input_tokens": write,
                "cache_creation": {"ephemeral_1h_input_tokens": write - w5, "ephemeral_5m_input_tokens": w5},
            },
        },
    }


def pr_create(ts, mid, tool_id):
    return assistant(ts, mid, content=[{"type": "tool_use", "id": tool_id, "input": {"command": "gh pr create --fill"}}])


def pr_result(ts, tool_id, number, repo=REPO):
    return {"type": "user", "timestamp": ts, "message": {"content": [{"type": "tool_result", "tool_use_id": tool_id, "content": f"https://github.com/{repo}/pull/{number}\n"}]}}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class Converter(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.prs = self.tmp / "prs.json"
        self.prs.write_text(
            json.dumps(
                [
                    {"number": 1, "mergedAt": "2026-11-24T10:00:00Z"},
                    {"number": 2, "mergedAt": "2026-11-26T10:00:00Z"},
                    {"number": 9, "mergedAt": "2026-11-25T10:00:00Z"},  # no session opened it
                ]
            )
        )

    def run_tool(self, files, windows=("2026-11-23..2026-11-29",)):
        args = ["--transcripts", *map(str, files), "--repo", REPO, "--prs", str(self.prs), "--feature", "build", "--out", str(self.tmp / "runs"), "--tasks-csv", str(self.tmp / "tasks.csv"), "--summary", str(self.tmp / "summary.json")]
        for w in windows:
            args += ["--window", w]
        with redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(t.main(args), 0)
        return json.loads(buf.getvalue())

    def record(self, date, pr):
        return json.loads((self.tmp / "runs" / date / f"pr-{pr}.json").read_text())

    def test_usage_goes_to_the_next_pull_request_and_streamed_copies_count_once(self):
        s = self.tmp / "proj" / "s1.jsonl"
        write_jsonl(
            s,
            [
                assistant("2026-11-24T09:00:00Z", "m1"),
                assistant("2026-11-24T09:00:00Z", "m1"),  # same message id, a second content block
                pr_create("2026-11-24T09:01:00Z", "m2", "tu1"),
                pr_result("2026-11-24T09:02:00Z", "tu1", 1),
                assistant("2026-11-25T09:00:00Z", "m3", out=50),
                pr_create("2026-11-25T09:01:00Z", "m4", "tu2"),
                pr_result("2026-11-25T09:02:00Z", "tu2", 2),
                assistant("2026-11-26T09:00:00Z", "m5", out=999),  # after the last pull request
            ],
        )
        summary = self.run_tool([s])
        one = self.record("2026-11-24", 1)["model-a"]["usage"]
        self.assertEqual(one["num_turns"], 2)  # m1 once, m2
        self.assertEqual(one["output_tokens"], 20)
        two = self.record("2026-11-26", 2)["model-a"]["usage"]
        self.assertEqual(two["output_tokens"], 60)  # m3 and m4
        self.assertEqual(summary["unattributed_tokens"]["after the last pull request"], 1 + 999 + 100 + 20)
        self.assertEqual(summary["no_session_found"], {"2026-11-23..2026-11-29": [9]})

    def test_subagents_count_inside_their_session_and_models_stay_apart(self):
        s = self.tmp / "proj" / "s2.jsonl"
        write_jsonl(s, [pr_create("2026-11-24T09:01:00Z", "m1", "tu1"), pr_result("2026-11-24T09:02:00Z", "tu1", 1)])
        write_jsonl(self.tmp / "proj" / "s2" / "subagents" / "agent-x.jsonl", [assistant("2026-11-24T08:00:00Z", "sub1", model="model-b", w5=5)])
        self.run_tool([s])
        rec = self.record("2026-11-24", 1)
        self.assertEqual(sorted(rec), ["model-a", "model-b"])
        self.assertEqual(rec["model-b"]["usage"]["cache_creation"], {"ephemeral_1h_input_tokens": 15, "ephemeral_5m_input_tokens": 5})
        self.assertEqual(rec["model-b"]["cache_write_ttl"], "mixed")
        self.assertEqual(rec["model-a"]["cache_write_ttl"], "1h")

    def test_unmerged_and_other_repository_pull_requests_are_not_tasks(self):
        s = self.tmp / "proj" / "s3.jsonl"
        write_jsonl(
            s,
            [
                assistant("2026-11-24T08:00:00Z", "m1", out=7),
                pr_create("2026-11-24T09:01:00Z", "m2", "tu1"),
                pr_result("2026-11-24T09:02:00Z", "tu1", 5),  # not merged
                pr_create("2026-11-24T10:01:00Z", "m3", "tu2"),
                pr_result("2026-11-24T10:02:00Z", "tu2", 1, repo="other/repo"),  # another repository
            ],
        )
        summary = self.run_tool([s])
        self.assertFalse((self.tmp / "runs").exists() and any((self.tmp / "runs").rglob("*.json")))
        self.assertGreater(summary["unattributed_tokens"]["before a pull request that did not merge"], 0)

    def test_tasks_csv_counts_merged_pull_requests_with_usage_per_window(self):
        s = self.tmp / "proj" / "s4.jsonl"
        write_jsonl(
            s,
            [
                pr_create("2026-11-24T09:01:00Z", "m1", "tu1"),
                pr_result("2026-11-24T09:02:00Z", "tu1", 1),
                pr_create("2026-11-25T09:01:00Z", "m2", "tu2"),
                pr_result("2026-11-25T09:02:00Z", "tu2", 2),
            ],
        )
        self.run_tool([s], windows=("2026-11-23..2026-11-25", "2026-11-26..2026-11-29"))
        rows = list(csv.DictReader((self.tmp / "tasks.csv").read_text().splitlines()))
        self.assertEqual([(r["start"], r["tasks"]) for r in rows], [("2026-11-23", "1"), ("2026-11-26", "1")])
        self.assertTrue(all(r["feature"] == "build" and r["source"] for r in rows))
        summary = json.loads((self.tmp / "summary.json").read_text())
        w = summary["windows"]["2026-11-23..2026-11-25"]
        self.assertEqual((w["merged_pull_requests"], w["with_usage"]), (2, 1))  # PR 9 merged with no session
        self.assertEqual(w["tokens"]["all"], 131)
        self.assertEqual(w["tokens_per_merged_pull_request"], 131)

    def test_a_forked_session_does_not_count_its_parents_history_again(self):
        parent = self.tmp / "proj" / "parent.jsonl"
        history = [assistant("2026-11-24T08:00:00Z", "m0", out=100), pr_create("2026-11-24T09:01:00Z", "m1", "tu1"), pr_result("2026-11-24T09:02:00Z", "tu1", 1)]
        write_jsonl(parent, history)
        fork = self.tmp / "proj" / "fork.jsonl"
        write_jsonl(fork, history + [assistant("2026-11-25T09:00:00Z", "m3", out=7), pr_create("2026-11-25T09:01:00Z", "m4", "tu2"), pr_result("2026-11-25T09:02:00Z", "tu2", 2)])
        self.run_tool([fork, parent])
        self.assertEqual(self.record("2026-11-24", 1)["model-a"]["usage"]["output_tokens"], 110)  # m0 + m1, once
        self.assertEqual(self.record("2026-11-26", 2)["model-a"]["usage"]["output_tokens"], 17)  # only the fork's own m3 + m4

    def test_records_are_written_only_for_pull_requests_inside_a_window(self):
        s = self.tmp / "proj" / "s7.jsonl"
        write_jsonl(s, [assistant("2026-11-24T08:00:00Z", "m0"), pr_create("2026-11-24T09:01:00Z", "m1", "tu1"), pr_result("2026-11-24T09:02:00Z", "tu1", 1)])
        self.run_tool([s], windows=("2026-11-25..2026-11-29",))
        self.assertFalse((self.tmp / "runs" / "2026-11-24" / "pr-1.json").exists())
        self.run_tool([s])
        self.assertTrue((self.tmp / "runs" / "2026-11-24" / "pr-1.json").exists())

    def test_a_cache_split_that_disagrees_with_its_total_is_corrected(self):
        # Seen in real transcripts: every count 0, but a one-hour split of 504.
        bad = assistant("2026-11-24T08:30:00Z", "m9", inp=0, out=0, read=0, write=0)
        bad["message"]["usage"]["cache_creation"] = {"ephemeral_1h_input_tokens": 504, "ephemeral_5m_input_tokens": 0}
        over5 = assistant("2026-11-24T08:40:00Z", "m8", write=20)
        over5["message"]["usage"]["cache_creation"] = {"ephemeral_1h_input_tokens": 0, "ephemeral_5m_input_tokens": 30}
        s = self.tmp / "proj" / "s6.jsonl"
        write_jsonl(s, [assistant("2026-11-24T08:00:00Z", "m0", write=20, w5=5), bad, over5, pr_create("2026-11-24T09:01:00Z", "m1", "tu1"), pr_result("2026-11-24T09:02:00Z", "tu1", 1)])
        summary = self.run_tool([s])
        usage = self.record("2026-11-24", 1)["model-a"]["usage"]
        split = usage["cache_creation"]
        self.assertEqual(split["ephemeral_1h_input_tokens"] + split["ephemeral_5m_input_tokens"], usage["cache_creation_input_tokens"])
        # m0: 15 one-hour + 5 five-minute; m9: nothing; m8: capped at its total of 20 five-minute; pr_create m1: 20 one-hour.
        self.assertEqual((split["ephemeral_1h_input_tokens"], split["ephemeral_5m_input_tokens"]), (35, 25))
        self.assertEqual(summary["messages_with_cache_split_corrected"], 2)

    def test_the_skill_reads_what_it_writes(self):
        s = self.tmp / "proj" / "s5.jsonl"
        write_jsonl(s, [assistant("2026-11-24T08:00:00Z", "m0"), pr_create("2026-11-24T09:01:00Z", "m1", "tu1"), pr_result("2026-11-24T09:02:00Z", "tu1", 1)])
        self.run_tool([s])
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "cost-budget-check" / "scripts"))
        import readers  # noqa: PLC0415

        read = readers.read_run_records("build", sorted((self.tmp / "runs").rglob("*.json")), "1h")
        self.assertEqual(len(read.records), 1)
        r = read.records[0]
        self.assertEqual((r.model, str(r.date), r.requests), ("model-a", "2026-11-24", 2))
        self.assertEqual(r.tokens["cache_write_1h"], 40)


if __name__ == "__main__":
    unittest.main()
