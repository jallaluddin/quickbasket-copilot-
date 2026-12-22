# Plan: Help center knowledge base

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build Feature 4 in four test-first layers:

1. **Settings and fakes (K3, K4):** add `get_embeddings()`, `get_vector_client()` and the `rag` check to `copilot/config.py`, and add `fake_embeddings()` / `memory_qdrant()` to `tests/fakes.py`.
2. **Pages and chunks (K1, K2):** build `copilot/knowledge.py` with `load_help_pages` and `split_pages`.
3. **Index and search (K3-K8):** add `build_index` and `HelpSearch`, using the embeddings and Qdrant client passed in.
4. **Rebuild command (K5):** add `rebuild-index` to `copilot/cli.py` and verify it twice.

Use only current LangChain v1 APIs: `Document`, `Embeddings`, `RecursiveCharacterTextSplitter`, and `QdrantVectorStore` from `langchain_qdrant`. Do not use the deprecated `Qdrant` class or the legacy `QdrantClient.search`; `QdrantVectorStore.similarity_search_with_score` uses `QdrantClient.query_points`.

All automated tests use `fake_embeddings()` and an in-memory or temporary local Qdrant; none calls Gemini or Qdrant Cloud. Real Gemini and Qdrant are used only for manual checks.

| Rule | Handled in | Decision |
|---|---|---|
| K1 | `load_help_pages` | Sorted `data/help/*.md`, one Document per file, metadata `file` and `title`. |
| K2 | `split_pages` | Group by `## `, then `RecursiveCharacterTextSplitter` with `chunk_size=max_chars` and overlap `min(100, max_chars // 4)`. |
| K3 | `get_embeddings`, `build_index`, `HelpSearch` | One embeddings object is passed to both indexing and search; `knowledge.py` never creates a model. |
| K4 | `get_vector_client`, `build_index`, `HelpSearch` | Cloud URL/key or local path; the caller passes the collection name. |
| K5 | `build_index`, `rebuild-index` | Delete, create, add every chunk, return and print the counts; running twice is idempotent. |
| K6 | `HelpSearch.search` | Query with `k=3`, sort by score, map `text`, `source`, `file`, `score`. |
| K7 | `HelpSearch.search` | Compare the best score to `min_score`; a score equal to the cutoff is found. |
| K8 | `HelpSearch.search` | Catch indexing, vector-store and embedding errors; return a clear error and never raise. |

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| copilot/knowledge.py | new | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch`, and the private error-text helper |
| copilot/config.py | changed | Adds `get_embeddings()`, `get_vector_client()` and the `rag` command in `main()`; `get_model()` and `store_today()` stay unchanged |
| copilot/cli.py | changed | Adds the `rebuild-index` subcommand and its handler |
| tests/fakes.py | changed | Adds `fake_embeddings()` and `memory_qdrant()` |
| tests/test_setup.py | changed | Adds the P3/P4 setup tests |
| tests/test_knowledge.py | new | K1-K8 tests, setup-driven edges, the CLI rebuild test and the local-folder test |
| specs/04-knowledge-base/plan.md | changed | This plan |
| specs/04-knowledge-base/spec.md | unchanged | Approved input; no rule is changed here |
| .env.example | unchanged | Already has all Phase 2 settings (P2) |
| pyproject.toml, uv.lock | unchanged | Already list the Phase 2 packages (P1); `uv sync` installs them |
| .gitignore | unchanged | Already ignores `db/` and `qdrant_data/` (P5) |
| data/help/ | unchanged | Read-only input |
| copilot/store.py, copilot/safety.py, copilot/logs.py, copilot/agent.py | unchanged | Phase 1-3 behaviour and existing tests are preserved |

## 3. Data

Document from `load_help_pages`:

```
Document(
  page_content="# Refund policy\n\n## Who can get a refund\nOnly delivered orders...",
  metadata={"file": "07-refund-policy.md", "title": "Refund policy"},
)
```

Chunk from `split_pages`:

```
Document(
  page_content="Only delivered orders can get a refund, one item line at a time. ...",
  metadata={"file": "07-refund-policy.md", "title": "Refund policy",
            "heading": "Who can get a refund",
            "source": "Refund policy › Who can get a refund"},
)
```

Qdrant collection:

```
name: quickbasket_help (or the QDRANT_COLLECTION setting)
vector: the embedding size (768 for the configured Gemini model, 64 for the fake)
distance: cosine
payload per point: {"page_content": "...",
                    "metadata": {"file", "title", "heading", "source"}}
```

Search result:

```
{"found": True,
 "results": [{"text": "...", "source": "Refund policy › Who can get a refund",
              "file": "07-refund-policy.md", "score": 0.87}],
 "error": None}
```

Rebuild output:

```
Pages: 20
Chunks: 53
```

The counts are data-driven: `chunks` is always `len(split_pages(load_help_pages()))`. The current dataset gives 53 because every one of its 53 sections is shorter than 800 characters; the number 53 is a baseline, not a business rule.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `get_embeddings()` | none (environment) | `GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL, output_dimensionality=int(EMBEDDING_DIM), google_api_key=GOOGLE_API_KEY)`; no `task_type` | K3 |
| `get_vector_client()` | none (environment) | `QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY)` when `QDRANT_URL` is set, else `QdrantClient(path=QDRANT_PATH)` | K4 |
| `main(argv=None)` in `copilot/config.py` | command words | `0`; `rag` prints the embedding length and `Qdrant OK`; no argument keeps the Phase 1 model check | K3, K4 |
| `fake_embeddings()` | none | `DeterministicFakeEmbedding(size=64)` | test support |
| `memory_qdrant()` | none | `QdrantClient(":memory:")` | test support |
| `load_help_pages(folder="data/help")` | folder | `list[Document]`, one per `.md`, sorted by file name; metadata exactly `file`, `title` | K1 |
| `split_pages(pages, max_chars=800)` | Documents | `list[Document]` chunks; split at `## `, then by size with overlap; metadata exactly `file`, `title`, `heading`, `source` | K2 |
| `build_index(client, embeddings, collection="quickbasket_help", folder="data/help")` | client, embeddings, collection, folder | `{"pages": int, "chunks": int}` | K3, K4, K5 |
| `HelpSearch(client, embeddings, collection="quickbasket_help", min_score=0.6)` | client, embeddings, collection, cutoff | object with `search(query)` | K6, K7, K8 |
| `HelpSearch.search(query)` | text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}`; at most 3, best first | K6, K7, K8 |
| `copilot.cli rebuild-index` | none | prints `Pages: N` and `Chunks: N` | K5 |

Implementation notes (not new rules):

- `get_embeddings` reads `EMBEDDING_MODEL`, `EMBEDDING_DIM` (default `768`) and `GOOGLE_API_KEY`. A missing model or key raises a clear `ValueError` naming the setting and never printing a value, like `get_model()`.
- `get_vector_client` reads `QDRANT_URL`, `QDRANT_API_KEY` and `QDRANT_PATH` (default `qdrant_data`). It returns a new client every call; no global client is kept.
- `load_help_pages` uses `Path(folder).glob("*.md")` sorted by name, reads UTF-8, takes the first `# ` line as the title (file stem when absent), and keeps the page text unchanged. A missing folder raises a clear `FileNotFoundError`.
- `split_pages` removes the title line, groups the remaining lines under each `## ` heading, and strips each body. A body longer than `max_chars` goes through `RecursiveCharacterTextSplitter(chunk_size=max_chars, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", " ", ""])`, where `overlap = min(100, max_chars // 4)`. Text before the first heading uses the page title as its heading; empty bodies are skipped. Each chunk gets exactly `file`, `title`, `heading` and `source` (`f"{title} › {heading}"`).
- `build_index` loads and splits, then stops with a clear `ValueError` when there are no chunks. It learns the vector size with one `embeddings.embed_documents([chunks[0].page_content])`, deletes an existing collection, creates `VectorParams(size=dim, distance=Distance.COSINE)`, and calls `QdrantVectorStore(client=client, collection_name=collection, embedding=embeddings).add_documents(chunks)`. It returns the two counts.
- `HelpSearch` only stores its four inputs. `search` returns the not-found result for an empty question without touching Qdrant. Otherwise it builds `QdrantVectorStore(..., validate_collection_config=False)` inside the `try` (so a missing collection is a K8 error, not a constructor crash), calls `similarity_search_with_score(query, k=3)`, sorts by score descending, maps the fields and applies the cutoff to the best score. A cutoff miss keeps `error` None.
- On any exception, `search` returns `found` False, empty results, and `_error_text(exc)`. `_error_text` is `"Help search is not available: " + reason`, where `reason` is the exception text passed through the existing `copilot.logs._sanitize_text` with `copilot.logs._secret_values()` and cut to 300 characters. No traceback, API key or personal data is returned.
- The CLI handler reads the collection from `QDRANT_COLLECTION` (default `quickbasket_help`), calls `build_index(get_vector_client(), get_embeddings(), collection=...)`, prints both counts, closes the client in `finally`, and prints a sanitized failure message instead of a traceback.
- No module creates a model except `copilot/config.py`; no global client, embeddings, chunks or search state is kept.

## 5. Screens

Terminal only.

- `uv run python -m copilot.config rag`: prints `Embedding length: 768` (or `64` with fakes) and then `Qdrant OK`, or a clear error if Qdrant cannot be reached.
- `uv run python -m copilot.cli rebuild-index`: prints `Pages: 20` and `Chunks: 53`; running it twice prints the same numbers.
- No search screen in this feature: the `search_help` tool and the web chat are Features 5 and 7.

## 6. Test plan

Every acceptance criterion has at least one named test. All tests use `fake_embeddings()` and an in-memory Qdrant (`memory_qdrant()`) or a temporary local Qdrant under `tmp_path`, and never call Gemini or Qdrant Cloud.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_P3a_get_embeddings_reads_model_and_dim | K3-a (model and dimension) | tests/test_setup.py |
| test_P3b_get_vector_client_cloud_url | K4-b | tests/test_setup.py |
| test_P3c_get_vector_client_local_path | K4-c | tests/test_setup.py |
| test_P3d_config_rag_prints_embedding_length_and_qdrant_ok | K3, K4 (rag check) | tests/test_setup.py |
| test_P3e_missing_embedding_setting_is_clear | K3/K4 config edge | tests/test_setup.py |
| test_P4a_fake_embeddings_is_deterministic_64 | test support for K3 | tests/test_setup.py |
| test_P4b_memory_qdrant_is_in_memory | test support for K4 | tests/test_setup.py |
| test_K1a_loads_one_document_per_md_page | K1-a | tests/test_knowledge.py |
| test_K1b_page_metadata_file_and_title | K1-b | tests/test_knowledge.py |
| test_K1c_ignores_non_markdown_files | K1-c | tests/test_knowledge.py |
| test_edge_load_page_without_title_uses_file_stem | §7 default | tests/test_knowledge.py |
| test_edge_load_missing_folder_is_clear_error | §7 default | tests/test_knowledge.py |
| test_edge_help_page_injection_stays_plain_text | §5 edge | tests/test_knowledge.py |
| test_K2a_splits_at_h2_headings_with_source | K2-a | tests/test_knowledge.py |
| test_K2b_long_section_split_to_800_with_overlap | K2-b | tests/test_knowledge.py |
| test_K2c_chunk_metadata_has_file_title_heading_source | K2-c | tests/test_knowledge.py |
| test_K2d_exactly_800_is_one_chunk_and_801_is_two | K2-d | tests/test_knowledge.py |
| test_edge_page_without_sections_uses_title_heading | §5 edge | tests/test_knowledge.py |
| test_edge_empty_section_is_skipped | §5 edge | tests/test_knowledge.py |
| test_edge_overlap_never_crosses_heading | §5 edge | tests/test_knowledge.py |
| test_edge_small_max_chars_keeps_overlap_valid | §7 overlap default | tests/test_knowledge.py |
| test_K3a_every_chunk_is_stored_with_configured_dimension | K3-a | tests/test_knowledge.py |
| test_K3b_search_embeds_query_with_the_same_model | K3-b | tests/test_knowledge.py |
| test_K3c_exact_match_is_first_result_with_score_near_one | K3-c | tests/test_knowledge.py |
| test_K4a_build_index_uses_given_collection | K4-a | tests/test_knowledge.py |
| test_edge_local_folder_build_and_search | K4-c integration (§5 local folder) | tests/test_knowledge.py |
| test_K5a_build_index_returns_current_dataset_baseline | K5-a | tests/test_knowledge.py |
| test_K5b_rebuild_twice_same_numbers_no_duplicates | K5-b | tests/test_knowledge.py |
| test_K5c_rebuild_replaces_old_points | K5-c | tests/test_knowledge.py |
| test_K5d_cli_rebuild_index_prints_counts | K5-d | tests/test_knowledge.py |
| test_K6a_exact_chunk_query_is_first_result | K6-a | tests/test_knowledge.py |
| test_K6b_at_most_three_results_best_first | K6-b | tests/test_knowledge.py |
| test_K6c_result_keys_text_source_file_score | K6-c | tests/test_knowledge.py |
| test_K7a_below_cutoff_not_found_and_empty | K7-a | tests/test_knowledge.py |
| test_K7b_exact_match_at_default_cutoff_found | K7-b | tests/test_knowledge.py |
| test_K7c_exact_match_at_measured_cutoff_found | K7-c | tests/test_knowledge.py |
| test_K7d_not_found_is_not_an_error | K7-d | tests/test_knowledge.py |
| test_edge_empty_query_not_found | §7 default | tests/test_knowledge.py |
| test_K8a_qdrant_error_returns_clear_error_no_crash | K8-a | tests/test_knowledge.py |
| test_K8b_missing_collection_returns_clear_error | K8-b | tests/test_knowledge.py |
| test_K8c_embedding_error_returns_clear_error | K8-c | tests/test_knowledge.py |
| test_K8d_broken_index_returns_clear_error | K8-d | tests/test_knowledge.py |
| test_edge_cli_rebuild_failure_prints_clear_error | K8 index-building path | tests/test_knowledge.py |
| test_edge_error_text_redacts_secret | K8 error safety (G18) | tests/test_knowledge.py |

Test details that matter:

- `test_K5a_build_index_returns_current_dataset_baseline` asserts `pages == 20`, `chunks == len(split_pages(load_help_pages()))`, and `chunks == 53` only for the current supplied dataset.
- `test_K7c_exact_match_at_measured_cutoff_found` first searches with `min_score=-1.0`, reads the exact chunk's score `S`, then searches again with `min_score=S` and expects `found` True.
- `test_K6b_at_most_three_results_best_first` uses `min_score=-1.0`, because fake embeddings can produce negative cosine scores.
- `test_K2b_long_section_split_to_800_with_overlap` uses a synthetic 2,000-character section with no spaces, so the splitter must cut by characters.
- `test_K8a`, `test_K8b`, `test_K8c` and `test_K8d` use a failing client, an empty in-memory client, failing embeddings and an existing but unusable collection; `test_edge_error_text_redacts_secret` raises with a sentinel secret and asserts it is not in the returned error. `test_edge_cli_rebuild_failure_prints_clear_error` makes the rebuild dependencies raise and expects exit code 1, a sanitized message and no traceback.
- Phase 1-3 tests are all run unchanged by the final `uv run pytest`.

## 7. Risks

- **Qdrant local folder lock:** the on-disk client locks `QDRANT_PATH` on Windows. Tests use `:memory:` and always `close()` any path client; `qdrant_data/` is already ignored.
- **Constructor validation:** `QdrantVectorStore` validates the collection in `__init__` by default. `HelpSearch` constructs it inside the `try` with `validate_collection_config=False`, or a missing collection would escape K8.
- **Deprecated APIs:** `langchain_qdrant.vectorstores.Qdrant` is deprecated and `QdrantClient.search` is legacy. Use `QdrantVectorStore` and `similarity_search_with_score`/`query_points`.
- **Chunk boundary math:** overlap must always be smaller than `max_chars`. Test exactly 800/801 and a small `max_chars` so the splitter cannot raise.
- **Metadata drift:** the four chunk keys and the `" › "` separator are contract names. Test them exactly; do not let Qdrant's `_id`/`_collection_name` leak into the search result.
- **Score meaning:** Qdrant cosine scores are similarities (higher is better), not distances. Do not hard-code a score; K7-c measures `S` first. Fake embeddings can score negative, so "found" tests use `min_score=-1.0` or an exact chunk.
- **K5-a baseline drift:** the 20/53 numbers depend on the supplied pages and the chunking defaults. Assert them against `split_pages(load_help_pages())` and treat 53 as the current dataset's baseline.
- **Rebuild duplicates:** delete the collection before creating it; test two rebuilds and a rebuild over old points.
- **Empty input:** an empty help folder stops with a clear error instead of creating an index with no vector size.
- **Error leakage:** a Qdrant exception can contain a URL, a key-looking value or personal data. Sanitize with the existing logs helpers before returning it, and test with a sentinel.
- **Embedding consistency:** indexing and search must use the same embeddings object. Test with a recording fake; never create a model inside `knowledge.py`.
- **Phase 1 regression:** adding a CLI subcommand or changing `config.py`'s entry point could break the staff chat. Keep `get_model`, `store_today` and the no-argument model check, and run the full suite.
- **Python version conflict:** `pyproject.toml` says `requires-python = ">=3.14"`, while `AGENTS.md` and Phase 1 S1 say Python 3.12 or 3.13. This feature does not change it; ask the lead.
- **FastEmbed backup:** not installed and only allowed if the lead asks. Do not add it.
