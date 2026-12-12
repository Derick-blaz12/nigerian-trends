(function () {
  "use strict";

  var A = window.TrendsAdmin;
  var C = window.TrendsCommunity;
  if (!A || !C) return;
  var el = A.el;
  var text = A.text;

  var TABS = [["new", "To review"], ["added", "Added"], ["dismissed", "Dismissed"]];

  function number(value) {
    return typeof value === "number" ? value.toLocaleString("en-GB") : "unknown";
  }

  function showLeads(container) {
    var params = new URLSearchParams(window.location.search);
    var status = A.pick(params.get("status"), TABS, "new");
    var page = A.pageNumber();
    var perPage = 20;
    var flash = A.flash();
    var list = el("div");

    var tabs = el("nav", { className: "tabs", "aria-label": "Lead status" }, TABS.map(function (tab) {
      return el("a", {
        href: "/admin/leads" + (tab[0] === "new" ? "" : "?status=" + tab[0]),
        className: tab[0] === status ? "btn primary" : "btn",
        text: tab[1],
      });
    }));

    A.render(container, [
      el("h1", { text: "Scouting leads" }),
      el("p", { className: "muted", text: "Artists spotted on Last.fm charts who aren't listed here yet, biggest first. Add the ones worth listing, then invite them to send their own details and photo." }),
      tabs,
      flash,
      list,
    ]);

    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    function card(item) {
      var title = item.url
        ? el("a", { href: item.url, target: "_blank", rel: "noopener noreferrer", text: item.name })
        : el("strong", { text: item.name });
      var parts = [
        el("p", {}, [
          title,
            typeof item.listeners === "number" ? el("span", { className: "badge", text: number(item.listeners) + " listeners" }) : null,
            typeof item.playcount === "number" ? el("span", { className: "muted", text: " " + number(item.playcount) + " plays" }) : null,
        ]),
        el("p", { className: "muted", text: item.tags.length ? "Tags: " + item.tags.join(", ") : "No tags." }),
        el("p", { className: "muted", text: item.source }),
      ];
      if (item.status === "new") {
        parts.push(el("div", { className: "row-actions" }, [
          el("button", {
            type: "button", className: "btn primary", text: "Add as artist",
            onclick: function () {
              if (!A.confirmAction("Add " + item.name + " to the site? They will be listed with no songs or photo yet.")) return;
              A.api("POST", "/admin/leads/" + item.id + "/add", {})
                .then(function () { load("Added " + item.name + ". Find them under Artists to fill in more."); }).catch(fail);
            },
          }),
          el("button", {
            type: "button", className: "btn", text: "Dismiss",
            onclick: function () {
              A.api("POST", "/admin/leads/" + item.id + "/dismiss", {})
                .then(function () { load("Dismissed."); }).catch(fail);
            },
          }),
        ]));
      }
      if (item.status === "added" && item.artist_id) {
        parts.push(el("p", {}, [el("a", { href: "/admin/artists/" + item.artist_id, text: "Open in Artists" })]));
      }
      return el("li", {}, parts);
    }

    function load(message) {
      A.api("GET", "/admin/leads?status=" + status + "&per_page=" + perPage + "&page=" + page).then(function (res) {
        if (message) A.setFlash(flash, message, false);
        if (!res.data.length) {
          A.render(list, [el("p", { className: "message", text: status === "new" ? "No leads. Run the scouting command to find some." : "Nothing here." })]);
          return;
        }
        A.render(list, [
          el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " lead" : " leads") }),
          el("ul", { className: "items" }, res.data.map(card)),
          A.pager("/admin/leads", status === "new" ? {} : { status: status }, page, perPage, res.meta.total),
        ]);
      }).catch(function (error) {
        console.error(error);
        fail(error);
      });
    }
    load();
  }

  A.register("leads", "Leads", function (container) { showLeads(container); });
})();