"""Check tokenizer reuse between independent workflows without reusing their data."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import os

import httpx
import pytest
from tokenizers import Tokenizer, models, pre_tokenizers

from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings, _read_only_tokenizer


@pytest.fixture
def source(tmp_path):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "ion": 1}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.enable_padding(length=4)
    path = tmp_path / "tokenizer.json"
    tokenizer.save(str(path))
    _read_only_tokenizer.cache_clear()
    try:
        yield path
    finally:
        _read_only_tokenizer.cache_clear()


def count(path, user):
    settings = ModelSettings("https://offline.invalid", "fixture", "test", s3_tokenizer_file=str(path))
    with closing(JsonModelClient(settings, transport=httpx.MockTransport(lambda _: pytest.fail("network")))) as client:
        return client._s3_input_counts("ion", user)


def test_runs_reuse_parser_but_count_each_message_independently(source):
    assert count(source, "ion")["user"] == 4
    texts = ["ion " * n for n in range(1, 10)]
    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(lambda text: count(source, text), texts))
    assert _read_only_tokenizer.cache_info().misses == 1
    original = Tokenizer.from_file(str(source))
    for text, actual in zip(texts, results, strict=True):
        system, user = original.encode_batch(["ion", text], add_special_tokens=False)
        assert actual["estimated_input_tokens"] == len(system.ids) + len(user.ids) + 64


def test_new_client_reads_changed_bytes_even_at_same_size_and_timestamp(source):
    assert count(source, "ion")["user"] == 4
    stamp = source.stat()
    tokenizer = Tokenizer.from_file(str(source))
    tokenizer.enable_padding(length=8)
    tokenizer.save(str(source))
    os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert source.stat().st_size == stamp.st_size
    assert count(source, "ion")["user"] == 8
    assert _read_only_tokenizer.cache_info().currsize == 1
    source.unlink()
    with pytest.raises(FileNotFoundError):
        count(source, "ion")


def test_no_tokenizer_configured_preserves_byte_budget(source):
    assert count("", "黄酮")["user"] == len("黄酮".encode())
    assert _read_only_tokenizer.cache_info().currsize == 0
