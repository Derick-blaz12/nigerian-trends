(function () {
  "use strict";

  var A = window.TrendsAdmin;
  if (!A || !A.artistPicker) return;
  var el = A.el;
  var text = A.text;

  var STATUSES = [["active", "Active"], ["archived", "Archived"], ["all", "All"]];
  var ROLES = [
    ["primary", "Main artist"], ["featured", "Featured"], ["producer", "Producer"], ["writer", "Writer"],
  ];

  function roleLabel(value) {
    for (var i = 0; i < ROLES.length; i++) {
      if (ROLES[i][0] === value) return ROLES[i][1];
    }
    return value;
  }

  function creditText(artists) {
    var main = [];
    var featured = [];
    artists.forEach(function (a) {
      if (a.role === "primary") main.push(a.name);
      else if (a.role === "featured") featured.push(a.name);
    });
    return main.join(", ") + (featured.length ? " feat. " + featured.join(", ") : "");
  }

  // ---------- the list ----------

  function showList(container) {
    var params = new URLSearchParams(window.location.search);
    var q = (params.get("q") || "").trim();
    var status = A.pick(params.get("status"), STATUSES, "active");
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();

    var searchBox = el("input", { type: "search", name: "q", maxlength: 100, placeholder: "Search by title", "aria-label": "Search songs" });
    searchBox.value = q;
    var statusBox = el("select", { name: "status", "aria-label": "Show" }, STATUSES.map(function (s) {
      return el("option", { value: s[0], text: s[1] });
    }));
    statusBox.value = status;
    var filter = el("form", { method: "get", action: "/admin/songs", className: "row-actions" }, [
      searchBox, statusBox, el("button", { type: "submit", className: "btn", text: "Search" }),
    ]);

    var picker = A.artistPicker("Main artist for the new song");
    var titleBox = el("input", { type: "text", name: "title", required: "", maxlength: 200, placeholder: "New song title", "aria-label": "New song title" });
    var create = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        var chosen = picker.id();
        if (!chosen) { A.setFlash(flash, "Find and choose the main artist first.", true); return; }
        A.api("POST", "/admin/songs", { title: titleBox.value, artists: [{ artist_id: chosen, role: "primary" }] })
          .then(function (res) { A.go("/admin/songs/" + res.data.id); })
          .catch(function (error) { A.setFlash(flash, A.describe(error), true); });
      },
    }, [
      el("strong", { text: "Add a song" }),
      picker.node,
      el("div", { className: "row-actions" }, [
        titleBox, el("button", { type: "submit", className: "btn primary", text: "Add song" }),
      ]),
    ]);

    var results = el("div");
    A.render(container, [el("h1", { text: "Songs" }), create, flash, filter, results]);

    var url = "/admin/songs?per_page=" + perPage + "&page=" + page + "&status=" + status +
      (q ? "&q=" + encodeURIComponent(q) : "");
    A.api("GET", url).then(function (res) {
      if (!res.data.length) {
        A.render(results, [el("p", { className: "message", text: "No songs found." })]);
        return;
      }
      var rows = res.data.map(function (song) {
        return el("li", {}, [
          el("a", { href: "/admin/songs/" + song.id, text: song.title }),
          el("span", { className: "muted", text: " " + creditText(song.artists) }),
          song.album ? el("span", { className: "badge", text: song.album.title }) : null,
          song.release_date ? el("span", { className: "badge", text: A.formatDay(song.release_date) }) : null,
          song.archived_at ? el("span", { className: "badge", text: "archived" }) : null,
        ]);
      });
      A.render(results, [
        el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " song" : " songs") }),
        el("ul", { className: "items" }, rows),
        A.pager("/admin/songs", { q: q, status: status }, page, perPage, res.meta.total),
      ]);
    }).catch(function (error) {
      console.error(error);
      A.setFlash(flash, A.describe(error), true);
    });
  }

  // ---------- one song ----------

  function showEditor(container, rawId, notice) {
    var id = parseInt(rawId, 10);
    if (!(id >= 1)) {
      A.render(container, [el("p", { className: "message", text: "No song has this id." })]);
      return;
    }
    A.api("GET", "/admin/songs/" + id).then(function (res) {
      var song = res.data;
      var artistIds = [];
      song.artists.forEach(function (a) {
        if (artistIds.indexOf(a.id) === -1) artistIds.push(a.id);
      });
      var albumLookups = artistIds.map(function (artistId) {
        return A.api("GET", "/admin/albums?per_page=100&status=all&artist_id=" + artistId)
          .then(function (r) { return r.data; });
      });
      return Promise.all([A.genres()].concat(albumLookups)).then(function (parts) {
        var albums = [].concat.apply([], parts.slice(1));
        buildEditor(container, id, song, parts[0], albums, notice);
      });
    }).catch(function (error) {
      console.error(error);
      A.render(container, [el("p", {
        className: "message",
        text: error.status === 404 ? "No song has this id." : A.describe(error),
      })]);
    });
  }

  function buildEditor(container, id, song, allGenres, albums, notice) {
    var flash = A.flash();
    if (notice) A.setFlash(flash, notice, false);
    var archived = !!song.archived_at;

    function again(message) { showEditor(container, id, message); }
    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    // --- details ---
    var titleBox = el("input", { type: "text", name: "title", required: "", maxlength: 200 });
    titleBox.value = song.title;
    var dateBox = el("input", { type: "date", name: "release_date" });
    dateBox.value = song.release_date || "";
    var durationBox = el("input", { type: "text", name: "duration", maxlength: 6, placeholder: "3:25" });
    durationBox.value = A.formatDuration(song.duration_seconds);
    var isrcBox = el("input", { type: "text", name: "isrc", maxlength: 14, placeholder: "Optional" });
    isrcBox.value = song.isrc || "";

    var albumBox = el("select", { name: "album_id" });
    albumBox.appendChild(el("option", { value: "", text: "No album (a single)" }));
    var seen = {};
    albums.forEach(function (album) {
      if (seen[album.id]) return;
      seen[album.id] = true;
      var label = album.title + " (" + album.artist.name + ")" + (album.archived_at ? " [archived]" : "");
      albumBox.appendChild(el("option", { value: String(album.id), text: label }));
    });
    if (song.album && !seen[song.album.id]) {
      albumBox.appendChild(el("option", { value: String(song.album.id), text: song.album.title }));
    }
    albumBox.value = song.album ? String(song.album.id) : "";
    var trackBox = el("input", { type: "number", name: "track_number", min: 1, max: 200 });
    trackBox.value = song.track_number || "";

    var genres = A.genreBoxes(allGenres, song.genres.map(function (g) { return g.slug; }));

    var detailsForm = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        var duration = A.parseDuration(durationBox.value);
        if (duration !== null && isNaN(duration)) {
          A.setFlash(flash, "Enter the length like 3:25.", true);
          return;
        }
        var albumId = albumBox.value === "" ? null : parseInt(albumBox.value, 10);
        var track = trackBox.value.trim();
        A.api("PATCH", "/admin/songs/" + id, {
          title: titleBox.value,
          release_date: dateBox.value || null,
          duration_seconds: duration,
          isrc: isrcBox.value,
          album_id: albumId,
          track_number: albumId === null || track === "" ? null : parseInt(track, 10),
          genres: genres.values(),
        }).then(function () { again("Saved."); }).catch(fail);
      },
    }, [
      A.field("Title", titleBox),
      A.field("Release date", dateBox),
      A.field("Length (minutes:seconds)", durationBox),
      A.field("ISRC", isrcBox),
      A.field("Album", albumBox),
      A.field("Track number", trackBox),
      el("div", {}, [el("strong", { text: "Genres" }), genres.node]),
      el("div", { className: "row-actions" }, [el("button", { type: "submit", className: "btn primary", text: "Save changes" })]),
    ]);

    // --- credits ---
    var credits = song.artists.map(function (a) {
      return { artist_id: a.id, name: a.name, role: a.role };
    });
    var creditList = el("ul", { className: "items" });

    function move(index, step) {
      var target = index + step;
      if (target < 0 || target >= credits.length) return;
      var item = credits.splice(index, 1)[0];
      credits.splice(target, 0, item);
      drawCredits();
    }

    function drawCredits() {
      A.clear(creditList);
      credits.forEach(function (credit, index) {
        var roleBox = el("select", { "aria-label": "Role for " + credit.name }, ROLES.map(function (r) {
          return el("option", { value: r[0], text: r[1] });
        }));
        roleBox.value = credit.role;
        roleBox.addEventListener("change", function () { credit.role = roleBox.value; });
        creditList.appendChild(el("li", {}, [
          el("strong", { text: credit.name }),
          roleBox,
          el("button", { type: "button", className: "btn", text: "Up", onclick: function () { move(index, -1); } }),
          el("button", { type: "button", className: "btn", text: "Down", onclick: function () { move(index, 1); } }),
          el("button", {
            type: "button", className: "btn", text: "Remove",
            onclick: function () { credits.splice(index, 1); drawCredits(); },
          }),
        ]));
      });
    }
    drawCredits();

    var picker = A.artistPicker("Artist to credit");
    var newRole = el("select", { "aria-label": "Role for the new credit" }, ROLES.map(function (r) {
      return el("option", { value: r[0], text: r[1] });
    }));
    newRole.value = "featured";
    var addCredit = el("div", { className: "row-actions" }, [
      picker.node,
      newRole,
      el("button", {
        type: "button", className: "btn", text: "Add credit",
        onclick: function () {
          var chosen = picker.id();
          if (!chosen) { A.setFlash(flash, "Find and choose an artist first.", true); return; }
          credits.push({ artist_id: chosen, name: picker.name(), role: newRole.value });
          drawCredits();
        },
      }),
    ]);
    var saveCredits = el("button", {
      type: "button", className: "btn primary", text: "Save credits",
      onclick: function () {
        A.api("PATCH", "/admin/songs/" + id, {
          artists: credits.map(function (c) { return { artist_id: c.artist_id, role: c.role }; }),
        }).then(function () { again("Credits saved."); }).catch(fail);
      },
    });

    var archiveButton = el("button", {
      type: "button", className: "btn", text: archived ? "Restore song" : "Archive song",
      onclick: function () {
        if (!archived && !A.confirmAction("Archive this song? It disappears from the public site. You can restore it any time.")) return;
        A.api("POST", "/admin/songs/" + id + (archived ? "/restore" : "/archive"))
          .then(function () { again(archived ? "Song restored." : "Song archived."); }).catch(fail);
      },
    });

    A.render(container, [
      el("p", {}, [el("a", { href: "/admin/songs", text: "Back to all songs" })]),
      el("h1", { text: song.title }),
      el("p", { className: "muted" }, [
        text(creditText(song.artists) + (archived ? ". Archived: hidden from the public site. " : ". Live. ")),
        archived ? null : el("a", { href: "/songs/" + id, text: "View the public page" }),
      ]),
      flash,
      el("h2", { text: "Details" }),
      detailsForm,
      el("h2", { text: "Credits" }),
      el("p", { className: "muted", text: "The first main artist is shown first. At least one main artist is needed. If the song is on an album, that album's artist must be credited." }),
      creditList,
      addCredit,
      saveCredits,
    ].concat(A.linksSection("songs", id, song.links, again, fail)).concat([
      el("h2", { text: archived ? "Restore" : "Archive" }),
      el("p", { className: "muted", text: archived ? "Bring this song back to the public site." : "Hide this song from the public site. Nothing is deleted, so you can restore it later." }),
      archiveButton,
    ]));
  }

  A.register("songs", "Songs", function (container, id) {
    if (id) showEditor(container, id);
    else showList(container);
  });
})();