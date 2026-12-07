(function () {
  "use strict";

  var A = window.TrendsAdmin;
  if (!A) return;
  var el = A.el;
  var text = A.text;

  var PLATFORMS = [
    ["spotify", "Spotify"], ["apple_music", "Apple Music"], ["youtube", "YouTube"],
    ["audiomack", "Audiomack"], ["boomplay", "Boomplay"], ["deezer", "Deezer"],
    ["soundcloud", "SoundCloud"], ["tidal", "Tidal"], ["website", "Website"],
  ];

  function platformLabel(value) {
    for (var i = 0; i < PLATFORMS.length; i++) {
      if (PLATFORMS[i][0] === value) return PLATFORMS[i][1];
    }
    return value;
  }

  function field(label, control) {
    return el("label", {}, [text(label), control]);
  }

  // Type a name, press Find, choose from the results.
  function artistPicker(label) {
    var queryBox = el("input", {
      type: "search", maxlength: 100, placeholder: "Type an artist name", "aria-label": label,
    });
    var select = el("select", { "aria-label": label + " results" });
    select.disabled = true;
    var note = el("span", { className: "muted" });

    function find() {
      var q = queryBox.value.trim();
      if (!q) { note.textContent = "Type a name first."; return; }
      note.textContent = "Searching...";
      A.api("GET", "/admin/artists?per_page=10&q=" + encodeURIComponent(q)).then(function (res) {
        A.clear(select);
        res.data.forEach(function (artist) {
          var extra = artist.origin_city ? " (" + artist.origin_city + ")" : "";
          select.appendChild(el("option", { value: String(artist.id), text: artist.name + extra }));
        });
        select.disabled = !res.data.length;
        note.textContent = res.data.length ? "" : "No artist found. Add them under Artists first.";
      }).catch(function (error) { note.textContent = A.describe(error); });
    }

    queryBox.addEventListener("keydown", function (event) {
      if (event.key === "Enter") { event.preventDefault(); find(); }
    });

    return {
      node: el("span", { className: "row-actions" }, [
        queryBox,
        el("button", { type: "button", className: "btn", text: "Find", onclick: find }),
        select,
        note,
      ]),
      id: function () {
        var value = parseInt(select.value, 10);
        return value >= 1 ? value : null;
      },
      name: function () {
        var option = select.options[select.selectedIndex];
        return option ? option.textContent : "";
      },
    };
  }

  function genreBoxes(allGenres, selectedSlugs) {
    var chosen = {};
    selectedSlugs.forEach(function (slug) { chosen[slug] = true; });
    var grid = el("div", { className: "genre-grid" });
    var boxes = [];
    allGenres.forEach(function (genre) {
      var input = el("input", { type: "checkbox", name: "genres", value: genre.slug });
      input.checked = !!chosen[genre.slug];
      boxes.push({ slug: genre.slug, input: input });
      grid.appendChild(el("label", { className: "toggle" }, [input, el("span", { text: genre.name })]));
    });
    return {
      node: grid,
      values: function () {
        return boxes.filter(function (b) { return b.input.checked; }).map(function (b) { return b.slug; });
      },
    };
  }

  // kind is "songs" or "albums". `again(message)` reloads the editor, `fail(error)` shows an error.
  function linksSection(kind, id, links, again, fail) {
    var rows = links.map(function (link) {
      return el("li", {}, [
        el("span", { className: "badge", text: platformLabel(link.platform) }),
        el("span", { text: link.url }),
        el("button", {
          type: "button", className: "btn", text: "Remove",
          onclick: function () {
            A.api("DELETE", "/admin/links/" + link.id)
              .then(function () { again("Link removed."); }).catch(fail);
          },
        }),
      ]);
    });
    var platformBox = el("select", { name: "platform", "aria-label": "Platform" }, PLATFORMS.map(function (p) {
      return el("option", { value: p[0], text: p[1] });
    }));
    var urlBox = el("input", {
      type: "url", name: "url", required: "", maxlength: 500, placeholder: "https://", "aria-label": "Link address",
    });
    var form = el("form", {
      className: "row-actions",
      onsubmit: function (event) {
        event.preventDefault();
        A.api("POST", "/admin/" + kind + "/" + id + "/links", { platform: platformBox.value, url: urlBox.value })
          .then(function () { again("Link added."); }).catch(fail);
      },
    }, [platformBox, urlBox, el("button", { type: "submit", className: "btn", text: "Add link" })]);

    return [
      el("h2", { text: "Listening links" }),
      rows.length
        ? el("ul", { className: "items" }, rows)
        : el("p", { className: "muted", text: "No links yet." }),
      form,
    ];
  }

  function formatDuration(seconds) {
    if (!seconds) return "";
    var minutes = Math.floor(seconds / 60);
    var rest = seconds % 60;
    return minutes + ":" + (rest < 10 ? "0" : "") + rest;
  }

  // "3:25" or "205" -> seconds. Empty -> null. Anything else -> NaN.
  function parseDuration(value) {
    value = (value || "").trim();
    if (!value) return null;
    var match = /^(\d{1,3}):([0-5]\d)$/.exec(value);
    if (match) return parseInt(match[1], 10) * 60 + parseInt(match[2], 10);
    if (/^\d{1,4}$/.test(value)) return parseInt(value, 10);
    return NaN;
  }

  A.field = field;
  A.platformLabel = platformLabel;
  A.artistPicker = artistPicker;
  A.genreBoxes = genreBoxes;
  A.linksSection = linksSection;
  A.formatDuration = formatDuration;
  A.parseDuration = parseDuration;
})();