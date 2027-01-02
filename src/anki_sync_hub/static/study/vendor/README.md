# Code from other projects

The study app uses these files as they are. There is no build step.

| File | Package | From |
| --- | --- | --- |
| `preact.js` | preact 11.3.0, MIT | `dist/preact.mjs` |
| `hooks.js` | preact 11.3.0, MIT | `hooks/dist/hooks.mjs` |
| `htm.js` | htm 3.1.1, Apache-2.0 | `dist/htm.module.js` |

Two changes were made: `hooks.js` imports `./preact.js`, because a browser can't find `preact` by its
name, and the lines that point to source maps are gone.

To update one, run `npm pack` for the package, copy the file and make the same changes.
