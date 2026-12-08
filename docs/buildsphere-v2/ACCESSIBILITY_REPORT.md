# Accessibility verification

The existing skip link passes the desktop browser test. Project routes expose headings, visible form labels and button names. The code workspace uses file buttons, symbol links and a focusable source block. X-Ray retains the accessible graph and paginated node table alongside WebGL.

Learning suggestions were refined to avoid overlapping text at mobile width. A review toggle exposes its state through its action label. Explanation level and repository version have visible labels.

Automated scans now run WCAG 2 A/AA, 2.1 AA and 2.2 AA tags on home, learning, source inspection and the X-Ray node view. The initial X-Ray scan caught undersized filter checkboxes. The targets were corrected and the unchanged scan passed on desktop and mobile. Secondary-text tokens and shared mobile control minimum sizes were improved.

Outstanding work includes screen-reader testing, contextual-panel focus management, light-theme scans and keyboard camera controls. The source editor supports read-only keyboard selection and Find, verified in both browser profiles. These checks cover named screens and do not constitute a complete accessibility audit.

Latest browser verification passed 23 checks across desktop and mobile, with one intentional mobile keyboard skip. Light-theme Professional navigation also passed the unchanged axe scan. Closed mobile navigation is hidden from keyboard focus and accessibility APIs, and its trigger exposes expanded state.
