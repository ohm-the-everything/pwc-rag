"""UI interaction checks with a fake chat transport (no server/model)."""

from pathlib import Path

import pytest

pytest.importorskip('streamlit')  # UI is an optional dependency
from streamlit.testing.v1 import AppTest

UI = Path(__file__).parents[1] / 'ui'


@pytest.mark.parametrize(('page', 'button', 'mode_key'), [
    ('ask.py', 'Ask', 'ask_mode'),
    ('test_bench.py', '▶ Run scenario', 'bench_mode'),
    ('test_bench.py', '▶ Run 16 scenarios', 'bench_mode'),
])
def test_answer_modes_inherit_server_until_selected(monkeypatch, page, button, mode_key):
    monkeypatch.syspath_prepend(str(UI))
    import common
    calls = []
    def fake_chat(question, **kwargs):
        calls.append(kwargs.get('grounded'))
        return None, 'offline transport'
    monkeypatch.setattr(common, 'stream_chat', fake_chat)
    at = AppTest.from_file(str(UI / 'views' / page)).run()
    if page == 'ask.py':
        at.text_area[0].set_value('What is AI literacy?').run()
    # Batch label depends on the selected scenario set; locate by its suffix.
    def run():
        target = next(b for b in at.button if b.label == button or
                      (button.endswith('scenarios') and b.label.endswith('scenarios')))
        target.click().run()
        assert not at.exception
    run()
    assert calls and all(value is None for value in calls)
    for selection, expected in [('Grounded facts', True), ('Free text', False), ('Server default', None)]:
        calls.clear()
        at.selectbox(key=mode_key).select(selection).run()
        run()
        assert calls and all(value is expected for value in calls)
