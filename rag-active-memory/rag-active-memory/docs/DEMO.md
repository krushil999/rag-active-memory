# Demo script for the sample knowledge base

The sample files in `backend/sample_data/` describe two **fictional** projects from an imaginary company, Skylark Labs:

- `nimbus_architecture.pdf` – 4 pages about the Nimbus weather-data platform
- `nimbus_lite_handbook.md` – Nimbus Lite, a separate school weather-station kit
- `skylark_faq.txt` – FAQ (error codes, licence, style guide)
- `skylark_onboarding.docx` – onboarding and code-review rules

Upload all four on the Documents page, then try these in Chat. Open **How I found this answer** after each one.

| # | Shows | Ask | What to look for |
|---|---|---|---|
| 1 | Direct answer | *How many requests per hour can anonymous clients make to the forecast API?* | Answer "60" citing `[nimbus_architecture.pdf, page 3]`, high confidence. |
| 2 | Page-specific evidence | *What happens to readings older than 72 hours?* | Error NIM-409, citing **page 2** of the PDF (and possibly the FAQ). |
| 3 | Rewriting a follow-up | After #1: *And with a token?* | The panel shows the rewritten query about API-token rate limits; answer 1,000/hour. |
| 4 | Ambiguity / clarification | *When is the next release planned?* | Two projects match. The assistant either asks which project you mean or answers for both, clearly separated and cited. |
| 5 | Insufficient evidence | *What is the maximum wind speed the Cleaner service accepts?* | The documents only give temperature limits, so it says so and asks for more detail instead of inventing a number. |
| 6 | Retry | *Who signs off before code goes live?* | Wording differs from the documents ("approves production deployments"); if the first search is weak, the attempts list shows a retry with a rephrased query. |
| 7 | Memory + response format | *I prefer answers as short bullet points.* then start a **New conversation** and ask *Summarize the second document* | Memory page shows the saved preference; the new chat shows **Memory used** and answers in bullets. "the second document" is resolved from upload order. |
| 8 | Memory resolves a reference | Add the memory *"The user is working on Project Nimbus Lite"* (category Project information), then ask *When is my project's next release?* | Memory is used to resolve "my project" to Nimbus Lite (September 2026). |
| 9 | Conversation recall | *What did I ask you today?* | Answers from your own saved messages rather than documents. |

Whether retries or clarifications happen depends on the embedding model and thresholds, so results can vary. The panel always shows what actually happened.
