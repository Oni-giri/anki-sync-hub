#!/usr/bin/env node
// Omakase style check: finds what the system does not allow in an app's UI code.
// Usage: node check.mjs [file or dir ...]   Without one it reads src, or the whole project when there is no src.
// Exit code 1 if anything is found, or if there was nothing to read.
// It reads text, not meaning, so it can be wrong. Fix each hit, or add the comment omakase-ignore to a line that is fine and say why.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { basename, extname, join, relative } from 'node:path';

const known = JSON.parse(readFileSync(new URL('known.json', import.meta.url), 'utf8'));
const classes = new Set(known.classes), variables = new Set(known.variables), themes = new Set(known.themes), icons = new Set(known.icons), charts = new Set(known.charts);
const tones = new Set(['blue', 'amber', 'green', 'red', 'purple', 'neutral']);
const dirs = process.argv.length > 2 ? process.argv.slice(2) : [existsSync('src') ? 'src' : '.'];
const exts = new Set(['.tsx', '.jsx', '.ts', '.js', '.mjs', '.html', '.vue', '.svelte', '.astro', '.css', '.scss']);
const skip = new Set(['node_modules', 'dist', 'build', '.next', '.git', '.claude']);
const all = (re, l) => [...l.matchAll(re)].map((m) => m[1] ?? m[2] ?? m[3]);
const isCss = (p) => /\.s?css$/.test(p);

// A copy of the text in which only the wanted stretches are left and every line keeps its place.
const keep = (s, spans) => { let out = '', at = 0; const blank = (t) => t.replace(/[^\n]/g, ' '); for (const [a, b] of spans.sort((x, y) => x[0] - y[0])) { if (b <= at) continue; const from = Math.max(a, at); out += blank(s.slice(at, from)) + s.slice(from, b); at = b; } return out + blank(s.slice(at)); };
// From an opening bracket to its partner.
const close = (s, i) => { const open = s[i], end = { '{': '}', '(': ')' }[open]; let depth = 0; for (let k = i; k < s.length; k++) { if (s[k] === open) depth++; else if (s[k] === end && --depth === 0) return k + 1; } return s.length; };
const spans = (s, re) => [...s.matchAll(re)].map((m) => { const a = m.index + m[0].length - 1, c = s[a]; return [a, '{('.includes(c) ? close(s, a) : (s.indexOf(c, a + 1) + 1 || s.length)]; });
// Where class names are written: class="", className={}, classList.add(), cn(), and a string that already holds a class of ours.
const classText = (s) => keep(s, [
  ...spans(s, /\bclass(?:Name|:list)?\s*=\s*["'`{]/g), ...spans(s, /\bclassList\.\w+\s*\(/g), ...spans(s, /\b(?:cn|cx|clsx|cva|twMerge|classNames?|classnames)\s*\(/g),
  ...[...s.matchAll(/(["'`])((?:(?!\1)[^\n])*)\1/g)].filter((m) => { const w = m[2].trim().split(/\s+/); return w.length > 1 && w.some((x) => classes.has(x)) && !/[<>]/.test(m[2]); }).map((m) => [m.index, m.index + m[0].length]),
]);
// Where styles are written: style sheets, <style>, style="" and style={{}}.
const styleText = (p, s) => isCss(p) ? s : keep(s, [
  ...[...s.matchAll(/<style\b[^>]*>([\s\S]*?)<\/style>/g)].map((m) => { const a = m.index + m[0].indexOf('>') + 1; return [a, a + m[1].length]; }),
  ...spans(s, /\bstyle\s*=\s*["'`{]/g),
]);
const plain = (s) => s.replace(/@font-face\s*\{[^}]*\}/g, (t) => t.replace(/[^\n]/g, ' ')).replace(/url\([^)]*\)/g, '').replace(/--[\w-]+(?!\s*:)(?![\w-])/g, '');
const names = 'aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan darkgoldenrod darkgr[ae]y darkgreen darkkhaki darkmagenta darkolivegreen darkorange darkorchid darkred darksalmon darkseagreen darkslateblue darkslategr[ae]y darkturquoise darkviolet deeppink deepskyblue dimgr[ae]y dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro ghostwhite gold goldenrod gr[ae]y green greenyellow honeydew hotpink indianred indigo ivory khaki lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgr[ae]y lightgreen lightpink lightsalmon lightseagreen lightskyblue lightyellow lime limegreen linen magenta maroon midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab orange orangered orchid palegreen paleturquoise palevioletred papayawhip peachpuff peru pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown seagreen seashell sienna silver skyblue slateblue slategr[ae]y snow springgreen steelblue tan teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen'.split(' ').join('|');
const hex = '#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\\w-])', colourProp = '(?:color|background|border|outline|fill|stroke|box-?shadow|text-?shadow|caret|accent|stop|flood|gradient)[\\w-]*';
const fn = '(?:(?:rgba?|hsla?|hwb|oklab|oklch)\\(\\s*[\\d.-][^)]*\\)|color\\(\\s*(?:srgb|display-p3)[^)]*\\))';
const inStyle = new RegExp(`\\b${colourProp}["']?\\s*:[^;{}]*?(${hex}|(?<![\\w-])(?:${names})(?![\\w-]))`, 'gi');
const inMarkup = [new RegExp(`(${fn})`, 'g'), new RegExp(`\\b(?:fill|stroke|stop-color|stopColor|color|bgcolor)=\\{?["'](${hex}|${names})["']`, 'g'), new RegExp(`-\\[(${hex})\\]`, 'g'), new RegExp(`\\b${colourProp}["']?\\s*[:=]\\s*["'\`](${hex})["'\`]`, 'gi'), /[:=]\s*["'`](#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}))["'`]/g];
// What may be written instead: a token, or nothing at all.
const allowed = /^(?:["'`]?\s*(?:0|none|inherit|initial|unset|revert|normal|50%|100%)\s*["'`]?)$/;
const byHand = /\b(border-?radius|box-?shadow|font-?family|letter-?spacing)["']?\s*:\s*([^;\n]*?)\s*(?=[;}\n]|,\s*["'\w]+\s*:|$)/gi;
const literal = (name) => new RegExp(`${name}=(?:["']([\\w-]+)["']|\\{\\s*["'\`]([\\w-]+)["'\`]\\s*\\})`, 'g');
const either = (name, l) => all(new RegExp(`${name}=\\{([^}]*)\\}`, 'g'), l).flatMap((x) => all(/[?:]\s*["'`]([\w-]+)["'`]/g, x));

const rules = [
  { id: 'unknown-class', find: (l, own, t) => all(/(?<![\w-])(om-[a-zA-Z0-9-]*[a-zA-Z0-9])(?![\w-]|\$\{)/g, t.cls.replace(/--om-[\w-]+/g, '')).filter((c) => !classes.has(c) && !variables.has('--' + c) && !own.has(c)),
    msg: (x) => `${x} does not exist. See docs/components.md; if this app comes from 0.4, see docs/upgrade-1.0.md.` },
  { id: 'unknown-variable', find: (l, own) => all(/var\(\s*(--om-[\w-]+)/g, l).filter((v) => !variables.has(v) && !own.has(v)), msg: (x) => `${x} does not exist. Every variable is in tokens/tokens.json.` },
  { id: 'unknown-theme', find: (l) => [...all(literal('data-theme'), l), ...either('data-theme', l)].filter((x) => !themes.has(x)), msg: (x) => `"${x}" is not a theme. Use a style and a mode, such as studio-light. To follow the system setting, call Omakase.theme(root, 'studio', 'auto').` },
  { id: 'unknown-tone', find: (l) => [...all(literal('data-tone'), l), ...either('data-tone', l)].filter((x) => !tones.has(x)), msg: (x) => `"${x}" is not a tone. Use blue, amber, green, red, purple or neutral.` },
  { id: 'unknown-icon', find: (l) => all(/\bOmakase\.icon\(\s*["'`]([\w-]+)["'`]/g, l).filter((x) => !icons.has(x)), msg: (x) => `There is no icon named "${x}". The names are in docs/icons.md.` },
  { id: 'unknown-chart', find: (l) => all(/\bOmakase\.chart\([^"'`]*?,\s*["'`]([\w-]+)["'`]/g, l).filter((x) => !charts.has(x)), msg: (x) => `There is no chart named "${x}". Use ${[...charts].join(', ')}.` },
  { id: 'raw-colour', // A drawing with its own shading (an inline SVG with gradient stops) keeps its colours.
    find: (l, own, t) => { const m = l.replace(/<svg\b.*<stop\b.*<\/svg>/g, ''); return [...all(inStyle, t.css), ...inMarkup.flatMap((re) => all(re, m))].filter(Boolean); }, msg: (x) => `Hard-coded colour ${x}. Use a token, so every style and both modes keep working.` },
  { id: 'loop', find: (l) => /\banimation[\w-]*["']?\s*:[^;]*\binfinite\b|\banimate-(?:pulse|ping|bounce)\b|\biterations\s*:\s*Infinity/i.test(l) ? [''] : [], msg: () => 'Something moves forever. Nothing loops here, except a spinner while work is under way.' },
  { id: 'emoji', find: (l) => /\p{Extended_Pictographic}/u.test(l.replace(/[©®™]/g, '')) ? [''] : [], msg: () => 'Emoji in the interface. Use Omakase.icon() or plain words.' },
  { id: 'by-hand', find: (l, own, t) => [...t.raw.matchAll(byHand)].filter((m) => !/var\(\s*--/.test(m[2]) && !allowed.test(m[2].replace(/!important/, '').trim())).map((m) => m[1]), msg: (x) => `${x} set by hand. Each style has its own; use a part or a token.` },
];

const hits = [], files = [];
const walk = (p, top) => {
  let st; try { st = statSync(p); } catch { console.error(`Omakase check: ${p} does not exist.`); process.exitCode = 1; return; }
  if (st.isDirectory()) {
    // Never the installed copy of Omakase itself. It is the folder with a VERSION file.
    if (!top && (skip.has(basename(p)) || (existsSync(join(p, 'VERSION')) && existsSync(join(p, 'css/omakase.css'))))) return;
    for (const e of readdirSync(p)) walk(join(p, e)); return;
  }
  if (exts.has(extname(p)) && !/\.min\.(?:js|css)$|\.d\.ts$/.test(p)) files.push([p, readFileSync(p, 'utf8')]);
};
dirs.forEach((d) => walk(d, true));
if (!files.length) { console.error(`Omakase check: no files to read in ${dirs.join(', ')}, so nothing was checked. Name the folder that holds your pages: node check.mjs <folder>`); process.exit(1); }
// Names the app defines itself are the app's business.
const own = new Set(files.flatMap(([p, s]) => /\.s?css$|\.html$|\.vue$|\.svelte$|\.astro$/.test(p) ? [...all(/\.(om-[\w-]+)[^;{}]*\{/g, s), ...all(/(--om-[\w-]+)\s*:/g, s)] : all(/['"](--om-[\w-]+)['"]\s*:/g, s)));
for (const [p, s] of files) {
  // Comments in a style sheet are words, not styles.
  const styles = styleText(p, s), raw = styles.replace(/\/\*[\s\S]*?\*\//g, (t) => t.replace(/[^\n]/g, ' ')), css = plain(raw).split('\n'), cls = (isCss(p) ? '' : classText(s)).split('\n'), raws = raw.replace(/@font-face\s*\{[^}]*\}/g, (t) => t.replace(/[^\n]/g, ' ')).split('\n');
  s.split('\n').forEach((l, i) => {
  if (/omakase-ignore/.test(l)) return;
  const t = { cls: cls[i] ?? '', css: css[i] ?? '', raw: raws[i] ?? '' };
  for (const r of rules) for (const x of new Set(r.find(l, own, t))) hits.push(`${relative(process.cwd(), p)}:${i + 1}  [${r.id}] ${r.msg(x)}`);
  });
}
if (hits.length) { console.log(hits.join('\n') + `\n\n${hits.length} to fix.`); process.exit(1); }
if (process.exitCode) process.exit();
console.log(`Omakase check: nothing found in ${files.length} file${files.length === 1 ? '' : 's'}. Still look at it yourself: one primary action per view, 390px wide, light and dark.`);
