(function () {
  "use strict";

  var A = window.TrendsAdmin;
  if (!A || !A.artistPicker) return;
  var el = A.el;
  var text = A.text;

  var FILTERS = [["", "All"], ["pick", "Editor's picks"], ["excluded", "Excluded"]];
  var STATUS_LABELS = { pick: "Editor's pick", excluded: "Excluded" };

  function statusLabel(value) { return STATUS_LABELS[value] || value; }

  // ---------- the list ----------

  function showList(container) {
    var params = new URLSearchParams(window.location.search);
    var status = A.pick(params.get("status") || "", FILTERS, "");
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();

    var picker = A.artistPicker("Artist to check");
    var checkForm = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        var chosen = picker.id();
        if (!chosen) { A.setFlash(flash, "Find and choose an artist first.", true); return; }
        A.go("/admin/radar/" + chosen);
      },
    }, [
      el("strong", { text: "Check an artist" }),
      el("p", { className: "muted", text: "See why an artist is or isn't on the Radar, and make them a pick or exclude them." }),
      picker.node,
      el("div", { className: "row-actions" }, [el("button", { type: "submit", className: "btn primary", text: "Open" })]),
    ]);

    var statusBox = el("select", { name: "status", "aria-label": "Show" }, FILTERS.map(function (f) {
      return el("option", { value: f[0], text: f[1] });
    }));
    statusBox.value = status;
    var filter = el("form", { method: "get", action: "/admin/radar", className: "row-actions" }, [
      statusBox, el("button", { type: "submit", className: "btn", text: "Show" }),
    ]);

    var results = el("div");
    A.render(container, [el("h1", { text: "Radar" }), checkForm, flash, el("h2", { text: "Picks and exclusions" }), filter, results]);

    A.api("GET", "/admin/radar/entries?per_page=" + perPage + "&page=" + page + (status ? "&status=" + status : ""))
      .then(function (res) {
        if (!res.data.length) {
          A.render(results, [el("p", { className: "message", text: "No picks or exclusions yet. Artists reach the Radar by the rules alone." })]);
          return;
        }
        var rows = res.data.map(function (entry) {
          return el("li", {}, [
            el("a", { href: "/admin/radar/" + entry.artist.id, text: entry.artist.name }),
            el("span", { className: "badge", text: statusLabel(entry.status) }),
            entry.expires_at ? el("span", { className: "badge", text: "ends " + A.formatDay(entry.expires_at.slice(0, 10)) }) : null,
            entry.note ? el("span", { className: "muted", text: " " + entry.note }) : null,
          ]);
        });
        A.render(results, [
          el("ul", { className: "items" }, rows),
          A.pager("/admin/radar", { status: status }, page, perPage, res.meta.total),
        ]);
      }).catch(function (error) {
        console.error(error);
        A.setFlash(flash, A.describe(error), true);
      });
  }

  // ---------- one artist ----------

  function showArtist(container, rawId, notice) {
    var id = parseInt(rawId, 10);
    if (!(id >= 1)) {
      A.render(container, [el("p", { className: "message", text: "No artist has this id." })]);
      return;
    }
    Promise.all([
      A.api("GET", "/admin/radar/explain/" + id),
      A.api("GET", "/admin/radar/entries?per_page=100"),
    ]).then(function (results) {
      var entry = null;
      results[1].data.forEach(function (e) { if (e.artist.id === id) entry = e; });
      buildArtist(container, id, results[0].data, entry, notice);
    }).catch(function (error) {
      console.error(error);
      A.render(container, [el("p", {
        className: "message",
        text: error.status === 404 ? "No artist has this id." : A.describe(error),
      })]);
    });
  }

  function buildArtist(container, id, info, entry, notice) {
    var flash = A.flash();
    if (notice) A.setFlash(flash, notice, false);
    function again(message) { showArtist(container, id, message); }
    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    var checks = info.checks.map(function (check) {
      return el("li", {}, [
        el("span", { className: "badge", text: check.passed ? "Passed" : "Failed" }),
        el("strong", { text: " " + check.name.replace(/_/g, " ") }),
        el("span", { className: "muted", text: " " + (check.detail || "") }),
      ]);
    });
    var components = info.components.map(function (part) {
      return el("li", {}, [
        el("span", { className: "badge", text: "+" + part.points }),
        el("strong", { text: " " + part.name.replace(/_/g, " ") }),
        el("span", { className: "muted", text: " " + (part.detail || "") }),
      ]);
    });
    var inputs = info.inputs;
    function inputLine(label, value) {
      return el("li", {}, [el("strong", { text: label + ": " }), text(value === null || value === undefined ? "none" : String(value))]);
    }

    var statusBox = el("select", { name: "status", "aria-label": "Status" }, [
      el("option", { value: "pick", text: "Editor's pick (always on the Radar)" }),
      el("option", { value: "excluded", text: "Excluded (never on the Radar)" }),
    ]);
    statusBox.value = entry ? entry.status : "pick";
    var noteBox = el("input", { type: "text", name: "note", maxlength: 200, placeholder: "Public note, for example why we like them" });
    noteBox.value = entry && entry.note ? entry.note : "";
    var endBox = el("input", { type: "date", name: "expires_on" });
    endBox.value = entry && entry.expires_at ? entry.expires_at.slice(0, 10) : "";

    var form = el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        A.api("PUT", "/admin/radar/entries/" + id, {
          status: statusBox.value,
          note: noteBox.value,
          expires_on: statusBox.value === "pick" && endBox.value ? endBox.value : null,
        }).then(function () { again("Saved."); }).catch(fail);
      },
    }, [
      A.field("Status", statusBox),
      A.field("Note (shown on the public Radar for picks)", noteBox),
      A.field("Pick ends on (optional, picks only)", endBox),
      el("div", { className: "row-actions" }, [
        el("button", { type: "submit", className: "btn primary", text: entry ? "Update" : "Save" }),
        entry ? el("button", {
          type: "button", className: "btn", text: "Remove entry",
          onclick: function () {
            if (!A.confirmAction("Remove this entry? The artist goes back to the rules alone.")) return;
            A.api("DELETE", "/admin/radar/entries/" + id).then(function () { again("Entry removed."); }).catch(fail);
          },
        }) : null,
      ]),
    ]);

    var heading = info.appears
      ? "On the Radar, score " + info.score
      : "Not on the Radar" + (info.eligible ? " (score " + info.score + ", needs " + info.min_score_to_appear + ")" : "");

    A.render(container, [
      el("p", {}, [el("a", { href: "/admin/radar", text: "Back to Radar" })]),
      el("h1", { text: info.artist.name }),
      el("p", {}, [
        el("strong", { text: heading }),
        info.editors_pick ? el("span", { className: "badge", text: "Editor's pick" }) : null,
        info.artist.archived ? el("span", { className: "badge", text: "archived" }) : null,
      ]),
      info.overridden_checks && info.overridden_checks.length
        ? el("p", { className: "muted", text: "The pick overrides: " + info.overridden_checks.join(", ").replace(/_/g, " ") + "." })
        : null,
      flash,
      el("h2", { text: "Checks" }),
      el("ul", { className: "items" }, checks),
      el("h2", { text: "Points" }),
      components.length
        ? el("ul", { className: "items" }, components)
        : el("p", { className: "muted", text: "No points earned." }),
      el("h2", { text: "What the rules saw" }),
      el("ul", { className: "items" }, [
        inputLine("Debut year", inputs.debut_year),
        inputLine("Has public songs or albums", inputs.has_public_content ? "yes" : "no"),
        inputLine("Last release", inputs.last_release_date),
        inputLine("Last news story", inputs.last_update_at),
        inputLine("Listeners now", inputs.listeners_latest),
        inputLine("Listeners before", inputs.listeners_base),
        inputLine("Days between", inputs.span_days),
      ]),
      el("h2", { text: "Editor's decision" }),
      form,
    ]);
  }

  A.register("radar", "Radar", function (container, id) {
    if (id) showArtist(container, id);
    else showList(container);
  });
})();