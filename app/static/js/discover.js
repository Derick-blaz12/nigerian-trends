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
  var TONES = 6;
  var SHAPES = 3;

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
    return el("div", { className: "tabs scroll" }, options.map(function (option) {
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
    return el("div", { className: "tabs scroll" }, [all].concat(rest));
  }

  // The same title always gets the same colours, so the page looks steady between visits.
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

  // One tile: a photo when we have one, otherwise a coloured cover with the first letter.
  function card(options) {
    var art = [];
    var photo = localImage(options.image);
    if (photo) {
      art.push(el("img", { src: photo, alt: "", loading: "lazy" }));
    } else {
      art.push(el("span", { className: "card-initial", "aria-hidden": "true", text: initialOf(options.title) }));
    }
    if (options.kind) art.push(el("span", { className: "card-kind", text: options.kind }));

    var body = [el("span", { className: "card-title", text: options.title })];
    if (options.line) body.push(el("span", { className: "card-meta", text: options.line }));
    if (options.date) body.push(el("span", { className: "card-meta", text: options.date }));

    return el("li", {
      className: "card tone-" + toneFor(options.title) + " shape-" + (options.index % SHAPES) + (options.round ? " artist" : ""),
    }, [
      el("a", { className: "card-link", href: options.href }, [
        el("div", { className: "card-art" }, art),
        el("div", { className: "card-body" }, body),
      ]),
    ]);
  }

  function releaseCard(entry, index) {
    var item = entry.item;
    if (entry.kind === "song") {
      var by = item.artists
        .filter(function (a) { return a.role === "primary" || a.role === "featured"; })
        .map(function (a) { return a.name; })
        .join(", ");
      return card({
        href: "/songs/" + item.id, title: item.title, line: by, date: formatDay(entry.date),
        kind: "Song", index: index,
      });
    }
    return card({
      href: "/albums/" + item.id, title: item.title, line: item.artist.name, date: formatDay(entry.date),
      kind: item.album_type, image: item.cover_url, index: index,
    });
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
      el("ul", { className: "cards" }, body.data.map(function (artist, index) {
        var genres = artist.genres.map(function (g) { return g.name; }).join(", ");
        return card({
          href: "/artists/" + encodeURIComponent(artist.slug), title: artist.name,
          line: genres || artist.origin_city || "", image: artist.image_url, index: index, round: true,
        });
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
    load("/directory/artists?sort=new&per_page=24" + genreQuery),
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
      nodes.push(el("ul", { className: "cards masonry" }, releases.data.map(releaseCard)));
      var more = pager(releases.meta.total);
      if (more) nodes.push(more);
    }

    var artists = artistsBlock(results[2]);
    if (artists) nodes.push(artists);
    C.show(nodes);
  });
})();