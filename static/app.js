(function () {
  "use strict";

  var button = document.getElementById("new-quote");
  var quoteArea = document.getElementById("quote-area");
  var messageEl = document.getElementById("message");
  var historyEl = document.getElementById("history");

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text !== undefined) { node.textContent = text; } // textContent: never parsed as HTML
    return node;
  }

  function showMessage(text, kind) {
    messageEl.textContent = text;
    messageEl.className = "alert alert-" + kind;
  }

  function hideMessage() {
    messageEl.textContent = "";
    messageEl.className = "alert d-none";
  }

  function showQuote(quote) {
    quoteArea.textContent = "";
    quoteArea.appendChild(el("p", "quote-text", "\u201C" + quote.text + "\u201D"));
    quoteArea.appendChild(el("p", "quote-author", "\u2014 " + quote.author));
  }

  function renderHistory(items) {
    historyEl.textContent = "";
    if (!items.length) {
      historyEl.appendChild(el("li", "list-group-item text-muted", "No quotes saved yet."));
      return;
    }
    items.forEach(function (item) {
      var li = el("li", "list-group-item");
      li.appendChild(el("p", "history-text", "\u201C" + item.text + "\u201D"));
      var when = new Date(item.fetched_at);
      var stamp = isNaN(when.getTime()) ? item.fetched_at : when.toLocaleString();
      li.appendChild(el("span", "history-meta", item.author + " \u00B7 " + stamp));
      historyEl.appendChild(li);
    });
  }

  function loadHistory() {
    return fetch("/history")
      .then(function (res) { return res.json(); })
      .then(renderHistory)
      .catch(function () {
        historyEl.textContent = "";
        historyEl.appendChild(el("li", "list-group-item text-muted", "Could not load the history."));
      });
  }

  button.addEventListener("click", function () {
    hideMessage();
    button.disabled = true;
    button.textContent = "Fetching...";

    fetch("/quote", { method: "POST" })
      .then(function (res) {
        return res.json().catch(function () { return {}; }).then(function (data) {
          return { ok: res.ok, data: data };
        });
      })
      .then(function (result) {
        var data = result.data;
        if (!result.ok) {
          // API failed: friendly message, the page keeps working
          showMessage(data.error || "Something went wrong. Please try again.", "warning");
          if (data.history) { renderHistory(data.history); }
          return;
        }
        showQuote(data.quote);
        if (!data.saved) {
          showMessage("You already have this quote in your history, so it was not saved again.", "info");
        }
        renderHistory(data.history);
      })
      .catch(function () {
        showMessage("We couldn't reach the server. Please try again in a moment.", "warning");
      })
      .then(function () {
        button.disabled = false;
        button.textContent = "New quote";
      });
  });

  loadHistory();
})();
