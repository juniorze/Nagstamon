# The new look of DashManage

Source of the pages below `/next/` of DashManage, which *Open DashManage* opens. The former look is still in
`Nagstamon/resources/web/`.

**Using Nagstamon does not need Node.js.** The built files are in the repository, in `Nagstamon/resources/web/next/`.
Node.js 24 or later is only needed to change them:

```
cd web
npm ci --ignore-scripts
npm run check
npm run build
```

Commit the built files together with the source, CI fails if they do not match.

To see it: *Open DashManage* in Nagstamon.

| File | What it does |
|---|---|
| `src/model.ts` | everything made of the alerts: search, order, groups, news; no React, tested |
| `src/commands.ts` | what may be sent, one after the other and never twice; tested |
| `src/feed.ts` | the connection: gets changes by a stream while the page is visible, asks every 5 seconds when there is none |
| `src/stream.ts` | reads the events of `web_events.py` and puts a change into the list; tested |
| `src/view.ts` | what Nagstamon keeps for the next time; the allowed values are in `web_view.py` |
| `src/route.ts` | every page with its place in the menu |
| `src/drawing.ts`, `src/tree.ts` | where things are in a drawing, and which rows of a tree are shown; tested |
| `src/fields.ts` | what becomes of a field of a form or of the settings; tested |
| `src/api.ts` | questions to Nagstamon, confirmations, files; tested |
| `src/tools.ts`, `src/components/frame.tsx` | forms, details and questions every page can open |
| `src/pages/` | all pages but alerts and shift panel, which are in `app.tsx` |
| `src/app.tsx` | the frame, the list of alerts and its state |
| `src/components/` | table, details, dialogs, search |

## Rules
- The content security policy in `Nagstamon/web_panel.py` stays as it is. It refuses `<style>` elements, `style` attributes in
  HTML, `data:` images, own fonts and everything from the internet. Styles set by scripts (`style={{...}}` in React) are fine.
- Colors only in `src/tokens.css`. Severities have their own colors and shapes, which are never used for anything else.
- `glass` is only for the frame of the page. Tables, logs and forms are `solid`.
- Nothing may appear above the table by a click there: the lines would move away from the mouse.
- Texts of monitors are shown as text, never as HTML.
- Only licenses which fit to the GPL version 2, see `LICENSES` in `tests/test_web_next.py`. Apache-2.0 does not.
- A new file in the build needs an entry in `FILES` of `Nagstamon/web_panel.py`, there is no access to the whole folder.

## Packages tested with the policy (2026-12-22)

| Package | Result |
|---|---|
| React, Radix (dialog, menu, hint, tabs, switch, checkbox, popover), lucide-react, TanStack Virtual, TanStack Table, cmdk, React Flow, react-grid-layout | work |
| Radix dialog and modal menu | need `src/style-singleton.ts`, otherwise the page behind them can be scrolled |
| Radix Select and ScrollArea | write a `<style>` element, use the controls of the browser |
| ECharts | draws, but its default tooltip uses `style` attributes; license Apache-2.0; not needed, the chart and the drawings are own code |
| Motion | no violation, but the test did not show the animation working; CSS transitions are enough so far |
| class-variance-authority | license Apache-2.0, not used |
