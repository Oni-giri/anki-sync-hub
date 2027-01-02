// Runs before the first paint, so the page never shows the other mode first.
// It is a file of its own because the content security policy blocks inline scripts.
(() => {
  let chosen = null;
  try {
    chosen = localStorage.getItem("study-theme");
  } catch {
    // Without storage, the page follows the system.
  }
  const mode = chosen === "light" || chosen === "dark" ? chosen : "auto";
  Omakase.theme(document.documentElement, "grove", mode);
})();
