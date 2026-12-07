(function () {
  var messagesEl = document.getElementById("messages");
  if (!messagesEl) return;

  var form = document.getElementById("send-form");
  var contentEl = document.getElementById("content");
  var errorEl = document.getElementById("form-error");
  var counterEl = document.getElementById("counter");
  var onlineCountEl = document.getElementById("online-count");
  var onlineListEl = document.getElementById("online-list");
  var banner = document.getElementById("db-banner");

  function esc(value) {
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function pad(n) {
    return n < 10 ? "0" + n : "" + n;
  }

  function fmtTime(ms) {
    var d = new Date(Number(ms));
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) +
      " " + pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  function renderMessages(list) {
    if (!list || !list.length) {
      messagesEl.innerHTML = '<p class="empty">还没有消息，发送第一条吧。</p>';
      return;
    }
    messagesEl.innerHTML = list.map(function (m) {
      return '<article class="msg" data-key="' + esc(m.key) + '">' +
        '<div class="msg-head">' +
        '<span class="msg-nick">' + esc(m.nickname) + '</span>' +
        '<span class="msg-time">' + fmtTime(m.sent_at) + '</span>' +
        '<span class="msg-seq">#' + esc(m.seq) + '</span>' +
        '</div>' +
        '<div class="msg-body">' + esc(m.content) + '</div>' +
        '</article>';
    }).join("");
  }

  function renderOnline(online) {
    if (!online) return;
    onlineCountEl.textContent = online.count;
    if (!online.members || !online.members.length) {
      onlineListEl.innerHTML = '<li class="muted">暂无在线成员</li>';
      return;
    }
    onlineListEl.innerHTML = online.members.map(function (name) {
      return "<li>" + esc(name) + "</li>";
    }).join("");
  }

  async function refresh() {
    try {
      var res = await fetch("/api/messages", { headers: { "Accept": "application/json" } });
      if (res.status === 401) {
        window.location.href = "/login";
        return;
      }
      if (!res.ok) return;
      var data = await res.json();
      renderMessages(data.messages);
      renderOnline(data.online);
    } catch (err) {
      // 网络抖动时保持当前画面，下一轮继续。
    }
  }

  async function checkStatus() {
    try {
      var res = await fetch("/api/status", { headers: { "Accept": "application/json" } });
      var data = await res.json();
      banner.hidden = !!data.db_ok;
    } catch (err) {
      banner.hidden = false;
    }
  }

  function updateCounter() {
    counterEl.textContent = contentEl.value.length;
  }

  contentEl.addEventListener("input", updateCounter);

  contentEl.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      form.requestSubmit();
    }
  });

  form.addEventListener("submit", async function (event) {
    event.preventDefault();
    var content = contentEl.value.trim();
    if (!content) {
      errorEl.textContent = "消息内容不能为空";
      return;
    }
    errorEl.textContent = "";
    try {
      var res = await fetch("/api/send", {
        method: "POST",
        headers: {
          "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
          "Accept": "application/json"
        },
        body: new URLSearchParams({ content: content })
      });
      if (res.status === 401) {
        window.location.href = "/login";
        return;
      }
      var data = await res.json();
      if (!res.ok) {
        errorEl.textContent = data.error || "发送失败";
        return;
      }
      contentEl.value = "";
      updateCounter();
      await refresh();
    } catch (err) {
      errorEl.textContent = "网络异常，请稍后重试";
    }
  });

  updateCounter();
  refresh();
  checkStatus();

  // 3 秒轮询最新消息与在线状态。
  setInterval(refresh, 3000);
  // 每分钟心跳，配合 10 分钟无活动离线规则。
  setInterval(function () {
    fetch("/api/heartbeat", { method: "POST" }).catch(function () {});
  }, 60000);
  // 5 秒检查一次 MySQL 健康状态，用于降级横幅。
  setInterval(checkStatus, 5000);
})();
