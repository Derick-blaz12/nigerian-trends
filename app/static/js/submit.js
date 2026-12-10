(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C || document.body.dataset.page !== "submit") return;
  var el = C.el;
  var text = C.text;

  var PLATFORMS = [
    ["spotify", "Spotify"], ["apple_music", "Apple Music"], ["youtube", "YouTube"],
    ["audiomack", "Audiomack"], ["boomplay", "Boomplay"], ["deezer", "Deezer"],
    ["soundcloud", "SoundCloud"], ["tidal", "Tidal"], ["website", "Website"],
  ];
  var KINDS = [["song", "Song"], ["ep", "EP"], ["album", "Album"]];
  var STATUS_TEXT = {
    pending: "Waiting for review",
    approved: "Approved",
    rejected: "Not approved",
    withdrawn: "Withdrawn",
  };
  var MAX_IMAGE_BYTES = 5 * 1024 * 1024;
  var MAX_LINKS = 10;
  var MAX_RELEASES = 10;

  function field(label, control, hint) {
    return el("label", {}, [text(label), control, hint ? el("small", { className: "muted", text: hint }) : null]);
  }

  function options(list) {
    return list.map(function (item) { return el("option", { value: item[0], text: item[1] }); });
  }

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

  function photoProblem(file) {
    if (!file) return "Choose a photo first.";
    if (file.size > MAX_IMAGE_BYTES) return "That photo is too big. Keep it under 5 MB.";
    return "";
  }

  // ---------- the photo box (used on the form and on waiting submissions) ----------

  function photoBox() {
    var file = el("input", { type: "file", accept: "image/jpeg,image/png,image/webp", "aria-label": "Artist photo" });
    var rights = el("input", { type: "checkbox" });
    var rightsLabel = el("label", { className: "check" }, [
      rights,
      text(" This photo is mine, or I have permission to use it on this site."),
    ]);
    return { file: file, rights: rights, nodes: [
      field("Artist photo (optional, JPG, PNG or WebP, up to 5 MB)", file),
      rightsLabel,
    ] };
  }

  function sendPhoto(submissionId, box) {
    var chosen = box.file.files && box.file.files[0];
    var problem = photoProblem(chosen);
    if (problem) return Promise.reject(new Error(problem));
    if (!box.rights.checked) return Promise.reject(new Error("Tick the box to confirm the photo is yours."));
    var data = new FormData();
    data.append("image", chosen);
    data.append("rights_confirmed", "true");
    return upload("/me/submissions/" + submissionId + "/photo", data);
  }

  // ---------- one row in a repeating list ----------

  function repeater(title, max, makeRow, startRows, addLabel) {
    var holder = el("div");
    var rows = [];
    var addButton = el("button", { type: "button", className: "btn", text: addLabel });

    function add() {
      var row = makeRow();
      rows.push(row);
      holder.appendChild(row.node);
      addButton.disabled = rows.length >= max;
    }
    addButton.addEventListener("click", add);
    for (var i = 0; i < startRows; i++) add();

    return {
      node: el("fieldset", {}, [el("legend", { text: title }), holder, addButton]),
      values: function () {
        return rows.map(function (row) { return row.value(); }).filter(function (value) { return value; });
      },
    };
  }

  function linkRow() {
    var platform = el("select", { "aria-label": "Platform" }, options(PLATFORMS));
    var url = el("input", { type: "url", maxlength: 500, placeholder: "https://...", "aria-label": "Link" });
    return {
      node: el("div", { className: "row-actions" }, [platform, url]),
      value: function () {
        var address = url.value.trim();
        return address ? { platform: platform.value, url: address } : null;
      },
    };
  }

  function releaseRow() {
    var title = el("input", { type: "text", maxlength: 200, placeholder: "Title", "aria-label": "Release title" });
    var kind = el("select", { "aria-label": "Kind" }, options(KINDS));
    var day = el("input", { type: "date", "aria-label": "Release date" });
    return {
      node: el("div", { className: "row-actions" }, [title, kind, day]),
      value: function () {
        var name = title.value.trim();
        if (!name) return null;
        return { title: name, kind: kind.value, release_date: day.value || null };
      },
    };
  }

  // ---------- the form ----------

  function form(genreList, done) {
    var flash = el("p", { className: "flash", role: "status" });
    var name = el("input", { type: "text", maxlength: 200, required: true, "aria-label": "Artist or group name" });
    var city = el("input", { type: "text", maxlength: 100 });
    var year = el("input", { type: "number", min: 1950, max: 2100 });
    var bio = el("textarea", { maxlength: 2000 });
    var note = el("textarea", { maxlength: 1000 });
    var photo = photoBox();
    var boxes = genreList.map(function (genre) {
      var box = el("input", { type: "checkbox", value: genre.slug });
      return { box: box, node: el("label", { className: "check" }, [box, text(" " + genre.name)]) };
    });
    var links = repeater("Where people can listen", MAX_LINKS, linkRow, 2, "Add another link");
    var releases = repeater("Music you have out (up to 10)", MAX_RELEASES, releaseRow, 2, "Add another release");
    var send = el("button", { type: "submit", className: "btn primary", text: "Send for review" });

    var element = el("form", { className: "stack", novalidate: true }, [
      el("h2", { text: "Tell us about the artist" }),
      flash,
      field("Artist or group name", name),
      field("Home city", city),
      field("Year you started making music", year),
      field("Short bio", bio, "A few lines in your own words."),
      el("fieldset", {}, [el("legend", { text: "Genres" }), el("div", { className: "chips" }, boxes.map(function (b) { return b.node; }))]),
      links.node,
      releases.node,
      el("fieldset", {}, [el("legend", { text: "Photo" })].concat(photo.nodes)),
      field("Anything the editors should know? (optional)", note),
      send,
    ]);

    element.addEventListener("submit", function (event) {
      event.preventDefault();
      var body = {
        name: name.value.trim(),
        genres: boxes.filter(function (b) { return b.box.checked; }).map(function (b) { return b.box.value; }),
        links: links.values(),
        releases: releases.values(),
      };
      if (city.value.trim()) body.origin_city = city.value.trim();
      if (year.value) body.debut_year = parseInt(year.value, 10);
      if (bio.value.trim()) body.bio = bio.value.trim();
      if (note.value.trim()) body.note = note.value.trim();
      if (!body.name) {
        C.setFlash(flash, "Please enter the artist's name.", true);
        return;
      }
      var wantsPhoto = !!(photo.file.files && photo.file.files[0]);
      if (wantsPhoto) {
        var problem = photoProblem(photo.file.files[0]);
        if (problem) { C.setFlash(flash, problem, true); return; }
        if (!photo.rights.checked) {
          C.setFlash(flash, "Tick the box to confirm the photo is yours.", true);
          return;
        }
      }
      send.disabled = true;
      C.api("POST", "/me/submissions", body).then(function (res) {
        if (!wantsPhoto) return done("Thanks. Your submission is with our editors.");
        return sendPhoto(res.data.id, photo).then(function () {
          done("Thanks. Your submission is with our editors.");
        }).catch(function (error) {
          done("Your submission was sent, but the photo did not upload: " + C.describe(error) + " You can add it below.", true);
        });
      }).catch(function (error) {
        send.disabled = false;
        C.setFlash(flash, C.describe(error), true);
      });
    });
    return element;
  }

  // ---------- the member's submissions ----------

  function card(item, reload) {
    var flash = el("p", { className: "flash", role: "status" });
    var parts = [
      el("p", {}, [
        el("strong", { text: item.name }),
        el("span", { className: "badge", text: STATUS_TEXT[item.status] || item.status }),
        el("span", { className: "muted", text: " " + C.formatWhen(item.created_at) }),
      ]),
    ];
    if (item.photo_url) {
      parts.push(el("img", { src: item.photo_url, alt: "Photo for " + item.name, width: 96, height: 96, loading: "lazy" }));
    }
    if (item.status === "approved" && item.artist_slug) {
      parts.push(el("p", {}, [el("a", { href: "/artists/" + item.artist_slug, text: "See your artist page" })]));
    }
    if (item.status === "rejected" && item.review_note) {
      parts.push(el("p", {}, [el("strong", { text: "Editor's note: " }), text(item.review_note)]));
      parts.push(el("p", { className: "muted", text: "You can fix this and send a new submission." }));
    }
    if (item.status === "pending") {
      var photo = photoBox();
      var addPhoto = el("button", { type: "button", className: "btn", text: item.photo_url ? "Replace photo" : "Add photo" });
      addPhoto.addEventListener("click", function () {
        sendPhoto(item.id, photo).then(function () { reload("Photo added."); })
          .catch(function (error) { C.setFlash(flash, C.describe(error), true); });
      });
      var withdraw = el("button", { type: "button", className: "btn", text: "Withdraw" });
      withdraw.addEventListener("click", function () {
        if (!window.confirm("Withdraw this submission?")) return;
        C.api("POST", "/me/submissions/" + item.id + "/withdraw", {})
          .then(function () { reload("Submission withdrawn."); })
          .catch(function (error) { C.setFlash(flash, C.describe(error), true); });
      });
      parts.push(el("div", { className: "stack" }, photo.nodes.concat([el("div", { className: "row-actions" }, [addPhoto, withdraw])])));
    }
    parts.push(flash);
    return el("li", {}, parts);
  }

  function page(message, isError) {
    return Promise.all([C.api("GET", "/me/submissions"), C.api("GET", "/genres?per_page=100")]).then(function (results) {
      var items = results[0].data;
      var waiting = items.some(function (item) { return item.status === "pending"; });
      var flash = el("p", { className: "flash", role: "status" });
      if (message) C.setFlash(flash, message, !!isError);

      var nodes = [
        el("h1", { text: "List your music" }),
        el("p", { className: "muted", text: "Make music and want to be found? Tell us about yourself. An editor checks every submission before anything goes live." }),
        flash,
      ];
      if (items.length) {
        nodes.push(el("h2", { text: "Your submissions" }));
        nodes.push(el("ul", { className: "items" }, items.map(function (item) { return card(item, page); })));
      }
      if (waiting) {
        nodes.push(el("p", { className: "message", text: "You have a submission waiting for review. You can send another once it has been decided." }));
      } else {
        nodes.push(form(results[1].data, page));
      }
      C.show(nodes);
    });
  }

  C.ready.then(function () {
    if (!C.currentUser()) {
      var note = el("p", { className: "flash" });
      C.promptLogin(note, "Log in or sign up to list your music.");
      C.show([el("h1", { text: "List your music" }), note]);
      return;
    }
    page().catch(function (error) {
      console.error(error);
      C.showMessage(C.describe(error));
    });
  });
})();