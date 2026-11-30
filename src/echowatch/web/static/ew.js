/* EchoWatch dashboard behaviour. No inline scripts or handlers anywhere in the
   templates, so the Content-Security-Policy can forbid them (script-src 'self').
   Everything here is progressive: every form works without it. */
(function () {
  "use strict";

  /* print = the one-page situation sheet: open folded zones first */
  addEventListener("beforeprint", function () {
    document.querySelectorAll("details").forEach(function (d) { d.open = true; });
  });

  document.addEventListener("click", function (e) {
    var el = e.target.closest && e.target.closest("[data-action=print]");
    if (el) { e.preventDefault(); print(); }
  });

  /* data-confirm: ask before an irreversible post (delete, revoke, purge) */
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!(f instanceof HTMLFormElement)) return;
    var q = f.getAttribute("data-confirm");
    if (q && !confirm(q)) { e.preventDefault(); return; }
    /* data-busy-text: a slow action (live search) shows it is working and cannot be double-sent */
    var busy = f.getAttribute("data-busy-text");
    if (busy) {
      var b = f.querySelector("button[type=submit]");
      if (b) { b.disabled = true; b.textContent = busy; }
    }
  });

  /* read the chosen CSV file into the textarea (no multipart needed); larger files go through the CLI */
  var file = document.getElementById("csvfile");
  if (file) {
    file.addEventListener("change", function (e) {
      var f = e.target.files[0]; if (!f) return;
      if (f.size > 3 * 1024 * 1024) { alert(file.getAttribute("data-too-big") || "CSV > 3 MB: use the CLI (echowatch import --csv)"); e.target.value = ""; return; }
      var r = new FileReader();
      r.onload = function () {
        document.getElementById("csvtext").value = r.result;
        document.getElementById("csvname").value = f.name;
      };
      r.readAsText(f);
    });
  }


  /* ---- keyboard ---------------------------------------------------------------
     One registry (SHORTCUTS) drives the key handler, the "?" table and the
     palette, so they cannot drift apart. Single keys never fire while typing in
     a field or while an input method is composing (Chinese/Japanese IMEs). */
  var GO = { s: "/", m: "/mentions", e: "/events", c: "/compare", i: "/ai", a: "/alerts",
             u: "/subscriptions", d: "/sources", b: "/briefs", t: "/settings" };
  var SHORTCUTS = [
    { keys: "/", id: "search" },
    { keys: "?", id: "help" },
    { keys: "Ctrl+K / ⌘K", id: "palette" },
    { keys: "Esc", id: "close" }
  ];
  Object.keys(GO).forEach(function (k) { SHORTCUTS.push({ keys: "g " + k, id: "go", path: GO[k] }); });

  var body = document.body;
  function label(name, fallback) { return (body && body.getAttribute("data-kb-" + name)) || fallback; }
  function navLabel(path) {
    var a = document.querySelector('.mainnav a[href^="' + path + '"]');
    if (path === "/") a = document.querySelector('.mainnav a[href="/"], .mainnav a[href^="/?"]');
    return a ? a.textContent.trim() : path;
  }
  function langPath(path) { return document.documentElement.lang === "en" ? path + (path.indexOf("?") < 0 ? "?" : "&") + "lang=en" : path; }
  function typing(e) {
    if (e.isComposing || e.keyCode === 229) return true;
    var t = e.target;
    if (!t || !t.closest) return false;
    return !!t.closest("input, textarea, select, [contenteditable=''], [contenteditable=true]");
  }

  var dialog = null;
  function closeDialog() { if (dialog) { dialog.remove(); dialog = null; } }
  function openDialog(title, build) {
    closeDialog();
    dialog = document.createElement("div");
    dialog.className = "kb-dialog";
    dialog.setAttribute("role", "dialog");
    dialog.setAttribute("aria-modal", "true");
    dialog.setAttribute("aria-label", title);
    var box = document.createElement("div");
    box.className = "kb-box";
    var h = document.createElement("h2");
    h.textContent = title;
    box.appendChild(h);
    build(box);
    dialog.appendChild(box);
    dialog.addEventListener("click", function (e) { if (e.target === dialog) closeDialog(); });
    document.body.appendChild(dialog);
    var first = box.querySelector("input, a, button");
    if (first) first.focus();
  }

  function describe(sc) {
    if (sc.id === "go") return label("go", "Go to") + " " + navLabel(sc.path);
    return label(sc.id, sc.id);
  }

  function showHelp() {
    openDialog(label("help-title", "Keyboard shortcuts"), function (box) {
      var table = document.createElement("table");
      table.className = "dt";
      SHORTCUTS.forEach(function (sc) {
        var tr = document.createElement("tr");
        var k = document.createElement("td"); var kbd = document.createElement("kbd"); kbd.textContent = sc.keys; k.appendChild(kbd);
        var d = document.createElement("td"); d.textContent = describe(sc);
        tr.appendChild(k); tr.appendChild(d); table.appendChild(tr);
      });
      box.appendChild(table);
    });
  }

  function showPalette() {
    var entries = Object.keys(GO).map(function (k) { return { text: navLabel(GO[k]), href: langPath(GO[k]) }; });
    openDialog(label("palette", "Command palette"), function (box) {
      var input = document.createElement("input");
      input.type = "search";
      input.setAttribute("aria-label", label("palette-filter", "Type to filter"));
      input.placeholder = label("palette-filter", "Type to filter");
      var list = document.createElement("ul");
      list.className = "kb-list";
      function render() {
        var q = input.value.trim().toLowerCase();
        list.innerHTML = "";
        var hits = entries.filter(function (x) { return !q || x.text.toLowerCase().indexOf(q) >= 0; });
        if (q) hits.push({ text: label("search", "Search mentions") + ": “" + input.value.trim() + "”",
                           href: langPath("/mentions?q=" + encodeURIComponent(input.value.trim())) });
        hits.forEach(function (x) {
          var li = document.createElement("li"); var a = document.createElement("a");
          a.href = x.href; a.textContent = x.text; li.appendChild(a); list.appendChild(li);
        });
      }
      input.addEventListener("input", render);
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter") { var a = list.querySelector("a"); if (a) { e.preventDefault(); location.href = a.href; } }
      });
      box.appendChild(input); box.appendChild(list); render();
    });
  }

  var pendingG = 0;
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { closeDialog(); return; }
    if ((e.metaKey || e.ctrlKey) && (e.key === "k" || e.key === "K") && !e.isComposing) {
      e.preventDefault(); showPalette(); return;
    }
    if (e.metaKey || e.ctrlKey || e.altKey || typing(e)) return;
    if (pendingG && Date.now() - pendingG < 1200 && GO[e.key]) {
      pendingG = 0; e.preventDefault(); location.href = langPath(GO[e.key]); return;
    }
    pendingG = 0;
    if (e.key === "g") { pendingG = Date.now(); return; }
    if (e.key === "/") {
      var q = document.querySelector('.qbox input[name="q"]');
      if (q) { e.preventDefault(); q.focus(); q.select(); }
      return;
    }
    if (e.key === "?") { e.preventDefault(); showHelp(); }
  });

  /* exposed for tests: the registry as data */
  window.EchoWatchShortcuts = SHORTCUTS;

  /* API docs: show this server's origin in the example */
  document.querySelectorAll("pre.cfg").forEach(function (p) {
    p.textContent = p.textContent.replace("{origin}", location.origin);
  });
})();
