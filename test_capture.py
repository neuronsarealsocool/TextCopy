from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest

from capture import Config, DEFAULT_TEMPLATE, Monitor, claude_prompt, codex_prompt, render_note

NOW = datetime(2026, 11, 29, 5, 0, tzinfo=timezone.utc)
META = {"id": "session-1", "originator": "Codex Desktop", "thread_source": "user", "source": "vscode"}


def codex(message="prompt-1", text="A submitted prompt", when=NOW):
    return {"timestamp": when.isoformat(), "type": "response_item", "payload": {
        "type": "message", "id": message, "role": "user",
        "content": [{"type": "input_text", "text": text}],
        "internal_chat_message_metadata_passthrough": {
            "content_item_kinds": ["user.text"],
            "content_item_metadata": [{"provenance": {"type": "user"}}]}}}


def claude(message="prompt-1", text="A submitted prompt", when=NOW):
    return {"type": "user", "entrypoint": "claude-desktop", "uuid": message,
            "sessionId": "session-1", "timestamp": when.isoformat(),
            "message": {"role": "user", "content": text}, "isSidechain": False}


class ParserTests(unittest.TestCase):
    def test_codex_preserves_multiline_paste_and_unicode(self):
        text = "Fix this:\n\n```python\nprint('🦘 café')\n```\n{{date}}"
        self.assertEqual(codex_prompt(codex(text=text), META).text, text)

    def test_codex_excludes_assistant_and_tool_output(self):
        for role in ("assistant", "tool", "developer", "system"):
            row = codex()
            row["payload"]["role"] = role
            self.assertIsNone(codex_prompt(row, META))

    def test_codex_excludes_cli_and_subagents(self):
        for metadata in ({**META, "originator": "codex_cli_rs"},
                         {**META, "thread_source": "subagent"},
                         {**META, "source": {"subagent": "review"}}):
            self.assertIsNone(codex_prompt(codex(), metadata))

    def test_codex_excludes_injected_environment(self):
        row = codex(text="<environment_context>injected</environment_context>")
        row["payload"]["internal_chat_message_metadata_passthrough"] = {
            "content_item_kinds": ["system.text"],
            "content_item_metadata": [{"provenance": {"type": "system"}}]}
        self.assertIsNone(codex_prompt(row, META))
        del row["payload"]["internal_chat_message_metadata_passthrough"]
        self.assertIsNone(codex_prompt(row, META))

    def test_user_authored_environment_tag_is_preserved_with_provenance(self):
        row = codex(text="<environment_context>my actual question</environment_context>")
        self.assertIsNotNone(codex_prompt(row, META))

    def test_claude_accepts_text_and_attachment_blocks(self):
        row = claude(text=[{"type": "image", "source": {}}, {"type": "text", "text": "Describe this"}])
        self.assertEqual(claude_prompt(row).text, "Describe this")

    def test_claude_excludes_tool_results_even_when_mixed_with_text(self):
        row = claude(text=[{"type": "tool_result", "content": "private output"},
                           {"type": "text", "text": "injected context"}])
        self.assertIsNone(claude_prompt(row))

    def test_claude_excludes_cli_summaries_subagents_and_meta(self):
        for field, value in [("entrypoint", "cli"), ("isMeta", True), ("isSidechain", True),
                             ("isCompactSummary", True), ("sourceToolAssistantUUID", "tool-1"),
                             ("toolUseResult", {})]:
            self.assertIsNone(claude_prompt({**claude(), field: value}))

    def test_claude_excludes_notifications(self):
        self.assertIsNone(claude_prompt(claude(text="<task-notification>finished</task-notification>")))
        self.assertIsNone(claude_prompt(claude(text="[Request interrupted by user for tool use]")))

    def test_missing_id_time_or_text_is_not_a_prompt(self):
        for row in (claude(text=""), {**claude(), "uuid": None}, {**claude(), "timestamp": "bad"}):
            self.assertIsNone(claude_prompt(row))

    def test_template_preserves_code_and_literal_placeholders(self):
        prompt = claude_prompt(claude(text="A\n\n```md\n{{date}}\n```"))
        note = render_note(prompt, "{{app}}\n{{prompt}}\n{{session_id}}")
        self.assertIn("Claude Code\nA\n\n```md\n{{date}}\n```\nsession-1", note)

    def test_yaml_title_is_quoted(self):
        prompt = claude_prompt(claude(text='A: "quoted" title\n---\nbody'))
        self.assertIn('title: "A: \\"quoted\\" title"', render_note(prompt, DEFAULT_TEMPLATE))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = Config(output_dir=self.root / "notes", codex_root=self.root / "codex",
                             claude_root=self.root / "claude")
        for path in (self.config.output_dir, self.config.codex_root, self.config.claude_root / "project"):
            path.mkdir(parents=True)
        self.events = []
        self.monitor = None
        self.addCleanup(self.close)

    def close(self):
        if self.monitor:
            self.monitor.close()
            self.monitor = None

    def start(self):
        self.close()
        self.monitor = Monitor(self.root / "state", self.config, self.events.append, now=NOW)

    def append(self, row, path=None, newline=True):
        path = path or self.config.claude_root / "project/session.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as stream:
            stream.write(json.dumps(row, ensure_ascii=False).encode("utf-8") + (b"\n" if newline else b""))
        return path

    def notes(self):
        return sorted(self.config.output_dir.glob("*.md"))

    def test_first_launch_skips_existing_history(self):
        self.append(claude(when=NOW - timedelta(days=1)))
        self.start()
        self.monitor.poll()
        self.assertEqual(self.notes(), [])
        self.append(claude("next"))
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_both_desktop_sources_write_notes(self):
        self.start()
        path = self.config.codex_root / "2026/11/29/session.jsonl"
        self.append({"type": "session_meta", "payload": META}, path)
        self.append(codex(), path)
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 2)
        self.assertTrue(any("Codex Desktop" in p.read_text(encoding="utf-8") for p in self.notes()))
        self.assertTrue(any("Claude Code" in p.read_text(encoding="utf-8") for p in self.notes()))

    def test_repeated_same_text_is_saved_for_each_submission(self):
        self.start()
        self.append(claude("one"))
        self.append(claude("two"))
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 2)

    def test_duplicate_record_and_restart_do_not_duplicate_notes(self):
        self.start()
        self.append(claude())
        self.append(claude())
        self.monitor.poll()
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_restart_catches_prompts_submitted_while_stopped(self):
        self.start()
        self.append(claude("one"))
        self.monitor.poll()
        self.close()
        self.append(claude("two"))
        self.start()
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 2)

    def test_newly_discovered_old_transcript_is_not_imported(self):
        self.start()
        self.append(claude(when=NOW - timedelta(days=1)))
        self.monitor.poll()
        self.assertEqual(self.notes(), [])

    def test_incomplete_record_waits_for_newline(self):
        self.start()
        path = self.append(claude(text="🦘 pasted text"), newline=False)
        self.monitor.poll()
        self.assertEqual(self.notes(), [])
        with path.open("ab") as stream:
            stream.write(b"\n")
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_new_codex_header_can_arrive_in_parts(self):
        self.start()
        path = self.config.codex_root / "session.jsonl"
        path.write_bytes(b'{"type":"session_meta",')
        self.monitor.poll()
        path.write_text(json.dumps({"type": "session_meta", "payload": META}) + "\n", encoding="utf-8")
        self.append(codex(), path)
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_malformed_line_does_not_block_following_prompt(self):
        self.start()
        path = self.config.claude_root / "project/session.jsonl"
        path.write_bytes(b"not-json\n[]\n")
        self.append(claude(), path)
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_offline_notes_folder_is_durable_and_retried_after_restart(self):
        self.config.output_dir.rmdir()
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(self.monitor.db.execute("SELECT saved FROM notes").fetchone()[0], 0)
        self.start()
        self.config.output_dir.mkdir()
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)
        self.assertEqual(self.monitor.db.execute("SELECT saved FROM notes").fetchone()[0], 1)

    def test_different_existing_note_is_never_overwritten(self):
        self.start()
        self.monitor.queue_prompt(claude_prompt(claude()))
        self.monitor.db.commit()
        target = Path(self.monitor.db.execute("SELECT target FROM notes").fetchone()[0])
        target.write_text("My existing note", encoding="utf-8")
        self.monitor.poll()
        self.assertEqual(target.read_text(encoding="utf-8"), "My existing note")
        self.assertEqual(self.monitor.db.execute("SELECT saved FROM notes").fetchone()[0], 0)

    def test_crash_after_file_write_before_commit_is_idempotent(self):
        self.start()
        prompt = claude_prompt(claude())
        self.monitor.queue_prompt(prompt)
        self.monitor.db.commit()
        target, body = self.monitor.db.execute("SELECT target, body FROM notes").fetchone()
        Path(target).write_text(body + "\nMy later edit", encoding="utf-8")
        self.start()
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("My later edit", Path(target).read_text(encoding="utf-8"))
        self.assertEqual(self.monitor.db.execute("SELECT saved FROM notes").fetchone()[0], 1)

    def test_paused_and_disabled_sources_are_not_replayed(self):
        self.start()
        self.monitor.paused = True
        self.append(claude("paused"))
        self.monitor.poll()
        self.monitor.paused = False
        self.config.claude_enabled = False
        self.append(claude("disabled"))
        self.monitor.poll()
        self.config.claude_enabled = True
        self.append(claude("enabled"))
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)

    def test_claude_subagent_files_are_not_watched(self):
        self.start()
        self.append(claude(), self.config.claude_root / "project/session/subagents/agent-1.jsonl")
        self.monitor.poll()
        self.assertEqual(self.notes(), [])

    def test_invalid_template_does_not_lose_prompt(self):
        self.start()
        template = self.root / "template.md"
        template.write_text("Forgot the prompt placeholder", encoding="utf-8")
        self.config.template_path = str(template)
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(self.notes(), [])
        template.write_text("## {{app}}\n{{prompt}}", encoding="utf-8")
        self.monitor.poll()
        self.assertEqual(len(self.notes()), 1)


if __name__ == "__main__":
    unittest.main()
