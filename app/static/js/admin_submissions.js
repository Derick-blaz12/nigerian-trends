(function () {
  "use strict";

  var A = window.TrendsAdmin;
  var C = window.TrendsCommunity;
  if (!A || !C) return;
  var el = A.el;
  var text = A.text;

  var TABS = [["pending", "Waiting"], ["approved", "Approved"], ["rejected", "Rejected"], ["withdrawn", "Withdrawn"]];
  var PLATFORM_NAMES = {
    spotify: "Spotify", apple_music: "Apple Music", youtube: "YouTube", audiomack: "Audiomack",
    boomplay: "Boomplay", deezer: "Deezer", soundcloud: "SoundCloud", tidal: "Tidal", website: "Website",
  };

  function when(iso) {
    return iso && C.formatWhen ? C.formatWhen(iso) : iso || "";
  }

  function showSubmissions(container) {
    var params = new URLSearchParams(window.location.search);
    var status = A.pick(params.get("status"), TABS, "pending");
    var page = A.pageNumber();
    var perPage = 10;
    var flash = A.flash();
    var list = el("div");

    var tabs = el("nav", { className: "tabs", "aria-label": "Submission status" }, TABS.map(function (tab) {
      return el("a", {
        href: "/admin/submissions" + (tab[0] === "pending" ? "" : "?status=" + tab[0]),
        className: tab[0] === status ? "btn primary" : "btn",
        text: tab[1],
      });
    }));

    A.render(container, [
      el("h1", { text: "Artist submissions" }),
      el("p", { className: "muted", text: "Members send these to be listed. Check the details, then approve to create the artist or reject with a reason they can read." }),
      tabs,
      flash,
      list,
    ]);

    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    function detail(label, value) {
      if (!value) return null;
      return el("p", {}, [el("strong", { text: label + ": " }), text(String(value))]);
    }

    function card(item) {
      var parts = [
        el("p", {}, [
          el("strong", { text: item.name }),
          el("span", { className: "badge", text: item.status }),
          text(" from " + item.username + " "),
          el("span", { className: "muted", text: when(item.created_at) }),
        ]),
      ];
      if (item.photo_url) {
        parts.push(el("img", { src: item.photo_url, alt: "Photo of " + item.name, width: 120, height: 120, loading: "lazy" }));
        parts.push(el("p", { className: "muted", text: item.photo_rights_confirmed ? "The member confirmed they have the rights to this photo." : "Rights not confirmed." }));
      } else {
        parts.push(el("p", { className: "muted", text: "No photo." }));
      }
      parts.push(detail("City", item.origin_city));
      parts.push(detail("Started", item.debut_year));
      parts.push(detail("Genres", (item.genres || []).join(", ")));
      parts.push(detail("Bio", item.bio));
      parts.push(detail("Note to editors", item.note));

      if (item.links.length) {
        parts.push(el("p", {}, [el("strong", { text: "Links:" })]));
        parts.push(el("ul", { className: "items" }, item.links.map(function (link) {
          return el("li", {}, [
            text((PLATFORM_NAMES[link.platform] || link.platform) + ": "),
            el("a", { href: link.url, target: "_blank", rel: "noopener noreferrer", text: link.url }),
          ]);
        })));
      }
      if (item.releases.length) {
        parts.push(el("p", {}, [el("strong", { text: "Releases:" })]));
        parts.push(el("ul", { className: "items" }, item.releases.map(function (release) {
          var line = release.title + " (" + release.kind + (release.release_date ? ", " + release.release_date : "") + ")";
          return el("li", { text: line });
        })));
      }
      if (item.review_note) parts.push(detail("Review note", item.review_note));
      if (item.status === "approved" && item.artist_slug) {
        parts.push(el("p", {}, [el("a", { href: "/artists/" + item.artist_slug, text: "Open the artist page" })]));
      }

      if (item.status === "pending") {
        var noteBox = el("input", { type: "text", maxlength: 500, placeholder: "Reason (required to reject)", "aria-label": "Reason for rejecting" });
        parts.push(el("div", { className: "row-actions" }, [
          el("button", {
            type: "button", className: "btn primary", text: "Approve",
            onclick: function () {
              if (!A.confirmAction("Approve " + item.name + "? This creates the artist and everything they listed.")) return;
              A.api("POST", "/admin/submissions/" + item.id + "/approve", {}).then(function (res) {
                var warnings = res.data.warnings || [];
                load(warnings.length
                  ? "Approved, but some items were skipped: " + warnings.join(" | ")
                  : "Approved. The artist is now live.");
              }).catch(fail);
            },
          }),
          noteBox,
          el("button", {
            type: "button", className: "btn", text: "Reject",
            onclick: function () {
              var note = noteBox.value.trim();
              if (!note) { A.setFlash(flash, "Write a short reason first, so the member can fix it.", true); return; }
              A.api("POST", "/admin/submissions/" + item.id + "/reject", { note: note })
                .then(function () { load("Rejected. The member can see your reason."); }).catch(fail);
            },
          }),
        ]));
      }
      return el("li", {}, parts);
    }

    function load(message) {
      A.api("GET", "/admin/submissions?status=" + status + "&per_page=" + perPage + "&page=" + page).then(function (res) {
        if (message) A.setFlash(flash, message, false);
        if (!res.data.length) {
          A.render(list, [el("p", { className: "message", text: "Nothing here." })]);
          return;
        }
        A.render(list, [
          el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " submission" : " submissions") }),
          el("ul", { className: "items" }, res.data.map(card)),
          A.pager("/admin/submissions", status === "pending" ? {} : { status: status }, page, perPage, res.meta.total),
        ]);
      }).catch(function (error) {
        console.error(error);
        fail(error);
      });
    }
    load();
  }

  A.register("submissions", "Submissions", function (container) { showSubmissions(container); });
})();