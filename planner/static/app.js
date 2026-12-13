const addCourse = document.querySelector("#add-course");
if (addCourse) {
    document.querySelectorAll("[data-translation]").forEach(preview => {
        const field = preview.previousElementSibling;
        field.addEventListener("input", () => { preview.hidden = field.value !== field.defaultValue; });
    });
    const list = document.querySelector("#course-list");
    const template = document.querySelector("#course-template");
    const total = document.querySelector("#id_courses-TOTAL_FORMS");
    addCourse.addEventListener("click", () => {
        const row = template.innerHTML.replaceAll("__prefix__", total.value);
        list.insertAdjacentHTML("beforeend", row);
        total.value = Number(total.value) + 1;
        list.lastElementChild.querySelector('input[name$="-name"]').focus();
    });
}

const clock = document.querySelector("[data-start]");
if (clock) {
    const started = Date.parse(clock.dataset.start);
    function tick() {
        const elapsed = Math.max(0, Math.floor((Date.now() - started) / 1000));
        clock.textContent = [Math.floor(elapsed / 3600), Math.floor(elapsed / 60) % 60, elapsed % 60]
            .map(value => String(value).padStart(2, "0")).join(":");
    }
    tick();
    setInterval(tick, 1000);
}
const dialog = document.querySelector("#task-dialog");
if (dialog) {
    const form = document.querySelector("#task-form");
    const remove = document.querySelector("#remove");
    const deletion = document.querySelector("#delete-task");
    function openTask(task) {
        form.reset();
        form.elements.id.value = "";
        document.querySelector("#task-heading").textContent = task ? dialog.dataset.editLabel : dialog.dataset.add;
        remove.hidden = !task;
        if (task) {
            for (const field of ["id", "title", "subject", "minutes"]) {
                form.elements[field].value = task[field];
            }
            deletion.action = "/tasks/" + task.id + "/delete/";
        }
        dialog.showModal();
        form.elements.title.focus();
    }
    document.querySelector("[data-new]").onclick = () => openTask(null);
    document.querySelectorAll("[data-edit]").forEach(button => button.onclick = () => openTask(button.dataset));
    document.querySelector(".close").onclick = () => dialog.close();
    remove.onclick = () => { if (confirm(dialog.dataset.deleteLabel)) deletion.requestSubmit(); };
}
const durations = document.querySelector("[name=durations]");
if (durations) {
    const form = durations.form;
    form.addEventListener("input", () => durations.setCustomValidity(""));
    form.addEventListener("submit", event => {
        const values = durations.value.split(/[,،]/).map(value => value.trim()
            .replace(/[۰-۹]/g, digit => digit.charCodeAt(0) - 0x06F0)
            .replace(/[٠-٩]/g, digit => digit.charCodeAt(0) - 0x0660));
        if (values.length !== Number(form.elements.count.value) || values.some(v => !/^\d+$/.test(v) || +v < 1 || +v > 1440)) {
            event.preventDefault();
            durations.setCustomValidity(durations.dataset.error);
            durations.reportValidity();
        }
    });
}
document.querySelectorAll("[data-confirm]").forEach(form => form.onsubmit = () => confirm(form.dataset.confirm));

