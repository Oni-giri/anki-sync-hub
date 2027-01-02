# Motion

Movement explains what changed; it never decorates.

| Token | Value | For |
| --- | --- | --- |
| `--om-fast` | 140ms | Colour, border and focus |
| `--om-base` | 220ms | A thumb sliding, a menu or dialog opening |
| `--om-slow` | 560ms | A bar growing, a value changing |
| `--om-ease` | `cubic-bezier(.2, .7, .25, 1)` | Everything by default |
| `--om-spring` | `cubic-bezier(.3, 1.45, .55, 1)` | Small rewards: a tick, a switch, an icon nudge |

- Readings on charts fade in over 240ms and wait 110ms before fading out, so crossing from one mark to the next never flashes.
- Nothing loops. An entrance plays once.
- A public page does not arrive. It is simply there.
- With Reduce Motion on, every change is instant. Omakase handles its own parts; follow the same rule in yours.

See it: [`examples/components/Motion.html`](../../examples/components/Motion.html)
