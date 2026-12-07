(function () {
  "use strict";

  var A = window.TrendsAdmin;
  if (!A || !A.artistPicker) return;
  var el = A.el;
  var text = A.text;

  var TYPES = [["album", "Album"], ["ep", "EP"], ["single", "Single"], ["mixtape", "Mixtape"]];
  var STATUSES = [["active", "Active"], ["archived", "Archived"], ["all", "All"]];

  function typeLabel(value) {
    for (var i = 0; i < TYPES.length; i++) {
      if (TYPES[i][0] === value) return TYPES[i][1];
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
    var artistId = parseInt(params.get("artist_id"), 10);
    if (!(artistId >= 1)) artistId = null;
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();

    var searchBox = el("input", { type: "search", name: "q", maxlength: 100, placeholder: "Search by title", "aria-label": "Search albums" });
    searchBox.value = q;
    var statusBox = el("select", { name: "status", "aria-label": "Show" }, STATUSES.map(function (s) {
      return el("option", { value: s[0], text: s[1] });
    }));
    statusBox.value = status;
    var filterParts = [searchBox, statusBox];
    if (artistId) filterParts.push(el("input", { type: "hidden", name: "artist_id", value: String(artistId) }));
    filterParts.push(el("button", { type: "submit", className: "btn", text: "Search" }));
    var filter = el("form", { method: "get", action: "/admin/albums", className: "row-actions" }, filterParts);

    var picker = A.artistPicker("Artist for the new album");
    var titleBox = el("input", { type: "text", name: "title", required: "", maxlength: 200, placeholder: "New album title", "aria-label": "New album title" });
    var typeBox = el("select", { name: "album_type", "aria-label": "Type" }, TYPES.map(function (t) {
      return el("option", { value: t[0], text: t[1] });
    }));
    var create = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        var chosen = picker.id();
        if (!chosen) { A.setFlash(flash, "Find and choose the artist first.", true); return; }
        A.api("POST", "/admin/albums", { artist_id: chosen, title: titleBox.value, album_type: typeBox.value })
          .then(function (res) { A.go("/admin/albums/" + res.data.id); })
          .catch(function (error) { A.setFlash(flash, A.describe(error), true); });
      },
    }, [
      el("strong", { text: "Add an album" }),
      picker.node,
      el("div", { className: "row-actions" }, [
        titleBox, typeBox, el("button", { type: "submit", className: "btn primary", text: "Add album" }),
      ]),
    ]);

    var results = el("div");
    A.render(container, [el("h1", { text: "Albums" }), create, flash, filter, results]);

    var url = "/admin/albums?per_page=" + perPage + "&page=" + page + "&status=" + status +
      (q ? "&q=" + encodeURIComponent(q) : "") + (artistId ? "&artist_id=" + artistId : "");
    A.api("GET", url).then(function (res) {
      if (!res.data.length) {
        A.render(results, [el("p", { className: "message", text: "No albums found." })]);
        return;
      }
      var rows = res.data.map(function (album) {
        return el("li", {}, [
          el("a", { href: "/admin/albums/" + album.id, text: album.title }),
          el("span", { className: "muted", text: " by " + album.artist.name }),
          el("span", { className: "badge", text: typeLabel(album.album_type) }),
          album.release_date ? el("span", { className: "badge", text: A.formatDay(album.release_date) }) : null,
          album.archived_at ? el("span", { className: "badge", text: "archived" }) : null,
        ]);
      });
      A.render(results, [
        el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " album" : " albums") }),
        el("ul", { className: "items" }, rows),
        A.pager("/admin/albums", { q: q, status: status, artist_id: artistId }, page, perPage, res.meta.total),
      ]);
    }).catch(function (error) {
      console.error(error);
      A.setFlash(flash, A.describe(error), true);
    });
  }

  // ---------- one album ----------

  function showEditor(container, rawId, notice) {
    var id = parseInt(rawId, 10);
    if (!(id >= 1)) {
      A.render(container, [el("p", { className: "message", text: "No album has this id." })]);
      return;
    }
    A.api("GET", "/admin/albums/" + id).then(function (res) {
      buildEditor(container, id, res.data, notice);
    }).catch(function (error) {
      console.error(error);
      A.render(container, [el("p", {
        className: "message",
        text: error.status === 404 ? "No album has this id." : A.describe(error),
      })]);
    });
  }

  function buildEditor(container, id, album, notice) {
    var flash = A.flash();
    if (notice) A.setFlash(flash, notice, false);
    var archived = !!album.archived_at;

    function again(message) { showEditor(container, id, message); }
    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    var titleBox = el("input", { type: "text", name: "title", required: "", maxlength: 200 });
    titleBox.value = album.title;
    var typeBox = el("select", { name: "album_type" }, TYPES.map(function (t) {
      return el("option", { value: t[0], text: t[1] });
    }));
    typeBox.value = album.album_type;
    var dateBox = el("input", { type: "date", name: "release_date" });
    dateBox.value = album.release_date || "";

    var detailsForm = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        A.api("PATCH", "/admin/albums/" + id, {
          title: titleBox.value,
          album_type: typeBox.value,
          release_date: dateBox.value || null,
        }).then(function () { again("Saved."); }).catch(fail);
      },
    }, [
      A.field("Title", titleBox),
      A.field("Type", typeBox),
      A.field("Release date", dateBox),
      el("div", { className: "row-actions" }, [el("button", { type: "submit", className: "btn primary", text: "Save changes" })]),
    ]);

    // --- tracklist ---
    var trackRows = album.tracks.map(function (track) {
      var label = A.has("songs")
        ? el("a", { href: "/admin/songs/" + track.id, text: track.title })
        : el("span", { text: track.title });
      return el("li", {}, [
        el("span", { className: "badge", text: track.track_number ? "#" + track.track_number : "no number" }),
        label,
        el("span", { className: "muted", text: " " + creditText(track.artists) }),
        track.duration_seconds ? el("span", { className: "badge", text: A.formatDuration(track.duration_seconds) }) : null,
        track.archived_at ? el("span", { className: "badge", text: "archived" }) : null,
      ]);
    });

    var addSong = null;
    if (!archived && A.has("songs")) {
      var songTitle = el("input", { type: "text", name: "song_title", required: "", maxlength: 200, placeholder: "Song title", "aria-label": "Song title" });
      var songTrack = el("input", { type: "number", name: "track_number", min: 1, max: 200, placeholder: "Track no.", "aria-label": "Track number" });
      addSong = el("form", {
        className: "row-actions",
        onsubmit: function (event) {
          event.preventDefault();
          var body = {
            title: songTitle.value,
            album_id: id,
            artists: [{ artist_id: album.artist.id, role: "primary" }],
          };
          if (songTrack.value.trim() !== "") body.track_number = parseInt(songTrack.value, 10);
          if (album.release_date) body.release_date = album.release_date;
          A.api("POST", "/admin/songs", body)
            .then(function (res) { A.go("/admin/songs/" + res.data.id); }).catch(fail);
        },
      }, [songTitle, songTrack, el("button", { type: "submit", className: "btn", text: "Add song to this album" })]);
    }

    var archiveButton = el("button", {
      type: "button", className: "btn", text: archived ? "Restore album" : "Archive album",
      onclick: function () {
        if (!archived && !A.confirmAction("Archive this album? It disappears from the public site. You can restore it any time.")) return;
        A.api("POST", "/admin/albums/" + id + (archived ? "/restore" : "/archive"))
          .then(function () { again(archived ? "Album restored." : "Album archived."); }).catch(fail);
      },
    });

    A.render(container, [
      el("p", {}, [el("a", { href: "/admin/albums", text: "Back to all albums" })]),
      el("h1", { text: album.title }),
      el("p", { className: "muted" }, [
        text("By "),
        A.has("artists")
          ? el("a", { href: "/admin/artists/" + album.artist.id, text: album.artist.name })
          : text(album.artist.name),
        text(archived ? ". Archived: hidden from the public site. " : ". Live. "),
        archived ? null : el("a", { href: "/albums/" + id, text: "View the public page" }),
      ]),
      flash,
      el("h2", { text: "Details" }),
      detailsForm,
      el("h2", { text: "Tracklist" }),
      trackRows.length
        ? el("ul", { className: "items" }, trackRows)
        : el("p", { className: "muted", text: "No songs on this album yet." }),
      addSong,
    ].concat(A.linksSection("albums", id, album.links, again, fail)).concat([
      el("h2", { text: archived ? "Restore" : "Archive" }),
      el("p", { className: "muted", text: archived ? "Bring this album back to the public site." : "Hide this album from the public site. Nothing is deleted, so you can restore it later." }),
      archiveButton,
    ]));
  }

  A.register("albums", "Albums", function (container, id) {
    if (id) showEditor(container, id);
    else showList(container);
  });
})();