// Lets the examples open in any theme: Button.html?theme=grove-dark. An app does not need this file.
(() => { const t = new URLSearchParams(location.search).get('theme'); if (t) document.documentElement.setAttribute('data-theme', t); })();
