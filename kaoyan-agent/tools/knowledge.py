"""Version-preserving knowledge search backed by the existing Retriever."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from retrieval import Document, Retriever
from schemas import RELATED_QUESTION_LIMIT, StrictModel
from tools.registry import ValidatedTool


class SearchParameters(StrictModel):
    """Validated search scope; it cannot name a user or a database."""

    query: str = Field(min_length=1, max_length=8000)
    subject: str | None = None


class McpSearchParameters(SearchParameters):
    """Keep both retrieval domains on the child that owns the local Qdrant lock."""

    domain: Literal["knowledge", "question"] = "knowledge"


class QuestionStemSearchTool(ValidatedTool):
    """Return at most two current question stems through the configured transport."""

    def __init__(
        self, backend: Retriever, *,
        client_search: Callable[[str, str | None], Awaitable[list[Document]]] | None = None,
    ) -> None:
        """Bind the fixed question domain, independent of the knowledge search."""

        def search(query: str, subject: str | None = None) -> list[Document]:
            return backend.search(query, "question", RELATED_QUESTION_LIMIT, subject)

        def decode(values: list[dict[str, object]]) -> list[Document]:
            return [Document.model_validate(value) for value in values]

        super().__init__(
            "retrieve_question_stems",
            "检索已审核题干与选项，用于关联题目。",
            SearchParameters,
            client_search if client_search is not None else search,
            decode,
        )


@dataclass
class RetrievalHit:
    """Compatibility presentation wrapper, independent of LangChain Document."""

    page_content: str
    metadata: dict


class KnowledgeSearchTool(ValidatedTool):
    """Return only documents from the current immutable corpus version."""

    def __init__(self, backend: Retriever) -> None:
        """Bind the existing read-only retriever and validate restored documents."""

        def search(query: str, subject: str | None = None) -> list[Document]:
            return backend.search(query, "knowledge", 5, subject)

        def decode(values: list[dict]) -> list[RetrievalHit]:
            documents = [Document.model_validate(value) for value in values]
            return [RetrievalHit(item.content, {"chunk": item}) for item in documents]

        super().__init__(
            "retrieve_knowledge",
            "检索当前审核版本408资料，保留来源与原文定位。",
            SearchParameters,
            search,
            decode,
        )
