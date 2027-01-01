from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from capture import Config, Monitor, append_chunk, claude_prompt, codex_prompt, daily_note_created, find_daily_note, locked_note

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


def daily_header(when=NOW, created=None):
    created = created or when - timedelta(hours=1)
    return ("---\ncreated: " + created.astimezone().isoformat(timespec="minutes") +
            "\nupdated: unchanged\nedited_seconds: 30\n---\n" + when.astimezone().strftime("%d-%m-%Y") +
            "\n\n#thino/multi\n\n- [ ] I created a daily song\n- [ ] I created a daily video of me\n\n"
            "---\n\nhttps://dailymusiclistenings.mixa.site/Untitle_529\n\n---\n\n"
            "Total number of words in this note: 181\n\n---\n\n")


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
            "content_item_kinds": ["environments.environment_context"],
            "content_item_metadata": [{"provenance": {"type": "system"}}]}
        self.assertIsNone(codex_prompt(row, META))
        del row["payload"]["internal_chat_message_metadata_passthrough"]
        self.assertIsNone(codex_prompt(row, META))

    def test_user_authored_environment_tag_is_preserved_with_provenance(self):
        self.assertIsNotNone(codex_prompt(codex(text="<environment_context>my question</environment_context>"), META))

    def test_claude_accepts_text_and_attachment_blocks(self):
        row = claude(text=[{"type": "image", "source": {}}, {"type": "text", "text": "Describe this"}])
        self.assertEqual(claude_prompt(row).text, "Describe this")

    def test_claude_excludes_tool_results_even_when_mixed_with_text(self):
        self.assertIsNone(claude_prompt(claude(text=[{"type": "tool_result", "content": "private"},
                                                    {"type": "text", "text": "injected"}])))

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


class DailyNoteTests(unittest.TestCase):
    def test_iso_body_date_with_frontmatter(self):
        text = daily_header().replace(NOW.astimezone().strftime("%d-%m-%Y"), NOW.astimezone().strftime("%Y-%m-%d"))
        self.assertIsNotNone(daily_note_created(text.encode(), NOW, "#thino/multi"))

    def test_both_body_date_formats_without_frontmatter(self):
        for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
            text = NOW.astimezone().strftime(fmt) + "\n\n#thino/multi\n\nMy existing note"
            self.assertIsNotNone(daily_note_created(text.encode(), NOW, "#thino/multi", NOW - timedelta(hours=1)))

    def test_headerless_note_created_later_is_ineligible(self):
        text = NOW.astimezone().strftime("%Y-%m-%d") + "\n\n#thino/multi"
        self.assertIsNone(daily_note_created(text.encode(), NOW, "#thino/multi", NOW + timedelta(hours=1)))

    def test_explicit_future_creation_is_not_overridden_by_older_filesystem_time(self):
        text = daily_header(created=NOW + timedelta(hours=1))
        self.assertIsNone(daily_note_created(text.encode(), NOW, "#thino/multi", NOW - timedelta(hours=1)))

    def test_headerless_wrong_day_and_quoted_dates_are_not_matches(self):
        for text in ("2000-01-01\n\n#thino/multi\n\n" + NOW.astimezone().strftime("%Y-%m-%d"),
                     "My prompt\n\n" + NOW.astimezone().strftime("%Y-%m-%d") + "\n\n#thino/multi"):
            self.assertIsNone(daily_note_created(text.encode(), NOW, "#thino/multi", NOW - timedelta(hours=1)))

    def test_matches_body_date_and_template_marker(self):
        self.assertIsNotNone(daily_note_created(daily_header().encode(), NOW, "#thino/multi"))

    def test_wrong_day_quoted_date_and_missing_marker_do_not_match(self):
        old = daily_header(NOW - timedelta(days=1)) + "\n" + NOW.astimezone().strftime("%d-%m-%Y")
        for text in (old, daily_header().replace("#thino/multi", "#other"),
                     "# A prompt\n" + daily_header()):
            self.assertIsNone(daily_note_created(text.encode(), NOW, "#thino/multi"))

    def test_note_created_after_submission_does_not_match(self):
        self.assertIsNone(daily_note_created(daily_header(created=NOW + timedelta(hours=1)).encode(), NOW, "#thino/multi"))

    def test_daily_date_uses_local_submission_date(self):
        when = datetime(2026, 11, 28, 14, 30, tzinfo=timezone.utc)
        self.assertIsNotNone(daily_note_created(daily_header(when).encode(), when, "#thino/multi"))

    def test_separator_reuses_template_final_divider(self):
        original = daily_header().encode()
        result = original + append_chunk(original, "First\n{{date}}", "one")
        result += append_chunk(result, "Second", "two")
        self.assertTrue(result.startswith(original))
        self.assertIn(b"---\n\nFirst\n{{date}}", result)
        self.assertIn(b"<!-- textcopy:one -->\n\n---\n\nSecond", result)
        self.assertNotIn(b"---\n\n---", result)

    def test_crlf_is_preserved_and_no_frontmatter_is_rewritten(self):
        original = daily_header().replace("\n", "\r\n").encode()
        chunk = append_chunk(original, "Line one\nLine two 🦘", "key")
        self.assertIn(b"Line one\r\nLine two", chunk)
        self.assertTrue((original + chunk).startswith(original))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = Config(output_dir=self.root / "notes", codex_root=self.root / "codex",
                             claude_root=self.root / "claude")
        for path in (self.config.output_dir, self.config.codex_root, self.config.claude_root / "project"):
            path.mkdir(parents=True)
        self.events, self.monitor = [], None
        self.addCleanup(self.close)

    def close(self):
        if self.monitor:
            self.monitor.close()
            self.monitor = None

    def start(self):
        self.close()
        self.monitor = Monitor(self.root / "state", self.config, self.events.append, now=NOW)

    def daily(self, name="Untitled_529.md", when=NOW, created=None):
        path = self.config.output_dir / name
        path.write_text(daily_header(when, created), encoding="utf-8", newline="")
        return path

    def append(self, row, path=None, newline=True):
        path = path or self.config.claude_root / "project/session.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("ab") as stream:
            stream.write(json.dumps(row, ensure_ascii=False).encode("utf-8") + (b"\n" if newline else b""))
        return path

    def saved(self):
        return self.monitor.db.execute("SELECT COUNT(*) FROM daily_appends WHERE saved=1").fetchone()[0]

    def test_dot_label(self):
        from capture import Prompt, conversation_label
        prompt = Prompt("Dot", "desktop", "test", NOW, "Example")
        self.assertEqual(conversation_label(self.config, prompt), "**Dot - Main conversation:**")

    def test_conversation_names(self):
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(self.root / "state_5.sqlite")) as db:
            db.execute("CREATE TABLE threads(id, name, title)")
            db.execute("INSERT INTO threads VALUES ('session-1', 'Project A', 'private')")
            db.commit()
        note = self.daily()
        self.start()
        self.append(dict(type="custom-title", sessionId="session-1", customTitle="My\n[[chat]]"))
        self.append(claude())
        self.monitor.poll()
        self.assertIn(r"**Claude Code - My \[\[chat\]\]:**", note.read_text())
        with self.monitor.db:
            self.monitor.queue_prompt(codex_prompt(codex(), META))
        self.monitor.poll()
        self.assertIn("**Codex Desktop - Project A:**", note.read_text())
        self.assertNotIn("private", note.read_text())
        self.assertFalse(self.monitor.db.execute("SELECT * FROM pending_labels").fetchall())

    def test_all_attachments_above_prompt_in_submission_order(self):
        note = self.daily()
        self.start()
        from dataclasses import replace
        prompt = replace(codex_prompt(codex(text="Caption"), META),
                         files=(("first.PNG", b"a"), ("report.pdf", b"b"), ("notes.txt", b"c"),
                                ("sound.mp3", b"d"), ("clip.mp4", b"e"), ("last.jpg", b"f")))
        with self.monitor.db:
            self.monitor.queue_prompt(prompt)
        self.monitor.poll()
        body = note.read_text()
        order = [body.index(item) for item in (
            "![first.PNG]", "![report.pdf]", "[notes.txt]", "![sound.mp3]", "![clip.mp4]", "![last.jpg]", "Caption")]
        self.assertEqual(order, sorted(order))

    def test_code_block_preserves_nested_fences_and_attachments(self):
        note = self.daily()
        self.config.prompt_code_block = True
        self.start()
        text = "  Example \U0001f998\n```python\nprint(1)\n```\n---\n  "
        self.append(claude(text=[{"type": "text", "text": text}, {"type": "image",
            "source": {"type": "base64", "media_type": "image/png", "data": "YWJj"}}]))
        self.monitor.poll()
        body = note.read_text(encoding="utf-8")
        fence = "`" * 4
        self.assertIn(f".png)\n\n{fence}\n{text}\n{fence}\n\n<!-- textcopy:", body)
        self.assertEqual(body.count(fence), 2)

    def test_code_block_setting(self):
        self.assertFalse(Config.from_dict({}).prompt_code_block)
        cfg = Config(prompt_code_block=True)
        self.assertTrue(Config.from_dict(cfg.to_dict()).prompt_code_block)
        with self.assertRaises(ValueError):
            Config.from_dict({"prompt_code_block": "false"})

    def test_attachment_only_and_retry(self):
        self.config.prompt_code_block = True
        note = self.daily()
        self.start()
        row = claude(text=[{"type": "image", "source": {
            "type": "base64", "media_type": "image/png", "data": "YWJj"}}])
        self.append(row)
        self.append(row)
        self.monitor.poll()
        self.assertNotIn("```", note.read_text())
        image, = (note.parent / "TextCopy").iterdir()
        self.assertEqual(image.read_bytes(), b"abc")
        self.assertEqual(note.read_text().count("![attachment.png](TextCopy/" + image.name + ")"), 1)
        self.assertEqual(self.monitor.db.execute("SELECT count(*) FROM pending_files").fetchone()[0], 0)

    def test_codex_files_survive_restart(self):
        note = self.daily()
        self.start()
        files = [self.root / ("a file." + ext) for ext in ("txt", "pdf", "mp3", "mp4", "docx")]
        for path in files:
            path.write_bytes(b"sample")
        header = "\n".join("## " + p.name + ": " + str(p) for p in files)
        row = codex(text="# Files mentioned by the user:\n" + header + "\n## My request:\nRead this")
        with self.monitor.db:
            self.monitor.queue_prompt(codex_prompt(row, META))
        for path in files:
            path.unlink()
        self.start()
        self.monitor.poll()
        body = note.read_text()
        self.assertIn("Read this", body)
        self.assertNotIn(str(self.root), body)
        self.assertEqual(body.count("](TextCopy/"), 5)
        self.assertEqual(len(list((note.parent / "TextCopy").iterdir())), 5)

    def test_no_note_no_attachment(self):
        self.start()
        self.append(claude(text=[{"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": "YWJj"}}]))
        self.monitor.poll()
        self.assertFalse(list(self.config.output_dir.iterdir()))
        self.assertEqual(self.monitor.db.execute("SELECT count(*) FROM pending_files").fetchone()[0], 0)

    def test_codex_only_user_image(self):
        row = codex()
        p = row["payload"]
        p["content"] = [{"type": "input_image", "image_url": "data:image/png;base64,YWJj"}]
        meta = p["internal_chat_message_metadata_passthrough"]
        meta["content_item_kinds"] = ["user.image"]
        self.assertEqual(codex_prompt(row, META).files, (("attachment.png", b"abc"),))
        meta["content_item_metadata"][0]["provenance"]["type"] = "harness"
        self.assertIsNone(codex_prompt(row, META))

    def test_both_sources_append_only_to_existing_daily_note(self):
        note = self.daily()
        original = note.read_bytes()
        self.start()
        path = self.config.codex_root / "2026/11/29/session.jsonl"
        self.append({"type": "session_meta", "payload": META}, path)
        self.append(codex(text="Codex text 🦘\n```python\npass\n```"), path)
        self.append(claude(text="Claude text {{date}}"))
        self.monitor.poll()
        self.assertEqual(self.saved(), 2)
        self.assertEqual(len(list(self.config.output_dir.iterdir())), 1)
        self.assertTrue(note.read_bytes().startswith(original))
        text = note.read_text(encoding="utf-8")
        self.assertIn("Codex text 🦘\n```python\npass\n```", text)
        self.assertIn("\n\n---\n\n**Claude Code - Chat 84097828fc:**\n\nClaude text {{date}}", text)

    def test_headerless_iso_phone_note_accepts_both_sources(self):
        when = datetime.now(timezone.utc) + timedelta(seconds=1)
        note = self.config.output_dir / "Untitled_530.md"
        original = (when.astimezone().strftime("%Y-%m-%d") +
                    "\n\n#thino/multi\n\n- [ ] I created a daily song\n\n---\n\n").encode()
        note.write_bytes(original)
        self.start()
        cpath = self.config.codex_root / "session.jsonl"
        self.append({"type": "session_meta", "payload": META}, cpath)
        self.append(codex("iso-codex", "ISO Codex prompt", when), cpath)
        self.append(claude("iso-claude", "ISO Claude prompt", when))
        self.monitor.poll()
        self.assertEqual(self.saved(), 2)
        self.assertTrue(note.read_bytes().startswith(original))
        self.assertEqual(len(list(self.config.output_dir.iterdir())), 1)

    def test_missing_daily_note_skips_and_never_creates_a_file(self):
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(list(self.config.output_dir.iterdir()), [])
        self.assertEqual(self.monitor.db.execute("SELECT saved FROM daily_appends").fetchone()[0], 2)
        note = self.daily(created=NOW + timedelta(hours=1))
        original = note.read_bytes()
        self.monitor.poll()
        self.assertEqual(note.read_bytes(), original)

    def test_recently_modified_old_note_is_never_used(self):
        old = self.daily("Untitled_528.md", NOW - timedelta(days=18))
        original = old.read_bytes()
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(old.read_bytes(), original)
        self.assertEqual(self.saved(), 0)

    def test_multiple_matching_notes_choose_latest_created_not_latest_modified(self):
        old = self.daily("Untitled_1.md", created=NOW - timedelta(hours=2))
        recent = self.daily("Untitled_2.md", created=NOW - timedelta(hours=1))
        os.utime(old, (2_000_000_000, 2_000_000_000))
        self.assertEqual(find_daily_note(self.config.output_dir, NOW, "#thino/multi"), recent)

    def test_first_launch_skips_existing_history(self):
        self.daily()
        self.append(claude(when=NOW - timedelta(days=1)))
        self.start()
        self.monitor.poll()
        self.assertEqual(self.saved(), 0)
        self.append(claude("next"))
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)

    def test_identical_text_in_separate_submissions_is_appended_twice(self):
        note = self.daily()
        self.start()
        self.append(claude("one", "Same text"))
        self.append(claude("two", "Same text"))
        self.monitor.poll()
        self.assertEqual(note.read_text().count("Same text"), 2)

    def test_duplicate_record_and_restart_do_not_duplicate_appends(self):
        note = self.daily()
        self.start()
        self.append(claude())
        self.append(claude())
        self.monitor.poll()
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)
        self.assertEqual(note.read_text().count("A submitted prompt"), 1)

    def test_restart_catches_prompts_submitted_while_stopped(self):
        self.daily()
        self.start()
        self.append(claude("one"))
        self.monitor.poll()
        self.close()
        self.append(claude("two"))
        self.start()
        self.monitor.poll()
        self.assertEqual(self.saved(), 2)

    def test_incomplete_record_waits_for_newline(self):
        self.daily()
        self.start()
        path = self.append(claude(), newline=False)
        self.monitor.poll()
        self.assertEqual(self.saved(), 0)
        with path.open("ab") as stream:
            stream.write(b"\n")
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)

    def test_new_codex_header_can_arrive_in_parts(self):
        self.daily()
        self.start()
        path = self.config.codex_root / "session.jsonl"
        path.write_bytes(b'{"type":"session_meta",')
        self.monitor.poll()
        path.write_text(json.dumps({"type": "session_meta", "payload": META}) + "\n")
        self.append(codex(), path)
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)

    def test_malformed_line_does_not_block_following_prompt(self):
        self.daily()
        self.start()
        path = self.config.claude_root / "project/session.jsonl"
        path.write_bytes(b"not-json\n[]\n")
        self.append(claude(), path)
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)

    def test_offline_folder_retries_existing_note_after_restart(self):
        note = self.daily()
        self.start()
        offline = self.root / "offline"
        self.config.output_dir.rename(offline)
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(self.saved(), 0)
        self.start()
        offline.rename(self.config.output_dir)
        self.monitor.poll()
        self.assertEqual(self.saved(), 1)
        self.assertIn("A submitted prompt", note.read_text())

    def test_offline_folder_does_not_backfill_to_note_created_later(self):
        self.config.output_dir.rmdir()
        self.start()
        self.append(claude())
        self.monitor.poll()
        self.config.output_dir.mkdir()
        note = self.daily(created=NOW + timedelta(hours=1))
        original = note.read_bytes()
        self.monitor.poll()
        self.assertEqual(self.saved(), 0)
        self.assertEqual(note.read_bytes(), original)

    def test_removed_target_is_never_recreated(self):
        note = self.daily()
        self.start()
        self.monitor.queue_prompt(claude_prompt(claude()))
        self.monitor.db.commit()
        note.unlink()
        self.monitor.poll()
        self.assertFalse(note.exists())
        self.assertEqual(self.saved(), 0)

    def test_crash_after_append_before_saved_commit_does_not_repeat(self):
        note = self.daily()
        self.start()
        prompt = claude_prompt(claude())
        self.monitor.queue_prompt(prompt)
        self.monitor.db.commit()
        self.monitor.append_existing(prompt.key, note, prompt.text, prompt.timestamp)
        self.start()
        self.monitor.poll()
        self.assertEqual(note.read_text().count("A submitted prompt"), 1)
        self.assertEqual(self.saved(), 1)

    def test_partial_append_after_crash_is_completed_without_repetition(self):
        note = self.daily()
        original = note.read_bytes()
        self.start()
        prompt = claude_prompt(claude())
        self.monitor.queue_prompt(prompt)
        chunk = append_chunk(original, prompt.text, prompt.key)
        with self.monitor.db:
            self.monitor.db.execute("UPDATE daily_appends SET before_size=?, before_hash=?, chunk=? WHERE id=?",
                (len(original), hashlib.sha256(original).hexdigest(), chunk, prompt.key))
        with note.open("ab") as stream:
            stream.write(chunk[:19])
        self.start()
        self.monitor.poll()
        self.assertEqual(note.read_bytes(), original + chunk)
        self.assertEqual(self.saved(), 1)

    def test_conflicting_edit_after_partial_append_is_preserved(self):
        note = self.daily()
        original = note.read_bytes()
        self.start()
        prompt = claude_prompt(claude())
        self.monitor.queue_prompt(prompt)
        chunk = append_chunk(original, prompt.text, prompt.key)
        with self.monitor.db:
            self.monitor.db.execute("UPDATE daily_appends SET before_size=?, before_hash=?, chunk=? WHERE id=?",
                (len(original), hashlib.sha256(original).hexdigest(), chunk, prompt.key))
        with note.open("ab") as stream:
            stream.write(b"My manual edit")
        changed = note.read_bytes()
        self.monitor.poll()
        self.assertEqual(note.read_bytes(), changed)
        self.assertEqual(self.saved(), 0)
        self.assertTrue(any(event[0] == "error" for event in self.events))

    @unittest.skipUnless(os.name == "nt", "Windows sharing semantics")
    def test_open_note_is_locked_against_concurrent_writes(self):
        note = self.daily()
        with locked_note(note):
            with self.assertRaises(PermissionError):
                with note.open("ab") as stream:
                    stream.write(b"blocked")

    def test_paused_and_disabled_sources_are_not_replayed(self):
        self.daily()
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
        self.assertEqual(self.saved(), 1)

    def test_legacy_saved_individual_note_is_not_appended_again(self):
        self.daily()
        self.start()
        prompt = claude_prompt(claude())
        with self.monitor.db:
            self.monitor.db.execute("INSERT INTO notes VALUES (?, ?, '', 1)", (prompt.key, "old.md"))
        self.append(claude())
        self.monitor.poll()
        self.assertEqual(self.saved(), 0)


if __name__ == "__main__":
    unittest.main()
