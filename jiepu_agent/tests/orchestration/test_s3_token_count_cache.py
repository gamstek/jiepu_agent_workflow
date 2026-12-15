from tokenizers import Tokenizer, models, pre_tokenizers

from macfin.orchestration.llm.model_client import JsonModelClient, ModelSettings


def make_tokenizer(path, *, padding=False, split=True):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "[PAD]": 1, "a": 2, "b": 3}, unk_token="[UNK]"))
    if split:
        tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    if padding:
        tokenizer.enable_padding(pad_id=1, pad_token="[PAD]")
    tokenizer.save(str(path))
    return tokenizer


def test_token_count_cache_preserves_batch_padding(tmp_path):
    path = tmp_path / "tokenizer.json"
    make_tokenizer(path, padding=True)
    client = JsonModelClient(ModelSettings("http://offline.invalid", "test", "test", s3_tokenizer_file=str(path)))
    try:
        assert client._s3_token_lengths("a", "a b b") == [3, 3]
        assert client._s3_token_lengths("a", "b") == [1, 1]
    finally:
        client.close()


def test_tokenizer_is_shared_by_content_and_text_counts_are_bounded(tmp_path):
    path = tmp_path / "tokenizer.json"
    make_tokenizer(path)
    settings = ModelSettings("http://offline.invalid", "test", "test", s3_tokenizer_file=str(path))
    first = JsonModelClient(settings)
    second = JsonModelClient(settings)
    revised = JsonModelClient(settings)
    try:
        assert first._s3_token_lengths("a", "a b b") == [1, 3]
        assert second._s3_token_lengths("a", "a b b") == [1, 3]
        assert first._s3_tokenizer is second._s3_tokenizer
        make_tokenizer(path, split=False)
        assert revised._s3_token_lengths("a", "a b b") == [1, 1]
        assert first._s3_tokenizer is not revised._s3_tokenizer
        for i in range(20):
            assert first._s3_token_lengths("a", f"a b {i}") == [1, 3]
        assert len(first._s3_token_counts) <= 16
    finally:
        for client in (first, second, revised):
            client.close()
