(function () {
  "use strict";

  var C = window.TrendsCommunity;
  if (!C) return;
  var el = C.el;
  var text = C.text;
  var clear = C.clear;
  var show = C.show;
  var api = C.api;
  var describe = C.describe;
  var setFlash = C.setFlash;
  var page = document.body.dataset.page;

  var KIND_LABELS = { song: "New song", album: "New release", news: "News" };

  function formatDay(isoDate) {
    if (!isoDate) return "";
    var p = isoDate.split("-");
    return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).toLocaleDateString("en-GB", {
      day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
    });
  }

  function itemDate(kind, item, at) {
    if (kind === "news") return C.formatWhen(item.published_at || at);
    return formatDay(item.release_date);
  }

  function itemTitle(kind, item) {
    if (kind === "song") return el("a", { href: "/songs/" + item.id, text: item.title });
    if (kind === "news") return el("a", { href: "/news/" + item.id, text: item.title });
    return el("span", { text: item.title + (item.album_type ? " (" + item.album_type + ")" : "") });
  }

  function artistLink(artist) {
    return el("a", { href: "/artists/" + encodeURIComponent(artist.slug), text: artist.name });
  }

  function currentPageNumber() {
    var n = parseInt(new URLSearchParams(window.location.search).get("page"), 10);
    return n >= 1 ? n : 1;
  }

  function pager(path, pageNumber, perPage, total) {
    var links = [];
    if (pageNumber > 1) links.push(el("a", { href: path + "?page=" + (pageNumber - 1), text: "Newer" }));
    if (total > pageNumber * perPage) links.push(el("a", { href: path + "?page=" + (pageNumber + 1), text: "Older" }));
    return links.length ? el("p", { className: "pager" }, links) : null;
  }

  // These pages are for signed-in people only. The page itself holds no data.
  function requireLogin(render) {
    C.ready.then(function () {
      if (!C.currentUser()) {
        var note = el("p", { className: "flash" });
        C.promptLogin(note, "Log in to see this page.");
        show([note]);
        return;
      }
      render();
    });
  }

  // ---------- the Follow button on an artist page ----------

  function mountFollowButton(slug, container) {
    C.ready.then(function () {
      var url = "/artists/" + encodeURIComponent(slug) + "/follow";
      var state = { followers: 0, me: null };
      var flash = el("p", { className: "flash", role: "status" });
      var line = el("p", { className: "muted" });
      var followBtn = el("button", { type: "button", className: "btn" });
      var bellBtn = el("button", { type: "button", className: "btn" });
      bellBtn.hidden = true;

      function render() {
        var following = !!(state.me && state.me.following);
        followBtn.textContent = following ? "Following" : "Follow";
        followBtn.className = following ? "btn primary" : "btn";
        followBtn.setAttribute("aria-pressed", following ? "true" : "false");
        bellBtn.hidden = !following;
        bellBtn.textContent = state.me && state.me.notify ? "Notifications on" : "Notifications off";
        line.textContent = state.followers + (state.followers === 1 ? " follower" : " followers");
      }

      function load() {
        return api("GET", url).then(function (body) {
          state = body.data;
          render();
        }).catch(function (error) { console.error(error); });
      }

      followBtn.addEventListener("click", function () {
        if (!C.currentUser()) { C.promptLogin(flash, "Log in to follow artists."); return; }
        var following = !!(state.me && state.me.following);
        api(following ? "DELETE" : "PUT", url)
          .then(function () { setFlash(flash, ""); return load(); })
          .then(function () { C.refreshUnread(); })
          .catch(function (error) { setFlash(flash, describe(error), true); });
      });

      bellBtn.addEventListener("click", function () {
        api("PUT", url, { notify: !(state.me && state.me.notify) })
          .then(function () { setFlash(flash, ""); return load(); })
          .catch(function (error) { setFlash(flash, describe(error), true); });
      });

      var panel = el("div", { className: "follow-panel" }, [
        el("div", { className: "row-actions" }, [followBtn, bellBtn]),
        line,
        flash,
      ]);
      // Place it right under the artist's name and photo.
      container.insertBefore(panel, container.children[1] || null);
      render();
      load();
    });
  }

  window.TrendsFollow = { mountFollowButton: mountFollowButton };

  // ---------- Following: your feed and the artists you follow ----------

  function feedEntry(entry) {
    var item = entry.item;
    var meta = [KIND_LABELS[entry.kind], itemDate(entry.kind, item, entry.at)].filter(Boolean).join(" | ");
    return el("li", {}, [
      el("p", { className: "muted" }, [artistLink(entry.artist), text(" | " + meta)]),
      el("div", {}, [itemTitle(entry.kind, item)]),
      entry.kind === "news" && item.summary ? el("p", { text: item.summary }) : null,
    ]);
  }

  function initFollowing() {
    requireLogin(function () {
      var pageNumber = currentPageNumber();
      var perPage = 15;
      var flash = el("p", { className: "flash", role: "status" });
      var feedBox = el("div");
      var listBox = el("div");

      function loadFeed() {
        return api("GET", "/me/feed?per_page=" + perPage + "&page=" + pageNumber).then(function (body) {
          clear(feedBox);
          if (!body.data.length) {
            feedBox.appendChild(el("p", { className: "muted", text: "Nothing new yet. New songs, albums and news from artists you follow will show up here." }));
            return;
          }
          feedBox.appendChild(el("ul", { className: "items" }, body.data.map(feedEntry)));
          var links = pager("/following", pageNumber, perPage, body.meta.total);
          if (links) feedBox.appendChild(links);
        });
      }

      function change(method, url, body) {
        api(method, url, body)
          .then(function () { setFlash(flash, ""); return Promise.all([loadFeed(), loadList()]); })
          .catch(function (error) { setFlash(flash, describe(error), true); });
      }

      function loadList() {
        return api("GET", "/me/following?per_page=100").then(function (body) {
          clear(listBox);
          if (!body.data.length) {
            listBox.appendChild(el("p", { className: "muted" }, [
              text("You aren't following anyone yet. Find artists on the "),
              el("a", { href: "/radar", text: "Radar" }),
              text("."),
            ]));
            return;
          }
          listBox.appendChild(el("ul", { className: "items" }, body.data.map(function (artist) {
            var url = "/artists/" + encodeURIComponent(artist.slug) + "/follow";
            return el("li", {}, [
              artistLink(artist),
              el("div", { className: "row-actions" }, [
                el("button", {
                  type: "button", className: "btn",
                  text: artist.notify ? "Notifications on" : "Notifications off",
                  onclick: function () { change("PUT", url, { notify: !artist.notify }); },
                }),
                el("button", { type: "button", className: "btn", text: "Unfollow", onclick: function () { change("DELETE", url); } }),
              ]),
            ]);
          })));
        });
      }

      show([
        el("h1", { text: "Following" }),
        flash,
        el("h2", { text: "Your feed" }),
        feedBox,
        el("h2", { text: "Artists you follow" }),
        listBox,
      ]);
      Promise.all([loadFeed(), loadList()]).catch(function (error) {
        console.error(error);
        setFlash(flash, "Could not load this page. Please try again.", true);
      });
    });
  }

  // ---------- Notifications ----------

  function initNotifications() {
    requireLogin(function () {
      var pageNumber = currentPageNumber();
      var perPage = 20;
      var flash = el("p", { className: "flash", role: "status" });
      var listBox = el("div");
      var markAll = el("button", { type: "button", className: "btn", text: "Mark all as read" });
      markAll.hidden = true;

      function load() {
        return api("GET", "/me/notifications?per_page=" + perPage + "&page=" + pageNumber).then(function (body) {
          clear(listBox);
          markAll.hidden = body.meta.unread === 0;
          if (!body.data.length) {
            listBox.appendChild(el("p", { className: "muted", text: "No notifications yet. Follow artists to hear about new releases and news." }));
            return;
          }
          listBox.appendChild(el("ul", { className: "items" }, body.data.map(function (n) {
            var meta = [KIND_LABELS[n.kind], C.formatWhen(n.created_at)].filter(Boolean).join(" | ");
            var row = [
              el("p", { className: "muted" }, [artistLink(n.artist), text(" | " + meta)]),
              el("div", { className: n.read ? "" : "unread" }, [itemTitle(n.kind, n.item)]),
            ];
            if (!n.read) {
              row.push(el("div", { className: "row-actions" }, [
                el("button", {
                  type: "button", className: "btn", text: "Mark as read",
                  onclick: function () {
                    api("POST", "/me/notifications/" + n.id + "/read")
                      .then(load)
                      .then(function () { C.refreshUnread(); })
                      .catch(function (error) { setFlash(flash, describe(error), true); });
                  },
                }),
              ]));
            }
            return el("li", {}, row);
          })));
          var links = pager("/notifications", pageNumber, perPage, body.meta.total);
          if (links) listBox.appendChild(links);
        });
      }

      markAll.addEventListener("click", function () {
        api("POST", "/me/notifications/read-all")
          .then(load)
          .then(function () { C.refreshUnread(); })
          .catch(function (error) { setFlash(flash, describe(error), true); });
      });

      show([
        el("div", { className: "bar" }, [el("h1", { text: "Notifications" }), markAll]),
        flash,
        listBox,
      ]);
      load().catch(function (error) {
        console.error(error);
        setFlash(flash, "Could not load your notifications. Please try again.", true);
      });
    });
  }

  // ---------- Settings: notification choices and the digest preview ----------

  function initSettings() {
    requireLogin(function () {
      var flash = el("p", { className: "flash", role: "status" });
      var previewBox = el("div");
      var boxes = {};

      function loadPreview() {
        return api("GET", "/me/digest-preview").then(function (body) {
          clear(previewBox);
          var preview = body.data.preview;
          if (!preview) {
            previewBox.appendChild(el("p", { className: "muted", text: "Nothing new to show right now." }));
          } else {
            previewBox.appendChild(el("p", {}, [el("strong", { text: preview.subject })]));
            previewBox.appendChild(el("div", { className: "digest", text: preview.body }));
          }
          previewBox.appendChild(el("p", { className: "muted", text: body.meta.note }));
        });
      }

      function apply(prefs) {
        Object.keys(boxes).forEach(function (name) { boxes[name].checked = !!prefs[name]; });
      }

      function toggle(name, label) {
        var input = el("input", { type: "checkbox", name: name });
        boxes[name] = input;
        input.addEventListener("change", function () {
          var payload = {};
          payload[name] = input.checked;
          api("PATCH", "/me/notification-preferences", payload)
            .then(function (body) { apply(body.data); setFlash(flash, "Saved."); return loadPreview(); })
            .catch(function (error) {
              input.checked = !input.checked;
              setFlash(flash, describe(error), true);
            });
        });
        return el("label", { className: "toggle" }, [input, el("span", { text: label })]);
      }

      show([
        el("h1", { text: "Notification settings" }),
        el("div", { className: "stack" }, [
          toggle("notify_releases", "Tell me about new songs and releases from artists I follow"),
          toggle("notify_news", "Tell me about news from artists I follow"),
          toggle("email_digest", "Email me a digest (emails aren't sent yet; this saves your choice for when they are)"),
        ]),
        flash,
        el("p", { className: "muted", text: "You can also turn notifications off for a single artist from their page or from your Following page." }),
        el("p", {}, [el("a", { href: "/account", text: "Change your password or delete your account" })]),
        el("h2", { text: "What a digest would say" }),
        previewBox,
      ]);

      api("GET", "/me/notification-preferences")
        .then(function (body) { apply(body.data); return loadPreview(); })
        .catch(function (error) {
          console.error(error);
          setFlash(flash, "Could not load your settings. Please try again.", true);
        });
    });
  }

  // ---------- start ----------

  if (page === "following") initFollowing();
  else if (page === "notifications") initNotifications();
  else if (page === "settings") initSettings();
})();