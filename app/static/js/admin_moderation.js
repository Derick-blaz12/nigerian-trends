(function () {
  "use strict";

  var A = window.TrendsAdmin;
  var C = window.TrendsCommunity;
  if (!A || !C) return;
  var el = A.el;
  var text = A.text;

  var MUTE_CHOICES = [[1, "1 day"], [7, "7 days"], [30, "30 days"]];

  function when(iso) {
    return iso && C.formatWhen ? C.formatWhen(iso) : iso || "";
  }

  function isMuted(author) {
    return !!author.muted_until && new Date(author.muted_until) > new Date();
  }

  function showQueue(container) {
    var page = A.pageNumber();
    var perPage = 10;
    var flash = A.flash();
    var list = el("div");
    A.render(container, [
      el("h1", { text: "Reported comments" }),
      el("p", { className: "muted", text: "Comments that listeners have reported. Three open reports hide a comment automatically until you decide." }),
      flash,
      list,
    ]);

    function fail(error) { A.setFlash(flash, A.describe(error), true); }

    function act(method, path, body, message) {
      A.api(method, path, body).then(function () { load(message); }).catch(fail);
    }

    function card(item) {
      var comment = item.comment;
      var author = item.author;
      var muted = isMuted(author);

      var reasons = item.reports.map(function (report) {
        return el("li", {}, [
          el("span", { className: "badge", text: report.reporter }),
          text(" " + (report.reason || "No reason given")),
        ]);
      });

      var noteBox = el("input", { type: "text", maxlength: 200, placeholder: "Reason (optional)", "aria-label": "Reason for removing" });
      var removeButton = el("button", {
        type: "button", className: "btn", text: "Remove comment",
        onclick: function () {
          if (!A.confirmAction("Remove this comment? Its text is hidden from everyone.")) return;
          var note = noteBox.value.trim();
          act("POST", "/admin/moderation/comments/" + comment.id + "/remove", note ? { note: note } : {}, "Comment removed.");
        },
      });
      var dismissButton = el("button", {
        type: "button", className: "btn", text: "Dismiss reports",
        onclick: function () {
          act("POST", "/admin/moderation/comments/" + comment.id + "/dismiss", {}, "Reports dismissed.");
        },
      });

      var daysBox = el("select", { "aria-label": "Mute for" }, MUTE_CHOICES.map(function (choice) {
        return el("option", { value: String(choice[0]), text: choice[1] });
      }));
      var muteRow = muted
        ? el("div", { className: "row-actions" }, [
            el("span", { className: "muted", text: "Muted until " + when(author.muted_until) + ". " }),
            el("button", {
              type: "button", className: "btn", text: "Unmute " + author.username,
              onclick: function () {
                act("POST", "/admin/moderation/users/" + author.id + "/unmute", {}, "Member unmuted.");
              },
            }),
          ])
        : el("div", { className: "row-actions" }, [
            daysBox,
            el("button", {
              type: "button", className: "btn", text: "Mute " + author.username,
              onclick: function () {
                if (!A.confirmAction("Mute " + author.username + "? They can't comment or react while muted.")) return;
                act("POST", "/admin/moderation/users/" + author.id + "/mute", { days: parseInt(daysBox.value, 10) }, "Member muted.");
              },
            }),
          ]);

      return el("li", {}, [
        el("p", {}, [
          el("strong", { text: author.username }),
          text(" on "),
          el("a", { href: "/songs/" + comment.song_id, text: item.comment.song_title || "a song" }),
          el("span", { className: "badge", text: item.report_count + (item.report_count === 1 ? " report" : " reports") }),
          el("span", { className: "badge", text: comment.status }),
          el("span", { className: "muted", text: " " + when(comment.created_at) }),
        ]),
        el("blockquote", { text: comment.body }),
        el("ul", { className: "items" }, reasons),
        el("div", { className: "row-actions" }, [noteBox, removeButton, dismissButton]),
        muteRow,
      ]);
    }

    function load(message) {
      A.api("GET", "/admin/moderation/queue?per_page=" + perPage + "&page=" + page).then(function (res) {
        if (message) A.setFlash(flash, message, false);
        if (!res.data.length) {
          A.render(list, [el("p", { className: "message", text: "No reported comments. Nothing to review." })]);
          return;
        }
        A.render(list, [
          el("p", { className: "muted", text: res.meta.total + (res.meta.total === 1 ? " comment" : " comments") + " to review" }),
          el("ul", { className: "items" }, res.data.map(card)),
          A.pager("/admin/moderation", {}, page, perPage, res.meta.total),
        ]);
      }).catch(function (error) {
        console.error(error);
        fail(error);
      });
    }
    load();
  }

  A.register("moderation", "Moderation", function (container) { showQueue(container); });
})();