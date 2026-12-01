(function () {
  "use strict";

  var C = window.TrendsCommunity;
  var page = document.body.dataset.page;
  if (!C || (page !== "profile" && page !== "account")) return;
  var el = C.el;
  var text = C.text;
  var show = C.show;
  var api = C.api;
  var describe = C.describe;
  var setFlash = C.setFlash;

  // ---------- a public profile ----------

  function memberSince(iso) {
    var date = new Date(iso);
    if (isNaN(date.getTime())) return "";
    return "Member since " + date.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
  }

  function initProfile() {
    var parts = window.location.pathname.split("/").filter(Boolean);
    var username = decodeURIComponent(parts[1] || "");
    var pageNumber = parseInt(new URLSearchParams(window.location.search).get("page"), 10);
    if (!(pageNumber >= 1)) pageNumber = 1;
    var perPage = 10;
    var base = "/users/" + encodeURIComponent(username);

    Promise.all([
      api("GET", base),
      api("GET", base + "/comments?per_page=" + perPage + "&page=" + pageNumber),
      C.ready,
    ]).then(function (results) {
      var profile = results[0].data;
      var comments = results[1];
      var me = C.currentUser();
      var count = profile.comments + (profile.comments === 1 ? " comment" : " comments");
      var nodes = [
        el("h1", { text: "@" + profile.username }),
        el("p", { className: "muted", text: memberSince(profile.joined_at) + " | " + count }),
      ];
      if (me && me.username === profile.username) {
        nodes.push(el("p", {}, [el("a", { href: "/account", text: "Manage your account" })]));
      }
      nodes.push(el("h2", { text: "Recent comments" }));
      if (!comments.data.length) {
        nodes.push(el("p", { className: "muted", text: "No comments yet." }));
      } else {
        nodes.push(el("ul", { className: "items" }, comments.data.map(function (c) {
          return el("li", {}, [
            el("p", { className: "muted" }, [
              text("On "),
              el("a", { href: "/songs/" + c.song.id, text: c.song.title }),
              text(" | " + C.formatWhen(c.created_at)),
            ]),
            el("div", { className: "comment-body", text: c.body }),
          ]);
        })));
        var links = [];
        var path = "/u/" + encodeURIComponent(profile.username);
        if (pageNumber > 1) links.push(el("a", { href: path + "?page=" + (pageNumber - 1), text: "Newer" }));
        if (comments.meta.total > pageNumber * perPage) {
          links.push(el("a", { href: path + "?page=" + (pageNumber + 1), text: "Older" }));
        }
        if (links.length) nodes.push(el("p", { className: "pager" }, links));
      }
      show(nodes);
    }).catch(function (error) {
      console.error(error);
      C.showMessage(error.status === 404 ? "This profile doesn't exist." : "Could not load this profile. Please try again.");
    });
  }

  // ---------- your account ----------

  function passwordField(label, name, autocomplete) {
    var input = el("input", { type: "password", name: name, autocomplete: autocomplete, required: "", maxlength: 128 });
    return { input: input, node: el("label", {}, [text(label), input]) };
  }

  function changePasswordForm() {
    var current = passwordField("Current password", "current_password", "current-password");
    var next = passwordField("New password (at least 8 characters)", "new_password", "new-password");
    var again = passwordField("New password again", "new_password_again", "new-password");
    var note = el("p", { className: "flash", role: "status" });
    var button = el("button", { type: "submit", className: "btn primary", text: "Change password" });
    return el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        if (next.input.value !== again.input.value) {
          setFlash(note, "The two new passwords don't match.", true);
          return;
        }
        setFlash(note, "");
        button.setAttribute("disabled", "");
        api("POST", "/me/password", {
          current_password: current.input.value,
          new_password: next.input.value,
        }).then(function () {
          current.input.value = "";
          next.input.value = "";
          again.input.value = "";
          setFlash(note, "Password changed. Any other devices have been signed out.");
        }).catch(function (error) {
          setFlash(note, describe(error), true);
        }).then(function () {
          button.removeAttribute("disabled");
        });
      },
    }, [current.node, next.node, again.node, button, note]);
  }

  function deleteForm() {
    var password = passwordField("Your password", "password", "current-password");
    var sure = el("input", { type: "checkbox", name: "sure", required: "" });
    var note = el("p", { className: "flash", role: "status" });
    var button = el("button", { type: "submit", className: "btn", text: "Delete my account" });
    return el("form", {
      className: "stack",
      onsubmit: function (event) {
        event.preventDefault();
        if (!window.confirm("Delete your account for good? This cannot be undone.")) return;
        setFlash(note, "");
        button.setAttribute("disabled", "");
        api("POST", "/me/delete-account", { password: password.input.value })
          .then(function () { window.location.assign("/"); })
          .catch(function (error) {
            setFlash(note, describe(error), true);
            button.removeAttribute("disabled");
          });
      },
    }, [
      password.node,
      el("label", { className: "toggle" }, [sure, el("span", { text: "I understand this cannot be undone" })]),
      button,
      note,
    ]);
  }

  function initAccount() {
    C.ready.then(function () {
      var me = C.currentUser();
      if (!me) {
        var note = el("p", { className: "flash" });
        C.promptLogin(note, "Log in to manage your account.");
        show([note]);
        return;
      }
      show([
        el("h1", { text: "Your account" }),
        el("p", { className: "muted" }, [
          text("Signed in as @" + me.username + " (" + me.email + "). "),
          el("a", { href: "/u/" + encodeURIComponent(me.username), text: "View your profile" }),
        ]),
        el("h2", { text: "Change your password" }),
        changePasswordForm(),
        el("h2", { text: "Delete your account" }),
        el("p", { className: "muted", text: "This erases your email, username and password, your follows, reactions and notification settings, and the text of your comments. Replies other people wrote stay, under \"This comment was deleted.\" Your username and email become free to use again. This cannot be undone." }),
        deleteForm(),
      ]);
    });
  }

  if (page === "profile") initProfile();
  else initAccount();
})();