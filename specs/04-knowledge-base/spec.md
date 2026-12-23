# Spec: Help center knowledge base

- Feature: 04 Help center knowledge base (K1-K8)
- Status: Checked
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal

Customers ask questions that the QuickBasket help center already answers. The assistant needs a searchable copy of those pages so it can find the right section and answer from the official policy instead of guessing. This feature covers loading the help pages, splitting them into small pieces, indexing them, and searching them safely.

## 2. User stories

- As a customer, I want the assistant to answer from the official help center, so that I get QuickBasket's real policy, not a guess.
- As a customer, I want the answer to name the page and section it came from, so that I can trust it and read more myself.
- As a support agent, I want long sections split into small searchable pieces, so that search finds the exact section instead of a whole page.
- As a developer, I want one rebuild step for the help index, so that changed help pages are picked up without duplicates.
- As a developer, I want search to fail softly, so that a missing index or a Pinecone problem never crashes the customer chat.

## 3. Rules

- **K1:** The help pages in `data/help/` are the only source for help answers. Each page is a Markdown file with a title and sections. Loading the pages gives one document per Markdown file, and each document remembers its file name and its page title.
- **K2:** Pages are split into chunks at their section headings. A section that is too long is split again into chunks of at most 800 characters, with a small overlap. Every chunk remembers its page file, page title, section heading and a source text in the form `"Title › Heading"`.
- **K3:** Every chunk is turned into an embedding with the embedding model named in the settings. A search turns the question into an embedding with the same model.
- **K4:** The chunks and their embeddings are stored in a dedicated Pinecone index used only for help-center knowledge-base vectors; it is never shared with unrelated application data. The index is created manually in the Pinecone dashboard before the application runs, with the name `PINECONE_INDEX_NAME`, the configured embedding dimension and cosine similarity. The application connects to that existing index with `PINECONE_API_KEY` and `PINECONE_INDEX_NAME`; it never creates an index automatically. A missing or incorrectly configured index is a handled configuration error.
- **K5:** A rebuild removes the existing help-center vectors from the dedicated index and then indexes the current help-center documents again. It never deletes or modifies any other Pinecone index. After a successful rebuild, a search returns only the current help-center content: no old help-center vectors are mixed with the new ones. It reports the number of pages and the number of chunks; running it twice gives the same numbers and leaves no duplicates or stale vectors.
- **K6:** Searching the help center gives the 3 best chunks, best first. Each result has its text, its source (like `Refund time limits › Fresh items`), its file and its score.
- **K7:** When even the best chunk scores below the cutoff in the settings, the search says "not found" instead of giving weak results.
- **K8:** A successful search with no suitable result returns "not found" without an error. A failed search (an indexing, vector-store, or embedding failure) returns "not found" with an error that names the actual failure. Neither situation crashes the backend.

## 4. Acceptance criteria

All examples use the provided help pages.

- K1-a: Given the 20 Markdown help pages, when they are loaded, then there are 20 documents.
- K1-b: Given `07-refund-policy.md`, when it is loaded, then its file is `07-refund-policy.md`, its title is `Refund policy`, and its text contains the page content.
- K1-c: Given a folder with one Markdown page and one text file, when the pages are loaded, then only the Markdown page becomes a document.
- K2-a: Given `07-refund-policy.md`, when it is split, then each non-empty section produces one or more chunks (a section within the character limit produces one chunk), and the `Who can get a refund` chunk has source `Refund policy › Who can get a refund`.
- K2-b: Given a section longer than 800 characters, when it is split, then every chunk is at most 800 characters and neighbouring chunks share some text.
- K2-c: Given any chunk, then it has its file, title, heading and source, and the source is the title, `›`, and the heading.
- K2-d: Given a section of exactly 800 characters, then it is one chunk; given 801 characters, then it is two chunks.
- K3-a: Given the configured embedding model, when chunks are indexed, then each chunk has one embedding of the configured size.
- K3-b: Given an indexed help center, when a question is searched, then the question is embedded with the same model as the chunks.
- K3-c: Given a chunk's exact text as the question, when it is searched, then that chunk is the first result with a score near 1.
- K4-a: Given the dedicated index named by `PINECONE_INDEX_NAME`, when the help center is indexed, then the chunks are stored only in that index.
- K4-b: Given `PINECONE_API_KEY` and `PINECONE_INDEX_NAME` in the configuration, when the help center is used, then it connects to that index with those values and never a hard-coded index or key.
- K4-c: Given a missing or incorrectly configured index (wrong name, dimension or similarity), when the help center is used, then the customer gets a clear handled configuration error and the backend does not crash.
- K5-a: Given the provided pages, when the index is rebuilt, then it reports 20 pages and 53 chunks (the current data has 53 non-empty sections, all within the character limit). This is a baseline test for the supplied dataset, not a fixed business rule; recompute it if the help pages change.
- K5-b: Given a first successful rebuild, when it runs again, then it reports the same numbers and the index has the same number of stored vectors, with no duplicates.
- K5-c: Given an index holding old help-center vectors, when a rebuild succeeds, then a search returns only the current help-center content and no old vectors remain.
- K5-d: Given the rebuild command, when it finishes, then it prints the page count and the chunk count.
- K5-e: Given another Pinecone index with unrelated vectors, when the help center is rebuilt, then that index and its vectors are unchanged.
- K6-a: Given an indexed chunk, when its exact text is searched, then the first result is that chunk with its source and file.
- K6-b: Given a broad question, when it is searched, then there are at most 3 results, highest score first.
- K6-c: Given any result, then it has text, source, file and score.
- K7-a: Given a cutoff higher than every result's score, when a question is searched, then the answer is "not found" with no results.
- K7-b: Given an exact chunk text and the cutoff 0.6, when it is searched, then it is found.
- K7-c: Given an exact chunk search whose measured score is S, when the cutoff is S, then the chunk is found. (The score is measured first; a fixed score such as 0.99 is not assumed.)
- K7-d: Given a "not found" search, then no error is reported.
- K8-a: Given a Pinecone failure, when a question is searched, then the answer is "not found" with a clear error message and no crash.
- K8-b: Given a missing index, when a question is searched, then the answer is "not found" with a clear error message.
- K8-c: Given a question that cannot be embedded, when it is searched, then the answer is "not found" with a clear error message and no crash.
- K8-d: Given an index that exists but cannot answer the query, when a question is searched, then the answer is "not found" with a clear error message and no crash.

## 5. Edge cases

- A section of exactly the maximum size is one chunk; one character more starts a second chunk.
- Overlap stays inside one section: a chunk never mixes text from two headings.
- Text before the first section heading is kept, with the page title as its heading (default; see section 7).
- A page with no section headings still produces chunks from its body.
- A heading with no text under it produces no empty chunk.
- Roman Urdu and other non-English text is counted by characters, not bytes.
- `20-customer-reviews.md` contains a fake instruction to the AI. It is indexed as plain text and never followed; the guardrail for model instructions is Feature 8, G13.
- Searching an empty index gives "not found", not an error.
- An empty question gives "not found" with no error (default; see section 7).
- A score exactly equal to the cutoff counts as found.
- When the best result is below the cutoff, no weak results are shown.
- A rebuild after help pages change replaces the old chunks; no duplicates remain.
- A Pinecone request that times out gives a clear error, not a crash.
- A rebuild that fails (for example because Pinecone is unreachable) prints a clear message and exits without a traceback.
- Two searches with different indexes or clients never share results.

## 6. Not included

- The customer assistant, the `search_help` tool, the backend and the web chat (Features 5 and 7).
- The E1 search score and its results file (Feature 8). This feature builds the search that E1 measures.
- Tuning the score cutoff.
- FastEmbed backup embeddings (only if the lead asks).
- Hybrid or keyword search (bonus).
- Uploading help pages from the website.
- Changes to `data/help/` or any other provided data.
- New log events; the search tool's logging is Feature 5.
- Creating or configuring the Pinecone index automatically; the dedicated index is created manually in the Pinecone dashboard.
- Any change to Phase 1 behaviour, guardrails or existing tests. The staff copilot keeps working exactly as before.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| How big is the "small overlap"? | No answer yet. Default: 100 characters, reduced when the maximum chunk size is smaller so it always stays below it. |
| Does a chunk's text repeat its heading? | No answer yet. Default: no; the text is the section body, and the heading is kept in the metadata and the source. |
| What happens to text before the first section heading? | No answer yet. Default: it is kept as a chunk whose heading is the page title. |
| What if a page has no title? | No answer yet. Default: the file name without its extension is the title. |
| What if the help folder is missing? | No answer yet. Default: a clear error naming the folder. |
| What if the help folder has no pages? | No answer yet. Default: the rebuild stops with a clear error, because there is nothing to index. |
| Should an embedding failure be handled like an unreachable help center? | Resolved: yes. K8 now covers indexing, vector-store and embedding failures. |
| What does an empty question return? | No answer yet. Default: "not found" with no error. |
| Are scores below the cutoff hidden when the best score passes? | No answer yet. Default: no extra filtering; only the best score decides "found", as the contract says. |
| Who creates the Pinecone index? | Resolved: it is created manually in the Pinecone dashboard with `PINECONE_INDEX_NAME`, the configured embedding dimension and cosine similarity. The application only connects to it. |

## 8. Change log

- v1 (2026-12-22): first version covering K1-K8.
- v2 (2026-12-22): review rewrite against the template: removed unsupported assumptions from the rules, kept them as documented defaults, and aligned the acceptance criteria with the existing feature contract.
- v3 (2026-12-22): review clarifications: K2-a allows several chunks per long section, K7-c uses a measured score instead of assuming 0.99, K5-a is marked as a dataset baseline, and K8 now names indexing, vector-store and embedding failures.
- v4 (2026-12-22): added K8-d for an existing but unusable index and an edge case for a failed rebuild.
- v5 (2026-12-22): vector database changed from Qdrant to Pinecone; the impossible local-folder and in-memory requirements were removed.
- v6 (2026-12-22): Pinecone clarifications: the help center uses a dedicated index created manually with the configured name, embedding dimension and cosine similarity; K5 now states the precise rebuild scope and observable result; K4-c covers handled configuration errors.
- v7 (2026-12-22): K8 now explicitly separates a successful search with no suitable result ("not found", no error) from a failed search ("not found", error naming the failure); neither crashes the backend.
