"""Offline integration test of the sync loop with a fake translator and reviewer."""

import re
from pathlib import Path

from docdrift.agents import AgentSettings, RunLog
from doctwin import agents, sync as sync_mod
from doctwin.glossary import Glossary
from doctwin.ledger import Ledger


def fake_translate(settings, log, lang, label, items, glossary_entries, feedback=None):
    # "Translate" by upper-casing the word "the": prose changes, structure stays.
    return agents.TranslationBatch(
        sections=[agents.SectionText(key=i["key"], text=re.sub(r"\bthe\b", "THE", i["text"])) for i in items]
    )


def fake_review(settings, log, lang, label, pairs):
    return agents.ReviewBatch(sections=[agents.SectionReview(key=p["key"], faithful=True) for p in pairs])


def make_source(root: Path, extra: str = "") -> None:
    big = "\n\n".join(f"Paragraph {n} explains the setting and the reason behind it in some detail." * 8 for n in range(14))
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs" / "guide.md").write_text(
        "# Guide\n\nRead the intro first.\n\n## Install\n\nRun the setup:\n\n```bash\nopenminion setup\n```\n\n"
        f"## Big section\n\n{big}\n\n```python\nprint('the end')\n```\n\n## Last\n\nThe last words.{extra}\n",
        encoding="utf-8",
    )


def run(src: Path, out: Path, monkeypatch, max_chars: int = 1500):
    monkeypatch.setattr(agents, "translate", fake_translate)
    monkeypatch.setattr(agents, "review", fake_review)
    return sync_mod.sync(
        source=src, source_ref="test", out=out, lang="xx", files=["docs/guide.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s"),
        approve_term=None, max_chars=max_chars, progress=lambda _m: None,
    )


def test_large_section_across_chunks_assembles_completely(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    make_source(src)
    result = run(src, out, monkeypatch)
    source_text = (src / "docs/guide.md").read_text(encoding="utf-8")
    output = (out / "docs/guide.md").read_text(encoding="utf-8")

    assert result.files[0].code_blocks_identical is True
    assert [l for l in output.splitlines() if l.startswith("#")] == [l for l in source_text.splitlines() if l.startswith("#")]
    assert output.count("Paragraph 13") == source_text.count("Paragraph 13")  # last part survived
    assert output.count("Paragraph 0") == source_text.count("Paragraph 0")  # first part survived
    actions = [s.action for s in result.sections if s.action != "copied"]
    assert actions and set(actions) == {"translated"}
    big = next(s for s in result.sections if s.key.startswith("guide/big-section"))
    assert big.parts > 1


def test_second_sync_only_touches_the_changed_section(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    make_source(src)
    run(src, out, monkeypatch)
    make_source(src, extra=" A new sentence.")
    result = run(src, out, monkeypatch)
    changed = [s.key for s in result.sections if s.action == "translated"]
    assert changed == ["guide/last#1"]
    assert Ledger.load(out / ".doctwin" / "ledger.json", "xx").section("docs/guide.md", "guide/last#1").status == "ok"


def test_human_edit_is_respected(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    make_source(src)
    run(src, out, monkeypatch)
    edited = out / "docs/guide.md"
    edited.write_text(edited.read_text(encoding="utf-8") + "\nA human fixed this.\n", encoding="utf-8")
    make_source(src, extra=" Changed.")
    result = run(src, out, monkeypatch)
    assert result.files[0].status == "human_edited"
    assert edited.read_text(encoding="utf-8").endswith("A human fixed this.\n")


def test_translated_headings_preserve_anchors_without_polluting_ledger(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "README.md").write_text(
        "Read [Quick Start](#quick-start) first.\n\n## Quick Start\n\nRun the command.\n",
        encoding="utf-8",
    )

    def translate_heading(settings, log, lang, label, items, glossary_entries, feedback=None):
        return agents.TranslationBatch(
            sections=[
                agents.SectionText(
                    key=i["key"],
                    text=i["text"].replace("## Quick Start", "## Memulai Cepat").replace("Run the command.", "Jalankan perintah."),
                )
                for i in items
            ]
        )

    monkeypatch.setattr(agents, "translate", translate_heading)
    monkeypatch.setattr(agents, "review", fake_review)
    first = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["README.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s1"),
        approve_term=None, progress=lambda _m: None,
    )
    assert first.files[0].status == "written"
    written = (out / "README.md").read_text(encoding="utf-8")
    assert '## Memulai Cepat <a id="quick-start"></a>\n' in written
    # Ledger keeps pure section text so future incremental diffs never see synthetic HTML tags.
    stored = Ledger.load(out / ".doctwin" / "ledger.json", "id").section("README.md", "quick-start#1").text
    assert "<a id=" not in stored

    # Second sync must recognize the file as untouched (not human_edited) and reuse everything.
    second = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["README.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s2"),
        approve_term=None, progress=lambda _m: None,
    )
    assert second.files[0].status == "unchanged"
    assert all(s.action == "unchanged" for s in second.sections)


def test_gate_failure_retries_with_feedback_and_falls_back_to_english(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "metrics.md").write_text(
        "## Timing\n\nMeasured turn time is 33.76 seconds.\n\n"
        "## Command\n\nRun this command:\n\n```bash\nopenminion doctor\n```\n",
        encoding="utf-8",
    )
    seen_feedback: list[dict | None] = []

    def flaky_translate(settings, log, lang, label, items, glossary_entries, feedback=None):
        seen_feedback.append(dict(feedback) if feedback else None)
        sections = []
        for item in items:
            key, text = item["key"], item["text"]
            if key == "timing#1":
                if not feedback:
                    # First attempt localizes the decimal point -> must fail the number gate.
                    sections.append(agents.SectionText(key=key, text="## Waktu\n\nWaktu giliran terukur adalah 33,76 detik."))
                else:
                    # Retry sees the quoted gate error and preserves 33.76.
                    sections.append(agents.SectionText(key=key, text="## Waktu\n\nWaktu giliran terukur adalah 33.76 detik."))
            else:
                # Always drops the code placeholder -> must fail both tries and stay in English.
                sections.append(agents.SectionText(key=key, text="## Perintah\n\nJalankan perintah ini tanpa blok kode."))
        return agents.TranslationBatch(sections=sections)

    monkeypatch.setattr(agents, "translate", flaky_translate)
    monkeypatch.setattr(agents, "review", fake_review)
    result = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["metrics.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s"),
        approve_term=None, progress=lambda _m: None,
    )
    by_key = {s.key: s for s in result.sections}
    assert by_key["timing#1"].action == "translated"
    assert by_key["timing#1"].attempts == 2
    assert any(fb and "33.76" in " ".join(fb.get("timing#1", [])) for fb in seen_feedback)

    assert by_key["command#1"].action == "source_fallback"
    assert by_key["command#1"].attempts == 2
    assert any("⟦CODE1⟧" in err for err in by_key["command#1"].gate_errors)
    assert result.files[0].code_blocks_identical is True

    written = (out / "metrics.md").read_text(encoding="utf-8")
    assert "33.76 detik" in written
    assert "## Command\n\nRun this command:\n\n```bash\nopenminion doctor\n```" in written


def test_reviewer_rejection_repairs_once_then_marks_needs_review(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "policy.md").write_text(
        "## Fixed\n\nNever bypass the approval check.\n\n"
        "## Stubborn\n\nOnly read-only tools run without prompts.\n",
        encoding="utf-8",
    )

    def translate_with_repair(settings, log, lang, label, items, glossary_entries, feedback=None):
        sections = []
        for item in items:
            key = item["key"]
            if key == "fixed#1":
                text = "## Diperbaiki\n\nJangan pernah lewati pemeriksaan persetujuan." if feedback else "## Diperbaiki\n\nSelalu lewati pemeriksaan persetujuan."
            else:
                text = "## Membandel\n\nSemua alat berjalan tanpa prompt."
            sections.append(agents.SectionText(key=key, text=text))
        return agents.TranslationBatch(sections=sections)

    def skeptical_review(settings, log, lang, label, pairs):
        verdicts = []
        for p in pairs:
            if p["key"] == "fixed#1" and "Jangan pernah" in p["translation"]:
                verdicts.append(agents.SectionReview(key=p["key"], faithful=True))
            else:
                verdicts.append(agents.SectionReview(key=p["key"], faithful=False, issues=["negation or scope flipped"]))
        return agents.ReviewBatch(sections=verdicts)

    monkeypatch.setattr(agents, "translate", translate_with_repair)
    monkeypatch.setattr(agents, "review", skeptical_review)
    result = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["policy.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s"),
        approve_term=None, progress=lambda _m: None,
    )
    by_key = {s.key: s for s in result.sections}
    assert by_key["fixed#1"].action == "translated"
    assert by_key["stubborn#1"].action == "needs_review"
    assert by_key["stubborn#1"].review_issues == ["negation or scope flipped"]

    written = (out / "policy.md").read_text(encoding="utf-8")
    assert "<!-- doctwin: needs review -->" in written
    assert '## Membandel <a id="stubborn"></a>\n<!-- doctwin: needs review -->\n' in written
    assert '## Diperbaiki <a id="fixed"></a>\n<!-- doctwin: needs review -->' not in written
    assert Ledger.load(out / ".doctwin" / "ledger.json", "id").section("policy.md", "stubborn#1").status == "needs_review"


def test_unreviewed_sections_are_only_rereviewed_on_next_sync(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "guide.md").write_text("## Setup\n\nConfigure the agent profile first.\n", encoding="utf-8")

    translate_calls = 0

    def counting_translate(settings, log, lang, label, items, glossary_entries, feedback=None):
        nonlocal translate_calls
        translate_calls += 1
        return agents.TranslationBatch(
            sections=[agents.SectionText(key=i["key"], text="## Pengaturan\n\nKonfigurasikan profil agent terlebih dahulu.") for i in items]
        )

    monkeypatch.setattr(agents, "translate", counting_translate)
    monkeypatch.setattr(agents, "review", lambda *args, **kwargs: None)
    first = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["guide.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s1"),
        approve_term=None, progress=lambda _m: None,
    )
    assert first.sections[0].action == "unreviewed"
    assert Ledger.load(out / ".doctwin" / "ledger.json", "id").section("guide.md", "setup#1").status == "unreviewed"
    assert translate_calls == 1

    # On the next sync, the translator must NOT run again; only the reviewer runs.
    monkeypatch.setattr(agents, "review", fake_review)
    second = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["guide.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s2"),
        approve_term=None, progress=lambda _m: None,
    )
    assert translate_calls == 1
    assert second.sections[0].action == "reviewed"
    assert Ledger.load(out / ".doctwin" / "ledger.json", "id").section("guide.md", "setup#1").status == "ok"


def test_glossary_proposals_write_only_approved_terms(tmp_path: Path, monkeypatch):
    src, out = tmp_path / "src", tmp_path / "out"
    src.mkdir()
    (src / "terms.md").write_text("## Terms\n\nUse worktree isolation and handoff routing.\n", encoding="utf-8")

    def translate_with_terms(settings, log, lang, label, items, glossary_entries, feedback=None):
        return agents.TranslationBatch(
            sections=[agents.SectionText(key=i["key"], text="## Istilah\n\nGunakan isolasi worktree dan perutean handoff.") for i in items],
            new_terms=[
                agents.TermProposal(source="worktree", target="worktree", reason="Git term kept in English"),
                agents.TermProposal(source="handoff", target="serah terima", reason="Proposed translation"),
            ],
        )

    def fake_propose(settings, log, lang, proposals, approval_callback):
        for p in proposals:
            args = {"source": p.source, "target": p.target, "reason": p.reason}
            if approval_callback("add_glossary_term", args, f"apr-{p.source}"):
                agents.GLOSSARY.add(p.source, p.target, p.reason)

    monkeypatch.setattr(agents, "translate", translate_with_terms)
    monkeypatch.setattr(agents, "review", fake_review)
    monkeypatch.setattr(agents, "propose_terms", fake_propose)

    decisions = {"worktree": True, "handoff": False}
    result = sync_mod.sync(
        source=src, source_ref="v1", out=out, lang="id", files=["terms.md"],
        settings=AgentSettings(config_path="unused", agent_id=None), log=RunLog("s"),
        approve_term=lambda tool_name, tool_args, _id: tool_name == "add_glossary_term" and decisions.get(tool_args["source"], False),
        progress=lambda _m: None,
    )
    assert [p["source"] for p in result.proposals] == ["worktree", "handoff"]
    assert result.glossary_added == ["worktree"]
    saved = Glossary.load(out / "glossary.id.json", "id").terms
    assert "worktree" in saved and "handoff" not in saved
