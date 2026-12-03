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
  var STATUSES = [["active", "Active"], ["archived", "Archived"], ["all", "All"]];
  var MAX_IMAGE_BYTES = 5 * 1024 * 1024;

  function platformLabel(value) {
    for (var i = 0; i < PLATFORMS.length; i++) {
      if (PLATFORMS[i][0] === value) return PLATFORMS[i][1];
    }
    return value;
  }

  function field(label, control) {
    return el("label", {}, [text(label), control]);
  }

  // ---------- the list ----------

  function showList(container) {
    var params = new URLSearchParams(window.location.search);
    var q = (params.get("q") || "").trim();
    var status = A.pick(params.get("status"), STATUSES, "active");
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();

    var searchBox = el("input", { type: "search", name: "q", maxlength: 100, placeholder: "Search by name", "aria-label": "Search artists" });
    searchBox.value = q;
    var statusBox = el("select", { name: "status", "aria-label": "Show" }, STATUSES.map(function (s) {
      return el("option", { value: s[0], text: s[1] });
    }));
    statusBox.value = status;
    var filter = el("form", { method: "get", action: "/admin/artists", className: "row-actions" }, [
      searchBox, statusBox, el("button", { type: "submit", className: "btn", text: "Search" }),
    ]);

    var nameBox = el("input", { type: "text", name: "name", required: "", maxlength: 200, placeholder: "New artist name", "aria-label": "New artist name" });
    var create = el("form", {
      className: "row-actions",
      onsubmit: function (event) {
        event.preventDefault();
        A.api("POST", "/admin/artists", { name: nameBox.value })
          .then(function (res) { A.go("/admin/artists/" + res.data.id); })
          .catch(function (error) { A.setFlash(flash, A.describe(error), true); });
      },
    }, [nameBox, el("button", { type: "submit", className: "btn primary", text: "Add artist" })]);

    var results = el("div");
    A.render(container, [el("h1", { text: "Artists" }), create, flash, filter, results]);

    var url = "/admin/artists?per_page=" + perPage + "&page=" + page + "&status=" + status +
      (q ? "&q=" + encodeURIComponent(q) : "");
    A.api("GET", url).then(function (res) {
      if (!res.data.length) {
        A.render(results, [el("p", { className: "message", text: "No artists found." })]);
        return;
      }
      var rows = res.data.map(function (artist) {
        var genres = artist.genres.map(function (g) { return g.name; }).join(", ");
        return el("li", {}, [
          el("a", { href: "/admin/artists/" + artist.id, text: artist.name }),
          artist.archived_at ? el("span", { className: "badge", text: "archived" }) : null,
          artist.origin_city ? el("span", { className: "badge", text: artist.origin_city }) : null,
          genres ? el("span", { className: "badge", text: genres }) : null,
        ]);
      });
      A.render(results, [
        el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " artist" : " artists") }),
        el("ul", { className: "items" }, rows),
        A.pager("/admin/artists", { q: q, status: status }, page, perPage, res.meta.total),
      ]);
    }).catch(function (error) {
      console.error(error);
      A.setFlash(flash, A.describe(error), true);
    });
  }

  // ---------- one artist ----------

  function catalogueRows(items, section, badgesOf) {
    return items.map(function (item) {
      var label = A.has(section)
        ? el("a", { href: "/admin/" + section + "/" + item.id, text: item.title })
        : el("span", { text: item.title });
      var badges = badgesOf(item).filter(Boolean).map(function (b) {
        return el("span", { className: "badge", text: b });
      });
      return el("li", {}, [label].concat(badges));
    });
  }

  function showEditor(container, rawId, notice) {
    var id = parseInt(rawId, 10);
    if (!(id >= 1)) {
      A.render(container, [el("p", { className: "message", text: "No artist has this id." })]);
      return;
    }
    Promise.all([A.api("GET", "/admin/artists/" + id), A.genres()]).then(function (results) {
      buildEditor(container, id, results[0].data, results[1], notice);
    }).catch(function (error) {
      console.error(error);
      A.render(container, [el("p", {
        className: "message",
        text: error.status === 404 ? "No artist has this id." : A.describe(error),
      })]);
    });
  }

  function buildEditor(container, id, artist, genres, notice) {
    var flash = A.flash();
    if (notice) A.setFlash(flash, notice, false);
    var archived = !!artist.archived_at;

    function again(message) { showEditor(container, id, message); }
    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    // --- details ---
    var nameBox = el("input", { type: "text", name: "name", required: "", maxlength: 200 });
    nameBox.value = artist.name;
    var bioBox = el("textarea", { name: "bio", rows: 6, maxlength: 5000 });
    bioBox.value = artist.bio || "";
    var cityBox = el("input", { type: "text", name: "origin_city", maxlength: 100 });
    cityBox.value = artist.origin_city || "";
    var yearBox = el("input", { type: "number", name: "debut_year", min: 1950, max: 2100 });
    yearBox.value = artist.debut_year || "";

    var boxes = [];
    var grid = el("div", { className: "genre-grid" });
    var selected = {};
    artist.genres.forEach(function (g) { selected[g.slug] = true; });
    function addBox(genre, checked) {
      var input = el("input", { type: "checkbox", name: "genres", value: genre.slug });
      input.checked = checked;
      boxes.push({ slug: genre.slug, input: input });
      grid.appendChild(el("label", { className: "toggle" }, [input, el("span", { text: genre.name })]));
    }
    genres.forEach(function (g) { addBox(g, !!selected[g.slug]); });

    var detailsForm = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        var year = yearBox.value.trim();
        A.api("PATCH", "/admin/artists/" + id, {
          name: nameBox.value,
          bio: bioBox.value,
          origin_city: cityBox.value,
          debut_year: year === "" ? null : parseInt(year, 10),
          genres: boxes.filter(function (b) { return b.input.checked; }).map(function (b) { return b.slug; }),
        }).then(function () { again("Saved."); }).catch(fail);
      },
    }, [
      field("Name", nameBox),
      field("Biography", bioBox),
      field("Home city", cityBox),
      field("Debut year", yearBox),
      el("div", {}, [el("strong", { text: "Genres" }), grid]),
      el("div", { className: "row-actions" }, [el("button", { type: "submit", className: "btn primary", text: "Save changes" })]),
    ]);

    var newGenreBox = el("input", { type: "text", name: "new_genre", maxlength: 60, placeholder: "Add a new genre", "aria-label": "New genre" });
    var newGenreRow = el("div", { className: "row-actions" }, [
      newGenreBox,
      el("button", {
        type: "button", className: "btn", text: "Add genre",
        onclick: function () {
          var name = newGenreBox.value.trim();
          if (!name) return;
          A.api("POST", "/admin/genres", { name: name }).then(function (res) {
            addBox(res.data, true);
            newGenreBox.value = "";
            A.setFlash(flash, "Genre added and ticked. Remember to save your changes.", false);
          }).catch(fail);
        },
      }),
    ]);

    // --- photo ---
    var hasImage = artist.image_url && artist.image_url.charAt(0) === "/" && artist.image_url.charAt(1) !== "/";
    var fileBox = el("input", { type: "file", name: "image", accept: "image/jpeg,image/png,image/webp", "aria-label": "Artist photo" });
    var photoRow = el("div", { className: "row-actions" }, [
      fileBox,
      el("button", {
        type: "button", className: "btn", text: hasImage ? "Replace photo" : "Upload photo",
        onclick: function () {
          var file = fileBox.files && fileBox.files[0];
          if (!file) { A.setFlash(flash, "Choose a photo first.", true); return; }
          if (file.size > MAX_IMAGE_BYTES) { A.setFlash(flash, "That photo is over 5 MB. Choose a smaller one.", true); return; }
          var form = new FormData();
          form.append("image", file);
          A.upload("/admin/artists/" + id + "/image", form).then(function () { again("Photo saved."); }).catch(fail);
        },
      }),
      hasImage ? el("button", {
        type: "button", className: "btn", text: "Remove photo",
        onclick: function () {
          if (!A.confirmAction("Remove this photo?")) return;
          A.api("DELETE", "/admin/artists/" + id + "/image").then(function () { again("Photo removed."); }).catch(fail);
        },
      }) : null,
    ]);

    // --- listening links ---
    var linkRows = artist.links.map(function (link) {
      return el("li", {}, [
        el("span", { className: "badge", text: platformLabel(link.platform) }),
        el("span", { text: link.url }),
        el("button", {
          type: "button", className: "btn", text: "Remove",
          onclick: function () {
            A.api("DELETE", "/admin/links/" + link.id).then(function () { again("Link removed."); }).catch(fail);
          },
        }),
      ]);
    });
    var platformBox = el("select", { name: "platform", "aria-label": "Platform" }, PLATFORMS.map(function (p) {
      return el("option", { value: p[0], text: p[1] });
    }));
    var urlBox = el("input", { type: "url", name: "url", required: "", maxlength: 500, placeholder: "https://", "aria-label": "Link address" });
    var addLinkForm = el("form", {
      className: "row-actions",
      onsubmit: function (event) {
        event.preventDefault();
        A.api("POST", "/admin/artists/" + id + "/links", { platform: platformBox.value, url: urlBox.value })
          .then(function () { again("Link added."); }).catch(fail);
      },
    }, [platformBox, urlBox, el("button", { type: "submit", className: "btn", text: "Add link" })]);

    // --- archive or restore ---
    var archiveButton = el("button", {
      type: "button", className: "btn", text: archived ? "Restore artist" : "Archive artist",
      onclick: function () {
        if (!archived && !A.confirmAction("Archive this artist? They and their songs disappear from the public site. You can restore them any time.")) return;
        A.api("POST", "/admin/artists/" + id + (archived ? "/restore" : "/archive"))
          .then(function () { again(archived ? "Artist restored." : "Artist archived."); }).catch(fail);
      },
    });

    var albums = artist.albums;
    var songs = artist.songs;
    A.render(container, [
      el("p", {}, [el("a", { href: "/admin/artists", text: "Back to all artists" })]),
      el("h1", { text: artist.name }),
      el("p", { className: "muted" }, [
        text(archived ? "Archived: hidden from the public site. " : "Live. "),
        archived ? null : el("a", { href: "/artists/" + encodeURIComponent(artist.slug), text: "View the public page" }),
      ]),
      flash,
      el("h2", { text: "Details" }),
      detailsForm,
      newGenreRow,
      el("h2", { text: "Photo" }),
      hasImage
        ? el("img", { className: "portrait", src: artist.image_url, alt: artist.name })
        : el("p", { className: "muted", text: "No photo yet. Photos are resized and cleaned automatically (JPEG, PNG or WebP, up to 5 MB, at least 200 pixels wide)." }),
      photoRow,
      el("h2", { text: "Listening links" }),
      linkRows.length
        ? el("ul", { className: "items" }, linkRows)
        : el("p", { className: "muted", text: "No links yet." }),
      addLinkForm,
      el("h2", { text: "Albums and EPs" }),
      albums.length
        ? el("ul", { className: "items" }, catalogueRows(albums, "albums", function (a) {
            return [a.album_type, A.formatDay(a.release_date), a.archived_at ? "archived" : ""];
          }))
        : el("p", { className: "muted", text: "No albums or EPs yet." }),
      el("h2", { text: "Songs" }),
      songs.length
        ? el("ul", { className: "items" }, catalogueRows(songs, "songs", function (s) {
            return [s.role !== "primary" ? s.role : "", A.formatDay(s.release_date), s.archived_at ? "archived" : ""];
          }))
        : el("p", { className: "muted", text: "No songs yet." }),
      el("h2", { text: archived ? "Restore" : "Archive" }),
      el("p", { className: "muted", text: archived ? "Bring this artist and their songs back to the public site." : "Hide this artist and their songs from the public site. Nothing is deleted, so you can restore them later." }),
      archiveButton,
    ]);
  }

  A.register("artists", "Artists", function (container, id) {
    if (id) showEditor(container, id);
    else showList(container);
  });
})();