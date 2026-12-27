(() => {
  "use strict";
  const en = document.documentElement.lang === "en";
  const dialog = document.querySelector("#pg-create-dialog");
  const form = document.querySelector("#pg-new");
  const requestId = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
  let id;
  document.querySelector("#pg-create").onclick = () => {
    id = requestId();
    dialog.showModal();
  };
  dialog.querySelector(".pg-close").onclick = () => dialog.close();
  form.onsubmit = async e => {
    e.preventDefault();
    const data = new FormData(form);
    const payload = Object.fromEntries(data);
    payload.classes = data.getAll("classes");
    payload.request_id = id;
    const button = form.querySelector("[type=submit]");
    const error = form.querySelector("[role=alert]");
    if (!payload.classes.length) {
      error.textContent = en ? "Select at least one class." : "请选择参加班级。";
      return;
    }
    button.disabled = true;
    try {
      const response = await fetch(window.mathUrl("/api/teacher/paper-grading"), {
        method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error);
      location.assign(window.mathUrl("/teacher/paper-grading/" + encodeURIComponent(result.id)) + "#questions");
    } catch (ex) {
      error.textContent = ex.message;
      button.disabled = false;
    }
  };
})();
