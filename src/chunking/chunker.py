from functools import lru_cache
from hashlib import sha256
from tiktoken import Encoding, get_encoding

from src.chunking.models import ChunkingConfig, DEFAULT_CHUNKING_CONFIG
from ..ingestion.models import Chunk, Document


@lru_cache(maxsize=1)
def _get_encoding(tokenizer: str) -> Encoding:
    return get_encoding(tokenizer)


def _chunk_id(
    document: Document,
    chunk_index: int,
    config: ChunkingConfig,
) -> str:
    identity = (
        document.document_id,
        str(chunk_index),
        document.content_hash,
        config.tokenizer,
        str(config.chunk_size),
        str(config.overlap),
        config.chunker_version,
    )
    return sha256("\0".join(identity).encode("utf-8")).hexdigest()


def chunk_document(
    document: Document,
    config: ChunkingConfig = DEFAULT_CHUNKING_CONFIG,
) -> list[Chunk]:
    """Split text into overlapping token windows at valid UTF-8 boundaries."""
    chunk_size = config.chunk_size
    overlap = config.overlap

    encoding = _get_encoding(config.tokenizer)
    tokens = encoding.encode(document.content, disallowed_special=())
    content_bytes = document.content.encode("utf-8")
    token_byte_offsets = [0]
    for token in tokens:
        token_byte_offsets.append(
            token_byte_offsets[-1] + len(encoding.decode_single_token_bytes(token))
        )

    character_boundaries = {0}
    byte_offset = 0
    for character in document.content:
        byte_offset += len(character.encode("utf-8"))
        character_boundaries.add(byte_offset)

    chunks: list[Chunk] = []
    start_token = 0

    while start_token < len(tokens):
        end_token = min(start_token + chunk_size, len(tokens))
        while token_byte_offsets[end_token] not in character_boundaries:
            end_token += 1

        chunk_content = content_bytes[
            token_byte_offsets[start_token] : token_byte_offsets[end_token]
        ].decode("utf-8").strip()
        chunk_token_count = len(
            encoding.encode(chunk_content, disallowed_special=())
        )
        while chunk_token_count > chunk_size and end_token > start_token + 1:
            candidate_end = end_token - 1
            while (
                candidate_end > start_token
                and token_byte_offsets[candidate_end] not in character_boundaries
            ):
                candidate_end -= 1
            if candidate_end == start_token:
                break
            end_token = candidate_end
            chunk_content = content_bytes[
                token_byte_offsets[start_token] : token_byte_offsets[end_token]
            ].decode("utf-8").strip()
            chunk_token_count = len(
                encoding.encode(chunk_content, disallowed_special=())
            )

        # The smallest complete UTF-8 span can exceed a tiny token budget.
        if chunk_token_count > chunk_size:
            raise ValueError(
                f"Cannot fit valid UTF-8 content within chunk_size={chunk_size} "
                f"at token {start_token} in document {document.document_id}"
            )

        if chunk_content:
            chunk_index = len(chunks)
            chunks.append(
                Chunk(
                    chunk_id=_chunk_id(document, chunk_index, config),
                    document_id=document.document_id,
                    chunk_index=chunk_index,
                    content=chunk_content,
                    token_count=chunk_token_count,
                    start_token=start_token,
                    end_token=end_token,
                )
            )
        if end_token == len(tokens):
            break
        start_token = max(start_token + 1, end_token - overlap)
        while (
            start_token < len(tokens)
            and token_byte_offsets[start_token] not in character_boundaries
        ):
            start_token += 1

    return chunks


def generate_run_id(
    documents: list[Document],
    config: ChunkingConfig,
) -> str:
    """Generate a unique identifier for this chunking run."""
    document_ids = [document.document_id for document in documents]
    if len(document_ids) != len(set(document_ids)):
        raise ValueError("documents must have unique document_id values")

    identity = [
        str(len(documents)),
        str(config.chunk_size),
        str(config.overlap),
        config.tokenizer,
        config.chunker_version,
    ]
    sorted_documents = sorted(
        documents,
        key=lambda document: document.document_id,
    )
    for document in sorted_documents:
        identity.extend((document.document_id, document.content_hash))
    return sha256("\0".join(identity).encode("utf-8")).hexdigest()