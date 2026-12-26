from io import BytesIO

from clinical_data_app.main import render_captcha
from clinical_data_app.security import AuthStore
from PIL import Image


def test_captcha_is_png_and_previous_code_is_invalidated():
    store = AuthStore(clock=lambda: 0)
    first, first_code = store.issue_challenge("")
    second, second_code = store.issue_challenge(first)
    assert not store.consume_challenge(first, first_code)
    assert store.consume_challenge(second, second_code)
    assert not store.consume_challenge(second, second_code)
    with Image.open(BytesIO(render_captcha(second_code))) as image:
        assert image.format == "PNG"
        assert image.size == (156, 54)


def test_activity_extends_session_but_reading_does_not():
    now = [0]
    store = AuthStore(clock=lambda: now[0])
    session = store.start_session("")
    now[0] = 1799
    assert store.get_session(session)[1] == 1000
    assert store.get_session(session, active=True)[1] == 1_800_000
    now[0] += 1800
    assert store.get_session(session, active=True) is None
