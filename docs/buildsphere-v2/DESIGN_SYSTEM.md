# Design system

The shared system lives in `web/src/app/globals.css` and `web/src/components/ui/`. The sans stack starts with Inter and falls back to installed system fonts. No remote font dependency is introduced. Monospace content uses the existing installed editor-font stack.

Semantic tokens define background, surface, border, foreground, muted text, accent, success, warning and danger. Dark secondary text now uses #8493a5 and light secondary text #596879. Status conveys text as well as colour.

Buttons, inputs and selects use a 44px minimum height on narrow screens. Checkbox inputs use a 24px target inside larger mobile labels. Navigation follows the shared responsive sidebar. Suggested questions wrap into multiple lines with automatic height.

The 3D scene uses a dark canvas for consistent data contrast in both application themes. Gold identifies selection. Change comparison uses green for added files, red for removed files and blue for modified files. Every view includes a legend describing the encoding and its limitations.
