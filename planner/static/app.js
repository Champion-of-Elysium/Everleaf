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
const creation = document.querySelector("#create-material");
if (creation) {
    const group = document.querySelector("#package-rows");
    const format = creation.elements.format;
    if (format) {
        const syncFormat = () => {
            group.hidden = group.disabled = format.value !== "package";
        };
        format.addEventListener("change", syncFormat);
        syncFormat();
    }

    const rows = document.querySelector("#item-rows");
    const total = creation.elements.namedItem("items-TOTAL_FORMS");
    const template = document.querySelector("#empty-row");
    document.querySelector("#add-item").addEventListener("click", () => {
        rows.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__prefix__", total.value));
        total.value = rows.children.length;
        rows.lastElementChild.querySelector("input").focus();
    });
    rows.addEventListener("click", event => {
        if (!event.target.matches(".remove-row")) return;
        event.target.closest(".package-row").remove();
        Array.from(rows.children).forEach((row, index) => {
            row.querySelectorAll("input, label").forEach(element => {
                for (const attr of ["id", "for", "name", "aria-describedby"]) {
                    if (element.hasAttribute(attr)) {
                        element.setAttribute(attr, element.getAttribute(attr).replace(/items-\d+-/, "items-" + index + "-"));
                    }
                }
            });
        });
        total.value = rows.children.length;
    });
}

const materialDialog = document.querySelector("#material-dialog");
const playbackDialog = document.querySelector("#playback-speed-dialog");
function askPlaybackSpeed(materialForm) {
    if (!playbackDialog) return Promise.resolve(null);
    const form = playbackDialog.querySelector("form");
    const speed = form.elements.namedItem("playback_speed");
    const seconds = Number(materialForm.dataset.duration);
    speed.value = materialForm.dataset.playbackSpeed || "1";
    const preview = () => {
        const total = speed.validity.valid ? Math.round(seconds / Number(speed.value)) : null;
        playbackDialog.querySelector("output").textContent = total === null ? "—" :
            [Math.floor(total / 3600), Math.floor(total / 60) % 60, total % 60]
                .map(value => String(value).padStart(2, "0")).join(":");
    };
    speed.oninput = preview;
    preview();
    playbackDialog.querySelector("#playback-missing-duration").hidden = seconds > 0;
    playbackDialog.querySelectorAll("[data-cancel-speed]").forEach(button => {
        button.onclick = () => playbackDialog.close();
    });
    playbackDialog.returnValue = "";
    return new Promise(resolve => {
        playbackDialog.addEventListener("close", () => {
            resolve(playbackDialog.returnValue === "save" ? speed.value : null);
        }, {once: true});
        playbackDialog.showModal();
    });
}
document.querySelectorAll(".material-check").forEach(form => {
    const checkbox = form.elements.done;
    checkbox.addEventListener("change", async () => {
        const data = new FormData(form);
        const error = document.querySelector("#completion-error");
        checkbox.disabled = true;
        error.hidden = true;
        try {
            let speed;
            if (checkbox.checked && form.dataset?.playbackSpeed !== undefined) {
                speed = await askPlaybackSpeed(form);
                if (speed === null) {
                    checkbox.checked = false;
                    return;
                }
                data.set("playback_speed", speed);
            }
            const response = await fetch(form.getAttribute("action"), {
                method: "POST", body: data, headers: {Accept: "application/json"},
            });
            if (!response.ok) throw new Error("Completion was not saved");
            const saved = await response.json();
            checkbox.checked = saved.done;
            if (speed) form.dataset.playbackSpeed = speed;
            for (const total of saved.video_totals || []) {
                document.querySelectorAll("[data-video-name]").forEach(row => {
                    if (row.dataset.videoName === total.name) {
                        row.querySelector("[data-video-total]").textContent = total.total;
                        row.querySelector("[data-video-completed]").textContent = total.completed;
                    }
                });
            }
        } catch {
            checkbox.checked = !checkbox.checked;
            error.hidden = false;
        } finally {
            checkbox.disabled = false;
        }
    });
});
if (materialDialog) {
    materialDialog.addEventListener("cancel", () => window.location.replace(materialDialog.dataset.back));
    materialDialog.showModal();
}
document.querySelectorAll("[data-confirm]").forEach(form => form.onsubmit = () => confirm(form.dataset.confirm));

document.querySelectorAll("[data-course-expand]").forEach(button => {
    button.addEventListener("click", () => {
        const details = document.getElementById(button.getAttribute("aria-controls"));
        details.hidden = !details.hidden;
        button.setAttribute("aria-expanded", String(!details.hidden));
        button.setAttribute("aria-label", details.hidden ? button.dataset.expand : button.dataset.collapse);
    });
});

const completionDateDialog = document.querySelector("#completion-date-dialog");
if (completionDateDialog) {
    const form = completionDateDialog.querySelector("form");
    document.querySelectorAll("[data-completion-date]").forEach(button => {
        button.addEventListener("click", () => {
            form.reset();
            form.elements.namedItem("item").value = button.dataset.item;
            form.querySelectorAll(".errorlist").forEach(error => error.remove());
            completionDateDialog.showModal();
            form.elements.completion_date.focus();
        });
    });
    completionDateDialog.querySelectorAll("[data-close-date]").forEach(button => {
        button.addEventListener("click", () => completionDateDialog.close());
    });
    if (completionDateDialog.hasAttribute("data-open")) completionDateDialog.showModal();
}

