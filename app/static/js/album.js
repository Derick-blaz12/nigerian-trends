(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "album") return;
  var el = C.el;
  var text = C.text;

  var PLATFORM_LABELS = {
    spotify: "Spotify", apple_music: "Apple Music", youtube: "YouTube",
    audiomack: "Audiomack", boomplay: "Boomplay", deezer: "Deezer",
    soundcloud: "SoundCloud", tidal: "Tidal", website: "Website",
  };

  function formatDay(isoDate) {
    if (!isoDate) return "";
    var p = isoDate.split("-");
    return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).toLocaleDateString("en-GB", {
      day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
    });
  }

  function duration(seconds) {
    if (!seconds) return "";
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }

  // Outside links open in a new tab, and only https links are ever used.
  function externalLink(url, label) {
    var a = el("a", { text: label });
    if (/^https:\/\//i.test(url)) {
      a.setAttribute("href", url);
      a.setAttribute("target", "_blank");
      a.setAttribute("rel", "noopener noreferrer");
    }
    return a;
  }

  var parts = window.location.pathname.split("/").filter(Boolean);
  C.api("GET", "/albums/" + encodeURIComponent(parts[1] || "")).then(function (body) {
    var a = body.data;
    var label = a.album_type === "ep" ? "EP" : a.album_type.charAt(0).toUpperCase() + a.album_type.slice(1);
    var facts = [label, formatDay(a.release_date)].filter(Boolean).join(" | ");
    var cover = a.cover_url && a.cover_url.charAt(0) === "/" && a.cover_url.charAt(1) !== "/";
    document.title = a.title + " - " + a.artist.name + " | Nigerian Trends";

    var nodes = [
      el("div", { className: "profile" }, [
        cover ? el("img", { className: "portrait", src: a.cover_url, alt: a.title }) : null,
        el("div", {}, [
          el("h1", { text: a.title }),
          el("p", { className: "credits" }, [
            text("by "),
            el("a", { href: "/artists/" + encodeURIComponent(a.artist.slug), text: a.artist.name }),
          ]),
          facts ? el("p", { className: "muted", text: facts }) : null,
          a.cover_source === "coverartarchive" && cover
            ? el("p", { className: "muted", text: "Cover art from the Cover Art Archive. The artwork belongs to the artist and label." })
            : null,
        ]),
      ]),
    ];

    if (a.links.length) {
      nodes.push(el("h2", { text: "Listen" }));
      nodes.push(el("ul", { className: "links" }, a.links.map(function (link) {
        return el("li", {}, [externalLink(link.url, PLATFORM_LABELS[link.platform] || link.platform)]);
      })));
    }

    nodes.push(el("h2", { text: "Tracklist" }));
    if (!a.tracks.length) {
      nodes.push(el("p", { className: "muted", text: "The tracklist hasn't been added yet." }));
    } else {
      nodes.push(el("ul", { className: "items" }, a.tracks.map(function (t) {
        var by = t.artists
          .filter(function (c) { return c.role === "primary" || c.role === "featured"; })
          .map(function (c) { return c.name; })
          .join(", ");
        return el("li", {}, [
          el("span", { className: "badge", text: t.track_number ? String(t.track_number) : "-" }),
          el("a", { href: "/songs/" + t.id, text: t.title }),
          by ? el("span", { className: "badge", text: by }) : null,
          t.duration_seconds ? el("span", { className: "badge", text: duration(t.duration_seconds) }) : null,
        ]);
      })));
    }
    C.show(nodes);
  }).catch(function (error) {
    console.error(error);
    C.showMessage(error.status === 404 ? "This album doesn't exist." : "Could not load this album. Please try again.");
  });
})();