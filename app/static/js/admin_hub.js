(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "admin") return;
  var el = C.el;
  var text = C.text;
  var clear = C.clear;

  var sections = {};
  var order = [];

  // Each section script registers itself, and the menu is built from what is registered.
  function register(name, label, handler) {
    sections[name] = { label: label, handler: handler };
    if (order.indexOf(name) === -1) order.push(name);
  }

  function render(container, nodes) {
    clear(container);
    nodes.forEach(function (node) {
      if (node) container.appendChild(node);
    });
  }

  function flash() {
    return el("p", { className: "flash", role: "status" });
  }

  function pick(value, options, fallback) {
    return options.some(function (option) { return option[0] === value; }) ? value : fallback;
  }

  function pageNumber() {
    var n = parseInt(new URLSearchParams(window.location.search).get("page"), 10);
    return n >= 1 ? n : 1;
  }

  function pager(path, params, page, perPage, total) {
    function href(n) {
      var query = [];
      Object.keys(params).forEach(function (key) {
        var value = params[key];
        if (value !== "" && value !== null && value !== undefined) {
          query.push(key + "=" + encodeURIComponent(value));
        }
      });
      if (n > 1) query.push("page=" + n);
      return path + (query.length ? "?" + query.join("&") : "");
    }
    var links = [];
    if (page > 1) links.push(el("a", { href: href(page - 1), text: "Previous" }));
    if (total > page * perPage) links.push(el("a", { href: href(page + 1), text: "Next" }));
    return links.length ? el("p", { className: "pager" }, links) : null;
  }

  function formatDay(isoDate) {
    if (!isoDate) return "";
    var p = isoDate.split("-");
    return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).toLocaleDateString("en-GB", {
      day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    });
  }

  // A file upload needs its own request: the shared helper only sends JSON.
  function upload(path, formData) {
    return fetch("/api/v1/auth/csrf", { credentials: "same-origin" })
      .then(function (response) { return response.json(); })
      .then(function (token) {
        return fetch("/api/v1" + path, {
          method: "POST",
          headers: { Accept: "application/json", "X-CSRFToken": token.data.csrf_token },
          credentials: "same-origin",
          body: formData,
        });
      })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (payload) {
          if (!response.ok) {
            var error = new Error((payload.error && payload.error.message) || "The upload failed.");
            error.status = response.status;
            error.details = payload.error && payload.error.details;
            throw error;
          }
          return payload;
        });
      });
  }

  var genrePromise = null;
  function genres() {
    if (!genrePromise) {
      genrePromise = C.api("GET", "/genres?per_page=100")
        .then(function (res) { return res.data; })
        .catch(function (error) { genrePromise = null; throw error; });
    }
    return genrePromise;
  }

  // ---------- the overview ----------

  function overviewSection(container) {
    C.api("GET", "/admin/overview").then(function (res) {
      var d = res.data;

      function line(count, label, note) {
        return el("li", {}, [
          el("strong", { text: String(count) }),
          text(" " + label),
          note ? el("span", { className: "muted", text: " " + note }) : null,
        ]);
      }
      function archivedNote(split) {
        return split.archived ? "(" + split.archived + " archived)" : "";
      }

      var attention = d.needs_attention;
      var attentionLines = [];
      if (attention.reported_comments) {
        attentionLines.push(line(attention.reported_comments, "comments reported by listeners"));
      }
      if (attention.pending_matches) {
        attentionLines.push(line(attention.pending_matches, "artist matches waiting for your decision"));
      }
      if (attention.draft_updates) {
        attentionLines.push(line(attention.draft_updates, "news drafts not published yet"));
      }

      render(container, [
        el("h1", { text: "Admin" }),
        el("h2", { text: "Needs attention" }),
        attentionLines.length
          ? el("ul", { className: "items" }, attentionLines)
          : el("p", { className: "muted", text: "Nothing needs attention right now." }),
        el("h2", { text: "Catalogue" }),
        el("ul", { className: "items" }, [
          line(d.artists.active, "artists", archivedNote(d.artists)),
          line(d.albums.active, "albums and EPs", archivedNote(d.albums)),
          line(d.songs.active, "songs", archivedNote(d.songs)),
          line(d.genres, "genres"),
        ]),
        el("h2", { text: "News and community" }),
        el("ul", { className: "items" }, [
          line(d.updates.published, "published news stories", "(" + d.updates.draft + " drafts, " + d.updates.archived + " archived)"),
          line(d.users.active, "members", d.users.muted ? "(" + d.users.muted + " muted)" : ""),
        ]),
      ]);
    }).catch(function (error) {
      console.error(error);
      render(container, [el("p", { className: "message", text: C.describe(error) })]);
    });
  }

  register("overview", "Overview", overviewSection);

  // ---------- the shell ----------

  function nav(current) {
    var links = order.map(function (name) {
      return [name, name === "overview" ? "/admin" : "/admin/" + name, sections[name].label];
    });
    links.push(["editorial", "/admin/editorial", "Editorial"]);
    return el("nav", { className: "tabs", "aria-label": "Admin sections" }, links.map(function (link) {
      return el("a", { href: link[1], className: link[0] === current ? "btn primary" : "btn", text: link[2] });
    }));
  }

  function start() {
    C.ready.then(function () {
      var me = C.currentUser();
      if (!me) {
        var note = el("p", { className: "flash" });
        C.promptLogin(note, "Log in to open the admin area.");
        C.show([el("h1", { text: "Admin" }), note]);
        return;
      }
      if (me.role !== "admin") {
        C.showMessage("This area is for administrators.");
        return;
      }
      var parts = window.location.pathname.split("/").filter(Boolean);
      var name = parts[1] || "overview";
      var section = sections[name];
      var body = el("div");
      C.show([nav(section ? name : ""), body]);
      if (!section) {
        render(body, [el("p", { className: "message", text: "This admin section doesn't exist." })]);
        return;
      }
      section.handler(body, parts[2] || null);
    });
  }

  window.TrendsAdmin = {
    register: register,
    render: render,
    flash: flash,
    pick: pick,
    pageNumber: pageNumber,
    pager: pager,
    formatDay: formatDay,
    upload: upload,
    genres: genres,
    has: function (name) { return !!sections[name]; },
    go: function (path) { window.location.assign(path); },
    confirmAction: function (message) { return window.confirm(message); },
    api: C.api,
    el: el,
    text: text,
    clear: clear,
    setFlash: C.setFlash,
    describe: C.describe,
  };

  // Deferred scripts all run before this event, so every section has registered by now.
  document.addEventListener("DOMContentLoaded", start);
})();