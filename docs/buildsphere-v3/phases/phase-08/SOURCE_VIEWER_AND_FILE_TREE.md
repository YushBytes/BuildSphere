# Source viewer and file tree

Immediate children are grouped in SQL and fetched lazily, 60 entries per UI page (API maximum 100). Reveal-active ranking exposes a selected child outside the first page. Folders are actual inventory prefixes, not inferred module boundaries. File badges use recorded language/category/content status; unavailable metadata is not invented. Tree depth is bounded at 64 with search as an alternative.

The reader requests 160 lines at a time (API maximum 200). Existing source preview protection caps content at 256 KiB. Long displayed lines clip at 4096 characters and identify clipping; copying incomplete ranges is disabled. Empty files have an explicit state. File tabs are bounded at eight, recent locations and personal reading sequences at twelve. Preferences retain identity/location, not source bytes.

Python, JS/TS/JSX/TSX, SQL, JSON and Markdown use installed syntax extensions. Other languages remain readable plain text with an honest syntax label. Highlighting support does not imply parser or reference support. Font size, wrapping, native selection, literal-only in-file Find, line/range controls and Focus reading preserve clear source controls.
