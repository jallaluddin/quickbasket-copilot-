# Plan: Help center knowledge base

- Spec: specs/04-knowledge-base/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build Feature 4 in four test-first layers:

1. **Settings and fakes (K3, K4):** add `get_embeddings()`, `get_vector_client()` and the `rag` check to `copilot/config.py`, and add `fake_embeddings()` / `fake_pinecone_index()` to `tests/fakes.py`.
2. **Pages and chunks (K1, K2):** build `copilot/knowledge.py` with `load_help_pages` and `split_pages`.
3. **Index and search (K3-K8):** add `build_index` and `HelpSearch`, using the embeddings and the Pinecone index passed in. The index name always comes from configuration, never a default in code.
4. **Rebuild command (K5):** add `rebuild-index` to `copilot/cli.py` and verify it twice.

Use only current LangChain v1 APIs: `Document`, `Embeddings`, `RecursiveCharacterTextSplitter`, and `PineconeVectorStore` from `langchain_pinecone`. Use the current Pinecone SDK objects `Pinecone` (control client) and `Index` (data client). Do not use deprecated helpers such as `Pinecone.from_existing_index`, `from_texts` or `from_documents`, and do not use `langchain-community`; `PineconeVectorStore(index=..., embedding=...)` wraps the existing index.

The selected integration flattens metadata. `PineconeVectorStore` has a text key (default `"text"`): on upsert it writes `metadata["text"] = page_content` next to the document's own metadata keys, and on query it pops that key back into `Document.page_content`. It never stores a nested `{"metadata": {...}}` object. The plan therefore uses the integration's own layout and maps the returned document to the public result contract.

All automated tests use `fake_embeddings()` and `fake_pinecone_index()`; none calls Gemini or Pinecone. Real Gemini and Pinecone are used only for manual checks. There is no in-memory Pinecone, so the fake is a test double of the `Index` methods the integration uses.

The help center uses one namespace, `HELP_NAMESPACE = "quickbasket-help"`, for deletion, indexing and search. The namespace is a module constant, not a new environment variable.

| Rule | Handled in | Decision |
|---|---|---|
| K1 | `load_help_pages` | Sorted `data/help/*.md`, one Document per file, metadata `file` and `title`. |
| K2 | `split_pages` | Group by `## `, then `RecursiveCharacterTextSplitter` with `chunk_size=max_chars` and overlap `min(100, max_chars // 4)`. |
| K3 | `get_embeddings`, `build_index`, `HelpSearch` | One embeddings object is passed to both indexing and search; `knowledge.py` never creates a model. |
| K4 | `get_vector_client`, `build_index`, `HelpSearch` | `PINECONE_API_KEY` and `PINECONE_INDEX_NAME`; a dedicated index that already exists; the app connects, it never creates one. |
| K5 | `build_index`, `rebuild-index` | Check the help namespace first: if empty, skip deletion and zero-count polling; if populated, delete only the help namespace and wait for it to report zero. Then upsert current chunks with stable IDs, verify count and searchability, and return and print the counts. |
| K6 | `HelpSearch.search` | Query with `k=3` in `HELP_NAMESPACE`, sort by score, map `text`, `source`, `file`, `score`. |
| K7 | `HelpSearch.search` | Compare the best score to `min_score`; a score equal to the cutoff is found; an ordinary miss keeps `error` None. |
| K8 | `HelpSearch.search` | Catch indexing, vector-store and embedding errors; return an error naming the failure and never raise. An ordinary miss has no error. |

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| copilot/knowledge.py | new | `load_help_pages`, `split_pages`, `build_index`, `HelpSearch`, `HELP_NAMESPACE`, and the private error-text helper |
| copilot/config.py | changed | Adds `get_embeddings()`, `get_vector_client()` and the `rag` command in `main()`; `get_model()` and `store_today()` stay unchanged |
| copilot/cli.py | changed | Adds the `rebuild-index` subcommand and its handler |
| tests/fakes.py | changed | Adds `fake_embeddings()` and `fake_pinecone_index()` |
| tests/test_setup.py | changed | Adds the P3/P4 setup tests |
| tests/test_knowledge.py | new | K1-K8 tests, setup-driven edges and the CLI rebuild tests |
| specs/04-knowledge-base/plan.md | changed | This plan |
| specs/04-knowledge-base/spec.md | unchanged | Approved input; no rule is changed here |
| .env.example | changed | `PINECONE_API_KEY` and `PINECONE_INDEX_NAME` replace the old vector-store settings (P2) |
| pyproject.toml, uv.lock | changed | `langchain-pinecone` (with the Pinecone SDK) replaces `langchain-qdrant` (P1) |
| .gitignore | changed | Removes the obsolete vector-folder entry; still ignores `db/` (P5) |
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

Pinecone index:

```
index: PINECONE_INDEX_NAME (dedicated to help-center vectors), created manually
       in the Pinecone dashboard with the configured embedding dimension and cosine metric
namespace: HELP_NAMESPACE = "quickbasket-help", used by delete, upsert and query
vector id: sha256(f"{file}\x1f{heading}\x1f{page_content}") - stable across rebuilds
metadata per vector, flattened by PineconeVectorStore (text key "text"):
  {"text": "<chunk page_content>",
   "file": "07-refund-policy.md", "title": "Refund policy",
   "heading": "Who can get a refund",
   "source": "Refund policy › Who can get a refund"}
```

On query, the integration pops `text` and returns `Document(page_content=text, metadata={"file", "title", "heading", "source"})`. The public search result is still built by `HelpSearch`:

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
| `get_vector_client()` | none (environment) | The `Index` for `PINECONE_INDEX_NAME`, after checking that the index exists with `EMBEDDING_DIM` dimensions and the cosine metric | K4 |
| `main(argv=None)` in `copilot/config.py` | command words | `0`; `rag` prints the embedding length and `Pinecone OK`; no argument keeps the Phase 1 model check | K3, K4 |
| `fake_embeddings()` | none | `DeterministicFakeEmbedding(size=64)` | test support |
| `fake_pinecone_index()` | none | An offline `Index` double with `upsert`, `query`, `delete` and `describe_index_stats`, with namespace isolation | test support |
| `load_help_pages(folder="data/help")` | folder | `list[Document]`, one per `.md`, sorted by file name; metadata exactly `file`, `title` | K1 |
| `split_pages(pages, max_chars=800)` | Documents | `list[Document]` chunks; split at `## `, then by size with overlap; metadata exactly `file`, `title`, `heading`, `source` | K2 |
| `build_index(client, embeddings, index_name, folder="data/help")` | Index, embeddings, configured index name, folder | `{"pages": int, "chunks": int}` | K3, K4, K5 |
| `HelpSearch(client, embeddings, index_name, min_score=0.6)` | Index, embeddings, configured index name, cutoff | object with `search(query)` | K6, K7, K8 |
| `HelpSearch.search(query)` | text | `{"found": bool, "results": [{"text", "source", "file", "score"}], "error": str or None}`; at most 3, best first | K6, K7, K8 |
| `copilot.cli rebuild-index` | none | prints `Pages: N` and `Chunks: N` | K5 |

`index_name` is required: there is no default in `build_index` or `HelpSearch`. The CLI and the app pass `PINECONE_INDEX_NAME` from configuration; tests pass a test name explicitly.

Implementation notes (not new rules):

- `get_embeddings` reads `EMBEDDING_MODEL`, `EMBEDDING_DIM` (default `1024`) and `GOOGLE_API_KEY`. A missing model or key raises a clear `ValueError` naming the setting and never printing a value, like `get_model()`.
- `get_vector_client` reads `PINECONE_API_KEY`, `PINECONE_INDEX_NAME` and `EMBEDDING_DIM` (default `1024`). A missing key or name raises a clear `ValueError` naming the setting. It creates `Pinecone(api_key=...)`, calls `describe_index(PINECONE_INDEX_NAME)` and raises a clear configuration `ValueError` when the index is missing, has another dimension, or does not use cosine. It returns `Pinecone(api_key=...).Index(PINECONE_INDEX_NAME)`; no client is kept globally.
- `rag` embeds one question, prints `Embedding length: N`, then calls `get_vector_client()` and `describe_index_stats()`. It prints `Pinecone OK` only when both work; a failure prints a clear message and returns 1.
- `load_help_pages` uses `Path(folder).glob("*.md")` sorted by name, reads UTF-8, takes the first `# ` line as the title (file stem when absent), and keeps the page text unchanged. A missing folder raises a clear `FileNotFoundError`.
- `split_pages` removes the title line, groups the remaining lines under each `## ` heading, and strips each body. A body longer than `max_chars` goes through `RecursiveCharacterTextSplitter(chunk_size=max_chars, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", " ", ""])`, where `overlap = min(100, max_chars // 4)`. Text before the first heading uses the page title as its heading; empty bodies are skipped. Each chunk gets exactly `file`, `title`, `heading` and `source` (`f"{title} › {heading}"`).
- `build_index` loads and splits, and stops with a clear `ValueError` when there are no chunks. It learns the vector size with one `embeddings.embed_documents([chunks[0].page_content])` and checks it against the index's reported dimension. It then:
  1. checks the `quickbasket-help` (`HELP_NAMESPACE`) namespace's vector count in `describe_index_stats()`;
  2. if the namespace is populated, calls `client.delete(delete_all=True, namespace=HELP_NAMESPACE)` to delete vectors only from the help namespace and polls its count until it is 0 (short sleep, timeout), because Pinecone deletion is asynchronous; if the namespace is empty, skips deletion and the zero-count polling step;
  3. upserts with `PineconeVectorStore(index=client, embedding=embeddings, namespace=HELP_NAMESPACE).add_documents(chunks, ids=stable_ids)`, where each ID is a SHA-256 of file, heading and chunk text;
  4. polls the namespace count until it equals the number of chunks;
  5. verifies searchability: queries the namespace with the first newly indexed chunk text and confirms that the top match is the expected chunk (ID and text).
  Any timeout or failed step raises a clear `RuntimeError` and never reports success. A matching count alone is not accepted as proof that the new content is searchable.
- `HelpSearch` stores the four inputs. `search` returns the not-found result with `error` None for an empty question without touching Pinecone. Otherwise it builds `PineconeVectorStore(index=..., embedding=..., namespace=HELP_NAMESPACE)` and calls `similarity_search_with_score(query, k=3)`; the namespace is fixed, not caller-supplied. It sorts by score descending, maps the fields and applies the cutoff to the best score. An ordinary cutoff miss keeps `error` None (K8).
- On any exception, `search` returns `found` False, empty results, and `_error_text(exc)`. `_error_text` is `"Help search is not available: " + reason`, where `reason` is the exception text passed through the existing `copilot.logs._sanitize_text` with `copilot.logs._secret_values()` and cut to 300 characters. No traceback, API key or personal data is returned.
- The CLI handler reads `PINECONE_INDEX_NAME` (no default; a missing value is a clear error), calls `build_index(get_vector_client(), get_embeddings(), index_name=...)`, prints both counts, and prints a sanitized failure message with no traceback and exit code 1 on failure.
- No module creates a model except `copilot/config.py`; no global client, embeddings, chunks or search state is kept.

## 5. Screens

Terminal only.

- `uv run python -m copilot.config rag`: prints `Embedding length: 1024` (or `64` with fakes) and then `Pinecone OK`, or a clear error if the index cannot be reached or is misconfigured.
- `uv run python -m copilot.cli rebuild-index`: prints `Pages: 20` and `Chunks: 53`; running it twice prints the same numbers.
- No search screen in this feature: the `search_help` tool and the web chat are Features 5 and 7.

## 6. Test plan

Every acceptance criterion has at least one named test. All tests use `fake_embeddings()` and `fake_pinecone_index()` and never call Gemini or Pinecone.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_P3a_get_embeddings_reads_model_and_dim | K3-a (model and dimension) | tests/test_setup.py |
| test_P3b_get_vector_client_uses_configured_index | K4-b | tests/test_setup.py |
| test_P3c_get_vector_client_missing_or_wrong_index_is_clear | K4-c | tests/test_setup.py |
| test_P3d_config_rag_prints_embedding_length_and_pinecone_ok | K3, K4 (rag check) | tests/test_setup.py |
| test_P3e_missing_embedding_setting_is_clear | K3/K4 config edge | tests/test_setup.py |
| test_P4a_fake_embeddings_is_deterministic_64 | test support for K3 | tests/test_setup.py |
| test_P4b_fake_pinecone_index_is_offline | test support for K4 | tests/test_setup.py |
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
| test_K4a_build_index_uses_given_index | K4-a | tests/test_knowledge.py |
| test_K4b_search_uses_configured_index | K4-b | tests/test_knowledge.py |
| test_K4c_missing_index_is_handled_configuration_error | K4-c | tests/test_knowledge.py |
| test_K5a_build_index_returns_current_dataset_baseline | K5-a | tests/test_knowledge.py |
| test_K5b_rebuild_twice_same_numbers_no_duplicates | K5-b | tests/test_knowledge.py |
| test_K5c_rebuild_replaces_old_vectors | K5-c | tests/test_knowledge.py |
| test_K5d_cli_rebuild_index_prints_counts | K5-d | tests/test_knowledge.py |
| test_K5e_rebuild_leaves_other_index_unchanged | K5-e | tests/test_knowledge.py |
| test_K5f_rebuild_waits_for_deletion_before_upsert | K5 (eventual deletion) | tests/test_knowledge.py |
| test_K5g_rebuild_only_deletes_help_namespace | K5 (namespace scope) | tests/test_knowledge.py |
| test_K5h_rebuild_verifies_new_content_is_searchable | K5 (search verification) | tests/test_knowledge.py |
| test_K6a_exact_chunk_query_is_first_result | K6-a | tests/test_knowledge.py |
| test_K6b_at_most_three_results_best_first | K6-b | tests/test_knowledge.py |
| test_K6c_result_keys_text_source_file_score | K6-c | tests/test_knowledge.py |
| test_K6d_stored_metadata_is_flat_and_text_is_recovered | K6 (metadata retrieval) | tests/test_knowledge.py |
| test_K7a_below_cutoff_not_found_and_empty | K7-a | tests/test_knowledge.py |
| test_K7b_exact_match_at_default_cutoff_found | K7-b | tests/test_knowledge.py |
| test_K7c_exact_match_at_measured_cutoff_found | K7-c | tests/test_knowledge.py |
| test_K7d_not_found_is_not_an_error | K7-d | tests/test_knowledge.py |
| test_edge_empty_query_not_found | §7 default | tests/test_knowledge.py |
| test_K8a_pinecone_error_returns_clear_error_no_crash | K8-a | tests/test_knowledge.py |
| test_K8b_missing_index_returns_clear_error | K8-b | tests/test_knowledge.py |
| test_K8c_embedding_error_returns_clear_error | K8-c | tests/test_knowledge.py |
| test_K8d_broken_index_returns_clear_error | K8-d | tests/test_knowledge.py |
| test_K8e_ordinary_not_found_has_no_error | K8 distinction | tests/test_knowledge.py |
| test_edge_cli_rebuild_failure_prints_clear_error | K8 index-building path | tests/test_knowledge.py |
| test_edge_error_text_redacts_secret | K8 error safety (G18) | tests/test_knowledge.py |

Test details that matter:

- `fake_pinecone_index()` is an offline double of the `Index` surface the integration actually uses. It implements exactly:
  - `upsert(vectors=<iterable of (id, embedding, metadata)>, namespace=..., async_req=...)`, returning an object with `.get()`, because `PineconeVectorStore.add_texts` calls `.get()` on the result;
  - `query(vector=..., top_k=..., include_metadata=True, namespace=..., filter=...)`, returning a mapping with `"matches"`: a list of `{"id", "score", "metadata"}`;
  - `delete(delete_all=True, namespace=...)`;
  - `describe_index_stats()`, returning an object with `dimension` and per-namespace vector counts (the exact attribute names of the pinned SDK must be confirmed; see section 7).
  It stores vectors by `(namespace, id)`, scores with cosine inside one namespace only, rejects queries and deletes for other namespaces, and records calls. It can be told to raise, and it can delay counts or hide a vector from search so the rebuild checks can be tested. It never imports or constructs a real `Pinecone` or `Index`.
- `test_P3b_get_vector_client_uses_configured_index` monkeypatches `copilot.config.Pinecone` with a recording class and asserts the API key and index name come from the environment, never hard-coded values.
- `test_P3c_get_vector_client_missing_or_wrong_index_is_clear` makes `describe_index` report a missing index, a wrong dimension and a wrong metric, and expects a clear `ValueError` naming `PINECONE_INDEX_NAME`.
- `test_P4b_fake_pinecone_index_is_offline` asserts the fake stores and finds vectors locally, isolates namespaces, and makes no network call.
- `test_K5a_build_index_returns_current_dataset_baseline` asserts `pages == 20`, `chunks == len(split_pages(load_help_pages()))`, and `chunks == 53` only for the current supplied dataset.
- `test_K5c_rebuild_replaces_old_vectors` seeds the help namespace with an old vector, rebuilds, and asserts that a search returns only current content.
- `test_K5e_rebuild_leaves_other_index_unchanged` rebuilds one fake index and asserts a second fake index still has its vectors.
- `test_K5f_rebuild_waits_for_deletion_before_upsert` makes the help namespace count stay old for two polls, then reach 0, and asserts that no upsert happened before that.
- `test_K5g_rebuild_only_deletes_help_namespace` puts a vector in another namespace of the same fake index, rebuilds, and asserts that vector is untouched.
- `test_K5h_rebuild_verifies_new_content_is_searchable` makes the count reach the expected value while a query still misses the new chunk, and asserts that `build_index` raises a clear error instead of reporting success.
- `test_K6d_stored_metadata_is_flat_and_text_is_recovered` inspects the fake's stored metadata: `text`, `file`, `title`, `heading` and `source` are top-level keys (no nested `metadata`), and a search returns the original text plus the four metadata fields.
- `test_K2b_long_section_split_to_800_with_overlap` uses a synthetic 2,000-character section with no spaces, so the splitter must cut by characters.
- `test_K7c_exact_match_at_measured_cutoff_found` first searches with `min_score=-1.0`, reads the exact chunk's score `S`, then searches again with `min_score=S` and expects `found` True.
- `test_K6b_at_most_three_results_best_first` uses `min_score=-1.0`, because fake embeddings can produce negative cosine scores.
- `test_K8e_ordinary_not_found_has_no_error` asserts a cutoff miss has `error` None, while `test_K8a` to `test_K8d` assert a real failure has an `error` and no exception.
- `test_edge_error_text_redacts_secret` raises with a sentinel secret and asserts it is not in the returned error. `test_edge_cli_rebuild_failure_prints_clear_error` makes the rebuild dependencies raise and expects exit code 1, a sanitized message and no traceback.
- Phase 1-3 tests are all run unchanged by the final `uv run pytest`.

## 7. Risks

- **Pinecone eventual consistency:** deletes and upserts are not instantly visible. The rebuild polls the help namespace to zero before upserting, uses stable vector IDs, checks the final count, and then checks a real search. Any timeout is a clear error, never a false success.
- **Metadata layout:** `PineconeVectorStore` stores the page text under its text key (`text` by default) and flattens the document metadata next to it. Do not nest `{"metadata": {...}}`; do not assume the text key is `page_content`. If the pinned integration changes the text key or layout, adapt in one place and keep the public result contract.
- **Metadata mutation:** `add_texts` writes the text key into the metadata dict it receives. Pass copies, or never assert on chunk metadata after indexing.
- **No in-memory Pinecone:** tests cannot open a real client. The fake `Index` double must match exactly the calls the pinned integration makes; the current integration calls `upsert(..., async_req=...)` and `.get()`, `query(...)`, and `delete(...)`. If the pinned version differs, update the fake from its source, not from memory.
- **Manual index prerequisite:** the index must exist with the right dimension and cosine metric. A missing or wrong index becomes a clear configuration error; real-index setup cannot be tested offline.
- **Python compatibility:** the project lead confirmed that QuickBasket supports Python 3.12 and later, and `pyproject.toml` now requires `>=3.12`. Choose `langchain-pinecone` and `pinecone` versions whose declared `requires-python` includes the project's interpreter; do not assume a version is compatible without checking its declared Python requirement. The Pinecone dependencies stay unpinned until they are verified against the project environment.
- **Exact SDK interface:** `describe_index_stats()` attribute names (`dimension`, `total_vector_count`, per-namespace counts) must be confirmed against the pinned Pinecone SDK version. If they differ, adapt the accessor rather than guessing.
- **Namespace scope:** all help-center vectors use `HELP_NAMESPACE`. The index is dedicated, and deletion is limited to this namespace, so another application's namespace or index is never touched.
- **Metadata drift:** the four chunk keys and the `" › "` separator are contract names. The integration's text key must be popped before building the result; do not let it or the vector ID leak into the public result.
- **Score meaning:** Pinecone cosine scores are similarities (higher is better). Do not hard-code a score; K7-c measures `S` first. Fake embeddings can score negative, so "found" tests use `min_score=-1.0` or an exact chunk.
- **Error leakage:** a Pinecone exception can contain a host, a key-looking value or personal data. Sanitize with the existing logs helpers before returning it, and test with a sentinel.
- **Embedding consistency:** indexing and search must use the same embeddings object. Test with a recording fake; never create a model inside `knowledge.py`.
- **Phase 1 regression:** adding a CLI subcommand or changing `config.py`'s entry point could break the staff chat. Keep `get_model`, `store_today` and the no-argument model check, and run the full suite.
- **FastEmbed backup:** not installed and only allowed if the lead asks. Do not add it.
