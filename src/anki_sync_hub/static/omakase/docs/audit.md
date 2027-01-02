# Audit a finished UI

A prompt for an agent working on an app built with Omakase. Measure the screens in a browser; do not judge from the code.

1. **Run the style check**: `node omakase/scripts/check.mjs src`, with the folder that holds the pages. Fix every hit. “No files to read” means the folder is wrong, not that all is well.
2. **Open every screen** at 1280px, 390px and 320px, in light and dark. Nothing scrolls sideways, nothing is cut off, and touch targets are 44px on a phone.
3. **Measure the edges.** In each column, the title, the text and every box start on the same line. Neighbours are `--om-gap` apart, sections `--om-section-gap`, and text sits `--om-pad` from the edge of its box.
4. **Count the primary buttons.** One per view.
5. **Cover the colours.** Read each screen in greyscale. Every state can still be told apart by its shape and its word.
6. **Use the keyboard only.** Every control can be reached in reading order, the focus is visible, Escape closes what opened, and the focus goes back to where it was.
7. **Try the edges of the data**: nothing, one item, the longest name, and the longest list you expect. Charts still read.
8. **Do each main task once.** At every step, is it clear what can be pressed, what it will do, and what just happened? Can it be undone?
9. **Read every word aloud.** Cut what says nothing. Buttons name their result, and errors say how to fix things.

Fix what breaks a rule. Ask the person before you change a style, a type size, an icon, or the order of a screen. Finish with a short list: what you fixed, what you ask, and what you left and why.
