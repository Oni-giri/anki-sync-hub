// Draws the prototype from the markup in index.html. It exists only so that the design opens in a
// browser by itself. Do not ship it: port the markup and the logic into the real app instead.
//
//   {{ name }}            a value from renderVals()
//   <sc-if value>         shown when the value is true
//   <sc-for list as>      repeated for each item
const { h, render, Component: Base } = window.preact;

class DCLogic extends Base {
  render() {
    return draw(window.view, this.renderVals());
  }
}
window.DCLogic = DCLogic;

const HOLE = /\{\{\s*([^}]+?)\s*\}\}/g;
const look = (path, scope) => {
  if (path === "true" || path === "false") return path === "true";
  return path.split(".").reduce((value, key) => value?.[key], scope);
};

// A single hole keeps its type. Holes inside other text become text.
function fill(text, scope) {
  const whole = text.match(/^\{\{\s*([^}]+?)\s*\}\}$/);
  if (whole) return look(whole[1], scope);
  return text.replace(HOLE, (_, path) => look(path, scope) ?? "");
}

function draw(nodes, scope) {
  return [...nodes].map((node) => {
    if (node.nodeType === Node.TEXT_NODE) {
      if (!node.data.trim() && node.data.includes("\n")) return null;
      return fill(node.data, scope);
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return null;
    const tag = node.localName.replace(/^x-/, "");
    if (tag === "sc-if") {
      return fill(node.getAttribute("value"), scope) ? draw(node.childNodes, scope) : null;
    }
    if (tag === "sc-for") {
      const name = node.getAttribute("as");
      const list = fill(node.getAttribute("list"), scope) ?? [];
      return list.map((item) => draw(node.childNodes, { ...scope, [name]: item }));
    }
    const props = {};
    for (const { name, value } of node.attributes) {
      if (name.startsWith("hint-")) continue;
      const typed = name === "onchange" && (tag === "input" || tag === "textarea");
      props[typed ? "oninput" : name] = fill(value, scope);
    }
    return h(tag, props, draw(node.childNodes, scope));
  });
}

window.start = (App) => {
  // The browser drops unknown elements inside <select>, so it is read under another name.
  const source = document.getElementById("view").textContent.replace(/<(\/?)(select|option)\b/g, "<$1x-$2");
  window.view = new DOMParser().parseFromString(source, "text/html").body.childNodes;
  const query = new URLSearchParams(location.search);
  const props = { start: query.get("screen") || "today", theme: query.get("theme") || "light" };
  document.body.replaceChildren();
  render(h(App, props), document.body);
};
