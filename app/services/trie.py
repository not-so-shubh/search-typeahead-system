from dataclasses import dataclass
from typing import Any

from app.config import settings
from app.services.ranking_service import sort_suggestion_payloads
from app.utils.text import normalize_text


@dataclass(frozen=True)
class TrieSuggestion:
    text: str
    normalized_text: str
    score: float
    category: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "normalized_text": self.normalized_text,
            "score": self.score,
            "category": self.category,
        }


class TrieNode:
    def __init__(self) -> None:
        self.children: dict[str, TrieNode] = {}
        self.is_end_of_word = False
        self.top_suggestions: list[TrieSuggestion] = []


class TriePrefixIndex:
    def __init__(self, top_k: int = settings.trie_top_k) -> None:
        self.root = TrieNode()
        self.top_k = top_k
        self.suggestion_count = 0
        self.all_suggestions: dict[str, TrieSuggestion] = {}

    @property
    def is_loaded(self) -> bool:
        return self.suggestion_count > 0

    def clear(self) -> None:
        self.root = TrieNode()
        self.suggestion_count = 0
        self.all_suggestions = {}

    def insert(self, phrase: str, score: float, category: str | None = None) -> None:
        normalized_phrase = normalize_text(phrase)
        if not normalized_phrase:
            return

        payload = TrieSuggestion(
            text=phrase,
            normalized_text=normalized_phrase,
            score=round(float(score), 4),
            category=category,
        )
        is_new_suggestion = normalized_phrase not in self.all_suggestions
        self.all_suggestions[normalized_phrase] = payload

        node = self.root
        for char in normalized_phrase:
            node = node.children.setdefault(char, TrieNode())
            self._update_top_suggestions(node, payload)
        node.is_end_of_word = True
        if is_new_suggestion:
            self.suggestion_count += 1

    def search(self, prefix: str, limit: int = 5) -> list[dict[str, Any]]:
        normalized_prefix = normalize_text(prefix)
        if not normalized_prefix:
            return []

        node = self.root
        for char in normalized_prefix:
            if char not in node.children:
                return []
            node = node.children[char]

        return [suggestion.to_dict() for suggestion in node.top_suggestions[:limit]]

    def fuzzy_search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        normalized_query = normalize_text(query)
        if not normalized_query:
            return []

        max_distance = 1 if len(normalized_query) <= 5 else 2
        candidates: list[dict[str, Any]] = []
        for suggestion in self.all_suggestions.values():
            if abs(len(suggestion.normalized_text) - len(normalized_query)) > max_distance:
                continue
            distance = _bounded_levenshtein(
                normalized_query, suggestion.normalized_text, max_distance
            )
            if distance <= max_distance:
                payload = suggestion.to_dict()
                payload["score"] = round(
                    max(0.0, float(payload["score"]) * (1.0 - 0.1 * distance)),
                    4,
                )
                payload["edit_distance"] = distance
                candidates.append(payload)

        candidates.sort(
            key=lambda item: (
                int(item["edit_distance"]),
                -float(item["score"]),
                item["text"],
            )
        )
        return candidates[:limit]

    def rebuild(self, suggestions: list[Any]) -> int:
        self.clear()
        for suggestion in suggestions:
            if not getattr(suggestion, "is_active", True):
                continue
            self.insert(
                phrase=suggestion.phrase,
                score=suggestion.score,
                category=getattr(suggestion, "category", None),
            )
        return self.suggestion_count

    def _update_top_suggestions(
        self, node: TrieNode, suggestion: TrieSuggestion
    ) -> None:
        existing = {
            item.normalized_text: item for item in node.top_suggestions
        }
        existing[suggestion.normalized_text] = suggestion

        sorted_payloads = sort_suggestion_payloads(
            [item.to_dict() for item in existing.values()]
        )
        node.top_suggestions = [
            TrieSuggestion(
                text=item["text"],
                normalized_text=item["normalized_text"],
                score=item["score"],
                category=item.get("category"),
            )
            for item in sorted_payloads[: self.top_k]
        ]


prefix_index = TriePrefixIndex()


def _bounded_levenshtein(source: str, target: str, max_distance: int) -> int:
    if source == target:
        return 0
    if abs(len(source) - len(target)) > max_distance:
        return max_distance + 1

    previous = list(range(len(target) + 1))
    for i, source_char in enumerate(source, start=1):
        current = [i]
        row_min = current[0]
        for j, target_char in enumerate(target, start=1):
            insert_cost = current[j - 1] + 1
            delete_cost = previous[j] + 1
            replace_cost = previous[j - 1] + (source_char != target_char)
            value = min(insert_cost, delete_cost, replace_cost)
            current.append(value)
            row_min = min(row_min, value)
        if row_min > max_distance:
            return max_distance + 1
        previous = current
    return previous[-1]
