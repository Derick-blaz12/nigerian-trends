(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "artists") return;
  var el = C.el;

  var PER_PAGE = 24;
  var TONES = 6;
  var SHAPES = 3;

  var params = new URLSearchParams(window.location.search);
  var state = {
    q: (params.get("q") || "").trim().slice(0, 100),
    genre: (params.get("genre") || "").toLowerCase(),
    page: Math.max(1, parseInt(params.get("page"), 10) || 1),
  };

  // A link to this page with some filters changed. All state lives in the address.
  function link(overrides) {
    var next = {};
    Object.keys(state).forEach(function (key) { next[key] = state[key]; });
    Object.keys(overrides).forEach(function (key) { next[key] = overrides[key]; });
    var query = [];
    if (next.q) query.push("q=" + encodeURIComponent(next.q));
    if (next.genre) query.push("genre=" + encodeURIComponent(next.genre));
    if (next.page > 1) query.push("page=" + next.page);
    return "/artists" + (query.length ? "?" + query.join("&") : "");
  }

  function toneFor(label) {
    var sum = 0;
    for (var i = 0; i < label.length; i++) sum = (sum * 31 + label.charCodeAt(i)) % 9973;
    return sum % TONES;
  }

  function initialOf(label) {
    var match = /[A-Za-z0-9]/.exec(label);
    return match ? match[0].toUpperCase() : "?";
  }

  function localImage(url) {
    return url && url.charAt(0) === "/" && url.charAt(1) !== "/" ? url : null;
  }

  function artistCard(artist, index) {
    var art = [];
    var photo = localImage(artist.image_url);
    if (photo) {
      art.push(el("img", { src: photo, alt: "", loading: "lazy" }));
    } else {
      art.push(el("span", { className: "card-initial", "aria-hidden": "true", text: initialOf(artist.name) }));
    }
    var genres = artist.genres.map(function (g) { return g.name; }).join(", ");
    var line = genres || artist.origin_city || "";
    var body = [el("span", { className: "card-title", text: artist.name })];
    if (line) body.push(el("span", { className: "card-meta", text: line }));
    return el("li", { className: "card artist tone-" + toneFor(artist.name) + " shape-" + (index % SHAPES) }, [
      el("a", { className: "card-link", href: "/artists/" + encodeURIComponent(artist.slug) }, [
        el("div", { className: "card-art" }, art),
        el("div", { className: "card-body" }, body),
      ]),
    ]);
  }

  function searchForm() {
    var box = el("input", {
      type: "search", name: "q", maxlength: 100, placeholder: "Search artists by name", "aria-label": "Search artists",
    });
    box.value = state.q;
    var parts = [box, el("button", { type: "submit", className: "btn primary", text: "Search" })];
    if (state.genre) parts.unshift(el("input", { type: "hidden", name: "genre", value: state.genre }));
    return el("form", { className: "filter-form", action: "/artists", method: "get", role: "search" }, parts);
  }

  function genreTabs(genres) {
    var all = el("a", { href: link({ genre: "", page: 1 }), className: state.genre ? "btn" : "btn primary", text: "All genres" });
    var rest = genres.map(function (genre) {
      return el("a", {
        href: link({ genre: genre.slug, page: 1 }),
        className: state.genre === genre.slug ? "btn primary" : "btn",
        text: genre.name,
      });
    });
    return el("div", { className: "tabs scroll" }, [all].concat(rest));
  }

  function pager(total) {
    var links = [];
    if (state.page > 1) links.push(el("a", { href: link({ page: state.page - 1 }), text: "Previous" }));
    if (total > state.page * PER_PAGE) links.push(el("a", { href: link({ page: state.page + 1 }), text: "More" }));
    return links.length ? el("p", { className: "pager" }, links) : null;
  }

  function load(path) {
    return C.api("GET", path).catch(function (error) {
      console.error(error);
      return null;
    });
  }

  var query = "/directory/artists?per_page=" + PER_PAGE + "&page=" + state.page;
  if (state.q) query += "&q=" + encodeURIComponent(state.q);
  if (state.genre) query += "&genre=" + encodeURIComponent(state.genre);

  Promise.all([load("/directory/genres"), load(query)]).then(function (results) {
    var genres = results[0] ? results[0].data : [];
    var list = results[1];
    var nodes = [el("h1", { text: "Artists" }), searchForm()];
    if (genres.length) nodes.push(genreTabs(genres));

    if (!list) {
      nodes.push(el("p", { className: "message", text: "Could not load the artists. Please try again." }));
    } else if (!list.data.length) {
      nodes.push(el("p", {
        className: "message",
        text: state.q ? "No artists match \"" + state.q + "\"." : "No artists here yet.",
      }));
    } else {
      nodes.push(el("p", { className: "muted", text: list.meta.total + (list.meta.total === 1 ? " artist" : " artists") }));
      nodes.push(el("ul", { className: "cards" }, list.data.map(artistCard)));
      var more = pager(list.meta.total);
      if (more) nodes.push(more);
    }
    C.show(nodes);
  });
})();