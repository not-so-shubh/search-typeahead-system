from app.services.trie import TriePrefixIndex


def test_insert_one_suggestion() -> None:
    trie = TriePrefixIndex(top_k=10)
    trie.insert("iphone", 0.98, "electronics")

    results = trie.search("iph")

    assert len(results) == 1
    assert results[0]["text"] == "iphone"
    assert results[0]["score"] == 0.98


def test_insert_multiple_suggestions_with_shared_prefix() -> None:
    trie = TriePrefixIndex(top_k=10)
    trie.insert("iphone case", 0.91, "accessories")
    trie.insert("iphone", 0.98, "electronics")
    trie.insert("iphone 15", 0.94, "electronics")

    results = trie.search("iph")

    assert [item["text"] for item in results] == [
        "iphone",
        "iphone 15",
        "iphone case",
    ]


def test_search_missing_prefix_returns_empty_list() -> None:
    trie = TriePrefixIndex(top_k=10)
    trie.insert("iphone", 0.98)

    assert trie.search("zzz") == []


def test_ranking_order_tiebreaks_alphabetically() -> None:
    trie = TriePrefixIndex(top_k=10)
    trie.insert("iphone case", 0.90)
    trie.insert("iphone cable", 0.90)
    trie.insert("iphone", 0.95)

    results = trie.search("iphone")

    assert [item["text"] for item in results] == [
        "iphone",
        "iphone cable",
        "iphone case",
    ]


def test_limit_works() -> None:
    trie = TriePrefixIndex(top_k=10)
    trie.insert("iphone", 0.98)
    trie.insert("iphone 15", 0.94)
    trie.insert("iphone case", 0.91)

    assert len(trie.search("iph", limit=2)) == 2
