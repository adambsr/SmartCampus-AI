## SA-45 chunking strategy

Use **heading-aware chunks**. Each chunk should make sense on its own and serve as both the search result and the passage the LLM can cite.

### Splitting rules

- **Follow document structure.** Split on reliable headings, then group consecutive paragraphs or list items within each section. For PDFs without reliable headings, use paragraph boundaries where detectable and keep the page references.
- **Cap each embedded passage at 400 tokens**, measured with the embedding model’s tokenizer and including the heading prefix. Split oversized prose at sentence boundaries, with a token split as the fallback. Use up to **60 tokens of overlap** within a long section. Start fresh at each new heading.
- **Keep readable table rows with their labels.** Group consecutive rows from the same table when they fit. Repeat the column labels in each chunk so a value such as `7 500 TND` retains its program and fee context. If a row exceeds the budget, split its cell content and repeat the row identifier and relevant column label.
- **Carry source metadata.** Each chunk gets a zero-based index within the document version, the document ID and version, the heading path when available, the PDF page range when available, and the token count.

### Verification

Test nested headings, a long section, a PDF without reliable headings, and a tuition table with similar program names. Verify that chunks stay within budget, overlap stays within sections, and each fee remains associated with the correct program and column labels. Start with **400/60** and revisit those values using the French retrieval questions in SA-57/58.
