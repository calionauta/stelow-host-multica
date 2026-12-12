#!/usr/bin/env python3
"""Tests for bin/stelow-host — an installer of stelow skills into Multica.

The fake mirrors only the CLI surface the tool reads and writes, so a passing
suite says the plan is right and the writes are the ones the plan promised:
nothing here proves what a real workspace does with them.
"""
import importlib.util
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_loader(
    "stelow_host", importlib.machinery.SourceFileLoader("stelow_host", str(ROOT / "bin" / "stelow-host"))
)
HOST = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HOST)


class FakeMultica:
    """A workspace as the CLI reports it, plus a log of every write."""

    def __init__(self, skills=None, agents=None):
        self._skills = dict(skills or {})       # name -> id
        self._agents = dict(agents or {})       # name -> id
        self._skill_of = {v: k for k, v in self._skills.items()}
        self._agent_skills = {}                 # agent id -> set of skill ids
        self.writes = []
        self.refuse_imports = set()             # skill names the CLI will not register

    # reads
    def skills(self):
        return dict(self._skills)

    def agents(self):
        return dict(self._agents)

    def agent_skill_ids(self, agent_id):
        return set(self._agent_skills.get(agent_id, set()))

    # writes
    def import_skill(self, repo, ref, root, skill):
        self.writes.append(("import", skill))
        if skill in self.refuse_imports:
            raise HOST.Fail(f"import of {skill} did not register it — check https://github.com/{repo}/tree/{ref}/{root}/{skill}")
        self._skills[skill] = f"sk-{skill}"
        self._skill_of[f"sk-{skill}"] = skill

    def refresh_skill(self, skill_id, skill):
        self.writes.append(("refresh", skill))

    def upsert_agent(self, agent_id, name, body, description, host):
        self.writes.append(("update" if agent_id else "create", name))
        if agent_id is None:
            agent_id = f"ag-{name}"
            self._agents[name] = agent_id
        return agent_id

    def set_agent_skills(self, agent_id, skill_ids):
        self.writes.append(("set-skills", agent_id, sorted(skill_ids)))
        self._agent_skills[agent_id] = set(skill_ids)


HOSTCFG = {
    "stelow": {"repo": "calionauta/stelow", "ref": "1c2c042213da38237582d79579205f908eb89fe8", "skill_root": "skills"},
    "multica": {"runtime_id": "rt-1", "model": "m", "thinking_level": "high"},
    "agents": {"name_prefix": "stelow", "permission": "private", "description_suffix": "(stelow)"},
}
INSTALL = {
    "agents": {
        "explore": {"skills": ["stelow-a", "stelow-b"]},
        "research": {"skills": ["stelow-c"]},
    }
}


def quiet(fn, *args, **kwargs):
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = fn(*args, **kwargs)
    return code, buffer.getvalue()


class TestPlan(unittest.TestCase):
    def test_offline_plan_asks_for_every_skill_and_compares_no_agent(self):
        code, out = quiet(HOST.cmd_plan, HOSTCFG, INSTALL, None)
        self.assertEqual(code, 0)
        self.assertIn("skills to import: 3", out)
        self.assertIn("unknown", out)
        self.assertIn("live state unavailable", out)

    def test_live_plan_lists_only_what_is_missing(self):
        live = FakeMultica(skills={"stelow-a": "sk-a"})
        code, out = quiet(HOST.cmd_plan, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 0)
        self.assertIn("skills to import: 2", out)
        self.assertIn("agent stelow-explore: create", out)
        self.assertNotIn("stelow-c,", out.split("skills to import: 2")[1][:40])

    def test_an_agent_that_already_matches_is_unchanged(self):
        live = FakeMultica(skills={"stelow-c": "sk-c"}, agents={"stelow-research": "ag-r"})
        live._agent_skills["ag-r"] = {"sk-c"}
        plan = HOST.plan(HOSTCFG, INSTALL, live)
        self.assertEqual(plan["agents"]["research"]["action"], "unchanged")

    def test_a_missing_skill_makes_an_otherwise_current_agent_update(self):
        live = FakeMultica(skills={"stelow-a": "sk-a", "stelow-b": "sk-b"}, agents={"stelow-explore": "ag-e"})
        live._agent_skills["ag-e"] = {"sk-a", "sk-b"}
        plan = HOST.plan(HOSTCFG, INSTALL, live)
        self.assertEqual(plan["agents"]["explore"]["action"], "unchanged")

    def test_an_ambiguous_payload_is_refused_not_read_as_empty(self):
        with self.assertRaises(HOST.Fail) as caught:
            HOST.Multica.rows({"a": [{"name": "x"}], "b": [{"name": "y"}]}, "skill list")
        self.assertIn("refusing to guess", str(caught.exception))


class TestApply(unittest.TestCase):
    def test_apply_imports_then_creates_then_attaches(self):
        live = FakeMultica(skills={"stelow-a": "sk-a"})
        code, out = quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 0)
        self.assertEqual(
            [w for w in live.writes if w[0] in ("import", "create")],
            [("import", "stelow-b"), ("import", "stelow-c"), ("create", "stelow-explore"), ("create", "stelow-research")],
        )
        self.assertEqual(live.agent_skill_ids("ag-stelow-explore"), {"sk-a", "sk-stelow-b"}, "the ids the workspace really has, not the names")

    def test_apply_is_idempotent(self):
        live = FakeMultica()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        live.writes.clear()
        code, _ = quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 0)
        self.assertEqual(live.writes, [], "a second apply writes nothing")

    def test_apply_drops_a_skill_the_config_no_longer_names(self):
        live = FakeMultica()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        narrowed = {"agents": {"explore": {"skills": ["stelow-a"]}, "research": {"skills": ["stelow-c"]}}}
        live.writes.clear()
        quiet(HOST.cmd_apply, HOSTCFG, narrowed, live)
        self.assertIn(("set-skills", "ag-stelow-explore", ["sk-stelow-a"]), live.writes)

    def test_apply_refresh_touches_only_the_configured_skills(self):
        live = FakeMultica()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        live.writes.clear()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live, refresh=True)
        self.assertEqual(sorted(w[1] for w in live.writes if w[0] == "refresh"), ["stelow-a", "stelow-b", "stelow-c"])

    def test_an_import_that_does_not_register_is_named(self):
        live = FakeMultica()
        live.refuse_imports.add("stelow-b")
        with self.assertRaises(HOST.Fail) as caught:
            quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        self.assertIn("skills/stelow-b", str(caught.exception))


class TestVerify(unittest.TestCase):
    def test_verify_names_the_missing_skill(self):
        live = FakeMultica(skills={"stelow-c": "sk-c"})
        code, out = quiet(HOST.cmd_verify, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 1)
        self.assertIn("! skill missing: stelow-a", out)

    def test_verify_passes_after_apply(self):
        live = FakeMultica()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        code, out = quiet(HOST.cmd_verify, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 0, out)
        self.assertIn("workspace matches config", out)

    def test_verify_reports_an_extra_skill_as_drift(self):
        live = FakeMultica()
        quiet(HOST.cmd_apply, HOSTCFG, INSTALL, live)
        live._skills["stelow-extra"] = "sk-extra"
        live._agent_skills["ag-stelow-research"] = {"sk-c", "sk-extra"}
        code, out = quiet(HOST.cmd_verify, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 1)
        self.assertIn("extra skill: stelow-extra", out)

    def test_status_reports_drift_as_an_exit_code(self):
        live = FakeMultica()
        code, _ = quiet(HOST.cmd_status, HOSTCFG, INSTALL, live)
        self.assertEqual(code, 1)


class TestCliShape(unittest.TestCase):
    """The fake replaces the writes, so the arguments themselves need a witness:
    a renamed flag would keep every test above green and break the real run."""

    def multica(self, replies):
        m = HOST.Multica(HOSTCFG)
        m.calls = []

        def run(args, can_fail=False):
            m.calls.append(args)
            return 0, "", ""

        def js(args):
            m.calls.append(args)
            return replies.pop(0)

        m.run, m.json = run, js
        return m

    def test_import_names_the_pinned_tree_and_skips_a_conflict(self):
        m = self.multica([[{"name": "stelow-a", "id": "sk-a"}]])
        m.import_skill("calionauta/stelow", "1c2c042213da38237582d79579205f908eb89fe8", "skills", "stelow-a")
        self.assertEqual(
            m.calls[0],
            ["skill", "import", "--url",
             "https://github.com/calionauta/stelow/tree/1c2c042213da38237582d79579205f908eb89fe8/skills/stelow-a",
             "--on-conflict", "skip"],
        )
        self.assertEqual(m.calls[1], ["skill", "list"], "the import is only believed after the list shows it")

    def test_creating_an_agent_requires_a_runtime_and_carries_the_host_defaults(self):
        m = self.multica([{"id": "ag-1"}])
        self.assertEqual(m.upsert_agent(None, "stelow-explore", "body", "desc", HOSTCFG), "ag-1")
        args = m.calls[0]
        self.assertEqual(args[:2], ["agent", "create"])
        self.assertIn("--name", args)
        self.assertIn("--runtime-id", args)
        self.assertIn("rt-1", args)
        self.assertIn("--permission-mode", args)
        broken = dict(HOSTCFG, multica={"model": "m"})
        with self.assertRaises(HOST.Fail) as caught:
            self.multica([{"id": "ag-1"}]).upsert_agent(None, "x", "b", "d", broken)
        self.assertIn("runtime_id is required", str(caught.exception))

    def test_updating_an_agent_addresses_it_by_id(self):
        m = self.multica([])
        self.assertEqual(m.upsert_agent("ag-7", "stelow-explore", "body", "desc", HOSTCFG), "ag-7")
        self.assertEqual(m.calls[0][:3], ["agent", "update", "ag-7"], "the id from agent list, never a guessed name")


class TestConfig(unittest.TestCase):
    def test_a_local_overlay_fills_in_ids_without_touching_rules(self):
        host = {"stelow": {"repo": "calionauta/stelow", "ref": "abc"},
                "multica": {"bin": "multica", "runtime_id": "", "model": "m"}}
        overlay = {"multica": {"runtime_id": "rt-9"}, "agents": {"name_prefix": "mine"}}
        merged = HOST.merge_overlay(host, overlay)
        self.assertEqual(merged["multica"], {"bin": "multica", "runtime_id": "rt-9", "model": "m"},
                         "a section merges, it does not replace the keys it omits")
        self.assertEqual(merged["stelow"], host["stelow"], "an untouched section is untouched")
        self.assertEqual(merged["agents"], {"name_prefix": "mine"}, "a new section is taken whole")
        self.assertEqual(host["multica"]["runtime_id"], "", "the merged copy does not mutate the source")

    def test_a_missing_pin_is_refused(self):
        original = HOST.read_json

        def fake(path, what):
            if path.name == "host.json":
                return {"stelow": {"repo": "calionauta/stelow", "ref": ""}}
            return original(path, what)

        HOST.read_json = fake
        try:
            with self.assertRaises(HOST.Fail) as caught:
                HOST.load()
        finally:
            HOST.read_json = original
        self.assertIn("a commit, not a branch", str(caught.exception))

    def test_duplicate_skills_in_one_agent_are_refused(self):
        original = HOST.read_json

        def fake(path, what):
            if path.name == "install.json":
                return {"agents": {"x": {"skills": ["stelow-a", "stelow-a"]}}}
            return original(path, what)

        HOST.read_json = fake
        try:
            with self.assertRaises(HOST.Fail) as caught:
                HOST.load()
        finally:
            HOST.read_json = original
        self.assertIn("twice", str(caught.exception))

    def test_an_agent_without_skills_is_refused(self):
        original = HOST.read_json

        def fake(path, what):
            if path.name == "install.json":
                return {"agents": {"x": {"skills": []}}}
            return original(path, what)

        HOST.read_json = fake
        try:
            with self.assertRaises(HOST.Fail) as caught:
                HOST.load()
        finally:
            HOST.read_json = original
        self.assertIn("carries no skills", str(caught.exception))

    def test_the_real_config_loads(self):
        host, install = HOST.load()
        self.assertEqual(host["stelow"]["repo"], "calionauta/stelow")
        self.assertRegex(host["stelow"]["ref"], r"^[0-9a-f]{40}$", "the pin is a commit, not a branch")
        total = sum(len((s.get("skills") if isinstance(s, dict) else s)) for s in install["agents"].values())
        self.assertEqual(total, 35, "the two agents carry every skill the boards used to hand out")

    def test_agent_names_carry_the_prefix_once(self):
        self.assertEqual(HOST.agent_name(HOSTCFG, "explore"), "stelow-explore")
        self.assertEqual(HOST.agent_name(HOSTCFG, "stelow-explore"), "stelow-explore")


if __name__ == "__main__":
    unittest.main(verbosity=1)
