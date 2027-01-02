// Runs before the first paint, so the page never shows the other mode first.
// It is a file of its own because the content security policy blocks inline scripts.
Omakase.theme(document.documentElement, "grove", "auto");
