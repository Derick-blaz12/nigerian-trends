(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "discover") return;
  var el = C.el;

  var KINDS = [["all", "Everything"], ["songs", "Songs"], ["albums", "Albums and EPs"]];
  var WHENS = [["new", "Newest"], ["month", "This month"], ["year", "This year"], ["upcoming", "Coming soon"]];
  var HEADINGS = { new: "Newest releases", month: "Released this month", year: "Released this year", upcoming: "Coming soon" };
  var EMPTY = {
    new: "No releases to show yet.",
    month: "Nothing was released in the last month with these filters.",
    year: "Nothing was released in the last year with these filters.",
    upcoming: "No announced releases right now.",
  };
  var PER_PAGE = 12;

  function pick(value, options, fallback) {
    return options.some(function (option) { return option[0] === value; }) ? value : fallback;
  }

  var params = new URLSearchParams(window.location.search);
  var state = {
    genre: (params.get("genre") || "").toLowerCase(),
    kind: pick(params.get("kind"), KINDS, "all"),
    when: pick(params.get("when"), WHENS, "new"),
    page: Math.max(1, parseInt(params.get("page"), 10) || 1),
  };

  // A link to this page with some filters changed. All state lives in the address.
  function link(overrides) {
    var next = {};
    Object.keys(state).forEach(function (key) { next[key] = state[key]; });
    Object.keys(overrides).forEach(function (key) { next[key] = overrides[key]; });
    var query = [];
    if (next.genre) query.push("genre=" + encodeURIComponent(next.genre));
    if (next.kind !== "all") query.push("kind=" + next.kind);
    if (next.when !== "new") query.push("when=" + next.when);
    if (next.page > 1) query.push("page=" + next.page);
    return "/discover" + (query.length ? "?" + query.join("&") : "");
  }

  function formatDay(isoDate) {
    if (!isoDate) return "";
    var p = isoDate.split("-");
    return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).toLocaleDateString("en-GB", {
      day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    });
  }

  function tabs(options, key) {
    return el("div", { className: "tabs" }, options.map(function (option) {
      var overrides = { page: 1 };
      overrides[key] = option[0];
      return el("a", {
        href: link(overrides),
        className: state[key] === option[0] ? "btn primary" : "btn",
        text: option[1],
      });
    }));
  }

  function genreTabs(genres) {
    var all = el("a", { href: link({ genre: "", page: 1 }), className: state.genre ? "btn" : "btn primary", text: "All genres" });
    var rest = genres.map(function (genre) {
      return el("a", {
        href: link({ genre: genre.slug, page: 1 }),
        className: state.genre === genre.slug ? "btn primary" : "btn",
        title: genre.artists + " artists, " + genre.songs + " songs",
        text: genre.name,
      });
    });
    return el("div", { className: "tabs" }, [all].concat(rest));
  }

  function releaseRow(entry) {
    var item = entry.item;
    if (entry.kind === "song") {
      var by = item.artists
        .filter(function (a) { return a.role === "primary" || a.role === "featured"; })
        .map(function (a) { return a.name; })
        .join(", ");
      return el("li", {}, [
        el("a", { href: "/songs/" + item.id, text: item.title }),
        by ? el("span", { className: "badge", text: by }) : null,
        el("span", { className: "badge", text: formatDay(entry.date) }),
      ]);
    }
    return el("li", {}, [
      el("a", { href: "/albums/" + album.id, text: album.title }),
      el("span", { className: "badge", text: item.album_type }),
      el("a", { className: "badge", href: "/artists/" + encodeURIComponent(item.artist.slug), text: item.artist.name }),
      el("span", { className: "badge", text: formatDay(entry.date) }),
    ]);
  }

  function pager(total) {
    var links = [];
    if (state.page > 1) links.push(el("a", { href: link({ page: state.page - 1 }), text: "Previous" }));
    if (total > state.page * PER_PAGE) links.push(el("a", { href: link({ page: state.page + 1 }), text: "More" }));
    return links.length ? el("p", { className: "pager" }, links) : null;
  }

  function artistsBlock(body) {
    if (!body || !body.data.length) return null;
    return el("section", {}, [
      el("h2", { text: state.genre ? "Artists in this genre" : "Recently added artists" }),
      el("ul", { className: "items" }, body.data.map(function (artist) {
        var genres = artist.genres.map(function (g) { return g.name; }).join(", ");
        return el("li", {}, [
          el("a", { href: "/artists/" + encodeURIComponent(artist.slug), text: artist.name }),
          artist.origin_city ? el("span", { className: "badge", text: artist.origin_city }) : null,
          genres ? el("span", { className: "badge", text: genres }) : null,
        ]);
      })),
    ]);
  }

  // A section that fails to load is left out, so one slow list never blanks the page.
  function load(path) {
    return C.api("GET", path).catch(function (error) {
      console.error(error);
      return null;
    });
  }

  var genreQuery = state.genre ? "&genre=" + encodeURIComponent(state.genre) : "";
  var releasesPath = "/discover/releases?per_page=" + PER_PAGE + "&page=" + state.page +
    "&kind=" + state.kind + "&when=" + state.when + genreQuery;

  Promise.all([
    load("/discover/genres"),
    load(releasesPath),
    load("/discover/artists?per_page=8" + genreQuery),
  ]).then(function (results) {
    var genres = results[0] ? results[0].data : [];
    var releases = results[1];
    var nodes = [el("h1", { text: "Discover" })];
    if (genres.length) nodes.push(genreTabs(genres));
    nodes.push(tabs(KINDS, "kind"));
    nodes.push(tabs(WHENS, "when"));
    nodes.push(el("h2", { text: HEADINGS[state.when] }));

    if (!releases) {
      nodes.push(el("p", { className: "message", text: "Could not load the releases. Please try again." }));
    } else if (!releases.data.length) {
      nodes.push(el("p", { className: "message", text: EMPTY[state.when] }));
    } else {
      nodes.push(el("ul", { className: "items" }, releases.data.map(releaseRow)));
      var more = pager(releases.meta.total);
      if (more) nodes.push(more);
    }

    var artists = artistsBlock(results[2]);
    if (artists) nodes.push(artists);
    C.show(nodes);
  });
})();