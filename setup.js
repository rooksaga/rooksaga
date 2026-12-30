"use strict";
// Restores a backup on the first page. The code goes first, then the file. The key is in no address and in no header.
// Without that form somebody has just chosen the sign-in, and the page only waits until Rooksaga is back.
(() => {
  const form = document.getElementById("restore"), said = document.getElementById("said"), press = form?.querySelector("button");
  const wait = ms => new Promise(done => setTimeout(done, ms));
  const send = async (path, body) => {
    const r = await fetch(path, {method: "POST", body, headers: {"X-Rooksaga": "1", "Content-Type": typeof body === "string" ? "application/json" : "application/octet-stream"}});
    const answer = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof answer.detail === "string" ? answer.detail : `The server answered ${r.status}.`);
    return answer;
  };
  const back = async next => {
    // It stops first and then starts again with what came back.
    await wait(6000);
    for (let i = 0; i < 90; i++) {
      if (await fetch("/ready").then(r => r.ok, () => false)) return location.replace(next);
      await wait(2000);
    }
    said.textContent += " Rooksaga did not start again by itself. Start it on the server with: docker compose up -d";
  };
  if (!form) return back("/");
  form.addEventListener("submit", async event => {
    event.preventDefault();
    press.disabled = true;
    try {
      const file = form.elements.file.files[0];
      said.textContent = "One moment …";
      const {ticket} = await send("/setup/backup/open", JSON.stringify({code: form.elements.code?.value || ""}));
      said.textContent = "Sending the file …";
      await send("/setup/backup", new Blob([JSON.stringify({ticket, key: form.elements.key.value}) + "\n", file]));
      said.textContent = "Bringing everything back. This can take some minutes. Leave this page open.";
      for (;;) {
        await wait(1000);
        const now = await send("/setup/backup/state", JSON.stringify({ticket}));
        if (now.state === "failed") throw new Error(now.text);
        if (now.state === "done") {
          form.hidden = true;
          said.textContent = now.text + " Rooksaga starts again, and this page opens it.";
          return back(now.next);
        }
      }
    } catch (why) {
      said.textContent = why instanceof TypeError ? "The connection broke off. Try again." : why.message;
      press.disabled = false;
    }
  });
})();
