(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "home") return;
  var el = C.el;

  // A section that fails to load is simply left out, so one slow list never blanks the page.
  function load(path) {
    return C.api("GET", path).catch(function (error) {
      console.error(error);
      return null;
    });
  }

  function names(artists) {
    return artists.map(function (a) { return a.name; }).join(", ");
  }

  function block(title, moreHref, moreLabel, child) {
    var head = [el("h2", { text: title })];
    if (moreHref) head.push(el("a", { href: moreHref, text: moreLabel }));
    return el("section", {}, [el("div", { className: "bar" }, head), child]);
  }

  function radarBlock(body) {
    if (!body || !body.data.length) return null;
    return block("Next Up Radar", "/radar", "See all", el("ul", { className: "items" }, body.data.map(function (item) {
      var a = item.artist;
      var reason = item.reasons[0] ? item.reasons[0].label : "";
      return el("li", {}, [
        el("a", { href: "/artists/" + encodeURIComponent(a.slug), text: a.name }),
        item.editors_pick ? el("span", { className: "badge", text: "Editor's pick" }) : null,
        reason ? el("p", { className: "muted", text: reason }) : null,
      ]);
    })));
  }

  function songBlock(title, moreHref, moreLabel, songs) {
    if (!songs.length) return null;
    return block(title, moreHref, moreLabel, el("ul", { className: "items" }, songs.map(function (s) {
      return el("li", {}, [
        el("a", { href: "/songs/" + s.id, text: s.title }),
        el("span", { className: "badge", text: names(s.artists) }),
        s.release_date ? el("span", { className: "badge", text: C.formatWhen(s.release_date) }) : null,
      ]);
    })));
  }

  function newsBlock(body) {
    if (!body || !body.data.length) return null;
    return block("Latest news", "/news", "All news", el("ul", { className: "items" }, body.data.map(function (u) {
      return el("li", {}, [
        el("a", { href: "/news/" + u.id, text: u.title }),
        el("p", { className: "muted", text: u.artist.name + " | " + C.formatWhen(u.published_at) }),
        u.summary ? el("p", { text: u.summary }) : null,
      ]);
    })));
  }

  var hero = el("section", { className: "hero" }, [
    el("h1", { text: "Discover what's next in Nigerian music" }),
    el("p", { className: "muted", text: "Emerging artists, fresh songs, and what the community is loving." }),
        el("div", { className: "row-actions" }, [
      el("a", { href: "/discover", className: "btn primary", text: "Discover music" }),
      el("a", { href: "/radar", className: "btn", text: "Open the Radar" }),
      el("a", { href: "/charts", className: "btn", text: "See the charts" }),
    ]),
  ]);

  Promise.all([
    load("/radar?limit=6"),
    load("/rankings/songs?period=trending&limit=5"),
    load("/songs?per_page=6"),
    load("/updates?per_page=4"),
  ]).then(function (results) {
    var trending = results[1] ? results[1].data.map(function (item) { return item.song; }) : [];
    var fresh = results[2] ? results[2].data : [];
    var sections = [
      radarBlock(results[0]),
      songBlock("Trending with listeners", "/charts", "All charts", trending),
      songBlock("New songs", null, null, fresh),
      newsBlock(results[3]),
    ].filter(Boolean);

    if (!sections.length) {
      sections.push(el("p", { className: "message", text: "We're just getting started. Check back soon." }));
    }
    C.show([hero].concat(sections));
  });
})();