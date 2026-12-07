(function () {
  "use strict";

  var A = window.TrendsAdmin;
  var C = window.TrendsCommunity;
  if (!A || !C) return;
  var el = A.el;
  var text = A.text;

  var TABS = [["pending", "Pending"], ["confirmed", "Confirmed"], ["rejected", "Rejected"]];

  function when(iso) {
    return iso && C.formatWhen ? C.formatWhen(iso) : iso || "";
  }

  // ---------- matches ----------

  function showMatches(container) {
    var params = new URLSearchParams(window.location.search);
    var status = A.pick(params.get("status"), TABS, "pending");
    var page = A.pageNumber();
    var perPage = 10;
    var flash = A.flash();
    var list = el("div");

    var tabs = el("nav", { className: "tabs", "aria-label": "Match status" }, TABS.map(function (tab) {
      return el("a", {
        href: "/admin/matches" + (tab[0] === "pending" ? "" : "?status=" + tab[0]),
        className: tab[0] === status ? "btn primary" : "btn",
        text: tab[1],
      });
    }));

    A.render(container, [
      el("h1", { text: "Artist matches" }),
      el("p", { className: "muted", text: "When the importer isn't sure it found the right MusicBrainz artist, it asks you. Open the MusicBrainz page, compare, then confirm or reject." }),
      tabs,
      flash,
      list,
    ]);

    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    function card(item) {
      var cand = item.candidate;
      var facts = [];
      if (cand.country) facts.push(cand.country);
      if (cand.begin_year) facts.push("started " + cand.begin_year);
      if (cand.disambiguation) facts.push(cand.disambiguation);
      var actions = null;
      if (item.status === "pending") {
        actions = el("div", { className: "row-actions" }, [
          el("button", {
            type: "button", className: "btn primary", text: "Confirm match",
            onclick: function () {
              A.api("POST", "/admin/match-candidates/" + item.id + "/confirm", {})
                .then(function () { load("Match confirmed. The next import will pull in their details."); }).catch(fail);
            },
          }),
          el("button", {
            type: "button", className: "btn", text: "Reject",
            onclick: function () {
              A.api("POST", "/admin/match-candidates/" + item.id + "/reject", {})
                .then(function () { load("Match rejected."); }).catch(fail);
            },
          }),
        ]);
      }
      return el("li", {}, [
        el("p", {}, [
          el("strong", { text: "Our artist: " }),
          el("a", { href: "/admin/artists/" + item.artist.id, text: item.artist.name }),
          el("span", { className: "badge", text: "score " + item.score }),
        ]),
        el("p", {}, [
          el("strong", { text: "MusicBrainz says: " }),
          text(cand.name + (facts.length ? " (" + facts.join(", ") + ") " : " ")),
          el("a", { href: cand.url, target: "_blank", rel: "noopener noreferrer", text: "Open on MusicBrainz" }),
        ]),
        actions,
      ]);
    }

    function load(message) {
      A.api("GET", "/admin/match-candidates?status=" + status + "&per_page=" + perPage + "&page=" + page).then(function (res) {
        if (message) A.setFlash(flash, message, false);
        if (!res.data.length) {
          A.render(list, [el("p", { className: "message", text: "Nothing here." })]);
          return;
        }
        A.render(list, [
          el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " match" : " matches") }),
          el("ul", { className: "items" }, res.data.map(card)),
          A.pager("/admin/matches", { status: status === "pending" ? "" : status }, page, perPage, res.meta.total),
        ]);
      }).catch(function (error) {
        console.error(error);
        fail(error);
      });
    }
    load();
  }

  // ---------- runs ----------

  function showRuns(container) {
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();
    var list = el("div");
    A.render(container, [
      el("h1", { text: "Collection runs" }),
      el("p", { className: "muted", text: "Every time the importers run, they leave a record here. Failed runs show what went wrong." }),
      flash,
      list,
    ]);

    A.api("GET", "/admin/collection-runs?per_page=" + perPage + "&page=" + page).then(function (res) {
      if (!res.data.length) {
        A.render(list, [el("p", { className: "message", text: "No runs yet." })]);
        return;
      }
      var rows = res.data.map(function (run) {
        var n = run.items;
        return el("li", {}, [
          el("p", {}, [
            el("strong", { text: run.source + ": " + run.job.replace(/_/g, " ") }),
            el("span", { className: "badge", text: run.status }),
            el("span", { className: "badge", text: run.triggered_by }),
            el("span", { className: "muted", text: " " + when(run.started_at) }),
          ]),
          el("p", { className: "muted", text:
            run.requests_made + " requests. Seen " + n.seen + ", created " + n.created +
            ", updated " + n.updated + ", skipped " + n.skipped + ", failed " + n.failed + "." }),
          run.error_summary ? el("p", { className: "message", text: run.error_summary }) : null,
        ]);
      });
      A.render(list, [
        el("ul", { className: "items" }, rows),
        A.pager("/admin/runs", {}, page, perPage, res.meta.total),
      ]);
    }).catch(function (error) {
      console.error(error);
      A.setFlash(flash, A.describe(error), true);
    });
  }

  A.register("matches", "Matches", function (container) { showMatches(container); });
  A.register("runs", "Runs", function (container) { showRuns(container); });
})();