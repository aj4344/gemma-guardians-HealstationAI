"""A key that does not belong to the data must stop the server, not corrupt the store (PRIV-01)."""

from __future__ import annotations

import json
import stat

import pytest

from healstation.runtime import Runtime
from healstation.settings import Settings
from healstation.store.crypto import new_key
from healstation.store.keycheck import CHECK_FILE, KeyMismatchError, verify_key


def make(tmp_path, key):
    settings = Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)
    return settings, Runtime(settings, kek=key)


def test_the_first_start_records_the_key_and_a_restart_verifies_it(tmp_path):
    key = new_key()
    settings, first = make(tmp_path, key)
    assert verify_key(settings.data_dir, first.db, key) == "verified"
    record = json.loads((settings.data_dir / CHECK_FILE).read_text())
    assert record["fingerprint"] and record["version"] == 1
    first.stop()
    again = Runtime(settings, kek=key)  # same key: starts normally
    again.stop()


def test_the_record_holds_a_fingerprint_not_the_key(tmp_path):
    import base64

    key = new_key()
    settings, runtime = make(tmp_path, key)
    runtime.stop()
    text = (settings.data_dir / CHECK_FILE).read_text()
    assert base64.b64encode(key).decode() not in text and key.hex() not in text
    assert (settings.data_dir / CHECK_FILE).stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO) == 0


def test_a_different_key_is_refused_with_data_present(tmp_path):
    key = new_key()
    settings, first = make(tmp_path, key)
    case = first.cases.create(language="en")
    first.stop()
    with pytest.raises(KeyMismatchError) as caught:
        Runtime(settings, kek=new_key())
    message = str(caught.value)
    assert "import-key" in message and "new, empty DATA_DIR" in message
    assert key.hex() not in message
    # nothing was written under the wrong key: the original still opens the case
    again = Runtime(settings, kek=key)
    assert again.cases.get(case.id) is not None
    again.stop()


def test_a_different_key_is_refused_even_before_any_case_exists(tmp_path):
    key = new_key()
    settings, first = make(tmp_path, key)
    first.stop()  # users, audit entries and sessions may exist without a case
    with pytest.raises(KeyMismatchError):
        Runtime(settings, kek=new_key())


def test_data_from_before_the_record_is_adopted_only_if_the_key_opens_a_case(tmp_path):
    key = new_key()
    settings, first = make(tmp_path, key)
    first.cases.create(language="en")
    first.stop()
    (settings.data_dir / CHECK_FILE).unlink()  # a store made before this check existed
    with pytest.raises(KeyMismatchError):
        Runtime(settings, kek=new_key())
    assert not (settings.data_dir / CHECK_FILE).exists()  # a refused key records nothing
    adopted = Runtime(settings, kek=key)
    assert (settings.data_dir / CHECK_FILE).is_file()
    adopted.stop()


@pytest.mark.parametrize("content", ["", "not json", "[]", '{"fingerprint": 7}', '{"other": 1}'])
def test_a_damaged_record_never_lets_a_wrong_key_through(tmp_path, content):
    key = new_key()
    settings, first = make(tmp_path, key)
    first.stop()
    (settings.data_dir / CHECK_FILE).write_text(content)
    with pytest.raises(KeyMismatchError):
        Runtime(settings, kek=key)  # unreadable record: stop and say so rather than guess


def test_an_empty_folder_with_a_stale_record_is_not_silently_rewritten(tmp_path):
    key = new_key()
    settings, first = make(tmp_path, key)
    first.stop()
    other = new_key()
    with pytest.raises(KeyMismatchError):
        Runtime(settings, kek=other)
    assert json.loads((settings.data_dir / CHECK_FILE).read_text())["fingerprint"] != ""
