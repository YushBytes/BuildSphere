# Accessibility verification

The existing skip link passes the desktop browser test. Project routes expose headings, visible form labels and button names. The code workspace uses file buttons, symbol links and a focusable source block. X-Ray retains the accessible graph and paginated node table alongside WebGL.

Learning suggestions were refined to avoid overlapping text at mobile width. A review toggle exposes its state through its action label. Explanation level and repository version have visible labels.

Automated scans now run WCAG 2 A/AA, 2.1 AA and 2.2 AA tags on home, learning, source inspection and the X-Ray node view. The initial X-Ray scan caught undersized filter checkboxes. The targets were corrected and the unchanged scan passed on desktop and mobile. Secondary-text tokens and shared mobile control minimum sizes were improved.

Outstanding work includes manual screen-reader testing and direct keyboard camera manipulation. Native orbit gestures have button/table alternatives, and light-theme/navigation/modal scans are covered. The source editor supports read-only keyboard selection and Find, verified in both browser profiles. These checks cover named screens and do not constitute a complete accessibility audit.

Latest browser verification passed 23 checks across desktop and mobile, with one intentional mobile keyboard skip. Light-theme Professional navigation also passed the unchanged axe scan. Closed mobile navigation is hidden from keyboard focus and accessibility APIs, and its trigger exposes expanded state.

Current acceptance includes 48 full browser checks including final tour integration, with two intentional mobile skips. New tour dialogs use native focus trapping/Escape behavior, bounded comparison lists are keyboard-focusable, and timeline records use semantic ordered lists and time elements. These do not replace a manual assistive-technology audit.
