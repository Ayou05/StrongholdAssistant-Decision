import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/prts-revision-preflight.py'
SPEC = importlib.util.spec_from_file_location('prts_revision_preflight', SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_touched_change_does_not_trigger_full_capture():
    old = {'pages': [{'title': '盟约报告', 'revid': 457327, 'touched': '2026-12-04'}]}
    new = {'pages': [{'title': '盟约报告', 'revid': 457327, 'touched': '2026-12-05'}]}
    assert not MODULE.revisions_changed(old, new)


def test_new_page_or_new_revision_triggers_full_capture():
    old = {'pages': [{'title': '盟约报告', 'revid': 457327}]}
    added = {'pages': [*old['pages'], {'title': '战场一览', 'revid': 451034}]}
    revised = {'pages': [{'title': '盟约报告', 'revid': 457328}]}
    assert MODULE.revisions_changed(old, added)
    assert MODULE.revisions_changed(old, revised)
