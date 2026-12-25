# 2026-12-25 — the page alone makes nothing public

The check of the work before this found it: in every release since 2.41.9 a dataset recorded as private could go public without a word.

- **How:** the upload dialog asks the robot who would see the dataset. When that question itself failed (the robot's service busy or gone, a time limit), the dialog showed no line about it, offered „Hochladen“ all the same and sent „public“, and the robot made what it was told.
- **Now** the one upload every path goes through takes „private“ when the record or the page says so, and asks once more when the record does not know but names its origins. No answer about an origin is no „public“ either: before, the first one that stayed silent ended the question with „public“, also when the next one was private. Nothing is created then.
- **The dialog** offers no upload after a failed question, only „Erneut versuchen“. When Hugging Face could not be asked it says so; the upload then asks itself.
- **Looked at,** where a page's word alone decides about public: the upload of Daten, an older page's, the end of a recording and „Beide behalten“ all end in that one upload. The Aufnahme form decides for a new dataset, as it should.
